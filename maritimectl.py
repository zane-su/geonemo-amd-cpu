#!/usr/bin/env python3
"""Host commands for the optional GeoNeMo Maritime CPU binding."""

import argparse
import json
import os
import subprocess
import sys

from geo.maritime import BASE, LOCKS, PRODUCTS
from geo.settings import PY, ROOT, basic
from geoctl import guard

SCENES = json.loads((LOCKS / "scenes.json").read_text())


def invoke(module, *args, download=False):
    env = basic()
    if module == "profile" and args and args[0] in ("enable", "disable"):
        # Only the host-side profile switch talks to the systemd user manager.
        for key in ("XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS"):
            if key in os.environ:
                env[key] = os.environ[key]
    if download:
        # Only the acquisition processes may use the user's proxy configuration.
        for key in ("NO_PROXY", "no_proxy"):
            env.pop(key, None)
        for key in (
            "HTTPS_PROXY",
            "https_proxy",
            "HTTP_PROXY",
            "http_proxy",
            "NO_PROXY",
            "no_proxy",
            "SSL_CERT_FILE",
        ):
            if key in os.environ:
                env[key] = os.environ[key]
    if os.environ.get("CPU_OFFLINE") == "1":
        env.update(CPU_OFFLINE="1", UV_OFFLINE="1")
    subprocess.run(
        [PY, "-Bu", "-m", "geo.maritime." + module, *args], cwd=ROOT, env=env, check=True
    )


def prepare(offline):
    invoke("install", *(["--offline"] if offline else []), download=not offline)
    for sensor in ("s2", "s1"):
        missing = any(
            sum(f.is_file() for f in (PRODUCTS / scene["filename"]).rglob("*")) != scene["files"]
            for record, scene in SCENES.items()
            if record.startswith(sensor)
        )
        if missing:
            if offline:
                raise RuntimeError(f"{sensor} products missing. Offline mode never fetches scenes.")
            invoke("fetch_" + sensor, download=True)
    invoke("catalog")
    invoke("profile", "prepare")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="op", required=True)
    setup = sub.add_parser(
        "prepare", help="Install the two CPU workers, renderer and six fixed products"
    )
    setup.add_argument("--offline", action="store_true", help="Use local caches only")
    for name, desc in [
        ("check", "Verify worker environments, model files and six products"),
        ("pixels", "Check S2 preprocessing with the upstream reference fixture"),
        ("enable", "Switch this checkout's API to the CPU profile and register the six products"),
        ("disable", "Restore the default profile when idle"),
        ("health", "Check the optional CPU controllers"),
        ("mcp", "Run the scoped upstream stdio bridge"),
    ]:
        sub.add_parser(name, help=desc)
    for name in ("offline", "start", "status", "run", "watch"):
        sp = sub.add_parser(name, help="One explicitly selected full scene")
        sp.add_argument("scene", choices=sorted(SCENES))
        if name in ("start", "run"):
            sp.add_argument("--trial", default="v1", help="Changing this key starts a new job")
    a = p.parse_args()
    os.umask(0o077)
    os.chdir(ROOT)
    guard()
    if not PY.is_file():
        raise RuntimeError("Run bash scripts/bootstrap.sh services first.")
    offline = os.environ.get("CPU_OFFLINE") == "1"
    if a.op == "prepare":
        return prepare(offline or a.offline)
    if a.op == "check":
        invoke("install", "--verify")
        return invoke("catalog")
    if a.op == "pixels":
        return invoke("pixels", download=not offline)
    if a.op == "enable":
        invoke("install", "--verify")
        invoke("catalog")
        invoke("profile", "enable")
        return invoke("catalog", "--register")
    if a.op in ("disable", "health"):
        return invoke("profile", "disable" if a.op == "disable" else "status")
    if a.op == "mcp":
        from geo.maritime.profile import stdio_config

        cfg = stdio_config()
        os.execve(cfg["command"], [cfg["command"], *cfg["args"]], cfg["env"])
    if a.op == "offline":
        if not (BASE / "inventory" / (a.scene + ".json")).is_file():
            raise RuntimeError("Run python3 maritimectl.py prepare first.")
        return invoke("dispatch", a.scene)
    args = ["--trial", a.trial] if a.op in ("start", "run") else []
    invoke("detect", a.op, a.scene, *args)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, RuntimeError, ValueError, subprocess.CalledProcessError) as exc:
        print("Maritime CPU:", exc, file=sys.stderr)
        sys.exit(1)
