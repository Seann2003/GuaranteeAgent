"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useMemo, useState, useSyncExternalStore, type FormEvent, type ReactNode } from "react";
import { api, methods, money, post, read, sum, write, type Agent, type Loan, type Network, type Plan, type Session } from "./model";
import { RiskLab } from "./risk-lab";
import { NetworkReplay } from "./replay";

const sections = {
  overview: "Overview", network: "Network", compare: "Compare",
  "risk-lab": "Risk Lab", settlement: "Settlement", settings: "Settings",
};

export function Amount({ label, value, test }: { label: string; value: string; test?: string }) {
  return <div className="amount"><span>{label}</span><strong data-testid={test} data-amount={value}>{money(value)}</strong></div>;
}

export function AgentMetrics({ agent }: { agent: Agent }) {
  return <div className="metrics compact">
    <Amount label="Own debt" value={agent.ownDebtBaseUnits} test="own-debt" />
    <Amount label="Free collateral" value={agent.collateralFreeBaseUnits} test="collateral-free" />
    <Amount label="Locked collateral" value={agent.collateralLockedBaseUnits} test="collateral-locked" />
    <Amount label="Operating reserve" value={agent.reserveBaseUnits} test="reserve" />
    <div className="amount"><span>Active guarantees</span><strong data-testid="active-guarantees">{agent.activeGuarantees.length}</strong></div>
  </div>;
}

export function useAction() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function act(action: () => Promise<void>) {
    setBusy(true);
    setError("");
    try { await action(); }
    catch (failure) { setError(failure instanceof Error ? failure.message : "Request failed"); }
    finally { setBusy(false); }
  }
  return { act, busy, error };
}

const subscribeSession = () => () => {};
const getSession = () => sessionStorage.getItem("agn-session");
const getServerSession = () => undefined;

export function Dashboard({ section, agentId }: { section: string; agentId?: string }) {
  const router = useRouter();
  const stored = useSyncExternalStore(subscribeSession, getSession, getServerSession);
  const session = useMemo(() => typeof stored === "string" ? JSON.parse(stored) as Session : stored, [stored]);
  const [network, setNetwork] = useState<Network>();
  const [error, setError] = useState("");
  const { act, busy, error: actionError } = useAction();
  useEffect(() => {
    if (session && section !== "home") {
      let keep = true;
      api<Network>("/organizations/" + session.id + "/network", session)
        .then(data => { if (keep) setNetwork(data); })
        .catch(failure => { if (keep) setError(failure.message); });
      return () => { keep = false; };
    }
  }, [section, session]);

  async function create() {
    const demo = await api<Session>("/organizations/demo", null, post());
    for (const key of ["comparison", "accepted", "loan", "run"]) write(key, null);
    write("session", demo);
    router.push("/overview");
  }

  if (section === "home" || session === null) {
    return <div className="landing">
      <div className="landing-nav"><Brand /><span className="mode">Local demo</span></div>
      <main className="landing-main">
        <div className="landing-grid" aria-hidden="true"><div /><div /><div /><div /><div /><div /></div>
        <p className="eyebrow">Collateral-backed agent finance</p>
        <h1>Agent Guarantee<br />Network</h1>
        <p>Allocate credit across an agent fleet, fund loans with mock tokens, and replay how a default can spread through the network.</p>
        <div className="controls">
          <button className="primary" disabled={busy} onClick={() => void act(create)}>{busy ? "Creating demo…" : "Create demo"}</button>
          {session && <Link className="button" href="/overview">Resume demo</Link>}
        </div>
        {actionError && <p role="alert">{actionError}</p>}
      </main>
    </div>;
  }

  const agent = network?.agents.find(item => item.id === agentId);
  const title = agent?.name ?? (section === "agents" ? "Agent detail" : sections[section as keyof typeof sections]);
  let content: ReactNode = <p role="status">Loading organization…</p>;
  if (error) content = <div className="panel"><p role="alert">{error}</p><Link href="/">Return to demo setup</Link></div>;
  if (session && network && !error) {
    if (section === "overview") content = <Overview network={network} />;
    if (section === "agents") content = agent ? <Profile agent={agent} session={session} /> : <p>Agent unavailable.</p>;
    if (section === "network") content = <LiveNetwork network={network} session={session} />;
    if (section === "compare") content = <Compare network={network} session={session} />;
    if (section === "settlement") content = <Settlement session={session} agents={network.agents} />;
    if (section === "risk-lab") content = <RiskLab session={session} network={network} />;
    if (section === "settings") content = <Settings session={session} network={network} />;
  }

  return <div className="shell">
    <aside className="sidebar">
      <Brand />
      <nav aria-label="Main navigation">
        {Object.entries(sections).map(([path, label], index) => <Link key={path} href={"/" + path}
          aria-current={section === path ? "page" : undefined}><span aria-hidden="true">{["▦", "◇", "≋", "◉", "↔", "⚙"][index]}</span>{label}</Link>)}
      </nav>
      <div className="sidebar-foot"><i /> Anvil · 31337</div>
    </aside>
    <main className="main">
      <header className="page-head"><div><p className="eyebrow">Agent Guarantee Network</p><h1>{title}</h1></div>
        <span className={"mode " + (section === "risk-lab" ? "simulation" : "")} data-testid="mode">
          {section === "risk-lab" ? "Simulation" : "Local-chain execution"}</span>
      </header>
      {content}
    </main>
  </div>;
}

