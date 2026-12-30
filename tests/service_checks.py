"""Offline checks against the pinned upstream Python contracts."""

import json
from types import SimpleNamespace
from uuid import uuid4

import pytest
from geonemo.core.parts import load_parts
from geonemo.packs.maritime.client.vessel_detection import VesselSensor
from geonemo.packs.maritime.vessel_detection.jobs import VesselJobsError

from geo.maritime import COLLECTION, LOCKS, catalog, jobs, part, profile
from geo.maritime.dispatch import worker_env

S1 = VesselSensor.SENTINEL_1
S2 = VesselSensor.SENTINEL_2


def test_partial_or_redirected_products_do_not_pass_full_check(tmp_path, monkeypatch):
    monkeypatch.setattr(catalog, "BASE", tmp_path)
    monkeypatch.setattr(catalog, "PRODUCTS", tmp_path / "products")
    names = [v["filename"] for v in json.loads((LOCKS / "scenes.json").read_text()).values()]
    for name in names[:-1]:
        (catalog.PRODUCTS / name).mkdir(parents=True)
    with pytest.raises(ValueError, match="exactly the six"):
        catalog.verify_sources()
    (catalog.PRODUCTS / names[-1]).symlink_to(catalog.PRODUCTS / names[0])
    with pytest.raises(ValueError, match="redirected"):
        catalog.verify_sources()
    with pytest.raises(ValueError, match="No matching"):
        catalog.verify_sources("unknown")


def test_only_cpu_hook_is_registered():
    registry = load_parts(("geo.maritime.part",), strict=True)
    hooks = registry.runtime_hooks["tools"]
    assert part._attach in hooks
    assert part.nvidia.attach_vessel_detection not in hooks
    assert (140, part._probes) in registry.service_probes
    assert (140, part.nvidia._service_probes) not in registry.service_probes
    assert profile.parts().count("module: geo.maritime.part") == 1


def test_wrong_development_binding_is_rejected(monkeypatch, tmp_path):
    parts = tmp_path / "parts.yaml"
    parts.write_text(
        profile.parts().replace("geo.maritime.part", "geonemo.packs.maritime.vessel_detection.part")
    )
    monkeypatch.setattr(profile, "PARTS", parts)
    with pytest.raises(RuntimeError, match="fixture fallback"):
        profile.configure({}, {})


def test_reject_inappropriate_mode():
    runtime = SimpleNamespace(
        settings=SimpleNamespace(
            vessel_detection_enabled=True, vessel_detection_development_mode=False
        )
    )
    with pytest.raises(RuntimeError, match="two-sensor"):
        part._attach(runtime)


def test_scope_is_isolated(monkeypatch, tmp_path):
    monkeypatch.setattr(profile, "SCOPE", tmp_path / "scope.json")
    monkeypatch.setattr(profile, "ENABLED", tmp_path / "enabled")
    profile.ENABLED.touch()
    values = profile.scope_values()
    assert values["allowed_collections"] == [COLLECTION]
    assert not values["allowed_gkb_projects"] and not values["capabilities"]
    assert not any(k.startswith("gkb_") for k in values["allowed_tools"])
    profile.SCOPE.write_text(json.dumps(values))
    assert profile.stdio_config()["args"][1] == str(profile.SCOPE)
    values["allowed_collections"].append("preview-imagery")
    profile.SCOPE.write_text(json.dumps(values))
    with pytest.raises(RuntimeError):
        profile.stdio_config()


def test_worker_does_not_inherit_api_credentials(monkeypatch, tmp_path):
    monkeypatch.setenv("GEONEMO_TOOLS_DATABASE_URL", "secret")
    monkeypatch.setenv("GEONEMO_SERVICES_TOKEN", "secret")
    env = worker_env(tmp_path)
    assert not set(env) & {
        "GEONEMO_TOOLS_DATABASE_URL",
        "GEONEMO_SERVICES_TOKEN",
        "PYTHONHOME",
        "HTTP_PROXY",
    }
    assert env["HF_HUB_OFFLINE"] == "1" and env["HOME"] == str(tmp_path)


@pytest.mark.parametrize(
    "name", ["cpu-s2-/tmp/test", "cpu-s2-../../escape", "cpu-s1-" + str(uuid4()), "other"]
)
def test_path_rejection(name):
    with pytest.raises(VesselJobsError):
        jobs.LocalJobs(S2).path(name)


def test_job_symlinks_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(jobs, "RUNS", tmp_path)
    name = str(uuid4())
    (tmp_path / name).symlink_to(tmp_path)
    with pytest.raises(VesselJobsError):
        jobs.LocalJobs(S1).path("cpu-s1-" + name)
