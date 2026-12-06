"""Run and own the loopback-only development or verification services."""
import argparse
from contextlib import ExitStack, contextmanager
import json
import os
from pathlib import Path
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import time
from urllib.error import URLError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
PYTHON = ROOT / (".venv/Scripts/python.exe" if os.name == "nt" else ".venv/bin/python")
NEXT = ROOT / "node_modules/next/dist/bin/next"
LOCAL = ROOT / "infra/.local"
TOOLS = LOCAL / "tools"
CHAIN_ID = 31337
SOLC_VERSION = "0.8.30"
DEFAULT_PORTS = {"WEB": 3000, "API": 8000, "DB": 55432, "RPC": 8545}


def solc_bin():
    local = TOOLS / ("solc.exe" if os.name == "nt" else "solc")
    return Path(os.environ.get("AGN_SOLC", local)).resolve()


def pg_bin(name):
    portable = TOOLS / "pgsql/bin"
    custom = os.environ.get("AGN_PG_BIN")
    directory = Path(custom).resolve() if custom else portable
    binary = directory / (name + ".exe" if os.name == "nt" else name)
    if binary.is_file():
        return str(binary)
    if not custom and (installed := shutil.which(name)):
        return installed
    raise RuntimeError(f"Missing PostgreSQL tool {name}. See README.md and AGN_PG_BIN.")


def settings(ports=None):
    if ports is None:
        ports = {
            key: int(os.environ.get(f"AGN_{key}_PORT", default))
            for key, default in DEFAULT_PORTS.items()
        }
    if len(set(ports.values())) != len(ports) or any(
        not 1024 <= value <= 65535 for value in ports.values()
    ):
        raise ValueError("Choose four distinct unprivileged TCP ports.")
    return {
        **os.environ,
        "AGN_WEB_URL": f"http://127.0.0.1:{ports['WEB']}",
        "AGN_API_URL": f"http://127.0.0.1:{ports['API']}",
        "AGN_RPC_URL": f"http://127.0.0.1:{ports['RPC']}",
        "AGN_CHAIN_ID": str(CHAIN_ID),
        "DATABASE_URL": f"postgresql://agn_local@127.0.0.1:{ports['DB']}/postgres",
        "NO_PROXY": "127.0.0.1,localhost",
        "no_proxy": "127.0.0.1,localhost",
        "NEXT_TELEMETRY_DISABLED": "1",
        "PLAYWRIGHT_BROWSERS_PATH": str(TOOLS / "playwright"),
        **{f"AGN_{key}_PORT": str(value) for key, value in ports.items()},
    }


def vacant_ports(keys):
    sockets = []
    try:
        for _ in keys:
            sock = socket.socket()
            sockets.append(sock)
            sock.bind(("127.0.0.1", 0))
        return dict(zip(keys, [sock.getsockname()[1] for sock in sockets], strict=True))
    finally:
        for sock in sockets:
            sock.close()


def fresh_api_endpoint(env):
    port = vacant_ports(("API",))["API"]
    return {**env, "AGN_API_PORT": str(port), "AGN_API_URL": f"http://127.0.0.1:{port}"}


def ensure_vacant(port):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", int(port)))


def get_json(url, data=None):
    request = Request(url, data=data, headers={"Content-Type": "application/json"})
    with urlopen(request, timeout=2) as response:
        return json.load(response)


def wait_for(process, label, ready, seconds=45):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f"{label} exited with status {process.returncode}")
        try:
            if ready():
                return
        except (OSError, URLError, ValueError, subprocess.TimeoutExpired):
            pass
        time.sleep(0.25)
    raise TimeoutError(f"{label} did not become ready in {seconds} seconds")


def stop(process):
    if process.poll() is not None:
        return
    if os.name == "nt":
        try:
            subprocess.run(
                ["taskkill.exe", "/PID", str(process.pid), "/T", "/F"],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10,
                check=False,
            )
        except subprocess.TimeoutExpired:
            pass
        if process.poll() is None:
            process.terminate()
    else:
        os.killpg(process.pid, signal.SIGTERM)
    try:
        process.wait(timeout=8)
    except subprocess.TimeoutExpired:
        if os.name == "nt":
            process.kill()
        else:
            os.killpg(process.pid, signal.SIGKILL)
        process.wait(timeout=5)


@contextmanager
def owned(command, env, log, cwd=ROOT, silent=False, error_log=None):
    with ExitStack() as streams:
        output = streams.enter_context(open(os.devnull, "wb") if silent else log.open("wb"))
        errors = streams.enter_context(error_log.open("wb")) if error_log else subprocess.STDOUT
        process = subprocess.Popen(
            [str(arg) for arg in command], cwd=cwd, env=env,
            stdout=output, stderr=errors,
            start_new_session=os.name != "nt",
            creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0,
        )
        try:
            yield process
        finally:
            stop(process)