function Brand() {
  return <Link href="/" className="brand"><span className="brand-mark" aria-hidden="true">◈</span><span>AGN<small>AGENT GUARANTEE NETWORK</small></span></Link>;
}

function Overview({ network }: { network: Network }) {
  const { agents } = network;
  return <>
    <div className="metrics">
      <Amount label="Available lender cash" value={network.lenderCashBaseUnits} />
      <Amount label="Outstanding credit" value={sum(agents.map(agent => agent.ownDebtBaseUnits))} />
      <Amount label="Collateral in custody" value={sum(agents.flatMap(agent => [agent.collateralFreeBaseUnits, agent.collateralLockedBaseUnits]))} />
      <Amount label="Guarantee exposure" value={sum(network.edges.map(edge => edge.amountBaseUnits))} />
    </div>
    <div className="section-head"><h2>Agent fleet <span data-testid="agent-count">{agents.length}</span></h2><Link className="button" href="/network">Open network</Link></div>
    <div className="cards">
      {agents.map(agent => <article className="panel agent-card" key={agent.id}>
        <div className="agent-icon" aria-hidden="true">◇</div><div><span className="eyebrow">{agent.sector}</span>
          <h3><Link href={"/agents/" + agent.id}>{agent.name}</Link></h3><p>{agent.roleLabel.replaceAll("-", " ")}</p></div>
        <Amount label="Free collateral" value={agent.collateralFreeBaseUnits} />
      </article>)}
    </div>
  </>;
}

function Profile({ agent, session }: { agent: Agent; session: Session }) {
  const [request, showRequest] = useState(false);
  return <>
    <div className="panel"><h2>{agent.sector}</h2><p className="address">{agent.wallet}</p><AgentMetrics agent={agent} /></div>
    <div className="section-head"><h2>Credit request</h2><button className="primary" onClick={() => showRequest(!request)}>{request ? "Close request" : "Request credit"}</button></div>
    {request && <CreditForm session={session} agents={[agent]} />}
  </>;
}

