"""Frozen orchestration and independent report checks for the local MVP."""
from datetime import datetime, timezone
from pathlib import Path
import os
import re
import signal
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from local import (
    ROOT, PYTHON, SOLC_VERSION, api, chain, database, fresh_api_endpoint,
    migrate, owned, seed, settings, solc_bin, stop, vacant_ports, web,
)

FOUNDRY_TESTS = {
    "unit": (
        "testInsufficientLiquidity", "testUnauthorizedCommitment", "testOverPledge",
        "testLockedWithdrawalRejected", "testInvalidMaturityAndExpiry", "testDuplicateClaim",
        "testPartialRepayment", "testDefaultConservation", "testCommitmentNonce",
        "testClaimCap", "testFullRepaymentReleases", "testDefaultBeforeMaturityRejected",
        "testDuplicateSettlement",
    ),
    "fuzz": ("testFuzzConservation", "testFuzzClaimCap"),
    "invariant": ("invariantCustody", "invariantConservation"),
}
BROWSER_TESTS = (
    "funds and repays a guaranteed loan, then replays a separate cascade",
    "settles a matured default with bounded real claims",
    "mobile › mobile navigation and shared accessible replay",
)


def check_report(path, required=(), name_pattern=None, run_minimum=0, call_minimum=0):
    try:
        root = ET.parse(path).getroot()
    except ET.ParseError as error:
        message = path.read_text(encoding="utf-8", errors="replace").splitlines()[:1]
        raise ValueError(f"{path.name} did not contain a test report: {message or error}") from error
    tests = list(root.iter("testcase"))
    suites = list(root.iter("testsuite"))
    bad_tags = {"skipped", "failure", "error", "rerun", "flakyFailure", "flakyError"}
    if not suites or not tests or any(node.tag in bad_tags for node in root.iter()):
        raise ValueError(f"{path.name} has no cases or contains skipped, failed or retried cases")
    if any(int(suite.get(key, "0")) for suite in suites for key in ("skipped", "failures", "errors", "disabled")):
        raise ValueError(f"{path.name} declares skipped, failed or disabled cases")
    names = [test.attrib["name"] for test in tests]
    if name_pattern and any(not re.fullmatch(name_pattern, name) for name in names):
        raise ValueError(f"{path.name} contains an unexpected test kind: {names}")
    canonical = {name.split("(", 1)[0] for name in names}
    if missing := set(required) - canonical:
        raise ValueError(f"{path.name} omitted mandatory cases: {sorted(missing)}")
    if run_minimum:
        for test in tests:
            details = test.findtext("system-out", "")
            runs = re.search(r"\bruns: (\d+)", details)
            calls = re.search(r"\bcalls: (\d+)", details)
            if not runs or int(runs[1]) < run_minimum or (
                call_minimum and (not calls or int(calls[1]) < call_minimum)
            ):
                raise ValueError(f"{test.attrib['name']} did not execute the required generated cases")
    print(f"{path.name}: {len(tests)} passing cases", flush=True)


