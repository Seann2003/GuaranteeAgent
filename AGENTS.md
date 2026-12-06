# AGN repository instructions

Build the complete **local, mock-token MVP** in PRODUCT_PLAN.md and ACCEPTANCE_CRITERIA.md. The product is a permissioned, risk-aware cross-guarantee network for autonomous agents and a separate interactive risk lab. Research results are synthetic; do not claim production safety or quantum advantage.

## Ownership and boundaries
- Work autonomously on routine repository design and implementation decisions. When several acceptable choices exist, choose the simplest coherent one and document it. Do not ask for routine UI, naming, library or architecture decisions.
- Use the current repository only. Preserve user files. Codex agents must not send messages, push branches, publish, deploy to a public chain, use real tokens, purchase services, access unrelated repositories, or circumvent permissions. The outer runner alone is authorized to commit and push the verified source to `https://github.com/Seann2003/GuaranteeAgent.git` branch `agn-build` without force. Local development chain and deterministic mock tokens are the required scope; optional public testnet deployment is a separately authorized task.
- Do not store private keys or secrets. Use ephemeral local-chain test accounts only. Do not weaken sandboxing, approvals or OS protections. If a required dependency is unavailable because of permissions, credentials, or a material external blocker, write `.agn/BLOCKED.md` with evidence, attempted safe alternatives and the smallest necessary human action.
- Never edit the supplied product plan, acceptance criteria, prompts, runner, routing, usage accounting, publication helper or research baseline. After bootstrap approval, never edit `scripts/verify.sh` or `tests/acceptance/`; add additional tests elsewhere. Never bypass, skip, weaken or falsify tests. A legitimate issue in a frozen test is a blocker to document, not permission to rewrite it.

## Workflow
1. Read the product plan, acceptance criteria, TASKS.json, PROGRESS.md, and most recent review findings.
2. Select the highest-priority unfinished milestone whose dependencies are satisfied; implement a vertical slice and test it.
3. Run relevant commands; fix failures; keep the repo runnable. Update TASKS.json and PROGRESS.md with concrete evidence and known gaps. The runner handles the final commit; do not create commits or push during model iterations.
4. A requirement is complete only if its actual acceptance checks pass. Do not stop at scaffolding, screenshots without interaction, or mock API responses that imply real execution.
5. Maintain a local README and `.env.example` without secrets. Provide simple `make setup`, `make dev`, `make verify`, and `make demo` commands or equivalent documented root commands.

## Quality rules
- Money at application boundaries and on-chain is integer base units serialized as strings; floats allowed only within the explicitly labeled research simulator. No LLM makes accounting or settlement decisions.
- Enforce immutable commitments, explicit authorization, no double pledging, no duplicate settlement, bounded collateral claims, real disbursement from prefunded lender cash, and conservation of value. Test normal and rejected actions in the local contracts without creating exploit tooling.
- Separate simulation event streams from confirmed local-chain events. Never invent transactions or settlement outcomes.
- Build accessible, responsive 3D and 2D views backed by the same event and data model. Use procedural assets, no paid 3D assets or external image reliance.
- Prefer a small, testable architecture. Do not expand scope with QUBO, paid LLMs, unsecured lending, multi-chain real-money settlement, production or public deployments.