function CreditForm({ session, agents, onCompared }: { session: Session; agents: Agent[]; onCompared?: (result: Comparison) => void }) {
  const router = useRouter();
  const { act, busy, error } = useAction();
  async function submit(form: FormData) {
    const borrowerId = String(form.get("borrower"));
    const credit = await api<{ id: string }>("/credit-requests", session, {
      ...post({ borrowerId, amountBaseUnits: form.get("amount"), durationSeconds: Number(form.get("duration")), purpose: form.get("purpose") }),
      headers: { "Idempotency-Key": crypto.randomUUID() },
    });
    const { plans } = await api<{ plans: Plan[] }>("/credit-requests/" + credit.id + "/compare", session, post());
    const result = { plans, requestId: credit.id };
    write("comparison", result);
    if (onCompared) onCompared(result);
    else router.push("/compare");
  }
  return <form className="panel form-grid" onSubmit={event => { event.preventDefault(); const form = new FormData(event.currentTarget); void act(() => submit(form)); }}>
    <label>Borrower<select name="borrower">{agents.map(agent => <option value={agent.id} key={agent.id}>{agent.name}</option>)}</select></label>
    <label>Requested amount (base units)<input name="amount" inputMode="numeric" pattern="[1-9][0-9]*" required defaultValue="1000000000" /></label>
    <label>Duration (seconds)<input name="duration" type="number" min="1" max="604800" required defaultValue="600" /></label>
    <label>Purpose<input name="purpose" maxLength={240} required defaultValue="Demo compute job" /></label>
    <div className="full"><button className="primary" disabled={busy}>Compare plans</button></div>
    {error && <p role="alert" className="full">{error}</p>}
  </form>;
}

type Comparison = { plans: Plan[]; requestId: string };
function Compare({ network, session }: { network: Network; session: Session }) {
  const router = useRouter();
  const [comparison, setComparison] = useState(() => read<Comparison>("comparison"));
  const [approved, setApproved] = useState(() => read<string>("accepted") ?? "");
  const { act, busy, error } = useAction();

  async function approve(plan: Plan) {
    await api("/plans/" + plan.id + "/accept", session, post());
    write("accepted", plan.id);
    setApproved(plan.id);
  }

  async function fund() {
    const loan = await api<Loan>("/plans/" + approved + "/fund", session, post());
    write("loan", loan.id);
    write("accepted", null);
    router.push("/settlement");
  }

  async function match(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!comparison) return;
    const form = new FormData(event.currentTarget);
    await act(async () => {
      const { plans } = await api<{ plans: Plan[] }>("/credit-requests/" + comparison.requestId + "/compare", session,
        post({ matchedCreditBaseUnits: form.get("matched") || null, allowPartial: !form.has("require-full") }));
      const result = { ...comparison, plans };
      write("comparison", result);
      write("accepted", null);
      setComparison(result);
      setApproved("");
    });
  }

  return <>
    {!comparison && <CreditForm agents={network.agents} session={session} onCompared={result => { setComparison(result); setApproved(""); }} />}
    {comparison && <>
      <form className="panel controls match" onSubmit={match}>
        <label>Matched funding amount (base units)<input name="matched" pattern="[1-9][0-9]*" inputMode="numeric" placeholder="Optional" /></label>
        <label className="check"><input type="checkbox" name="require-full" /> Require target funding</label>
        <button disabled={busy}>Recalculate</button>
      </form>
      <div className="cards plans">
        {comparison.plans.map(plan => <article className="panel" key={plan.id} data-testid={"plan-" + plan.method}>
          <span className={"badge " + plan.status}>{plan.status}</span><h2>{methods[plan.method]}</h2>
          <div className="metrics compact">
            <Amount label="Requested" value={plan.requestedBaseUnits} test="requested" /><Amount label="Fundable" value={plan.fundedBaseUnits} test="funded" />
            <Amount label="Shortfall" value={plan.shortfallBaseUnits} test="shortfall" /><Amount label="Worst-case claims" value={plan.claimRisk.worstCaseClaimBaseUnits} />
          </div>
          <p>{plan.assumptions[0]}</p>
          <ul>{plan.commitments.map(pledge => <li key={pledge.guarantorId}>{network.agents.find(agent => agent.id === pledge.guarantorId)?.name} · {money(pledge.maxClaimBaseUnits)} cap</li>)}</ul>
          <button disabled={busy || plan.status === "rejected"} onClick={() => void act(() => approve(plan))}>
            {approved === plan.id ? "Approved" : "Approve guarantee"}</button>
        </article>)}
      </div>
      {approved && <div className="panel controls"><p>Approved terms are ready for local execution. Funding locks the listed caps and transfers lender cash.</p>
        <button className="primary" disabled={busy} onClick={() => void act(fund)}>Fund loan</button></div>}
      <details className="panel"><summary>New credit request</summary><CreditForm agents={network.agents} session={session} onCompared={result => {
        write("accepted", null); setComparison(result); setApproved("");
      }} /></details>
    </>}
    {error && <p role="alert">{error}</p>}
  </>;
}

