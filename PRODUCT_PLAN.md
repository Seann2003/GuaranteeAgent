# Agent Guarantee Network — Product and Technical Plan

Status: proposed testnet MVP, not a production lending protocol. Working name: **Agent Guarantee Network (AGN)**.

## 1. Product thesis

Enable a company or cooperative to lend against explicitly committed unused collateral capacity from separately accounted autonomous agents. Compared with individual borrowing, limited cross-guarantees may improve credit availability. A guarantee is an enforceable, capped claim on pledged assets, not a new cash balance. Borrowed spendable funds come from a prefunded lender vault; collateral is not counted as lender liquidity.

Target user: operators of revenue-generating agent fleets (research, data, compute and execution work). MVP restricts participation to agents under the same organization, using mock USDC on a testnet. Independent organizations, real money, unsecured credit, live collateral-price feeds and automatic mainnet deployment are out of scope. CashETH can eventually be a credit source; this product manages explicit cross-agent guarantees and network risk, rather than financing invoices itself.

## 2. Research gate

Run the companion `guarantee_network_sim.py` with NumPy and SciPy:

```sh
python guarantee_network_sim.py 123456 240 160
python guarantee_network_sim.py 987654 240 160
```

Each run contains 240 independently generated 10-agent organizations, each with 160 stochastic paths. Four price regimes, clustered initial defaults, collateral realization discounts, operating-loss capacity, service dependencies, secondary defaults and multiple cascade rounds are modeled. Compare 0%, 25%, 50%, 75%, 100% spare-capacity pledges, a credit-volume-matched fixed allocation, reserve-guarded proportional allocation, risk-scored greedy allocation and an LP. All claims are limited to approved commitments and available recovery. Assumptions are synthetic, not calibrated default probabilities or actual agent cash flows. Historical August 2024 crypto prices anchor one stress regime; other price shocks are hypothetical.

The product should expose the credit/risk trade-off rather than assert that pooling is always better. The LP is a risk-scored linear allocation, not a globally optimal stochastic contagion solver. Compare against guarded proportional and greedy baselines. No quantum advantage has been demonstrated.

### Executed results (synthetic, seed 123456)

| Strategy | Average credit | Lender loss / credit | Mean guarantee claims | Paths with secondary defaults | Extreme loss / credit |
| --- | ---: | ---: | ---: | ---: | ---: |
| Isolated | $25,589 | 0.726% | $0 | 9.326% | 9.863% |
| Fixed 50% | $31,408 | 1.830% | $698 | 22.477% | 16.115% |
| Full spare pledge | $34,661 | 2.582% | $1,120 | 29.807% | 19.648% |
| Matched-credit fixed | $28,212 | 1.192% | $284 | 13.789% | 12.763% |
| Reserve-guarded proportional | $28,212 | 1.190% | $285 | 13.672% | 12.730% |
| Reserve-guarded greedy | $28,212 | 1.125% | $255 | 14.917% | 12.221% |
| Reserve-guarded LP | $28,212 | 1.117% | $256 | 15.042% | 12.194% |

LP gives ~10.25% more credit than isolated but with higher risks; it misses the 15% target. It reduces lender loss by 6.3% relative to fixed at identical credit (1.192% to 1.117%), but increases secondary-default incidence by 1.25 percentage points. The greedy allocator is almost as effective and takes ~0.14 ms vs ~1.51 ms for LP. No demonstrated 5% improvement in credit at equivalent risk. Second seed repeats the qualitative findings (isolated $25,738, covered methods $28,257; matched fixed loss 1.157%, guarded proportional 1.153%, greedy 1.103%, LP 1.098%; cascade 13.234%, 12.797%, 14.464%, 14.557% respectively). Under the chosen synthetic operating-loss mechanism, multiple propagation rounds occur and the longest observed path reaches eight rounds. Both runs pass capacity and recovery accounting assertions. These are comparative model outputs, not a forecast or validated credit model.

