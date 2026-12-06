# Agent Guarantee Network

AGN is a local mock-token cross-guarantee network for an agent fleet. The demo includes prefunded lending, capped collateral commitments, settlement on Anvil, and a separate synthetic Risk Lab.

The [public demo entry point](https://seann2003.github.io/GuaranteeAgent/) opens the original dashboard backed by a running local stack. The preview depends on its host and tunnel staying online. A [recorded walkthrough](https://seann2003.github.io/GuaranteeAgent/walkthrough.html) is available independently.

## Local setup

Use Node.js 24 with npm 11, Python 3.12, Git with Bash, and Foundry with `forge` and `anvil` on PATH. The bootstrap was exercised on Windows x64 with Node 24.20.0, npm 11.19.0, Python 3.12.10, Git Bash, Foundry 1.10.1 and PostgreSQL 17.12. Use the current repo as the working directory. On Windows, use Git Bash for the verification shell or invoke `npm.cmd run verify` from PowerShell with Git Bash on PATH.

```bash
npm run setup
npm run demo
```

Setup installs from `package-lock.json` and the hash-pinned Python lock into `node_modules` and `.venv`, installs Playwright Chromium into `infra/.local/tools/playwright`, and fetches the checksum-pinned native Solidity 0.8.30 compiler on supported x64 hosts. Windows x64 can also provision the checksum-pinned official PostgreSQL 17.12 ZIP under `infra/.local/tools/pgsql`. On other hosts, point `AGN_PG_BIN` at available PostgreSQL 17 binaries or put `initdb`, `postgres`, `pg_ctl` and `pg_isready` on PATH. If the native compiler is already provisioned or the setup downloader does not support your architecture, point `AGN_SOLC` at the native 0.8.30 compiler. Linux also needs the host libraries listed by Playwright for Chromium. Setup requests no system package installation. [Solidity compiler distribution](https://docs.soliditylang.org/en/latest/installing-solidity.html), [PostgreSQL Windows distributions](https://www.postgresql.org/download/windows/), [Playwright browser requirements](https://playwright.dev/docs/browsers).

Open `http://127.0.0.1:3000` for the dashboard, and `http://127.0.0.1:8000/healthz` for API readiness. PostgreSQL binds to port 55432 and Anvil to 8545 with chain ID 31337. See [.env.example](.env.example) for port overrides to export into the shell. The supervisor supplies fresh local service URLs internally. Dev PostgreSQL data and service logs remain in `infra/.local/runtime/`. Anvil starts in memory with ephemeral accounts. Press **Ctrl+C** in the owning terminal to stop the services. The launcher checks the ports before starting and tears down the processes it started.

| Command | Behavior |
| --- | --- |
| `npm run setup` | Installs locked local dependencies and checks native tools |
| `npm run dev` | Starts all four services and applies migrations |
| `npm run demo` | Starts all four services, applies migrations and runs the repeatable seed |
| `npm run infra` | Starts PostgreSQL and Anvil for a separate migration or seed session |
| `npm run chain` | Starts only the ephemeral loopback Anvil chain |
| `npm run migrate`, `npm run seed` | Run against the active local infrastructure from another terminal with matching port overrides |
| `npm run verify` | Runs the fail-closed gate and writes a timestamped evidence directory |

## Design and acceptance

Next.js serves the UI and proxies same-origin API calls to FastAPI. Alembic manages native PostgreSQL schema changes. Foundry validates Solidity state transitions, and the browser tests query Anvil directly for bytecode, receipts, token balances and vault positions. Each verification run provisions a separate PostgreSQL cluster and Anvil process on unused loopback ports. It exercises a migration round trip, repeated seed, API restarts, full research runs, and Playwright against a production web build. Both independent acceptance and app-owned suites must produce passing cases. Reports, service logs, research results and screenshots go under `test-results/verify-*/`. [Next.js App Router](https://nextjs.org/docs/app), [PostgreSQL initdb](https://www.postgresql.org/docs/17/app-initdb.html), [Foundry Anvil](https://www.getfoundry.sh/reference/anvil/anvil), [Playwright reports](https://playwright.dev/docs/test-reporters).

## ETHGlobal Agentic Markets Uniswap integration

The original local MVP is commit `4c36b7e`. The Agentic Markets work adds the read-only Uniswap data adapter and validation in `9d1aad9` and the Risk Lab controls and replay provenance in `4b22267`. Live lending continues to use the original local mock-token contracts.

1. Create a demo and open **Risk Lab**. Choose an initial default or select **Load cascade scenario**.
2. Select **Read Uniswap market**. The dashboard shows the latest finalized Ethereum block, the WETH/USDC one-hour geometric mean price, and its change from the preceding hour.
3. Select **Use market move as haircut**, then **Run simulation**. The simulator treats the magnitude of the observed move as a hypothetical downside, even after a rising market, with a maximum haircut of 100%. Changing the haircut slider returns to a manual scenario.
4. Use **Export run** to retrieve the source block, pool, prices, and trace. Replay uses the input saved with the run.

The adapter discovers the 0.05% WETH/USDC pool from the official v3 factory at the same finalized block that it uses for `observe([7200, 3600, 0])`. It uses a public Ethereum RPC by default. Set `AGN_UNISWAP_RPC_URL` in your shell before launch to use a different Ethereum mainnet RPC. The integration uses read-only calls. The market reference only informs synthetic collateral haircuts. Credits and settlement continue to use prefunded mock tokens on Anvil. [Adapter implementation](services/api/agn/uniswap.py) · [Risk Lab UI](apps/web/app/ui/risk-lab.tsx) · [Uniswap v3 deployments](https://developers.uniswap.org/docs/protocols/v3/deployments/v3-ethereum-deployments) · [Price oracle documentation](https://developers.uniswap.org/docs/protocols/v3/concepts/price-oracles)

Completed runs are available as an ordered JSON trace for browser playback and as SSE for event consumers. Both transports read the same stored event rows. [Replay endpoints](services/api/agn/simulations.py)

[Uniswap developer feedback](FEEDBACK.md) is prepared for the [Agentic Markets partner submission](https://ethglobal.com/events/agenticmarkets/prizes).

## Demonstration

1. Select **Create demo**, then open **Atlas** from Overview. Atlas has 300 mockUSDC of eligible collateral. Relay and Meridian can pledge capped amounts from their own custody positions.
2. Select **Request credit** and compare the default request for 1,000 mockUSDC. Isolated credit funds at most 300. The risk-scored plan can fund up to the 650 mockUSDC in the lender vault. Each plan shows the unfunded balance and maximum hypothetical claims. Use **Matched funding amount** for a comparison at a shared target.
3. Approve a plan and select **Fund loan**. The finite Anvil signer authorizes each exact pledge and submits funding as separate local transactions. Settlement reports the real funding receipt, outstanding principal and maturity.
4. Enter a partial repayment, then repay the rest. Check the confirmed receipt and released collateral. To exercise default, fund a new request, open **Demo clock controls**, advance the local clock, then select **Settle default**. Advancing time affects every demo on the running Anvil instance.
5. Open **Risk Lab**, select **Load cascade scenario**, then **Run simulation**. Compare credit, losses and defaults across the four strategies. Use **3D view** or **2D / table view** with Play, Pause, Step, Reset and the replay slider. Drag the 3D scene to orbit, scroll or pinch to zoom, and select an agent to inspect its position. The scenario and its ordered events can be exported as JSON.

Financial amounts use integer mockUSDC base units at API and contract boundaries. One mockUSDC is 1,000,000 base units. The test network starts with six registered agents and segregates custody and lender cash. PostgreSQL persists organization-scoped state and confirmed log references across API restarts. Anvil state is ephemeral across an entire stack restart, so create a new demo after restarting the chain.

The Risk Lab uses a seeded synthetic loan book, a collateral haircut, operating buffers and service dependency costs. Its strategy comparison uses the same scenario inputs with variable credit volumes. The credit planner separately supports matched funding. The frozen research benchmark uses a historical price anchor for one regime and synthetic defaults and shocks. The results establish neither production safety nor quantum advantage. The contracts and unlocked signer are for a loopback Anvil demo only.

The 3D view uses React Three Fiber with primitive geometry. The chain adapter checks successful transaction receipts before reconciling events. [React Three Fiber documentation](https://r3f.docs.pmnd.rs/getting-started/introduction), [Web3.py Eth API](https://web3py.readthedocs.io/en/stable/web3.eth.html).

See the [observable interfaces](tests/acceptance/CONTRACT.md) and [verification record](PROGRESS.md). The runner owns publication to the `agn-build` branch of `Seann2003/GuaranteeAgent`. The verification evidence directories contain generated reports and screenshots and are Git-ignored.