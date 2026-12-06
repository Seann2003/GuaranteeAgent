import { test, expect, devices, type Page, type APIRequestContext, type Locator } from "@playwright/test";
import { writeFile } from "node:fs/promises";
import { join } from "node:path";
import { parseEventLogs, isAddressEqual, type Address, type Hex } from "viem";
import {
  rpc, assertDeployment, assertTransfer, tokenBalance, supply, position, receipt, matureLoan,
  vaultAbi, type ConfirmedAction, type Deployment,
} from "./chain";

type Demo = { id: string; slug: string; demoToken: string; deployment: Deployment };
type Agent = { id: string; roleLabel: string; name: string; wallet: Address };
type Guarantee = { guarantorId: string; maxClaimBaseUnits: string; claimedBaseUnits: string };
type Loan = {
  id: string; chainLoanId: Hex; fundedAmountBaseUnits: string; outstandingAmountBaseUnits: string;
  borrowerCollateralBaseUnits: string; recoveryBaseUnits: string; lossBaseUnits: string;
  maturityTimestamp: number; status: string; guarantees: Guarantee[]; transactions: ConfirmedAction[];
};
type Replay = {
  seq: number; type: string; amountBaseUnits: string; mode: string; transactionHash?: string;
};

const requested = 1_000_000_000n;
const evidence = process.env.AGN_EVIDENCE_DIR!;

async function api<T>(request: APIRequestContext, path: string, demo: Demo): Promise<T> {
  const response = await request.get(process.env.AGN_API_URL + path, {
    headers: { Authorization: `Bearer ${demo.demoToken}` }, timeout: 8000,
  });
  expect(response.status()).toBe(200);
  return response.json();
}

async function clickAndReadPost(page: Page, button: Locator, suffix: RegExp, status: number) {
  await expect(button).toBeVisible();
  const [response] = await Promise.all([
    page.waitForResponse(response => response.request().method() === "POST" &&
      suffix.test(new URL(response.url()).pathname)),
    button.click(),
  ]);
  expect(response.status()).toBe(status);
  return response.json();
}

async function createDemo(page: Page): Promise<Demo> {
  await page.goto("/");
  const demo: Demo = await clickAndReadPost(page, page.getByRole("button", { name: "Create demo", exact: true }),
    /\/v1\/organizations\/demo$/, 200);
  await expect(page).toHaveURL(/\/overview$/);
  await expect(page.getByTestId("mode")).toHaveText("Local-chain execution");
  await assertDeployment(demo.deployment);
  return demo;
}

function confirmed(loan: Loan, type: ConfirmedAction["type"]) {
  const matches = loan.transactions.filter(event => event.type === type);
  expect(matches.length).toBeGreaterThan(0);
  const events = new Set(matches.map(event => `${event.chainId}/${event.transactionHash}/${event.logIndex}`));
  expect(events.size).toBe(matches.length);
  return matches.at(-1)!;
}

