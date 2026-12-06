# AGN progress

## Bootstrap review candidate

- Setup scope is complete. The 14-task backlog covers A01–A16. The first implementation task is `custody`, followed by loan resolution, then a demo registry backed by local contracts. All product acceptance criteria remain pending.
- The checkout uses one npm workspace, one FastAPI process, Alembic and native PostgreSQL, and Foundry/Anvil. Verification provisions a new loopback database and chain per run. Docker's engine was inaccessible in the Windows workspace. The official checksum-pinned PostgreSQL ZIP provided working native tools within the repo.
- `npm run setup` completed with Node 24.20.0, npm 11.19.0, Python 3.12.10, PostgreSQL 17.12, Solidity 0.8.30, Foundry 1.10.1 and Playwright Chromium. The browser exposed WebGL2 in a headless runtime. The isolated gate ran both 240 × 160 research seeds and reproduced the reference results. A disposable Foundry fixture exercised both fuzz and invariant report checks, and the report validator rejected missing, empty and skipped reports.
- The Windows smoke test reached FastAPI through the Next.js proxy, confirmed one PostgreSQL installation record after two seeds, and checked that all four service listeners closed. API restart checks use fresh loopback ports with the same database and Anvil instance so Windows socket reuse timing cannot block a restart.
- The latest `npm run verify` completed with exit 1. Lint, both TypeScript checks, the production build, migration round trip, repeatable seed, research and service teardown succeeded. Missing backend and contract suites, the demo API and browser controls produced expected failures. Financial persistence tests ran after restarting the API and failed on the missing browser workflow evidence. Local output is in `test-results/verify-20261206T083518Z-yv3whby5/`.
- The [acceptance contract](tests/acceptance/CONTRACT.md) defines the stable selectors, source data, SQL tables and chain ABI. Preserve `scripts/verify.sh` and `tests/acceptance/` after runner approval.
- The protected base manifest passed the runner's check. There was no prior `.agn/latest-review.json` finding to address. No gate approval or freeze has been recorded by bootstrap.

## Local MVP verification

- `npm run setup` completed with the locked dependencies after the running demo was stopped to release Windows' Next.js binary lock. `npm run demo` launched the dashboard and all three supporting services. The local browser smoke flow exercised funding, the demo clock, default, the Risk Lab and a 3D claim without page errors.
- `npm run verify` exited **0**. Lint, both TypeScript checks, the production build, the PostgreSQL migration round trip and repeated seed passed. All 29 reported cases passed, with 13 Solidity unit tests, two fuzz tests at 256 runs per test, two invariants at 128 runs and 4,096 calls, one Python unit test, one backend integration test, three independent API tests, two research seeds, three Playwright tests and two post-restart financial persistence tests.
- Evidence is in [verify-20261206T091645Z-e9w6ecdq](test-results/verify-20261206T091645Z-e9w6ecdq/). The desktop [3D claim](test-results/verify-20261206T091645Z-e9w6ecdq/desktop-3d-claim.png) shows the procedural rendering. The gate captures [desktop playback](test-results/verify-20261206T091645Z-e9w6ecdq/desktop.png) and [mobile playback](test-results/verify-20261206T091645Z-e9w6ecdq/mobile.png).
- The protected base manifest check passed. A final runner review and commit/push to `agn-build` remain publication steps. This checkout contains the verified source.

| Criterion | Status and evidence |
| --- | --- |
| A01 | Passed. Locked setup, four-service launch and verification teardown. |
| A02 | Passed. Migration round trip, repeatable seed, scoped reads and persisted IDs, loans and replay after API restart. |
| A03 | Passed. Six API-backed agents, overview balances and profile controls. |
| A04 | Passed. Four comparisons, visible shortfalls and explicit matched-volume target. |
| A05 | Passed. Integer planner unit coverage and independent reference case. |
| A06 | Passed. Solidity contract suite and independently decoded Anvil loan transfers. |
| A07 | Passed. Mandatory rejection, claim cap, nonce, fuzz and invariant reports. |
| A08 | Passed. Confirmed receipt records and both financial workflows verified after API restart. |
| A09 | Passed. Seeded default with dependency propagation, configurable shocks and strategy selector. |
| A10 | Passed. Repeatability tests and both frozen research seeds. |
| A11 | Passed. Chromium 3D view and inspected claim render with DOM inspection controls. |
| A12 | Passed. Playwright compared graph and event log at exact replay cursors in 3D and table views. |
| A13 | Passed. Core navigation, agent inspection and mobile policy persistence. |
| A14 | Passed. All three independent Playwright workflows. |
| A15 | Passed. Frozen verification gate exited zero with required reports. |
| A16 | Passed. README, walkthrough, evidence and limitations recorded. |

The demo uses one organization bearer credential per session and Anvil's ephemeral accounts. Ledger settlement is principal-only and uses one mock asset. Restarting Anvil resets deployed contracts. The Risk Lab is synthetic and the strategy table varies credit volume, with matched-volume planning available on Compare.

## Animated 3D demo recording

Agents now react to replay events while their bases stay in place. Playback controls sit above the scene, with the current event and camera instructions in view. Production build, lint, typecheck and all three independent browser workflows passed after the change. A live Chromium capture verified camera orbit, visible motion during playback, and a stable canvas after pausing. Live recordings cover mock-token settlement and the synthetic 3D cascade. They are stored in Git-ignored output directories. [Playwright video documentation](https://playwright.dev/docs/videos), [React Three Fiber frame hooks](https://r3f.docs.pmnd.rs/api/hooks).

## Agentic Markets integration

The Uniswap v3 adapter reads the official WETH/USDC pool at a finalized Ethereum block. The Risk Lab can use the absolute observed movement as a synthetic downside and retain the exact prices, pool, and block in exported runs. Chromium verified source data against a separate Ethereum RPC and confirmed the Anvil block stayed unchanged during reference and simulation. The full verification gate passed 31 cases during the integration. The browser consumes a JSON trace backed by the same replay rows as the SSE endpoint.

Submission screenshots, generated artwork, and recordings are kept in Git-ignored output directories.
