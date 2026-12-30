"""Process-specific local settings. No credentials are placed on the command line."""

import json
import os
import secrets
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import urlencode

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "geonemo"
BASE = ROOT / "local/geo"
DATA, RUN, CFG, LOG = (BASE / p for p in ("data", "run", "private", "logs"))
VENV, PGPREFIX = BASE / "venv", BASE / "pg/usr"
PY, CLI = VENV / "bin/python", VENV / "bin/geonemo-services"
PGBIN = PGPREFIX / "lib/postgresql/16/bin"
PGSOCK = RUN / "pg"
PGDATA = DATA / "pg16"
DBPORT = 55434
ADDR = "127.0.0.1"
API = f"http://{ADDR}:18102"
MCP = f"http://{ADDR}:18202/mcp"
UI = f"http://{ADDR}:13101"
DATASET = "s2-sample-amd"
REV = "d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81"
DOMAINS = ("gkb", "catalog", "telemetry", "agents", "tools")
SECRETS = CFG / "credentials.json"
RETRIEVAL = CFG / "retrieval.json"
READ = CFG / "read.json"
WRITE = CFG / "report.json"
READ_TOOLS = [
    "catalog_list_collections",
    "catalog_search",
    "catalog_get_record",
    "retrieval_list_corpora",
    "retrieval_list_artifacts",
    "retrieval_contracts",
    "retrieval_search",
    "gkb_get_artifact",
]


def basic():
    return dict(
        HOME=str(BASE / "home"),
        PATH="/usr/local/bin:/usr/bin:/bin",
        LANG="C.UTF-8",
        LC_ALL="C.UTF-8",
        TZ="UTC",
        PYTHONUNBUFFERED="1",
        PYTHONDONTWRITEBYTECODE="1",
        NO_PROXY="*",
        no_proxy="*",
        OPENBLAS_NUM_THREADS="1",
        OMP_NUM_THREADS="1",
        MKL_NUM_THREADS="1",
        PYTHON_DOTENV_DISABLED="1",
        NEXT_TELEMETRY_DISABLED="1",
        DO_NOT_TRACK="1",
        PROJ_NETWORK="OFF",
    )


def save(path, data):
    with NamedTemporaryFile(
        mode="w", dir=path.parent, prefix="." + path.name + ".", delete=False
    ) as f:
        tmp = Path(f.name)
        try:
            json.dump(data, f, ensure_ascii=False, indent=2, allow_nan=False)
            f.write("\n")
            f.flush()
            tmp.replace(path)
        except BaseException:
            tmp.unlink(missing_ok=True)
            raise


def prepare():
    os.umask(0o077)
    for p in [
        BASE / "home",
        BASE / "artifacts",
        LOG,
        CFG,
        PGSOCK,
        RUN / "mv",
        RUN / "api",
        *[
            DATA / k
            for k in (
                "state",
                "gkb",
                "media",
                "collections",
                "extensions",
                "milvus",
                "state/retrieval/artifacts",
            )
        ],
    ]:
        p.mkdir(parents=True, exist_ok=True, mode=0o700)
    if not SECRETS.exists():
        if (PGDATA / "PG_VERSION").exists():
            raise RuntimeError("Existing cluster has no credentials file. Restore it first.")
        fields = ["admin", "delegation", "access_runtime"] + [
            f"{d}_{r}" for d in DOMAINS for r in ("migrator", "runtime")
        ]
        save(SECRETS, {n: secrets.token_hex(32) for n in fields})
    if SECRETS.is_symlink() or SECRETS.stat().st_mode & 0o077:
        raise RuntimeError("Check private credentials file permissions")
    scope = dict(
        services_endpoint=API,
        project_id="default",
        allowed_collections=["preview-imagery"],
        allowed_datasets=[DATASET],
        allowed_gkb_projects=[],
        capabilities=[],
    )
    for path, desired in (
        (READ, dict(scope, allowed_tools=READ_TOOLS)),
        (
            WRITE,
            dict(
                scope,
                allowed_tools=["gkb_publish", "gkb_get_artifact"],
                capabilities=["gkb.write"],
            ),
        ),
    ):
        if path.is_symlink():
            raise RuntimeError("Invalid scope file")
        if not path.exists() or json.loads(path.read_text()) != desired:
            save(path, desired)