async function fund(page: Page, request: APIRequestContext) {
  const demo = await createDemo(page);
  const { deployment: { token, collateralVault, liquidityVault } } = demo;
  const { agents } = await api<{ agents: Agent[] }>(request, `/v1/organizations/${demo.id}/network`, demo);
  expect(agents.length).toBeGreaterThanOrEqual(6);
  const borrower = agents.find(agent => agent.roleLabel === "undersupplied-borrower")!;
  await expect(page.getByTestId("agent-count")).toHaveText(String(agents.length));
  await page.getByRole("link", { name: borrower.name, exact: true }).click();
  await expect(page.getByRole("heading", { name: borrower.name, exact: true })).toBeVisible();
  for (const name of ["own-debt", "collateral-free", "collateral-locked", "reserve", "active-guarantees"]) {
    await expect(page.getByTestId(name)).toBeVisible();
  }

  await page.getByRole("button", { name: "Request credit" }).click();
  await page.getByLabel("Requested amount (base units)").fill(requested.toString());
  await page.getByLabel("Duration (seconds)").fill("600");
  await page.getByLabel("Purpose").fill("Browser acceptance job");
  const { plans } = await clickAndReadPost(page, page.getByRole("button", { name: "Compare plans" }),
    /\/v1\/credit-requests\/[^/]+\/compare$/, 200);
  await expect(page).toHaveURL(/\/compare(?:[/?]|$)/);
  expect(plans.map((plan: { method: string }) => plan.method).sort()).toEqual(
    ["fixed", "guarded_proportional", "isolated", "risk_scored"],
  );
  for (const plan of plans) {
    const panel = page.getByTestId(`plan-${plan.method}`);
    await expect(panel.getByTestId("requested")).toHaveAttribute("data-amount", requested.toString());
    await expect(panel.getByTestId("funded")).toHaveAttribute("data-amount", plan.fundedBaseUnits);
    await expect(panel.getByTestId("shortfall")).toHaveAttribute("data-amount", plan.shortfallBaseUnits);
    expect(BigInt(plan.fundedBaseUnits) + BigInt(plan.shortfallBaseUnits)).toBe(requested);
  }
  const isolated = plans.find((plan: { method: string }) => plan.method === "isolated");
  const plan = plans.find((item: { method: string }) => item.method === "risk_scored");
  expect(["rejected", "partial"]).toContain(isolated.status);
  expect(isolated.fundedBaseUnits).toBe("300000000");
  const funded = BigInt(plan.fundedBaseUnits);
  expect(funded).toBeGreaterThan(300_000_000n);
  const participants = [borrower, ...plan.commitments.map((pledge: Guarantee) =>
    agents.find(agent => agent.id === pledge.guarantorId)!)];
  expect(participants.length).toBeGreaterThan(1);

  const cash = await tokenBalance(token, liquidityVault);
  const balance = await tokenBalance(token, borrower.wallet);
  const total = await supply(token);
  const deposits = await Promise.all(participants.map(agent => position(collateralVault, agent.wallet)));
  const approval = page.getByTestId("plan-risk_scored").getByRole("button", { name: "Approve guarantee" });
  const accepted = await clickAndReadPost(page, approval, /\/v1\/plans\/[^/]+\/accept$/, 200);
  expect(accepted.intents.length).toBeGreaterThan(0);
  expect(await tokenBalance(token, borrower.wallet)).toBe(balance);
  expect(await tokenBalance(token, liquidityVault)).toBe(cash);
  await expect(page.getByTestId("loan-status").filter({ hasText: /^Active$/ })).toHaveCount(0);
  await page.getByRole("button", { name: "Fund loan" }).click();
  await expect(page.getByTestId("loan-status")).toHaveText("Active");
  const id = await page.getByTestId("loan-status").getAttribute("data-loan-id");
  expect(id).toBeTruthy();
  const loan = await api<Loan>(request, `/v1/loans/${id}`, demo);
  expect(loan.status).toBe("active");
  expect(await tokenBalance(token, borrower.wallet)).toBe(balance + funded);
  expect(await tokenBalance(token, liquidityVault)).toBe(cash - funded);
  expect(loan.fundedAmountBaseUnits).toBe(funded.toString());
  expect(loan.outstandingAmountBaseUnits).toBe(funded.toString());
  expect(loan.borrowerCollateralBaseUnits).toBe(plan.borrowerCollateralBaseUnits);
  const caps = (pledges: Guarantee[]) => pledges.map(
    item => [item.guarantorId, item.maxClaimBaseUnits].join(":"),
  ).sort();
  expect(caps(loan.guarantees)).toEqual(caps(plan.commitments));
  const amounts = [BigInt(plan.borrowerCollateralBaseUnits),
    ...plan.commitments.map((item: Guarantee) => BigInt(item.maxClaimBaseUnits))];
  for (const [i, agent] of participants.entries()) {
    const [free, locked] = deposits[i];
    expect(await position(collateralVault, agent.wallet)).toEqual([free - amounts[i], locked + amounts[i]]);
  }
  const action = confirmed(loan, "LOAN_FUNDED");
  await assertTransfer(demo.deployment, action, loan.chainLoanId, "LoanFunded",
    borrower.wallet, liquidityVault, borrower.wallet, funded);
  await expect(page.getByTestId("transaction-hash").filter({ hasText: action.transactionHash })).toBeVisible();
  expect(await supply(token)).toBe(total);
  return { demo, borrower, loan, funded, cash, balance, total, participants, deposits };
}

