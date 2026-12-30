"""Local subprocess implementation of GeoNeMo's VesselJobsClient interface.

One process per sensor at a time. The PostgreSQL leases, source re-read, run
lifecycle, result validation, cancellation and commit belong to the original
ProductionVesselController. Never send user paths or credentials to inference.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import subprocess
from threading import Event, Thread
from time import monotonic

from geonemo.packs.maritime.client.vessel_detection import VesselDetectionResult, VesselSensor
from geonemo.packs.maritime.vessel_detection.controller import ProductionVesselController
from geonemo.packs.maritime.vessel_detection.jobs import (
    SdkNeMoPlatformVesselJobsClient,
    VesselJob,
    VesselJobProfile,
    VesselJobsError,
)
from geonemo.packs.maritime.vessel_detection.runtime_contract import VesselWorkerInput
from geonemo.packs.maritime.vessel_detection.runtime_profiles import S1, S2
from geonemo.packs.sentinel.resolver import CollectionResolutionError, ManifestCollectionResolver

from geo.settings import save

from . import BASE, COLLECTION, ROOT
from .dispatch import RUNS, Worker, sensor_name, worker_env

LOG = logging.getLogger(__name__)


def _digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class LocalJobs:
    def __init__(self, sensor):
        self.sensor = sensor
        self.tag = sensor_name(sensor)
        self.proc = None
        self.active = None
        self.started = 0.0

    def expected_profile(self, sensor):
        return Worker().expected_profile(sensor)

    def path(self, name):
        match = re.fullmatch("cpu-" + self.tag + r"-([0-9a-f-]{36})", name)
        if not match:
            raise VesselJobsError("Unknown local job", retryable=False)
        work = RUNS / match[1]
        if work.is_symlink() or work.resolve().parent != RUNS:
            raise VesselJobsError("Unsafe local job root", retryable=False)
        return work

    def submit(self, run_id, attempt, manifest):
        if manifest.sensor != self.sensor or manifest.source.collection != COLLECTION:
            raise CollectionResolutionError(
                "UNSUPPORTED_SOURCE", "Local Maritime requires its registered SAFE collection"
            )
        name = f"cpu-{self.tag}-{run_id}"
        work = self.path(name)
        work.mkdir(mode=0o700, parents=True, exist_ok=True)
        p = S1 if self.tag == "s1" else S2
        expected = self.expected_profile(manifest.sensor)
        profile = VesselJobProfile(sensor=self.sensor, name=p.name, image=expected.worker_image)
        raw = SdkNeMoPlatformVesselJobsClient._input_request(run_id, manifest, profile)
        request = VesselWorkerInput.model_validate(raw)
        file = work / "request.json"
        if file.exists():
            if VesselWorkerInput.model_validate_json(file.read_bytes()) != request:
                raise VesselJobsError("Input changed after preparation", retryable=False)
        else:
            save(file, request.model_dump(mode="json"))
        identity = dict(
            worker=expected.worker_image, input_sha256=_digest(file), sensor=self.sensor.value
        )
        header = work / "profile.json"
        if header.exists() and json.loads(header.read_text()) != identity:
            raise VesselJobsError("Previously staged CPU profile changed", retryable=False)
        save(header, identity)
        return VesselJob(name=name, status="created", input_sha256=identity["input_sha256"])

    def validate_job_profile(self, name, sensor, run_id, input_sha256):
        work = self.path(name)
        expected = dict(
            worker=self.expected_profile(sensor).worker_image,
            input_sha256=input_sha256,
            sensor=sensor.value,
        )
        if (
            work.name != run_id
            or sensor != self.sensor
            or _digest(work / "request.json") != input_sha256
            or json.loads((work / "profile.json").read_text()) != expected
        ):
            raise VesselJobsError("CPU job identity mismatch", retryable=False)

    def _terminate(self):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=12)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(timeout=8)
        self.active = self.proc = None

    def get_status(self, name):
        work = self.path(name)
        if self.proc is not None:
            if self.active != name:
                return "created"
            if self.proc.poll() is None:
                if monotonic() - self.started < 10800:
                    return "running"
                self._terminate()
                return "failed"
            code = self.proc.returncode
            self.active = self.proc = None
            if code or not (work / "result.json").is_file():
                LOG.error("Local Maritime worker %s failed, exit %s", name, code)
                return "failed"
        if (work / "result.json").is_file():
            return "completed"
        # Can recover an interrupted CPU process using the exact stored input.
        self.validate_job_profile(name, self.sensor, work.name, _digest(work / "request.json"))
        command = [BASE / f"{self.tag}-venv/bin/python", "-Bu", "-m", "geo.maritime.worker", work]
        with (work / "worker.log").open("ab") as log:
            self.proc = subprocess.Popen(
                command,
                cwd=ROOT,
                env=worker_env(work),
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=subprocess.STDOUT,
            )
        self.active = name
        self.started = monotonic()
        return "running"

    def cancel(self, name):
        self.path(name)
        if self.active == name:
            self._terminate()
        return "cancelled"

    def download_result(self, name):
        return VesselDetectionResult.model_validate_json(
            (self.path(name) / "result.json").read_bytes()
        )

    def close(self):
        self._terminate()


class LocalControllers:
    """Small lifecycle wrapper around the two unmodified production controllers."""

    def __init__(self, runtime):
        self.stop = Event()
        self.threads = []
        self.signals = []
        self.controllers = []
        self.health = {}
        for sensor in (VesselSensor.SENTINEL_1, VesselSensor.SENTINEL_2):
            if not runtime.settings.vessel_sensor_enabled(sensor.value):
                continue
            jobs = LocalJobs(sensor)
            ctl = ProductionVesselController(
                runtime.vessel_detection_store,
                ManifestCollectionResolver(runtime),
                jobs,
                worker_id=f"amd-cpu-{os.getpid()}-{jobs.tag}",
                enabled_sensors=(sensor,),
                lease_seconds=120,
                max_attempts=3,
                error_reporter=runtime.error_reporter,
            )
            self.controllers.append(ctl)
            signal = Event()
            self.signals.append(signal)
            thread = Thread(
                target=self._run,
                args=(ctl, signal, jobs.tag),
                name="maritime-" + jobs.tag,
                daemon=True,
            )
            self.threads.append(thread)
            thread.start()

    def _run(self, ctl, signal, tag):
        while not self.stop.is_set():
            signal.clear()
            try:
                counts = ctl.process_once()
                self.health[tag] = monotonic()
                delay = 5 if counts["claimed"] else 15
                if counts["completed"] or counts["cancelled"] or counts["failed"]:
                    delay = 0
            except Exception:
                LOG.exception("CPU controller could not process a lease")
                delay = 5
            if delay:
                signal.wait(delay)

    def submit(self, run_id, *, project_id):
        # The pack exposes get-by-id, but has no public list API. Retain just the
        # accepted UUID so queued and pre-validation failures are discoverable too.
        if project_id == "default" and re.fullmatch(
            r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}", run_id
        ):
            try:
                inbox = RUNS / ".accepted"
                if inbox.resolve() != inbox:
                    raise ValueError("Unexpected run index path")
                inbox.mkdir(mode=0o700, exist_ok=True)
                save(inbox / (run_id + ".json"), {"id": run_id})
            except (OSError, ValueError):
                LOG.warning("Could not index a submitted run for the local Console")
        for signal in self.signals:
            signal.set()

    def ready(self):
        return (
            len(self.threads) == 2
            and all(t.is_alive() for t in self.threads)
            and all(monotonic() - self.health.get(tag, 0) < 120 for tag in ("s1", "s2"))
        )

    def close(self):
        self.stop.set()
        self.submit("", project_id="default")
        for thread in self.threads:
            thread.join(timeout=12)
        for controller in self.controllers:
            controller.jobs.close()
