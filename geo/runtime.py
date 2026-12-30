"""Supervise local GeoNeMo processes as isolated user services."""

import json
import os
import resource
import signal
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

from .settings import (
    ADDR,
    API,
    BASE,
    CFG,
    CLI,
    DBPORT,
    LOG,
    MCP,
    PGBIN,
    PGDATA,
    PGSOCK,
    RETRIEVAL,
    REV,
    ROOT,
    SECRETS,
    SRC,
    UI,
    VENV,
    basic,
    pgenv,
    prepare,
    service_env,
)

UNITS = (
    "postgres",
    "milvus",
    "gkb",
    "retrieval",
    "api",
    "mcp",
    *(("console",) if (BASE / "current-ui/.amd-ready").is_file() else ()),
    "retention",
    "maintenance",
    "monitor",
)
ENDPOINTS = {
    "api": API + "/v1/health/live",
    "mcp": MCP.removesuffix("/mcp") + "/readyz",
    "console": UI + "/",
}
GET = urllib.request.build_opener(urllib.request.ProxyHandler({}))
REQUIRED = {
    "geonemo-services-api",
    "services-mcp",
    "telemetry-postgres",
    "gkb-postgres",
    "gkb-writer-set",
    "catalog-postgres",
    "embedding-retrieval",
    "retrieval-worker",
    "gkb-projection-worker",
    "gkb-maintenance",
    "health-monitor",
    "telemetry-retention",
}


def readiness(wait=0):
    """Report the upstream state, including optional services outside this installation."""
    deadline = time.monotonic() + wait
    diagnosis = "未收到就绪响应"
    while True:
        try:
            try:
                response = GET.open(API + "/v1/health/ready", timeout=8)
            except urllib.error.HTTPError as e:
                response = e
            with response:
                doc = json.load(response)
                states = {r["name"]: r["state"] for r in doc["checks"]}
                missing = sorted(n for n in REQUIRED if states.get(n) != "ready")
                diagnosis = f"HTTP {response.status}, ready={doc['ready']}, status={doc['status']}"
                if response.status == 200 and doc["ready"] is True and not missing:
                    notes = [
                        f"{k}={v}" for k, v in states.items() if v not in ("ready", "disabled")
                    ]
                    print(
                        diagnosis,
                        f"本部署 {len(REQUIRED)}/{len(REQUIRED)} 项就绪",
                        *notes,
                        flush=True,
                    )
                    return dict(
                        http=response.status, ready=True, status=doc["status"], checks=states
                    )
                diagnosis += " " + ", ".join(missing)
        except (OSError, ValueError, KeyError, TypeError) as e:
            diagnosis = type(e).__name__
        if time.monotonic() >= deadline:
            raise RuntimeError("GeoNeMo 未就绪，" + diagnosis)
        time.sleep(1)


def up():
    if not all(
        p.is_file()
        for p in (
            PGDATA / "PG_VERSION",
            RETRIEVAL,
            BASE / "artifacts/table.json",
            CFG / "migrated",
        )
    ):
        raise RuntimeError("Run python3 geoctl.py init after preparing the CPU release.")
    for role in UNITS:
        start(role)
    readiness(wait=90)


def down():
    for role in reversed(UNITS):
        stop(role)


def dbinit():
    prepare()
    if (PGDATA / "PG_VERSION").is_file():
        if (PGDATA / "PG_VERSION").read_text().strip() != "16":
            raise RuntimeError("Unexpected cluster version")
        return
    env = pgenv()
    secret = json.loads(SECRETS.read_text())["admin"]
    subprocess.run(
        [
            PGBIN / "initdb",
            "-D",
            PGDATA,
            "--username=geonemo_admin",
            "--encoding=UTF8",
            "--locale=C.UTF-8",
            "--pwfile=/dev/stdin",
            "--auth-local=scram-sha-256",
            "--auth-host=scram-sha-256",
            "--data-checksums",
        ],
        env=env,
        input=secret + "\n",
        text=True,
        check=True,
    )


def service_command(role):
    return {
        "api": [CLI, "api", "--role", "toolkit", "--host", ADDR, "--port", "18102"],
        "mcp": [
            VENV / "bin/geonemo-services-mcp",
            "--host",
            ADDR,
            "--port",
            "18202",
            "--path",
            "/mcp",
        ],
        "gkb": [CLI, "gkb", "worker"],
        "monitor": [CLI, "health-monitor", "--poll-seconds", "60"],
        "maintenance": [CLI, "gkb", "maintenance"],
        "retention": [CLI, "telemetry-retention"],
        # The fixed FLAT release is built separately by dataset-build.
        "retrieval": [CLI, "retrieval", "worker", "--no-build-indexes"],
    }[role]