async function runScenario(page: Page, request: APIRequestContext, demo: Demo) {
  await page.getByRole("link", { name: "Risk Lab", exact: true }).click();
  await expect(page.getByTestId("mode")).toHaveText("Simulation");
  await page.getByRole("button", { name: "Load cascade scenario" }).click();
  await page.getByLabel("Seed", { exact: true }).fill("713");
  await page.getByLabel("Guarantee strategy").selectOption("risk_scored");
  const shock = page.getByRole("slider", { name: "Collateral shock" });
  await shock.focus();
  await shock.press("ArrowRight");
  const { id, inputs } = await clickAndReadPost(page, page.getByRole("button", { name: "Run simulation" }),
    /\/v1\/simulations$/, 202);
  expect(inputs.seed).toBe(713);
  expect(inputs.strategy).toBe("risk_scored");
  expect(inputs.initialDefaultAgentIds.length).toBeGreaterThan(0);
  expect(inputs.dependencies.length).toBeGreaterThanOrEqual(2);
  expect(inputs.priceShocksBps.mockUSDC).toBe(Number(await shock.inputValue()));
  await expect(page.getByTestId("simulation-status")).toHaveText("Completed");
  const run = await api<{ metrics: { propagationRounds: number } }>(request, `/v1/simulations/${id}`, demo);
  expect(run.metrics.propagationRounds).toBeGreaterThanOrEqual(2);

  const response = await request.get(process.env.AGN_API_URL + `/v1/simulations/${id}/events`, {
    headers: { Authorization: `Bearer ${demo.demoToken}` }, timeout: 10000,
  });
  expect(response.headers()["content-type"]).toContain("text/event-stream");
  const events: Replay[] = (await response.text()).split(/\r?\n/)
    .filter(line => line.startsWith("data:")).map(line => JSON.parse(line.slice(5)));
  expect(events.length).toBeGreaterThan(2);
  expect(events.every(event => event.mode === "simulation" && !event.transactionHash)).toBe(true);
  await expect(page.getByTestId("transaction-hash")).toHaveCount(0);
  return { id, events };
}

async function replay(page: Page, events: Replay[], desktop: boolean) {
  const graph = page.getByTestId("network-graph");
  const log = page.getByTestId("event-log");
  const button = (name: string) => page.getByRole("button", { name, exact: true });
  if (desktop) {
    await button("3D view").click();
    await expect(graph.locator("canvas")).toBeVisible();
    await expect(graph.getByRole("button", { name: "Inspect lender vault" })).toBeVisible();
  }
  await button("Reset").click();
  const cursor = async (seq: number) => {
    await expect(graph).toHaveAttribute("data-seq", String(seq));
    await expect(log).toHaveAttribute("data-seq", String(seq));
    if (seq) {
      const active = log.locator(`[aria-current="true"][data-seq="${seq}"]`);
      await expect(active).toHaveAttribute("data-event-type", events[seq - 1].type);
      await expect(active).toHaveAttribute("data-amount", events[seq - 1].amountBaseUnits);
      await expect(graph).toHaveAttribute("data-event-type", events[seq - 1].type);
    }
  };
  await cursor(0);
  await button("Step").click();
  await cursor(1);
  await button("Play").click();
  await expect(button("Pause")).toBeEnabled();
  await button("Pause").click();
  const paused = await graph.getAttribute("data-seq");
  await expect(log).toHaveAttribute("data-seq", paused!);
  const seek = page.getByRole("slider", { name: "Replay position" });
  await seek.focus();
  await seek.press("End");
  await cursor(events.length);
  await button("2D / table view").click();
  await expect(graph.getByRole("table", { name: "Network positions" })).toBeVisible();
  const inspect = graph.getByRole("button", { name: /^Inspect agent / }).first();
  await inspect.focus();
  await inspect.press("Enter");
  const panel = page.getByRole("region", { name: "Agent inspector" });
  await expect(panel.getByTestId("collateral-locked")).toHaveAttribute("data-amount", /^\d+$/);
  await cursor(events.length);
  await button("Reset").click();
  await cursor(0);
}