def command(args, env, cwd=ROOT, timeout=90):
    subprocess.run([str(arg) for arg in args], check=True, cwd=cwd, env=env, timeout=timeout)


def migrate(env, *action):
    command([PYTHON, "-m", "alembic", "-c", "infra/alembic.ini", *(action or ("upgrade", "head"))], env)


def seed(env):
    command([PYTHON, "-m", "agn.seed"], env, ROOT / "services/api")


@contextmanager
def database(env, directory, logs):
    ensure_vacant(env["AGN_DB_PORT"])
    if not (directory / "PG_VERSION").is_file():
        command([pg_bin("initdb"), "-D", directory, "-U", "agn_local",
                 "--encoding=UTF8", "--locale=C", "--auth=trust"], env)
    postgres = [pg_bin("postgres"), "-D", directory, "-h", "127.0.0.1",
                "-p", env["AGN_DB_PORT"], "-c", "unix_socket_directories="]
    with owned(postgres, env, logs / "postgres.log") as process:
        def ready():
            result = subprocess.run(
                [pg_bin("pg_isready"), "-h", "127.0.0.1", "-p", env["AGN_DB_PORT"], "-t", "1"],
                stdout=subprocess.DEVNULL, check=False, timeout=3,
            )
            return result.returncode == 0

        wait_for(process, "PostgreSQL", ready)
        try:
            yield
        finally:
            command([pg_bin("pg_ctl"), "-D", directory, "-m", "fast", "-w", "-t", "12", "stop"], env, timeout=15)


@contextmanager
def chain(env, logs):
    ensure_vacant(env["AGN_RPC_PORT"])
    anvil = ["anvil", "--host", "127.0.0.1", "--port", env["AGN_RPC_PORT"],
             "--chain-id", str(CHAIN_ID), "--mnemonic-random", "--no-cors"]
    # Anvil's startup banner prints ephemeral keys. Discard its output entirely.
    with owned(anvil, env, logs / "anvil.log", silent=True) as process:
        payload = b'{"jsonrpc":"2.0","id":1,"method":"eth_chainId","params":[]}'
        wait_for(process, "Anvil", lambda: get_json(env["AGN_RPC_URL"], payload).get("result") == hex(CHAIN_ID))
        yield process


@contextmanager
def api(env, logs, label="api"):
    ensure_vacant(env["AGN_API_PORT"])
    args = [PYTHON, "-m", "uvicorn", "agn.main:app", "--host", "127.0.0.1",
            "--port", env["AGN_API_PORT"]]
    with owned(args, env, logs / f"{label}.log", ROOT / "services/api") as process:
        wait_for(process, label, lambda: get_json(env["AGN_API_URL"] + "/healthz") == {"status": "ok"})
        yield process


@contextmanager
def web(env, logs, production):
    ensure_vacant(env["AGN_WEB_PORT"])
    args = ["node", NEXT, "start" if production else "dev", "--hostname", "127.0.0.1",
            "--port", env["AGN_WEB_PORT"]]
    with owned(args, env, logs / "web.log", ROOT / "apps/web") as process:
        def ready():
            with urlopen(env["AGN_WEB_URL"], timeout=2) as response:
                return response.status == 200

        wait_for(process, "Next.js", ready)
        yield process


def foreground(*processes):
    print("Press Ctrl+C to stop the local services.", flush=True)
    while True:
        for process in processes:
            if process.poll() is not None:
                raise RuntimeError(f"A foreground service exited with status {process.returncode}")
        time.sleep(0.5)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["infra", "chain", "dev", "demo", "migrate", "seed"])
    mode = parser.parse_args().mode
    env = settings()
    runtime = LOCAL / "runtime"
    logs = runtime / "logs" / secrets.token_hex(5)
    logs.mkdir(parents=True)
    if mode == "migrate":
        migrate(env)
    elif mode == "seed":
        seed(env)
    elif mode == "chain":
        with chain(env, logs) as chain_process:
            print(env["AGN_RPC_URL"], flush=True)
            foreground(chain_process)
    else:
        with database(env, runtime / "postgres", logs), chain(env, logs) as chain_process:
            if mode == "infra":
                print(env["DATABASE_URL"], env["AGN_RPC_URL"], flush=True)
                foreground(chain_process)
            else:
                migrate(env)
                if mode == "demo":
                    seed(env)
                with api(env, logs) as api_process, web(env, logs, production=False) as web_process:
                    print(env["AGN_WEB_URL"], env["AGN_API_URL"], flush=True)
                    foreground(api_process, web_process, chain_process)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
