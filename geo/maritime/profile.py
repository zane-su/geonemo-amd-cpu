"""Explicit, reversible CPU profile for the existing loopback API."""

from __future__ import annotations

import argparse
import fcntl
import json
import os
import subprocess
from urllib.request import ProxyHandler, build_opener

from geo.settings import API, DATA, PY, ROOT, RUN, SRC, VENV, basic, save, service_env

from . import BASE, COLLECTION, PACK, PRODUCTS, REVISION

ENABLED = BASE / "enabled"
PARTS = BASE / "parts.yaml"
SCOPE = BASE / "scope.json"
CHECKS = {"vessel-controller", "vessel-cpu-s1", "vessel-cpu-s2", "vessel-tools-postgres"}
TOOLS = [
    "catalog_list_collections",
    "catalog_search",
    "catalog_get_record",
    "sentinel_1_vessel_detection_start",
    "sentinel_2_vessel_detection_start",
    "vessel_detection_get_status",
    "vessel_detection_get_result",
    "vessel_detection_cancel",
    "vessel_detection_render_report",
]


def parts():
    original = (SRC / "deploy/development/parts.yaml").read_text()
    module = "module: geonemo.packs.maritime.vessel_detection.part"
    if original.count(module) != 1:
        raise ValueError("Unexpected upstream parts file")
    return original.replace(module, "module: geo.maritime.part")


def renderer(sensor):
    return (
        PACK / f"skills/geonemo-sentinel-{sensor}-vessel-detection/scripts/render_vessel_report.py"
    )


def configure(vals, env):
    if PARTS.is_symlink() or PARTS.read_text() != parts():
        raise RuntimeError("Wrong local Maritime binding, refusing fixture fallback")
    env["PYTHONPATH"] = str(ROOT)
    vals.update(
        PARTS_FILE=PARTS,
        MEDIA_ROOTS=json.dumps([str(DATA / "media"), str(PRODUCTS)]),
        VESSEL_DETECTION_ENABLED=1,
        VESSEL_DETECTION_S1_ENABLED=1,
        VESSEL_DETECTION_S2_ENABLED=1,
        VESSEL_DETECTION_DEVELOPMENT_MODE=1,
        VESSEL_S2_WARM_WORKER_ENABLED=0,
        VESSEL_REPORT_RENDERER_PATH=renderer(2),
        VESSEL_S1_REPORT_RENDERER_PATH=renderer(1),
        VESSEL_REPORT_TIMEOUT_SECONDS=900,
    )


def scope_values():
    return dict(
        services_endpoint=API,
        project_id="default",
        allowed_tools=TOOLS,
        allowed_collections=[COLLECTION],
        allowed_datasets=[],
        allowed_gkb_projects=[],
        capabilities=[],
    )


def stdio_config():
    if (
        not ENABLED.is_file()
        or SCOPE.is_symlink()
        or json.loads(SCOPE.read_text()) != scope_values()
    ):
        raise RuntimeError("Expected the enabled loopback Maritime scope")
    return dict(
        command=str(VENV / "bin/geonemo-mcp"),
        args=["--scope-file", str(SCOPE)],
        env=dict(basic(), GEONEMO_SERVICES_TOKEN="local"),
    )


def prepare():
    if (
        subprocess.check_output(["git", "-C", SRC, "rev-parse", "HEAD"], text=True).strip()
        != REVISION
    ):
        raise RuntimeError("Unexpected GeoNeMo revision")
    for p in [PARTS, SCOPE, ENABLED, BASE / "runs", PRODUCTS]:
        if p.is_symlink():
            raise ValueError("Invalid local path")
    for p in [
        BASE / "s1-venv/bin/python",
        BASE / "s2-venv/bin/python",
        BASE / "s1-frozen.txt",
        BASE / "s2-frozen.txt",
        BASE / "s1-model/model.safetensors",
        BASE / "best.ckpt",
        BASE / "xview3.pth",
        renderer(1),
        renderer(2),
    ]:
        if not p.is_file():
            raise FileNotFoundError(p)
    (BASE / "runs").mkdir(exist_ok=True)
    if not PARTS.exists() or PARTS.read_text() != parts():
        tmp = PARTS.with_suffix(".staging")
        tmp.write_text(parts())
        tmp.replace(PARTS)
    save(SCOPE, scope_values())