test("funds and repays a guaranteed loan, then replays a separate cascade", async ({ page, request }) => {
  const flow = await fund(page, request);
  const { demo, borrower, loan, funded, cash, balance, total, participants, deposits } = flow;
  const { token, collateralVault, liquidityVault } = demo.deployment;
  const partial = funded / 3n;
  await page.getByLabel("Repayment amount (base units)").fill(partial.toString());
  await page.getByRole("button", { name: "Repay", exact: true }).click();
  await expect(page.getByTestId("outstanding")).toHaveAttribute("data-amount", (funded - partial).toString());
  const interim = await api<Loan>(request, `/v1/loans/${loan.id}`, demo);
  expect(interim.status).toBe("active");
  expect(interim.outstandingAmountBaseUnits).toBe((funded - partial).toString());
  const firstPayment = confirmed(interim, "REPAYMENT_RECEIVED");
  await assertTransfer(demo.deployment, firstPayment, loan.chainLoanId,
    "RepaymentReceived", borrower.wallet, borrower.wallet, liquidityVault, partial);
  for (const [i, agent] of participants.entries()) {
    expect((await position(collateralVault, agent.wallet))[1]).toBeGreaterThan(deposits[i][1]);
  }
  await page.getByLabel("Repayment amount (base units)").fill((funded - partial).toString());
  await page.getByRole("button", { name: "Repay", exact: true }).click();
  await expect(page.getByTestId("loan-status")).toHaveText("Repaid");
  const paid = await api<Loan>(request, `/v1/loans/${loan.id}`, demo);
  expect(paid).toMatchObject({ status: "repaid", outstandingAmountBaseUnits: "0" });
  const finalPayment = confirmed(paid, "REPAYMENT_RECEIVED");
  expect(finalPayment.transactionHash).not.toBe(firstPayment.transactionHash);
  await assertTransfer(demo.deployment, finalPayment, loan.chainLoanId,
    "RepaymentReceived", borrower.wallet, borrower.wallet, liquidityVault, funded - partial);
  for (const [i, agent] of participants.entries()) {
    expect(await position(collateralVault, agent.wallet)).toEqual(deposits[i]);
  }
  await expect(page.getByTestId("released-collateral")).toHaveAttribute("data-amount", funded.toString());
  expect(await tokenBalance(token, liquidityVault)).toBe(cash);
  expect(await tokenBalance(token, borrower.wallet)).toBe(balance);
  expect(await supply(token)).toBe(total);
  const before = await rpc.getBlockNumber({ cacheTime: 0 });
  const { id, events } = await runScenario(page, request, demo);
  await replay(page, events, true);
  await page.getByRole("button", { name: "3D view", exact: true }).click();
  await page.getByRole("button", { name: "Step", exact: true }).click();
  await page.screenshot({ path: join(evidence, "desktop.png") });
  expect(await rpc.getBlockNumber({ cacheTime: 0 })).toBe(before);
  await writeFile(join(evidence, "repaid.json"), JSON.stringify({
    organizationId: demo.id, loanId: paid.id, runId: id, payment: finalPayment,
    caps: paid.guarantees.map(item => item.maxClaimBaseUnits), funded: funded.toString(), eventCount: events.length,
  }));
});