Historical price reference: https://maketo.com/ethereum/historical-returns/2024 and https://maketo.com/bitcoin/historical-returns/2024 . The test combines August 5 asset lows conservatively; it does not use real loan defaults. Dependence assumptions, service replacement costs, operating-loss buffers, collateral haircuts and initial probabilities are synthetic. Loan proceeds are assumed already spent and no future job revenues are realized during the stress horizon; default probabilities are exogenous conditional on common regime and sector shocks; the model does not estimate true expected returns, liquidity market impact or legal recovery delays.

## 3. MVP user journey

1. Create a demo organization and select 6–10 seeded agents. Each has a wallet, role, collateral, simulated income and a minimum operating-loss buffer.
2. Fund the testnet lender vault and each separate agent collateral account with mock tokens. Deposit is distinct from spending balance.
3. Agent requests a short-duration loan for a job with stated cost, expected payout and maturity.
4. Risk engine calculates isolated credit capacity, then optionally proposes guarantees for the uncovered amount. Show a comparison of isolated, fixed, reserve-guarded and risk-scored methods with the same funding amount.
5. Guarantor or authorized organization policy signs a capped, time-bound commitment. Explain explicitly what is locked, what remains available, fees, and maximum loss.
6. Lender accepts; execution contract locks collateral and disburses prefunded tokens. The borrower receives spendable funds, not just a ledger assertion.
7. Agent finishes its demo job and repays; release unused collateral. Alternatively trigger a simulated default and replay guarantee calls. Testnet default must meet contract-defined maturity/repayment rules.
8. Risk Lab changes market shocks, defaulting agents, dependency links and guarantee caps, displays outcomes and exposes model assumptions. Risk Lab is a simulation namespace: it never silently moves on-chain funds.

## 4. Frontend and information architecture

Use Next.js App Router, TypeScript, Tailwind, shadcn/ui, Zustand for playback state, TanStack Query for API state, viem/wagmi for testnet wallet actions, and React Three Fiber + Drei for 3D. Provide 2D graph/table fallback for accessibility, mobile, and low-power devices. No 3D asset creation is required to ship the MVP.

| Screen | Main components | User action |
| --- | --- | --- |
| Overview | Funded credit, total collateral, guarantee exposure, reserves, scenario badges | Create demo, open network |
| Network | 3D/2D graph; node inspector; edge inspector; legend | Select agent, inspect exact obligations |
| Agent detail | Balances, own borrowing, commitments, spending policy, income/dependency info | Request credit, accept/revoke unused pledge |
| Compare | Side-by-side isolated/fixed/guarded/risk-scored plans and risk chart | Set requested credit, limits and choose proposal |
| Risk Lab | Sliders for prices, default triggers, playback timeline, event log | Run, pause, step, reset, export scenario |
| Settlement | Loan status, maturity, repayments, claims, explorer links | Fund, draw, repay, settle eligible default |
| Settings | Organization members, policies, model version, supported assets | Manage permissions and reserve floors |

### 3D direction: a miniature financial network

Build a clean dark/neutral isometric network, not a game world. Represent agents as small geometric robots or translucent capsules, with a base that indicates wallet collateral. A small central lender vault is visibly separate. Arrange nodes in rings or sector clusters, and keep positions stable between scenarios. Avoid force layout that constantly moves during playback.

| Visual element | Encoding |
| --- | --- |
| Agent shape | Capsule/head and two small emissive eyes (primitive geometry) |
| Base cylinder | Agent's available collateral, with a separate locked segment |
| Node color + icon | Healthy green/check, warning amber/triangle, default red/cross |
| Directed blue edge | Active guarantee, guarantor → borrower; thickness proportional to committed amount |
| Dashed gray edge | Service or revenue dependency; non-financial, can propagate disruption |
| Purple moving token | Actual funded draw or repayment; distinct from agreement line |
| Orange pulse along edge | Guarantee claim; direction guarantor → borrower recovery |
| Red ripple | Default propagation and sequence number |

