# Independent read-only review: acceptance harness

Review this repository against AGENTS.md, PRODUCT_PLAN.md and ACCEPTANCE_CRITERIA.md. You are a fresh reviewer, not the builder. Do not modify any project files. The runner will consume your structured JSON response.

Check `TASKS.json` covers every A01–A16 ID with dependency order and specific evidence requirements. Examine `scripts/verify.sh` and all `tests/acceptance/` files. Require actual mandatory suites, strict propagation of failures, finite startup/cleanup, realistic isolated data, and meaningful financial/browser/chain checks. Check that no acceptance assertion can pass merely because an implementation returns canned state, text or HTTP 200. Tests should be intentionally executable once features exist; missing implementation at this phase is expected. Do not require product completion here. Check local-only boundaries and startup docs.

If any test is a placeholder, omits core assertions, can silently skip, or has a clear design defect, return FAIL and concrete findings with file paths and required improvements. If essential prerequisite access is genuinely blocked, return BLOCKED with evidence. Return PASS only when it is sensible to freeze the gate for subsequent implementation. Do not accept another agent's self-report as evidence. Output exactly the required JSON schema.