test("settles a matured default with bounded real claims", async ({ page, request }) => {
  const { demo, loan, funded, cash, total, balance, borrower, participants, deposits } = await fund(page, request);
  const { token, collateralVault, liquidityVault, loanManager } = demo.deployment;
  const settle = page.getByRole("button", { name: "Settle default", exact: true });
  await expect(settle).toBeDisabled();
  await matureLoan(loan.maturityTimestamp);
  await page.reload();
  await expect(settle).toBeEnabled();
  await settle.click();
  await expect(page.getByTestId("loan-status")).toHaveText("Default settled");
  await expect(settle).toBeDisabled();
  const settled = await api<Loan>(request, `/v1/loans/${loan.id}`, demo);
  expect(settled).toMatchObject({ status: "defaulted", outstandingAmountBaseUnits: "0" });
  const recovery = BigInt(settled.recoveryBaseUnits);
  const loss = BigInt(settled.lossBaseUnits);
  expect(recovery + loss).toBe(funded);
  const action = confirmed(settled, "DEFAULT_SETTLED");
  const mined = await receipt(demo.deployment, action);
  const defaultLog = parseEventLogs({ abi: vaultAbi, eventName: "DefaultSettled", logs: mined.logs })
    .find(log => isAddressEqual(log.address, loanManager) && log.logIndex === action.logIndex);
  expect(defaultLog?.args).toEqual({ loanId: loan.chainLoanId, recovery, loss });
  const claims = parseEventLogs({ abi: vaultAbi, eventName: "GuaranteeClaimed", logs: mined.logs })
    .filter(log => isAddressEqual(log.address, loanManager) && log.args.loanId === loan.chainLoanId);
  expect(claims.length).toBeGreaterThan(0);
  expect(new Set(claims.map(claim => claim.args.guarantor.toLowerCase())).size).toBe(claims.length);
  expect(claims.reduce((sum, claim) => sum + claim.args.amount, 0n) +
    BigInt(loan.borrowerCollateralBaseUnits)).toBe(recovery);
  expect(await tokenBalance(token, borrower.wallet)).toBe(balance + funded);
  for (const [i, agent] of participants.entries()) {
    const [free, locked] = deposits[i];
    const used = i === 0 ? BigInt(loan.borrowerCollateralBaseUnits) :
      claims.find(claim => isAddressEqual(claim.args.guarantor, agent.wallet))?.args.amount ?? 0n;
    expect(await position(collateralVault, agent.wallet)).toEqual([free - used, locked]);
    if (i > 0) {
      const guarantee = settled.guarantees.find(value => value.guarantorId === agent.id)!;
      expect(guarantee.maxClaimBaseUnits).toBe(loan.guarantees.find(value => value.guarantorId === agent.id)?.maxClaimBaseUnits);
      expect(guarantee.claimedBaseUnits).toBe(used.toString());
      expect(used).toBeLessThanOrEqual(BigInt(guarantee.maxClaimBaseUnits));
    }
  }
  expect(await tokenBalance(token, liquidityVault)).toBe(cash - funded + recovery);
  expect(await supply(token)).toBe(total);
  await writeFile(join(evidence, "defaulted.json"), JSON.stringify({
    organizationId: demo.id, loanId: settled.id, payment: action,
    caps: settled.guarantees.map(item => item.maxClaimBaseUnits), funded: funded.toString(),
  }));
});

test.describe("mobile", () => {
  test.use({ viewport: devices["iPhone 13"].viewport, isMobile: true, hasTouch: true, reducedMotion: "reduce" });
  test("mobile navigation and shared accessible replay", async ({ page, request }) => {
    const demo = await createDemo(page);
    for (const name of ["Overview", "Network", "Compare", "Settlement", "Settings"]) {
      await page.getByRole("link", { name, exact: true }).click();
      await expect(page.getByRole("heading", { name, exact: true })).toBeVisible();
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(
        page.viewportSize()!.width,
      );
    }
    const policyPath = `/v1/organizations/${demo.id}/policy`;
    const previous = await api<{ reserveFloorBps: number }>(request, policyPath, demo);
    const updated = previous.reserveFloorBps < 10000 ? previous.reserveFloorBps + 1 : 9999;
    await page.getByLabel("Reserve floor (basis points)").fill(String(updated));
    await page.getByRole("button", { name: "Save policy", exact: true }).click();
    await expect.poll(() => api<{ reserveFloorBps: number }>(request, policyPath, demo))
      .toMatchObject({ reserveFloorBps: updated });
    await page.reload();
    await expect(page.getByLabel("Reserve floor (basis points)")).toHaveValue(String(updated));
    const { events } = await runScenario(page, request, demo);
    await replay(page, events, false);
    await expect(page.getByTestId("network-graph").locator("canvas")).toHaveCount(0);
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(
      page.viewportSize()!.width,
    );
    await page.getByRole("button", { name: "Step", exact: true }).click();
    await page.screenshot({ path: join(evidence, "mobile.png") });
  });
});