Do not conflate guarantee commitments with actual cash transfers. Event animation must use the ledger/scenario event payload, not invented transaction movements. Include numerical labels in inspectors and an event log. Color alone must not carry status. Respect reduced motion, keyboard controls, and accessible tabular values.

### Easiest asset pipeline

1. Make one reusable `<AgentNode />` from Three.js sphere, box/capsule and cylinder geometry, shared materials and simple glow. Use instancing only if the graph expands beyond a few dozen nodes.
2. Build edges with points/curves, line geometry and arrowheads. Draw moving pulses using frame interpolation; stop animation when paused.
3. Use Drei OrbitControls (bounded camera), Html/Text labels, and a fixed/stable layout. Use visible DOM tooltips/inspectors for exact USD amounts.
4. Optional polish: create a low-poly robot in Blender or Spline; export one reusable GLB and load with Drei `useGLTF`. Keep models small and reuse geometry/materials. Spline is best for a landing-page hero or static scene; use a procedural graph for changing financial data. Avoid spending hackathon time generating unique characters for every agent.
5. Use real graph-state replay to drive node state and edge animations; the rendering layer must never make financial decisions.

Documentation: https://r3f.docs.pmnd.rs/getting-started/introduction ; https://drei.docs.pmnd.rs/loaders/gltf-use-gltf ; https://docs.blender.org/manual/en/latest/addons/scene_gltf2.html ; https://docs.spline.design/exporting-your-scene/web/exporting-as-code . Pin compatible stable React/R3F versions.

## 5. Backend architecture

For a hackathon use one Python FastAPI service to host both the financial API and simulator (NumPy/SciPy), PostgreSQL for durable records, and a simple background job with SSE for replay. A Next.js route handler can proxy HTTP/SSE; no additional Node microservice is necessary. Keep the simulation pure and deterministic for identical seeds/inputs, separate from contract adapter and persistence. Use Python integer amounts or `Decimal` for application boundaries and integer token base units on-chain; never use floating point for settlement. The research model may use floating point but must not directly execute funds.

| Component | Responsibility |
| --- | --- |
| API/auth | Organization-scoped sessions and agent API keys; RBAC; request validation/idempotency |
| Agent registry | Wallet, role, policy, authorized operators and agent identity |
| Credit service | Validate request, obtain verified balances/debt, propose isolated and guarantee-assisted plans |
| Risk engine | LTV/haircuts, asset eligibility, reserve floors, exposure limits, scenario stress |
| Allocator | Proportional, reserve-guarded and risk-scored greedy; LP comparison; no LLM in money math |
| Simulator | Scenario generation, default processing, recovery/claims, service-dependency contagion and trace |
| Chain adapter | Read contract state, construct user-signable calls, reconcile receipts and confirmed events |
| Event store | Append-only event rows with sequence, timestamp, simulation/live namespace and provenance |
| Playback API | Stream snapshots/events over SSE; deterministic replay by run and sequence |

## 6. Data model

Use UUIDs internally, immutable hexadecimal commitment identifiers on-chain, timestamps in UTC and integer base units serialized as strings in JSON.

| Entity | Key fields |
| --- | --- |
| organizations | id, owner_wallet, policy_version |
| agents | id, org_id, wallet, role, sector, status, risk_model_version |
| collateral_positions | agent_id, asset, balance, free_amount, locked_amount, snapshot_block |
| credit_requests | id, borrower_id, amount, purpose, maturity, status, idempotency_key |
| plans | id, request_id, method, snapshot_hash, model_version, estimated_risk, expiry |
| guarantees | id, plan_id, guarantor_id, borrower_id, max_amount, remaining_amount, expiry, state, signature |
| loans | id, borrower_id, funded_amount, outstanding_amount, maturity, status, chain_loan_id |
| payments | id, loan_id, amount, kind, tx_hash, log_index, finality_status |
| scenarios | id, seed, price_shocks, initial_defaults, dependency_matrix, assumptions, model_version |
| simulation_runs | id, scenario_id, strategy, metrics_json, status |
| replay_events | run_id, seq, type, source_agent_id, target_agent_id, amount, round, payload |

