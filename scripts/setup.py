"""Install only repository-local Python, npm and Playwright dependencies."""
import os
import hashlib
from pathlib import Path
import platform
import shutil
import subprocess
import sys
from urllib.request import urlopen
import venv
import zipfile

from local import LOCAL, PYTHON, ROOT, SOLC_VERSION, TOOLS, pg_bin, solc_bin

SOLC_BUILDS = {
    "Windows": ("windows-amd64", "ccbd3ed44d5fbd26fe039702d403421f1212d2e8752e3cbe3bfd074986911586"),
    "Linux": ("linux-amd64", "f3e987dc6ecebd4bd350c48edcbc320b46cf9e3109bd3fc3d88f1acaf4c428f7"),
    "Darwin": ("macosx-amd64", "738dcdc6afddeb505ee4e4ef24f1c1fdba2b8c924e614cbbf5801a5b062dd683"),
}


def download(url, destination, expected):
    partial = destination.with_suffix(".download")
    try:
        with urlopen(url, timeout=45) as source, partial.open("wb") as output:
            shutil.copyfileobj(source, output)
        with partial.open("rb") as archive:
            if hashlib.file_digest(archive, "sha256").hexdigest() != expected:
                raise RuntimeError(f"Checksum mismatch for {url}")
        partial.replace(destination)
    finally:
        partial.unlink(missing_ok=True)


def native_tools():
    tools = TOOLS
    tools.mkdir(parents=True, exist_ok=True)
    compiler = solc_bin()
    if not compiler.is_file():
        if ("AGN_SOLC" in os.environ or platform.machine().lower() not in {"x86_64", "amd64"}
                or platform.system() not in SOLC_BUILDS):
            raise RuntimeError(f"Set AGN_SOLC to a native Solidity {SOLC_VERSION} compiler.")
        target, digest = SOLC_BUILDS[platform.system()]
        suffix = ".exe" if os.name == "nt" else ""
        name = f"solc-{target}-v{SOLC_VERSION}+commit.73712a01{suffix}"
        download(f"https://raw.githubusercontent.com/argotorg/solc-bin/gh-pages/{target}/{name}", compiler, digest)
        compiler.chmod(0o755)
    try:
        pg_bin("initdb")
    except RuntimeError:
        if os.name != "nt" or platform.machine().lower() not in {"x86_64", "amd64"} or "AGN_PG_BIN" in os.environ:
            raise
        archive = tools / "postgresql.zip"
        download("https://get.enterprisedb.com/postgresql/postgresql-17.12-3-windows-x64-binaries.zip",
                 archive, "6ae2465747d38647b156ad2465b16a3e463e88e4b22bd8e154333144c7b04ef4")
        with zipfile.ZipFile(archive) as package:
            package.extractall(tools)
        archive.unlink()
    for executable in (compiler, pg_bin("postgres"), pg_bin("pg_ctl"), pg_bin("pg_isready"), "forge", "anvil"):
        subprocess.run([str(executable), "--version"], check=True, timeout=15)


def main():
    if sys.version_info[:2] != (3, 12):
        raise SystemExit("Use Python 3.12 to match services/api/requirements.lock.")
    os.chdir(ROOT)
    native_tools()
    if not PYTHON.is_file():
        venv.create(".venv", with_pip=True)
    npm = "npm.cmd" if os.name == "nt" else "npm"
    env = {
        **os.environ,
        "PIP_CACHE_DIR": str(LOCAL / "pip-cache"),
        "PLAYWRIGHT_BROWSERS_PATH": str(TOOLS / "playwright"),
    }
    for command in [
        [PYTHON, "-m", "pip", "install", "--require-hashes", "-r", "services/api/requirements.lock"],
        [PYTHON, "-m", "pip", "check"],
        [npm, "ci", "--no-audit", "--no-fund"],
        ["node", Path("node_modules/@playwright/test/cli.js"), "install", "chromium"],
    ]:
        subprocess.run(command, env=env, check=True)


if __name__ == "__main__":
    main()
