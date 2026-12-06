# Build AGN with one command

This is a **development starter pack**, not the finished AGN application. It includes the actual product spec, tested research script, four Codex prompts, permanent repository instructions, acceptance criteria, guarded iterative launcher, and a pasteable interactive prompt.

## One-time setup (human)

1. Extract this folder into a dedicated development directory, not inside a parent Git repository. Use an isolated dev container or VM if possible. Do not expose production wallets, real secrets, personal files or cloud credentials to unattended code. The app is scoped to local mock tokens and a local EVM chain, not public deployment.
2. Install and authenticate the official Codex CLI once (https://developers.openai.com/codex/cli). For example `npm install -g @openai/codex`, then `codex login` or your normal authentication flow. Ensure Git, Bash and Python 3 are available. For a smooth unattended run, preinstall compatible Node.js, a package manager, Foundry (`forge`, `anvil`), Docker/Compose or local PostgreSQL, and Playwright browser prerequisites. Use project-local dependencies as far as possible. Review any tool install prompts yourself once; the runner will not bypass safeguards if dependencies cannot be downloaded.
3. Confirm Codex has sufficient usage quota and your normal workspace/network permission settings support the intended local work. Use your supported model list (`/model` in Codex). Preauthenticate GitHub (Git Credential Manager, `gh auth login` or your normal approved SSH setup) and set your local Git author name/email. The runner checks, commits and pushes only verified source to `https://github.com/Seann2003/GuaranteeAgent.git`, branch `agn-build`. It won't change a conflicting origin, use force, merge main, or publish real credentials. Keep the computer or container running and not asleep.

## Start

Open a terminal in the extracted `agn-codex-starter` folder, then run:

```bash
bash run-codex.sh
```

Optional iteration budget: `bash run-codex.sh 50`. Each invocation automatically begins or resumes the workflow, rather than rebuilding the completed harness. The launcher uses `codex exec --sandbox workspace-write` for builders and `--sandbox read-only` for reviewers. It never uses unrestricted sandbox or approval bypass. No external framework installation is needed. On Windows use Git Bash (or WSL); do not run Bash syntax directly in PowerShell. V2 is a fresh pack: do not overwrite an ongoing V1 project or its frozen manifests.

## Model routing and usage budget

| Work | Default model/effort |
| --- | --- |
| Focused routine task | `gpt-6-luna`, low |
| Standard integrated task | `gpt-6.2-sol`, medium |
| Financial math, contract logic, simulation and hard tasks | `gpt-6.2-sol`, high |
| Second attempt on same task | `gpt-6.2-sol`, high |
| Third or later stuck attempt | `gpt-6.2-astra`, high |
| Acceptance harness setup/review | `gpt-6.2-sol`, medium/high |
| Final independent review | `gpt-6.2-astra`, high |

The router reads the backlog and dependencies; it is deterministic and costs no model tokens. Actual reported input/output/cached tokens from completed Codex turns are tracked in `.agn/usage.json` across resumed runs. Default cumulative input + output threshold: 1,500,000 tokens. This is a soft stop between invocations, not an exact cost/credit cap; one long call may exceed it and cached input has different billing. Failed/interrupted calls may have unreported usage. Specify a lower threshold or adjust models if needed:

```bash
AGN_TOKEN_BUDGET=500000 bash run-codex.sh 30
AGN_TOKEN_BUDGET=2000000 bash run-codex.sh 50
```

Available models depend on account/auth/client. Override `AGN_CHEAP_MODEL`, `AGN_STANDARD_MODEL`, and `AGN_STRONG_MODEL` if the default models are unavailable. Do not override high-risk tasks with an inadequate model merely to meet a budget. A quota, authorization or unsupported-model error stops rather than endlessly retrying. Official model guide: https://developers.openai.com/codex/models

## What happens automatically

1. Initialize the dedicated Git repo if necessary.
2. A bootstrap agent creates the initial backlog, project foundation, dependency/setup instructions, independent acceptance tests and a comprehensive verification script.
3. A fresh read-only agent reviews the acceptance harness. Revise up to three times if it fails. Freeze the approved files and immutable source requirements using content hashes.
4. The router picks the next ready task and the cheapest appropriate model/effort; progress persists in `TASKS.json`, `PROGRESS.md`, working code and local Git history when available.
5. The launcher runs `scripts/verify.sh` itself. A passing result triggers a new strong read-only reviewer, followed by a second actual verification run. A failure starts another implementation cycle. Protected specs/gates must not be modified by builders.
6. Only after the gate and reviewer pass does the runner audit staged paths for obvious sensitive files/credentials, create a local commit and perform a non-force push to the authorized `agn-build` branch. It verifies the remote commit hash, marks `.agn/COMPLETE` and sends a best-effort desktop notification (macOS/Linux) and terminal bell. The scan is not exhaustive; do not expose real credentials to the workspace. Read `.agn/COMPLETION.md` and `.agn/PUBLISHED` for evidence and destination.

## If it stops early

- Progress is saved across cycles; rerun the same command to resume. An exhausted iteration budget means incomplete, not successful. A nonzero agent exit (auth, quota, access, tooling), a failed harness review, protected-file modification, or `.agn/BLOCKED.md` deliberately stops the run. Resolve the real issue; do not weaken the tests or permission boundaries.
- If GitHub publication fails after local verification/commit, `.agn/PUBLISH_PENDING` saves the exact verified commit. Rerun to reverify and retry that push without additional model calls. If the target branch already exists with divergent history, the non-force push stops. Preserve remote history; do not force-push. On a different existing branch or conflicting origin, use a dedicated clean repo or reconcile deliberately.
- On a genuine blocker, check `.agn/BLOCKED.md`, `.agn/latest-review.json` and `.agn/logs/`. After resolving a recorded blocker, remove that exact blocker note and rerun. If a frozen test genuinely needs correction, review the change deliberately and recreate/reapprove the harness rather than modifying the manifest to conceal it.
- `Ctrl+C` stops the launcher. If interrupted abruptly and an empty `.agn/run.lock` remains, verify no run is active before removing that lock directory.
- The installer/runner does not guarantee a completion deadline or flawless software. The AI-generated acceptance harness itself has limits; a fresh review is useful, but not a substitute for human review of real-funds software. The test scripts execute code locally, so use a disposable isolated environment and never supply real wallet credentials.

## If you use the Codex desktop app rather than CLI

Open this folder as the project and paste `START_PROMPT.md` into Codex. Keep its work in the repository. This can progress autonomously in a session, but the terminal launcher is the recommended way to get automatic fresh-context cycles and independent review when a session ends.

## Key files

| File | Role |
| --- | --- |
| `PRODUCT_PLAN.md` | Full AGN architecture, UI, API and risk research |
| `ACCEPTANCE_CRITERIA.md` | Sixteen concrete requirements and evidence |
| `AGENTS.md` | Permanent repository instructions |
| `.agn/prompts/BOOTSTRAP.md` | Create build harness and project structure |
| `.agn/prompts/BUILD.md` | Implement, test, fix and persist progress |
| `.agn/prompts/REVIEW_BOOTSTRAP.md` | Review acceptance harness before freezing |
| `.agn/prompts/REVIEW_FINAL.md` | Independent final product review |
| `run-codex.sh` | Bounded orchestration loop |
| `.agn/route.py` | Task-aware model selection and cumulative reported token usage |
| `.agn/publish.py` | Final verified GitHub publication and basic credential/path audit |
| `research/guarantee_network_sim.py` | Reproducible prior synthetic stress model |

No public blockchain deployment or real-money financial activity is part of this run. The required outcome is a fully functional local MVP demonstrating real local-chain token flows, deterministic analytics and interactive 3D risk replay, published as source code to the authorized GitHub branch only after verification.