Enforce organization scoping, unique `(chain_id, tx_hash, log_index)`, unique request idempotency key per organization, append-only simulation events, and one active commitment identity per pledge. Never store private signing keys in application database.

## 7. API surface

| Method | Endpoint | Purpose |
| --- | --- | --- |
| POST | `/v1/organizations/demo` | Create deterministic demo org |
| GET | `/v1/organizations/{id}/network` | Agents, edges, totals and snapshot version |
| POST | `/v1/agents` | Register agent; requires organization permission |
| POST | `/v1/credit-requests` | Create borrower request |
| POST | `/v1/credit-requests/{id}/compare` | Compare planning methods at matched credit and stress parameters |
| POST | `/v1/plans/{id}/accept` | Verify signatures, refresh state, return unsigned transaction intents |
| GET | `/v1/loans/{id}` | Loan and guarantees with explorer references |
| POST | `/v1/simulations` | Start deterministic what-if run |
| GET | `/v1/simulations/{id}` | Metrics, assumptions, current state |
| GET | `/v1/simulations/{id}/events` | SSE from Last-Event-ID; replay only |

Example playback event: `{ "runId": "...", "seq": 21, "round": 2, "type": "GUARANTEE_CLAIMED", "fromAgentId": "A", "toAgentId": "B", "amountBaseUnits": "250000000", "asset": "mockUSDC", "mode": "simulation" }`. Other events: `LOAN_FUNDED`, `REPAYMENT_RECEIVED`, `MARKET_SHOCK`, `AGENT_DEFAULTED`, `DEPENDENCY_COST`, `COLLATERAL_LOCKED`, `COLLATERAL_RELEASED`, `LOSS_RECORDED`. Simulation events never imply chain finality.

## 8. Contract design (testnet only)

Prefer a small Solidity system; deploy locally with Foundry first, then a supported EVM testnet such as Hedera. Hedera supports EVM Solidity and familiar Foundry/Hardhat tools: https://hedera.com/start-building/ . Do not assume ERC-20 support across native tokens without checking the adapter. Use mock ERC-20 stablecoin initially. A real multi-asset oracle and liquidation mechanism are not MVP features.

| Contract | Responsibility |
| --- | --- |
| MockUSDC | Test-only faucet token |
| CollateralVault | Separate owner balances, lock/unlock exact committed amounts; prevent withdrawal of pledged collateral |
| LiquidityVault | Lender deposits available cash, funds loans, receives repayments and recorded losses |
| GuaranteeManager | Explicit guarantor authority, maximum claim, expiry, idempotent commitment and claim accounting |
| LoanManager | Origination, principal, maturity, repayment, deterministic default settlement, release |

For speed, combine the last three into one well-tested MVP manager if needed. Testnet agent accounts use user/owner-authorized signatures. Use typed EIP-712 approvals binding chain, contract, borrower, guarantor, asset, amount, nonce and expiry if relayed approvals are needed. No default may be asserted merely by a backend score. Under the demo loan agreement, maturity plus nonpayment is the trigger. Default settlement first applies borrower collateral, then authorized guarantees only up to remaining shortfall and locked caps, then records unpaid loss. Healthy guarantors are never liable beyond their explicit commitments.

Critical invariants: free + locked equals tracked custody; no asset double-pledging; lender liquidity cannot be overdrawn; no claim twice; principal repaid + recovery + recorded loss equals principal at resolution; no guarantee released while backing an active loan; no pledge expiration earlier than loan obligation/claim period; only owners or expressly authorized agents may initiate commitments; all monetary amounts in base units; no upgrade or operator authority can silently seize unpledged collateral. Apply checks-effects-interactions, safe ERC-20 transfers and reentrancy protection; independently review before any production use. Default behavior, fees, economics and legal enforceability need separate professional review before real-funds deployment.

