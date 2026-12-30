"""Run the pinned standalone image without Docker or an exposed Milvus port."""

import asyncio
import socket
import subprocess

from .bridge import launch
from .settings import BASE, DATA, PGSOCK, RETRIEVAL, ROOT, RUN, SRC, VENV

BRIDGE = ROOT / "geo/bridge.py"
BWRAP = [
    "/usr/bin/bwrap",
    "--unshare-net",
    "--unshare-pid",
    "--unshare-ipc",
    "--die-with-parent",
    "--new-session",
    "--cap-drop",
    "ALL",
]
MOUNTS = ["--proc", "/proc", "--dev", "/dev", "--tmpfs", "/dev/shm", "--tmpfs", "/tmp"]


def namespace_check():
    args = [
        *BWRAP,
        "--ro-bind",
        "/usr",
        "/usr",
        "--symlink",
        "usr/lib",
        "/lib",
        "--symlink",
        "usr/lib64",
        "/lib64",
        *MOUNTS,
        "--chdir",
        "/tmp",
        "/usr/bin/python3.12",
        "-IB",
        "-c",
        "import socket;assert [n for _,n in socket.if_nameindex()]==['lo'];"
        "s=socket.socket();s.bind(('127.0.0.1',0));s.close()",
    ]
    result = subprocess.run(args, capture_output=True, text=True)
    if result.returncode:
        raise RuntimeError(
            "当前终端没有创建隔离回环网络的权限。请用已允许用户命名空间的普通用户会话运行。"
            "未改动系统设置。" + result.stderr.strip()[:160]
        )
    print("隔离网络检查通过，仅有回环接口。", flush=True)


def milvus_command(storage, bridge):
    root = BASE / "mv-bundle/rootfs"
    cfg = SRC / "deploy/development/milvus"
    if not (root / "milvus/bin/milvus").is_file():
        raise RuntimeError("Run geo.unpack first")
    # Empty mount points only. Existing files from the verified image stay read-only.
    for path in ("host", "var/lib/milvus", "bridge", "milvus/logs"):
        (root / path).mkdir(exist_ok=True)
    for path in ("milvus/configs/embedEtcd.yaml", "milvus/configs/user.yaml", "bridge.py"):
        if not (root / path).exists():
            (root / path).touch()
    args = [
        *BWRAP,
        "--ro-bind",
        root,
        "/",
        *MOUNTS,
        "--tmpfs",
        "/run",
        "--tmpfs",
        "/milvus/logs",
        "--bind",
        storage,
        "/var/lib/milvus",
        "--bind",
        bridge,
        "/bridge",
        "--ro-bind",
        cfg / "embedEtcd.yaml",
        "/milvus/configs/embedEtcd.yaml",
        "--ro-bind",
        cfg / "user.yaml",
        "/milvus/configs/user.yaml",
        "--ro-bind",
        ROOT / "geo/loopback.hosts",
        "/etc/hosts",
        "--ro-bind",
        "/usr",
        "/host",
        "--ro-bind",
        BRIDGE,
        "/bridge.py",
        "--chdir",
        "/milvus",
        "/host/lib/x86_64-linux-gnu/ld-linux-x86-64.so.2",
        "--library-path",
        "/host/lib/x86_64-linux-gnu",
        "/host/bin/python3.12",
        "-s",
        "-S",
        "-B",
        "/bridge.py",
        "milvus",
    ]
    return list(map(str, args)), {"PYTHONHOME": "/host", "PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"}


def milvus():
    args, env = milvus_command(DATA / "milvus", RUN / "mv")
    return subprocess.call(args, env=env)


def check_milvus(bridge=RUN / "mv"):
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
            sock.settimeout(3)
            sock.connect(str(bridge / "health.sock"))
            sock.sendall(b"GET /healthz HTTP/1.0\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n")
            return sock.makefile("rb").readline(255).split()[1:2] == [b"200"]
    except OSError:
        return False


def isolated(cmd, env, role):
    args = [
        *BWRAP,
        "--ro-bind",
        "/usr",
        "/usr",
        "--symlink",
        "usr/bin",
        "/bin",
        "--symlink",
        "usr/lib",
        "/lib",
        "--symlink",
        "usr/lib64",
        "/lib64",
        "--symlink",
        "usr/sbin",
        "/sbin",
        *MOUNTS,
        "--ro-bind",
        BRIDGE,
        "/bridge.py",
        "--ro-bind",
        RUN / "mv",
        "/mv",
        "--chdir",
        SRC,
    ]
    for p in (
        SRC,
        VENV,
        RETRIEVAL,
        PGSOCK,
        DATA / "media",
        DATA / "vectors",
        "/etc/hosts",
        "/etc/passwd",
        "/etc/group",
        "/etc/nsswitch.conf",
        "/etc/ssl/certs",
        "/etc/ld.so.cache",
        "/etc/localtime",
    ):
        args.extend(["--ro-bind", p, p])
    for p in (
        BASE / "home",
        DATA / "state",
        DATA / "gkb",
        DATA / "collections",
        DATA / "extensions",
    ):
        args.extend(["--bind", p, p])
    if role == "api":
        if env.get("GEONEMO_VESSEL_DETECTION_ENABLED") == "1":
            for p in (ROOT / "geo", BASE / "maritime"):
                args.extend(["--ro-bind", p, p])
            work = BASE / "maritime/runs"
            args.extend(["--bind", work, work])
        args.extend(["--bind", RUN / "api", "/api"])
    args += ["/usr/bin/python3.12", "-I", "-B", "/bridge.py", role, *cmd]
    tcp = {18102: RUN / "api/api.sock"} if role == "api" else {}
    unix = {RUN / "api/mcp.sock": 18202} if role == "api" else {}
    return asyncio.run(launch(args, env, tcp=tcp, unix=unix))
