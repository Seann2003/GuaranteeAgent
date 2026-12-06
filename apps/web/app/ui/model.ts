export const methods = {
  isolated: "Isolated", fixed: "Fixed pledge", guarded_proportional: "Reserve guarded", risk_scored: "Risk scored",
};
export type Method = keyof typeof methods;
export type Session = { id: string; demoToken: string };
export type Agent = {
  id: string; name: string; wallet: string; roleLabel: string; sector: string;
  ownDebtBaseUnits: string; collateralFreeBaseUnits: string; collateralLockedBaseUnits: string;
  reserveBaseUnits: string; activeGuarantees: Edge[];
};
export type Edge = {
  fromAgentId: string; toAgentId: string; type: "guarantee" | "dependency"; amountBaseUnits: string;
};
export type Network = { agents: Agent[]; edges: Edge[]; lenderCashBaseUnits: string };
export type Plan = {
  id: string; method: Method; status: string; requestedBaseUnits: string; fundedBaseUnits: string;
  shortfallBaseUnits: string; borrowerCollateralBaseUnits: string; assumptions: string[];
  claimRisk: { worstCaseClaimBaseUnits: string };
  commitments: { guarantorId: string; maxClaimBaseUnits: string }[];
};
export type Activity = {
  type: string; fromAgentId: string | null; toAgentId: string | null; amountBaseUnits: string;
  mode: "simulation" | "local-chain"; seq: number; round?: number; transactionHash?: string; blockNumber?: string; logIndex?: number;
};
export type Loan = {
  id: string; status: "active" | "repaid" | "defaulted"; borrowerId: string; maturityTimestamp: number;
  canSettle: boolean; fundedAmountBaseUnits: string; outstandingAmountBaseUnits: string;
  recoveryBaseUnits: string; lossBaseUnits: string; releasedCollateralBaseUnits: string;
  guarantees: { guarantorId: string; maxClaimBaseUnits: string; claimedBaseUnits: string }[];
  transactions: Activity[];
};
export type Metrics = {
  propagationRounds: number; defaultCount: number; portfolioCreditBaseUnits: string;
  defaultedPrincipalBaseUnits: string; recoveryBaseUnits: string; lossBaseUnits: string;
};
export type MarketReference = {
  protocol: "Uniswap v3"; pair: string; chainId: number; pool: string; blockNumber: string;
  timestamp: number; previousPriceBaseUnits: string; currentPriceBaseUnits: string;
  changeBps: number; scenarioShockBps: number;
};
export type Run = {
  id: string; status: string; metrics: Metrics; edges: Edge[]; comparisons: Record<Method, Metrics>;
  inputs: { marketReference?: MarketReference };
};
export type Dependency = { providerId: string; dependentId: string; costBaseUnits: string };

export function money(amount: string) {
  const base = BigInt(amount);
  const whole = base / 1000000n;
  const fraction = (base % 1000000n).toString().padStart(6, "0").replace(/0+$/, "");
  return whole.toLocaleString("en-US") + "." + fraction.padEnd(2, "0");
}

export function sum(values: string[]) {
  return values.reduce((total, value) => total + BigInt(value), 0n).toString();
}

export function read<T>(key: string): T | null {
  const value = sessionStorage.getItem("agn-" + key);
  return value ? JSON.parse(value) : null;
}

export function write(key: string, value: unknown) {
  sessionStorage.setItem("agn-" + key, JSON.stringify(value));
}

export async function api<T>(path: string, session: Session | null, options?: RequestInit): Promise<T> {
  const headers = new Headers(options?.headers);
  if (options?.body) headers.set("Content-Type", "application/json");
  if (session) headers.set("Authorization", "Bearer " + session.demoToken);
  const response = await fetch("/api/v1" + path, { ...options, headers, cache: "no-store" });
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(typeof body.detail === "string" ? body.detail : "Request failed (" + response.status + "). Check the input and try again.");
  }
  return response.json();
}

export function post(body: unknown = {}): RequestInit {
  return { method: "POST", body: JSON.stringify(body) };
}