def run(role):
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    if role == "postgres":
        cmd = [
            PGBIN / "postgres",
            "-D",
            PGDATA,
            "-k",
            PGSOCK,
            "-h",
            "",
            "-p",
            str(DBPORT),
            "-c",
            "unix_socket_permissions=0700",
            "-c",
            "max_connections=160",
            "-c",
            "shared_buffers=256MB",
            "-c",
            "jit=off",
            "-c",
            "log_min_error_statement=panic",
            "-c",
            "log_error_verbosity=terse",
        ]
        env = pgenv()
    elif role == "console":
        env = dict(
            basic(),
            NODE_ENV="production",
            PORT="13101",
            HOSTNAME=ADDR,
            GEONEMO_SERVICES_API_URL=API,
            GEONEMO_CONSOLE_ENVIRONMENT="isolated-development",
            GEONEMO_SERVICES_GIT_SHA=REV,
        )
        active = BASE / "current-ui"
        path = active.resolve()
        if (active / ".amd-ready").read_text().strip() != REV:
            raise RuntimeError("The Console belongs to another GeoNeMo release.")
        if not path.is_relative_to(BASE):
            raise RuntimeError("Console must be a local release.")
        os.chdir(path)
        cmd = [BASE / "node/bin/node", path / "server.js"]
    elif role == "milvus":
        from .network import milvus

        return milvus()
    else:
        env = service_env(role)
        os.chdir(SRC)
        cmd = service_command(role)
        if role in ("api", "retrieval") and RETRIEVAL.exists():
            from .network import isolated

            return isolated(cmd, env, role)
    os.execve(cmd[0], list(map(str, cmd)), env)


def unit(role):
    if role not in UNITS:
        raise ValueError(role)
    return "geonemo-amd-cpu-" + role + ".service"


def scope_unit(role):
    return unit(role).removesuffix(".service") + ".scope"


def processes(role):
    """Identify only processes in our own scope, with the registered working directory."""
    scope = scope_unit(role)
    out = subprocess.run(
        ["systemctl", "--user", "show", scope, "-p", "ControlGroup", "-p", "Description"],
        capture_output=True,
        text=True,
    )
    fields = dict(x.split("=", 1) for x in out.stdout.splitlines() if "=" in x)
    group = fields.get("ControlGroup", "")
    if not group:
        return {}
    if not group.endswith("/" + scope) or fields.get("Description") != f"{ROOT} ({role})":
        raise RuntimeError(f"Scope name conflict for {scope}")
    items = {}
    try:
        ids = Path("/sys/fs/cgroup" + group + "/cgroup.procs").read_text().split()
    except FileNotFoundError:
        return {}
    for number in ids:
        if number == "0":
            continue
        try:
            items[int(number)] = (
                Path("/proc", number, "cmdline").read_bytes().decode().strip("\0").split("\0")
            )
        except (FileNotFoundError, ProcessLookupError):
            pass
    return items


def pid(role):
    if role in ("milvus", "api", "retrieval"):
        entries = processes(role)
        for n, cmd in entries.items():
            if cmd[-3:] == ["geo.runtime", "exec", role]:
                return n
        if entries:
            return min(entries)
    r = subprocess.run(
        ["systemctl", "--user", "show", unit(role), "-p", "MainPID", "-p", "WorkingDirectory"],
        text=True,
        capture_output=True,
    )
    values = dict(line.split("=", 1) for line in r.stdout.splitlines() if "=" in line)
    if "MainPID" not in values and r.returncode:
        raise RuntimeError("无法连接用户 systemd。")
    n = int(values.get("MainPID") or "0")
    if n and values.get("WorkingDirectory") != str(ROOT):
        raise RuntimeError(f"Name conflict for {unit(role)}")
    return n


def live(role):
    if role == "postgres":
        return (
            subprocess.run(
                [PGBIN / "pg_isready", "-q", "-t", "2"], env=pgenv(admin=True)
            ).returncode
            == 0
        )
    if role == "milvus":
        from .network import check_milvus

        return check_milvus()
    if role in ENDPOINTS:
        try:
            with GET.open(ENDPOINTS[role], timeout=4) as f:
                return f.status == 200
        except (OSError, ValueError):
            return False
    return True