function Settlement({ session, agents }: { session: Session; agents: Agent[] }) {
  const [loans, setLoans] = useState<Loan[]>([]);
  const [selected, setSelected] = useState("");
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [repayment, setRepayment] = useState("");
  const { act, busy, error } = useAction();
  const loan = loans.find(item => item.id === selected);

  useEffect(() => {
    let keep = true;
    api<{ loans: Loan[] }>("/loans", session).then(({ loans }) => {
      if (!keep) return;
      const saved = read<string>("loan");
      const item = loans.find(loan => loan.id === saved) ?? loans[0];
      setLoans(loans);
      setSelected(item?.id ?? "");
      setRepayment(item?.outstandingAmountBaseUnits ?? "");
    }).catch(failure => { if (keep) setLoadError(failure.message); })
      .finally(() => { if (keep) setLoading(false); });
    return () => { keep = false; };
  }, [session]);

  useEffect(() => {
    if (!loan || loan.status !== "active" || loan.canSettle) return;
    const timer = window.setInterval(() => {
      void api<Loan>("/loans/" + loan.id, session).then(value => {
        if (value.canSettle || value.status !== "active") {
          setLoans(items => items.map(item => item.id === value.id ? value : item));
        }
      }).catch(() => setLoadError("Could not refresh local chain status."));
    }, 4000);
    return () => window.clearInterval(timer);
  }, [loan, session]);

  async function change(path: string, body?: object) {
    if (!loan) return;
    const updated = await api<Loan>("/loans/" + loan.id + "/" + path, session, post(body));
    setLoans(items => items.map(item => item.id === updated.id ? updated : item));
    setRepayment(updated.outstandingAmountBaseUnits);
  }

  if (!loan) return <div className="panel">{loadError ? <p role="alert">{loadError}</p> :
    loading ? <p role="status">Loading confirmed loans…</p> : <p>No funded loans. <Link href="/compare">Compare credit plans</Link> to fund one.</p>}</div>;
  const statuses = { active: "Active", repaid: "Repaid", defaulted: "Default settled" };
  return <>
    <div className="panel">
      <label>Loan<select value={selected} onChange={event => {
        const id = event.target.value;
        setSelected(id); write("loan", id);
        setRepayment(loans.find(item => item.id === id)?.outstandingAmountBaseUnits ?? "");
      }}>{loans.map(item => <option key={item.id} value={item.id}>{agents.find(agent => agent.id === item.borrowerId)?.name} · {item.id.slice(0, 8)}</option>)}</select></label>
      <div className="section-head"><h2 data-testid="loan-status" data-loan-id={loan.id}>{statuses[loan.status]}</h2>
        <span>Maturity {new Date(loan.maturityTimestamp * 1000).toLocaleString()}</span></div>
      <div className="metrics compact">
        <Amount label="Funded" value={loan.fundedAmountBaseUnits} /><Amount label="Outstanding" value={loan.outstandingAmountBaseUnits} test="outstanding" />
        <Amount label="Released collateral" value={loan.releasedCollateralBaseUnits} test="released-collateral" />
        <Amount label="Recovered" value={loan.recoveryBaseUnits} /><Amount label="Lender loss" value={loan.lossBaseUnits} />
      </div>
      {loan.guarantees.length > 0 && <ul>{loan.guarantees.map(item => <li key={item.guarantorId}>
        {agents.find(agent => agent.id === item.guarantorId)?.name} · {money(item.maxClaimBaseUnits)} cap · {money(item.claimedBaseUnits)} claimed</li>)}</ul>}
      <form className="controls match" onSubmit={event => { event.preventDefault(); void act(() => change("repay", {
        amountBaseUnits: repayment, operationId: crypto.randomUUID(),
      })); }}>
        <label>Repayment amount (base units)<input value={repayment} inputMode="numeric" pattern="[1-9][0-9]*" required disabled={loan.status !== "active"}
          onChange={event => setRepayment(event.target.value)} /></label>
        <button className="primary" disabled={busy || loan.status !== "active"}>Repay</button>
        <button type="button" disabled={busy || !loan.canSettle} onClick={() => void act(() => change("settle"))}>Settle default</button>
      </form>
      {loan.status === "active" && !loan.canSettle && <details>
        <summary>Demo clock controls</summary>
        <p>Advance the shared local Anvil clock past this loan’s maturity to exercise default settlement.</p>
        <button type="button" disabled={busy} onClick={() => void act(() => change("advance-demo-clock"))}>Advance past maturity</button>
      </details>}
      {(error || loadError) && <p role="alert">{error || loadError}</p>}
    </div>
    <section className="panel"><h2>Confirmed transactions</h2><ul className="transactions">
      {loan.transactions.map((event, index) => <li key={index}><strong>{event.type.replaceAll("_", " ")}</strong>
        <code data-testid={event.type === "GUARANTEE_CLAIMED" ? undefined : "transaction-hash"}>{event.transactionHash}</code></li>)}</ul></section>
  </>;
}