## 9. Risk / optimization design

Available credit = min(requested amount, own eligible collateral plus approved incoming guarantee capacity, lender cash, participant and organization limits). Donor spare capacity excludes its own debt and other live commitments. Reserve-guarded allocation limits pledges to conservative post-shock surplus and a configured fraction of operating-loss absorption capacity. Clamp values to nonnegative integers.

Policies must display exposure per borrower, aggregate donor exposure, sector/dependency concentration, worst-case claim and stressed collateral coverage. Compute a grid of candidate guarantee caps; compare at matched loan volume and risk budgets rather than just comparing maximum origination. Evaluate expected and extreme lender loss, healthy-agent claims and secondary-default incidence, plus credit unlocked. A plan that fails risk limits is not accepted just because it increases loans.

Advanced research: scenario-constrained optimization with CVaR/tail loss, edge limits, multi-period cash flows, endogenous defaults, portfolio-level credit budgets and out-of-sample testing using calibrated data. Current LP is only a proxy objective and should not be used as a stochastic risk guarantee. Quantum-inspired/QUBO work remains optional: first compare with greedy, LP/MILP at equal runtime and information. If no measurable improvement, omit it.

## 10. Verification and delivery milestones

**Phase 0 — research:** reproduce simulations, compare equal-credit baselines, sensitivity-test market/default probabilities and operating buffers. No claim of production safety.

**Phase 1 — vertical slice:** deterministic demo, agent cards, 2D graph, credit requests and compare API, simulator returning complete event traces. Automated tests for deterministic seed and accounting. Implement a visible failed-risk-limit example.

**Phase 2 — 3D network and Risk Lab:** reusable primitive nodes, stable layout, directed edges and replay controls, risk comparison charts, mobile/table fallback; screenshots for healthy, shocked and resolved states. Keep math and amounts identical to 2D/table.

**Phase 3 — testnet financial execution:** local Foundry tests and fuzz/invariant tests; token deposit, pledge, actual lender disbursement, repayment, release and maturity/default claim. Test insufficient liquidity, duplicate claim, over-pledge, authorization, expiry and partial payment. Deploy only to a testnet after local verification; use explorer links for actual transactions.

**Phase 4 — demo and hardening:** end-to-end Playwright test for seeded organization → compare → approve → fund → repay → replay separate stress scenario. Add loading/error states, data freshness and simulation/live labels, README, reproducible research code, demo video. Disable real-funds workflows; no real external lending or mainnet deployment.

The demo should open with a borrower denied in isolation, then show an eligible capped guarantee, real testnet funding, repayment, and separate what-if playback of simultaneous defaults comparing equal-credit plans. The strongest visual is a risk slider plus synchronized network playback; not a claim that full pooled credit always beats isolated credit.

## 11. Deployment and suggested monorepo

`apps/web` (Next.js), `services/api` (FastAPI, simulation, tests), `contracts` (Foundry), `packages/schema` (OpenAPI-generated TS client), `research` (reproducible scripts and outputs), `infra` (Docker Compose and migrations). Local Postgres and test chain via Docker/local tools. Use one backend process initially, an optional worker when simulations require queueing, and a free or low-cost test hosting tier subject to available limits. No paid 3D assets required.

## 12. Product go/no-go

The initial goal was 15% more credit versus isolation, 5% more than capped pooling at equal risk, lower guarantee claims and lower secondary defaults. Do not claim success unless measured on held-out paths with equal credit/risk comparisons. If a simple reserve guard works as well as a more complex optimizer, ship the reserve guard. If default/contagion cost outweighs the value of new credit, position the MVP as a risk simulator and permissioned guarantee layer, not a profit-maximizing lender. Real demand requires actual agent workload and repayment data, willingness to pledge collateral, and realistic credit economics.