class Gate:
    def __init__(self):
        moment = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        evidence = ROOT / "test-results"
        evidence.mkdir(exist_ok=True)
        self.logs = Path(tempfile.mkdtemp(prefix=f"verify-{moment}-", dir=evidence))
        self.failures = []
        self.env = settings(vacant_ports(("WEB", "API", "DB", "RPC")))
        self.env.pop("PYTEST_ADDOPTS", None)
        self.env.pop("PYTEST_PLUGINS", None)
        self.env["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
        self.env.update(
            AGN_EVIDENCE_DIR=str(self.logs),
            FOUNDRY_DISABLE_NIGHTLY_WARNING="1",
            PYTHONIOENCODING="utf-8",
            RAYON_NUM_THREADS="2",
        )
        print(f"Evidence directory: {self.logs}", flush=True)

    def stage(self, label, step):
        print(f"\n=== {label} ===", flush=True)
        try:
            step()
        except Exception as error:
            self.failures.append(label)
            print(f"FAIL {label}: {error}", file=sys.stderr, flush=True)

    def run(self, label, *args, cwd=ROOT, timeout=240, report=None):
        logfile = self.logs / f"{label}.log"
        with owned(args, self.env, report or logfile, cwd, error_log=logfile if report else None) as process:
            try:
                code = process.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                stop(process)
                raise TimeoutError(f"{label} exceeded {timeout}s") from None
        output = logfile.read_text(encoding="utf-8", errors="replace")
        print(output, end="" if output.endswith("\n") else "\n", flush=True)
        if code != 0:
            self.failed_command(label, code, logfile)
        return logfile

    @staticmethod
    def failed_command(label, code, logfile):
        raise RuntimeError(f"{label} exited {code}. See {logfile}")

    def pytest(self, label, directory, required=()):
        report = self.logs / f"{label}.xml"
        self.run(label, PYTHON, "-m", "pytest", "-ra", "--strict-markers",
                 "-o", "addopts=", "-o", "xfail_strict=true", f"--junitxml={report}", directory)
        check_report(report, required)

    def foundry(self, kind):
        patterns = {"unit": r"test(?!Fuzz)[A-Z].*", "fuzz": r"testFuzz[A-Z].*", "invariant": r"invariant[A-Z].*"}
        pattern = patterns[kind]
        selection = {"unit": r"^test[A-Z]", "fuzz": r"^testFuzz[A-Z]", "invariant": r"^invariant[A-Z]"}
        options = ["--no-match-test", "^testFuzz"] if kind == "unit" else []
        name = f"foundry-{kind}"
        version = self.run(f"{name}-compiler", solc_bin(), "--version").read_text(encoding="utf-8")
        if f"Version: {SOLC_VERSION}+commit.73712a01" not in version:
            raise ValueError(f"Expected Solidity {SOLC_VERSION}, got {version}")
        report = self.logs / f"{name}.xml"
        self.run(name, "forge", "test", "--offline", "--threads", "2", "--junit",
                 "--use", solc_bin(), "--match-test", selection[kind], *options,
                 cwd=ROOT / "contracts", report=report)
        check_report(report, FOUNDRY_TESTS[kind], pattern,
                     {"unit": 0, "fuzz": 256, "invariant": 128}[kind],
                     4096 if kind == "invariant" else 0)

    def migrations(self):
        migrate(self.env, "upgrade", "head")
        migrate(self.env, "downgrade", "base")
        migrate(self.env, "upgrade", "head")
        migrate(self.env, "upgrade", "head")
        migrate(self.env, "current", "--check-heads")
        seed(self.env)
        seed(self.env)

    def browser(self):
        report = self.logs / "playwright.xml"
        self.run("playwright", "node", "node_modules/@playwright/test/cli.js",
                 "test", "--config", "tests/acceptance/playwright.config.ts", timeout=420)
        check_report(report, BROWSER_TESTS)
        for artifact in ("desktop.png", "mobile.png"):
            if (self.logs / artifact).stat().st_size < 1000:
                raise ValueError(f"Missing or invalid screenshot {artifact}")

    def connected(self, build_ok):
        with tempfile.TemporaryDirectory(prefix="services-", dir=self.logs) as temporary:
            with database(self.env, Path(temporary) / "pg", self.logs), chain(self.env, self.logs):
                self.stage("migration round trip and repeatable seed", self.migrations)
                self.stage("backend integration", lambda: self.pytest("backend-integration", "services/api/tests/integration"))
                with api(self.env, self.logs):
                    self.stage("independent API and database", lambda: self.pytest(
                        "acceptance-api", "tests/acceptance/test_api.py",
                        ("test_registry_and_scoped_restart", "test_integer_reference_planner", "test_repeatable_cascade"),
                    ))
                    if build_ok:
                        with web(self.env, self.logs, production=True):
                            self.stage("Playwright", self.browser)
                if build_ok:
                    self.env = fresh_api_endpoint(self.env)
                    with api(self.env, self.logs, "api-after-browser"):
                        self.stage("financial persistence after API restart", lambda: self.pytest(
                            "financial-persistence", "tests/acceptance/test_financial_persistence.py",
                            ("test_browser_financial_records_survive_restart[repaid]",
                             "test_browser_financial_records_survive_restart[defaulted]"),
                        ))

    def execute(self):
        npm = "npm.cmd" if os.name == "nt" else "npm"
        signal.signal(signal.SIGTERM, interrupt)
        self.stage("frontend lint", lambda: self.run("lint", npm, "run", "lint"))
        self.stage("frontend typecheck", lambda: self.run("typecheck", npm, "run", "typecheck"))
        self.stage("acceptance typecheck", lambda: self.run(
            "acceptance-typecheck", "node", "node_modules/typescript/bin/tsc", "-p", "tests/acceptance/tsconfig.json",
        ))
        self.stage("production build", lambda: self.run("build", npm, "run", "build"))
        self.stage("backend unit", lambda: self.pytest("backend-unit", "services/api/tests/unit"))
        for kind in FOUNDRY_TESTS:
            self.stage(f"Foundry {kind}", lambda: self.foundry(kind))
        self.stage("research reproduction", lambda: self.pytest(
            "research", "tests/acceptance/test_research.py",
        ("test_frozen_research_reference[123456]", "test_frozen_research_reference[987654]"),
        ))
        self.stage("isolated services", lambda: self.connected("production build" not in self.failures))
        if self.failures:
            print(f"\nVerification failed: {', '.join(self.failures)}. Evidence: {self.logs}", file=sys.stderr)
            return 1
        print(f"\nVerification passed. Evidence: {self.logs}")
        return 0


def interrupt(_signum, _frame):
    raise KeyboardInterrupt


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    try:
        sys.exit(Gate().execute())
    except KeyboardInterrupt:
        sys.exit(130)