function LiveNetwork({ network, session }: { network: Network; session: Session }) {
  const [events, setEvents] = useState<Loan["transactions"]>([]);
  const [error, setError] = useState("");
  useEffect(() => {
    void api<{ loans: Loan[] }>("/loans", session).then(({ loans }) => {
      const trace = loans.flatMap(loan => loan.transactions).sort((a, b) => {
        const block = BigInt(a.blockNumber ?? "0") - BigInt(b.blockNumber ?? "0");
        return block === 0n ? (a.logIndex ?? 0) - (b.logIndex ?? 0) : block < 0n ? -1 : 1;
      });
      setEvents(trace.map((event, index) => ({ ...event, seq: index + 1 })));
    }).catch(failure => setError(failure.message));
  }, [session]);
  return <>{error && <p role="alert">{error}</p>}<NetworkReplay network={network} edges={network.edges} events={events} /></>;
}

function Settings({ session, network }: { session: Session; network: Network }) {
  const path = "/organizations/" + session.id + "/policy";
  const [reserve, setReserve] = useState<number>();
  const [saved, setSaved] = useState("");
  const [loadError, setLoadError] = useState("");
  const { act, busy, error } = useAction();
  useEffect(() => {
    void api<{ reserveFloorBps: number }>(path, session).then(policy => setReserve(policy.reserveFloorBps)).catch(failure => setLoadError(failure.message));
  }, [path, session]);
  return <>
    <form className="panel form-grid" onSubmit={event => {
      event.preventDefault();
      const floor = new FormData(event.currentTarget).get("reserve");
      void act(async () => {
        const policy = await api<{ reserveFloorBps: number }>(path, session, { ...post({ reserveFloorBps: Number(floor) }), method: "PATCH" });
        setReserve(policy.reserveFloorBps); setSaved("Policy saved");
      });
    }}>
      <h2 className="full">Organization policy</h2>
      {reserve === undefined ? <p role="status">Loading policy…</p> : <label>Reserve floor (basis points)<input name="reserve" type="number" min="0" max="10000" required defaultValue={reserve} onChange={() => setSaved("")} /></label>}
      <div className="controls"><button className="primary" disabled={busy || reserve === undefined}>Save policy</button></div>
      {saved && <p role="status">{saved}</p>}{(error || loadError) && <p role="alert">{error || loadError}</p>}
    </form>
    <section className="panel"><h2>Local organization members</h2><p>Settlement asset · mockUSDC</p>
      <ul className="transactions">{network.agents.map(agent => <li key={agent.id}><strong>{agent.name}</strong><code>{agent.wallet}</code></li>)}</ul>
    </section>
  </>;
}