def preflight():
    prepare()
    env = service_env("api")
    vals = {}
    configure(vals, env)
    env.update({"GEONEMO_" + k: str(v) for k, v in vals.items()})
    check = """
import os
from geonemo.core.parts import load_parts,part_names
from geo.maritime.jobs import LocalControllers
from geonemo.packs.maritime.vessel_detection.postgres_store import PostgresVesselDetectionStore
names,strict=part_names(role="toolkit")
assert "geo.maritime.part" in names and strict
load_parts(names,strict=strict)
store=PostgresVesselDetectionStore(os.environ["GEONEMO_TOOLS_DATABASE_URL"])
store.verify_schema()
store.close()
print("CPU part + vessel Postgres schema OK")
"""
    subprocess.run([PY, "-B", "-c", check], check=True, cwd=SRC, env=env)


def status(enabled=True):
    from geo import runtime as rt

    state = rt.readiness(45)
    client = build_opener(ProxyHandler({}))
    with client.open(API + "/v1/discovery", timeout=10) as response:
        doc = json.load(response)
    capability = next(c for c in doc["capabilities"] if c["name"] == "vessel_detection")
    actual = {k: v for k, v in state["checks"].items() if k in CHECKS}
    print("Maritime", capability["available"], actual)
    if capability["available"] != enabled or (enabled and actual != {k: "ready" for k in CHECKS}):
        raise RuntimeError("Unexpected Maritime service status")
    if enabled:
        save(BASE / "discovery.json", {"capability": capability, "cpu_checks": actual})


def require_idle():
    """Host-only administration. Do not expose this database check via MCP."""
    if not ENABLED.exists():
        return
    import psycopg

    dsn = service_env("api")["GEONEMO_TOOLS_DATABASE_URL"]
    with psycopg.connect(dsn, connect_timeout=5) as db:
        row = db.execute(
            "SELECT 1 FROM geonemo_tools.vessel_runs "
            "WHERE status NOT IN ('succeeded', 'failed', 'cancelled') LIMIT 1"
        ).fetchone()
        if row:
            raise RuntimeError("A Maritime job is still active. Wait for completion or cancel it.")


def change(enabled):
    from datetime import datetime, timezone

    from geo import runtime as rt
    from geo.network import namespace_check

    def marker(on):
        if on:
            save(
                ENABLED,
                dict(
                    revision=REVISION,
                    mode="local-cpu-fp32",
                    since=datetime.now(timezone.utc).isoformat(),
                ),
            )
        elif ENABLED.exists():
            ENABLED.replace(BASE / "disabled")

    with (RUN / "control.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if enabled:
            preflight()
        old = ENABLED.is_file()
        if old == enabled:
            return status(enabled)
        if not rt.pid("api"):
            raise RuntimeError("Start existing GeoNeMo services first")
        namespace_check()
        rt.readiness(10)
        if old and not enabled:
            require_idle()
        rt.stop("api")
        try:
            marker(enabled)
            rt.start("api")
            status(enabled)
        except BaseException:
            print("Restoring previous API profile", flush=True)
            rt.stop("api")
            marker(old)
            rt.start("api")
            rt.readiness(55)
            raise


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "action", choices=("enable", "disable", "preflight", "status", "prepare", "idle")
    )
    op = parser.parse_args().action
    if op in ("enable", "disable"):
        change(op == "enable")
    elif op == "idle":
        require_idle()
    elif op == "status":
        status(ENABLED.is_file())
    elif op == "prepare":
        prepare()
    else:
        preflight()