def start(role):
    prepare()
    if role == "postgres":
        dbinit()
    if not pid(role):
        if role in ENDPOINTS:
            port = {"api": 18102, "mcp": 18202, "console": 13101}[role]
            with socket.socket() as sock:
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                sock.bind((ADDR, port))
        path = LOG / (role + ".log")
        props = [
            "NoNewPrivileges=yes",
            "LimitCORE=0",
            "UMask=0077",
            "TimeoutStopSec=55",
            f"StandardOutput=append:{path}",
            "StandardError=inherit",
        ]
        if role == "postgres":
            props += ["KillMode=mixed", "KillSignal=SIGINT"]
        args = ["/usr/bin/python3.12", "-B", "-m", "geo.runtime", "exec", role]
        if role == "milvus" or (role in ("api", "retrieval") and RETRIEVAL.is_file()):
            # Inherit this user's ability to create an unprivileged network namespace.
            # A service from the Ubuntu user manager can lack it even when a scope works.
            limits = ["TasksMax=2048", "CPUQuota=400%", "MemoryMax=4G"] if role == "milvus" else []
            with path.open("ab") as log:
                child = subprocess.Popen(
                    [
                        "systemd-run",
                        "--user",
                        "--quiet",
                        "--collect",
                        "--scope",
                        f"--unit={scope_unit(role)}",
                        f"--description={ROOT} ({role})",
                        *(f"--property={p}" for p in limits),
                        *args,
                    ],
                    cwd=ROOT,
                    stdin=subprocess.DEVNULL,
                    stdout=log,
                    stderr=log,
                    start_new_session=True,
                )
            time.sleep(0.45)
            if child.poll() is not None:
                raise RuntimeError(f"{role} 未启动，检查 {path} 和 bwrap 回环网络权限。")
        else:
            subprocess.run(
                [
                    "systemd-run",
                    "--user",
                    "--quiet",
                    "--collect",
                    f"--unit={unit(role)}",
                    "--service-type=exec",
                    f"--working-directory={ROOT}",
                    *(f"--property={p}" for p in props),
                    *args,
                ],
                check=True,
            )
        time.sleep(0.4 if role in ENDPOINTS else 1)
    limit = time.monotonic() + (240 if role == "milvus" else 70)
    while time.monotonic() < limit:
        n = pid(role)
        if not n:
            raise RuntimeError(f"{role} 启动失败，见 {LOG / (role + '.log')}")
        if live(role):
            print(role, n, ENDPOINTS.get(role, "active"), flush=True)
            return
        time.sleep(0.65)
    raise RuntimeError(f"{role} 尚未就绪，见 {LOG / (role + '.log')}")


def stop(role):
    if role in ("milvus", "api", "retrieval") and (entries := processes(role)):
        # Signal the actual server before releasing its socket forwarders.
        for n, cmd in entries.items():
            if cmd[:3] == ["/milvus/bin/milvus", "run", "standalone"] or str(CLI) in cmd[:2]:
                try:
                    os.kill(n, signal.SIGTERM)
                except ProcessLookupError:
                    pass
                break
        limit = time.monotonic() + 52
        while processes(role) and time.monotonic() < limit:
            time.sleep(0.35)
        if processes(role):
            subprocess.run(["systemctl", "--user", "stop", scope_unit(role)], check=True)
        print(role, "stopped", flush=True)
        return
    if pid(role):
        subprocess.run(["systemctl", "--user", "stop", unit(role)], check=True)
        print(role, "stopped", flush=True)


def admin(*args):
    if args[0] == "retrieval":
        from .network import isolated

        code = isolated([CLI, *args], service_env("dataset"), "dataset")
        if code:
            raise SystemExit(code)
        return
    env = service_env("admin")
    subprocess.run([CLI, *args], env=env, cwd=SRC, check=True)


def bootstrap():
    start("postgres")
    marker = CFG / "migrated"
    if marker.exists() and marker.read_text().strip() == REV:
        return
    with (LOG / "migrate.log").open("a") as out:
        subprocess.run(
            ["/bin/bash", SRC / "deploy/images/postgres/initdb/01-service-databases.sh"],
            env=pgenv(admin=True),
            cwd=SRC,
            stdout=out,
            stderr=out,
            check=True,
        )
        subprocess.run(
            [CLI, "database", "migrate"],
            env=service_env("admin"),
            cwd=SRC,
            stdout=out,
            stderr=out,
            check=True,
        )
    marker.write_text(REV + "\n")
    print("5 个数据库已初始化并迁移。")


def status():
    result = 0
    for role in UNITS:
        n = pid(role)
        try:
            good = bool(n and live(role))
        except OSError:
            good = False
        print(f"{role:12} {n:8}  {'就绪' if good else '未就绪'}  {ENDPOINTS.get(role, '')}")
        if not good:
            result = 1
    if not result:
        try:
            readiness()
        except RuntimeError as e:
            print(e)
            result = 1
    return result


if __name__ == "__main__":
    os.umask(0o077)
    op, *args = sys.argv[1:]
    if op == "exec":
        sys.exit(run(*args))
    if op == "admin":
        admin(*args)
    elif op in ("stop", "start"):
        for role in args:
            (stop if op == "stop" else start)(role)
    elif op == "init":
        dbinit()
    elif op == "bootstrap":
        bootstrap()
    elif op == "status":
        sys.exit(status())
    else:
        raise SystemExit("Invalid action")
