"""Keep NVIDIA's Maritime registration and routes, with local CPU execution."""

from __future__ import annotations

from geonemo.packs.maritime.vessel_detection import part as nvidia


def _attach(runtime):
    from geonemo.packs.maritime.vessel_detection.postgres_store import PostgresVesselDetectionStore
    from geonemo.packs.maritime.vessel_detection.visual_report import VesselVisualReportService

    from .jobs import LocalControllers

    settings = runtime.settings
    if not settings.vessel_detection_enabled:
        return
    if not (
        settings.vessel_detection_development_mode
        and settings.vessel_detection_s1_enabled
        and settings.vessel_detection_s2_enabled
    ):
        raise RuntimeError("Only the isolated two-sensor development profile is supported")
    store = PostgresVesselDetectionStore(settings.resolve_tools_database_url())
    store.verify_schema()
    runtime.vessel_detection_store = store
    runtime.vessel_job_capabilities = None
    runtime.vessel_visual_reports = VesselVisualReportService(runtime)
    runtime.vessel_detection_controller = LocalControllers(runtime)


def _probes(runtime):
    from geonemo.core.health import ProbeState, ServiceProbe, probe_component

    from . import BASE, PRODUCTS
    from .worker import identity

    def active():
        ctl = runtime.vessel_detection_controller
        if ctl and ctl.ready():
            return ProbeState.READY, "Local CPU lease controllers ready"
        return ProbeState.FAILED, "Local CPU controllers not ready"

    def worker(s):
        # Full content verification is mandatory at inference, not on every health probe.
        file, size = ("best.ckpt", 1150160105) if s == "s2" else ("xview3.pth", 121712865)
        try:
            if (
                (BASE / file).stat().st_size == size
                and (BASE / f"{s}-venv/bin/python").is_file()
                and PRODUCTS.is_dir()
                and (s != "s1" or (BASE / "s1-model/model.safetensors").is_file())
            ):
                return ProbeState.READY, identity(s)
        except OSError:
            pass
        return ProbeState.FAILED, "Missing local CPU dependencies"

    def service(name, label, probe):
        return ServiceProbe(
            service_id=name,
            display_name=label,
            required=True,
            probe=probe,
            enabled=runtime.settings.vessel_detection_enabled,
        )

    return (
        service(
            "vessel-tools-postgres",
            "Vessel Tools Postgres",
            lambda: probe_component(runtime.vessel_detection_store),
        ),
        service("vessel-controller", "Local Maritime CPU Controllers", active),
        service("vessel-cpu-s1", "Sentinel-1 CircleNet CPU", lambda: worker("s1")),
        service("vessel-cpu-s2", "Sentinel-2 AllenAI CPU", lambda: worker("s2")),
    )


class _LocalBinding:
    def __init__(self, registry):
        self.registry = registry
        self.bound = False
        self.probed = False

    def __getattr__(self, name):
        return getattr(self.registry, name)

    def on_runtime(self, stage, hook):
        if hook is nvidia.attach_vessel_detection:
            self.bound = True
            hook = _attach
        self.registry.on_runtime(stage, hook)

    def add_service_probes(self, order, provider):
        if provider is nvidia._service_probes:
            self.probed = True
            provider = _probes
        self.registry.add_service_probes(order, provider)


def register(registry):
    binding = _LocalBinding(registry)
    nvidia.register(binding)
    if not binding.bound or not binding.probed:
        raise RuntimeError("Unexpected NVIDIA register() contract, refusing fixture fallback")