def pgenv(admin=False):
    lib = PGPREFIX / "lib/x86_64-linux-gnu"
    env = dict(
        basic(),
        PGPORT=str(DBPORT),
        PGHOST=str(PGSOCK),
        PGDATA=str(PGDATA),
        POSTGRES_USER="geonemo_admin",
        POSTGRES_DB="postgres",
        PGUSER="geonemo_admin",
        PGDATABASE="postgres",
        PGCONNECT_TIMEOUT="5",
        PROJ_DATA=str(PGPREFIX / "share/proj"),
        GDAL_DATA=str(PGPREFIX / "share/gdal"),
        LD_LIBRARY_PATH=f"{lib}:{lib}/blas:{lib}/lapack",
    )
    env["PATH"] = str(PGBIN) + ":" + env["PATH"]
    if admin:
        sec = json.loads(SECRETS.read_text())
        env.update(
            PGPASSWORD=sec["admin"],
            GEONEMO_ACCESS_POSTGRES_RUNTIME_USER="geonemo_access_runtime",
            GEONEMO_ACCESS_POSTGRES_RUNTIME_PASSWORD=sec["access_runtime"],
        )
        for dom in DOMAINS:
            prefix = f"GEONEMO_{dom.upper()}_POSTGRES_"
            env[prefix + "DB"] = f"geonemo_{dom}"
            env[prefix + "OWNER"] = f"geonemo_{dom}_owner"
            for role in ("migrator", "runtime"):
                env[prefix + role.upper() + "_USER"] = f"geonemo_{dom}_{role}"
                env[prefix + role.upper() + "_PASSWORD"] = sec[f"{dom}_{role}"]
    return env


def dburl(name, sec):
    db = "agents" if name == "access_runtime" else name.split("_")[0]
    options = urlencode(dict(host=str(PGSOCK), port=DBPORT, connect_timeout=5))
    return f"postgresql://geonemo_{name}:{sec[name]}@/geonemo_{db}?{options}"


def service_env(role):
    env = basic()
    sec = json.loads(SECRETS.read_text())
    cfg = SRC / "deploy/configs"
    env.update(
        GEONEMO_SERVICES_API_ENDPOINT=API,
        GEONEMO_PUBLIC_SERVICES_ENDPOINT=API,
        GEONEMO_MCP_ENDPOINT=MCP.removesuffix("/mcp"),
        GEONEMO_PUBLIC_MCP_ENDPOINT=MCP,
        GEONEMO_PUBLIC_CONSOLE_ENDPOINT=UI,
        GEONEMO_MCP_PROJECT_ID="default",
        GEONEMO_MCP_TOOL_TIMEOUT_SECONDS="45",
        GEONEMO_MCP_DELEGATION_KEY=sec["delegation"],
    )
    if role == "mcp":
        env.update(
            GEONEMO_MCP_SCOPE_FILE=str(READ),
            GEONEMO_MCP_SKILLS_ROOT=str(SRC / "core/mcp/src/geonemo/mcp/_skills"),
        )
        return env
    vals = dict(
        SERVICES_CONFIG=cfg / "services.yaml",
        PARTS_FILE=SRC / "deploy/development/parts.yaml",
        EMBEDDING_MODELS_FILE=cfg / "embedding-models.yaml",
        INFERENCE_GATEWAYS_FILE=cfg / "inference-gateways.yaml",
        STATE_ROOT=DATA / "state",
        GKB_ROOT=DATA / "gkb",
        GKB_WRITER_SET_ID="geonemo-amd-cpu",
        COLLECTION_ASSETS_ROOT=DATA / "collections",
        EXTENSION_REGISTRY_ROOT=DATA / "extensions",
        AGENT_RESOURCE_SNAPSHOT_FILE=DATA / "state/workloads.json",
        VESSEL_JOB_STAGING_ROOT=DATA / "state/vessel-jobs",
        ENVIRONMENT_IDENTITY="isolated-development",
        SERVER_IDENTITY="geonemo-services-isolated",
        AGENTS_ENABLED=0,
        AUTH_ENABLED=0,
        GPU_POOL_UUIDS="",
        VESSEL_DETECTION_ENABLED=0,
        COLLECTION_WORKFLOWS_ENABLED=0,
        MEDIA_GATEWAY_ENABLED=1,
        MEDIA_ROOTS=json.dumps([str(DATA / "media")]),
        NEMO_DEPLOYMENTS_RESOURCE_SCOPE="geonemo-amd-cpu-agents",
        SERVICES_GIT_SHA=REV,
        ACCESS_DATABASE_URL=dburl("access_runtime", sec),
    )
    for d in DOMAINS:
        if role != "api" or d != "agents":
            vals[d.upper() + "_DATABASE_URL"] = dburl(f"{d}_runtime", sec)
        if role == "admin":
            vals[d.upper() + "_MIGRATION_DATABASE_URL"] = dburl(f"{d}_migrator", sec)
    if role in ("api", "retrieval", "admin", "dataset") and RETRIEVAL.is_file():
        vals["RETRIEVAL_CONFIG_FILE"] = RETRIEVAL
        vals["RETRIEVAL_WORKER_REQUIRED"] = 1
    if role == "monitor":
        vals.update(
            GKB_ENABLED=0,
            STATUS_OBSERVATION_RETENTION_DAYS=30,
            STATUS_INCIDENT_RETENTION_DAYS=365,
        )
    maritime = BASE / "maritime"
    if role == "api" and (maritime / "enabled").is_file():
        from .maritime.profile import configure

        configure(vals, env)
    env.update({"GEONEMO_" + k: str(v) for k, v in vals.items()})
    return env
