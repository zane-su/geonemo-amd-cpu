#!/usr/bin/env python3
"""Host-only control of the CPU reference installation. No agent or GPU required."""

import argparse
import fcntl
import os
import shutil
import subprocess
import sys
from pathlib import Path

from geo import runtime as rt
from geo.settings import API, BASE, MCP, PGSOCK, PY, REV, ROOT, RUN, SRC, UI, basic


def guard():
    if os.geteuid() == 0 or not __debug__:
        raise RuntimeError("Use an unprivileged user and normal Python, without -O.")
    if len(os.fsencode(PGSOCK / ".s.PGSQL.55434")) >= 108:
        raise RuntimeError(
            "Checkout path too long for PostgreSQL's Unix socket. Use a shorter path."
        )
    for path in (ROOT / "local", BASE, SRC):
        if path.is_symlink():
            raise RuntimeError(f"Use a regular directory for {path.name}.")
    if SRC.exists():
        actual = subprocess.check_output(["git", "-C", SRC, "rev-parse", "HEAD"], text=True)
        if (
            actual.strip() != REV
            or subprocess.run(["git", "-C", SRC, "diff", "--quiet", "HEAD", "--"]).returncode
        ):
            raise RuntimeError("Use the pinned upstream checkout without tracked modifications.")


def doctor():
    from geo.network import namespace_check

    guard()
    for exe in ("systemctl", "systemd-run", "bwrap", "git", "curl", "dpkg-deb", "flock"):
        if not shutil.which(exe):
            raise RuntimeError(f"Missing {exe}")
    if not Path("/usr/bin/python3.12").is_file():
        raise RuntimeError("Ubuntu 24.04 and /usr/bin/python3.12 are required.")
    subprocess.run(
        ["systemctl", "--user", "show-environment"], stdout=subprocess.DEVNULL, check=True
    )
    namespace_check()
    print("User session and loopback namespace OK")
    for name, path in [
        ("CPU", BASE / "cpu/bin/python"),
        ("Services", PY),
        ("Console (optional)", BASE / "current-ui/.amd-ready"),
    ]:
        print(name, "installed" if path.is_file() else "not installed")


def service_module(module, *args):
    if not PY.is_file():
        raise RuntimeError("Run bash scripts/bootstrap.sh services first.")
    subprocess.run([PY, "-Bu", "-m", "geo." + module, *args], cwd=ROOT, env=basic(), check=True)


def initialize():
    """Import the fixed release and use one upstream example as a contract test."""
    from geo import publish

    art = BASE / "artifacts"
    for name in ("offline", "table", "clay"):
        if not (art / (name + ".json")).is_file():
            raise RuntimeError("Run bash scripts/produce.sh first.")
    if not PY.is_file():
        raise RuntimeError("Run bash scripts/bootstrap.sh services first.")
    doctor()
    rt.bootstrap()
    publish.ingest(publish.activate())
    rt.readiness(wait=90)
    if not (art / "seed.json").is_file():
        service_module("seed")
    if not (art / "cloud-gkb.json").is_file():
        service_module("reports", "cloud")
    service_module("reports", "tour")
    service_module("verify")


def links():
    print("API", API + "/v1/health/ready")
    print("Read-only MCP", MCP)
    if "console" in rt.UNITS:
        print("Reference Console", UI + "/")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "command", choices=("doctor", "init", "start", "status", "verify", "stop", "links")
    )
    p.add_argument(
        "--full", action="store_true", help="verify only: recheck source and weight digests"
    )
    args = p.parse_args()
    if args.full and args.command != "verify":
        p.error("--full applies to verify only")
    os.umask(0o077)
    os.chdir(ROOT)
    if args.command == "links":
        return links()
    if args.command == "doctor":
        return doctor()
    guard()
    if args.command == "status":
        return rt.status()
    if not BASE.is_dir():
        raise RuntimeError("No deployment. Read the installation instructions first.")
    RUN.mkdir(exist_ok=True)
    with (RUN / "control.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if args.command == "init":
            initialize()
        elif args.command == "start":
            doctor()
            rt.up()
        elif args.command == "verify":
            if not rt.pid("api") or not rt.pid("mcp"):
                raise RuntimeError("Start the local services from this checkout first.")
            return service_module("verify", *(["--full"] if args.full else []))
        elif args.command == "stop":
            if (BASE / "maritime/enabled").exists() and rt.pid("api"):
                service_module("maritime.profile", "idle")
            return rt.down()
        links()


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, RuntimeError, ValueError, subprocess.CalledProcessError) as exc:
        print("CPU deployment:", exc, file=sys.stderr)
        sys.exit(1)
