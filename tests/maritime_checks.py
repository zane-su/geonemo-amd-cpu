"""Verify prepared worker identities and local SAFE manifests, without live services."""

from uuid import uuid4

import pytest
from geonemo.packs.maritime.client.vessel_detection import VesselSensor
from geonemo.packs.maritime.vessel_detection.jobs import VesselJobsError
from geonemo.packs.maritime.vessel_detection.runtime_contract import VesselWorkerInput
from geonemo.packs.sentinel.resolver import CollectionResolutionError

from geo.maritime import BASE, LOCKS, jobs
from geo.maritime.dispatch import resolve_local
from geo.maritime.worker import identity

S1 = VesselSensor.SENTINEL_1
S2 = VesselSensor.SENTINEL_2
RECORD = "s2-20261004"


@pytest.fixture(scope="module")
def optical():
    if not (BASE / "inventory" / (RECORD + ".json")).exists():
        pytest.fail("Run python3 maritimectl.py prepare first")
    return resolve_local(RECORD)


def test_job_can_be_resumed_only_with_identical_input(optical, tmp_path, monkeypatch):
    monkeypatch.setattr(jobs, "RUNS", tmp_path)
    client = jobs.LocalJobs(S2)
    run = str(uuid4())
    a = client.submit(run, 1, optical)
    b = client.submit(run, 2, optical)
    assert a == b and a.status == "created"
    client.validate_job_profile(a.name, S2, run, a.input_sha256)
    data = tmp_path / run / "request.json"
    assert len(VesselWorkerInput.model_validate_json(data.read_bytes()).assets) == 95
    data.write_bytes(data.read_bytes() + b" ")
    with pytest.raises(VesselJobsError, match="identity"):
        client.validate_job_profile(a.name, S2, run, a.input_sha256)


def test_sensor_and_scope_are_bound(optical):
    with pytest.raises(CollectionResolutionError):
        jobs.LocalJobs(S1).submit(str(uuid4()), 1, optical)
    foreign = optical.model_copy(
        update=dict(source=optical.source.model_copy(update=dict(collection="preview-imagery")))
    )
    with pytest.raises(CollectionResolutionError):
        jobs.LocalJobs(S2).submit(str(uuid4()), 1, foreign)


@pytest.mark.parametrize("sensor", ["s1", "s2"])
def test_pinned_runtime_versions(sensor):
    assert (LOCKS / (sensor + ".txt")).read_bytes() == (
        BASE / (sensor + "-frozen.txt")
    ).read_bytes()
    assert identity(sensor).startswith("local-cpu/geonemo-maritime-" + sensor + "@sha256:")
