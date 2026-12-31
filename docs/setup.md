# Install and run GeoNeMo on AMD CPUs

**English** | [简体中文](zh-CN/setup.md)

[Home](../README.md) · [Quick start](../README.md#quick-start) · [Architecture](architecture.md) · [Test results](validation.md) · [Security](../SECURITY.md)

Run the commands from the repository root as a regular user. Keep Python assertions enabled. The entry points check both conditions. The scripts check out the NVIDIA source in `geonemo/` and store dependencies, data and logs in `local/geo/`. Git ignores both directories.

| Goal | Steps | Requirements |
|---|---|---|
| Check the source tree | 0 | Python 3.12 and Bash |
| Search for similar patches offline | 0–1 | Ubuntu 24.04 x86_64, system Python 3.12, Git, curl, flock and sha256sum |
| Search over REST or MCP | 0–2 | Also requires a systemd user session, bubblewrap, dpkg-deb, and support for user and network namespaces |
| Browse results in the reference Console | Optional build in step 2 | tar and xz. The installer provides Node.js |
| Run vessel detection on a full scene | 3 | Offline detection uses the `services` environment. MCP jobs also need the initialized services from step 2 |

Choose a short path such as `~/src/geonemo-amd-cpu` on a filesystem that supports hard links and Unix sockets. On our Ryzen AI Max+ 395 workstation with 128 GB of unified memory and Python 3.12.3, `local/geo/` occupied about 34 GiB. Allow 60 GiB for builds, caches and temporary files from full scenes.

## Compatible versions

| CPU platform | Extensions and task center | NVIDIA GeoNeMo |
|---|---|---|
| [`geonemo-amd-cpu v0.1.0`](https://github.com/zane-su/geonemo-amd-cpu/tree/v0.1.0) | [`geonemo-extensions-apps v0.1.0`](https://github.com/zane-su/geonemo-extensions-apps/tree/v0.1.0) | [`d7d7f93`](https://github.com/NVIDIA/GeoNeMo/tree/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81) |

The CPU platform alone supports image retrieval and vessel detection.

## 0. Check the source tree

These commands only read local files.

```bash
bash scripts/check.sh basic
python3 -B geoctl.py --help
python3 -B maritimectl.py --help
```

If you plan to run the services, run `python3 -B geoctl.py doctor` now. Some components will still show `not installed`. Check that the systemd user session and loopback network tests pass.

## 1. Generate patches and run a search

```bash
bash scripts/bootstrap.sh cpu
bash scripts/check.sh cpu
bash scripts/produce.sh --smoke
bash scripts/produce.sh --full
```

The installer verifies the versions of uv, GeoNeMo and Clay, then installs PyTorch, GDAL, Rasterio and FAISS from the [CPU lockfile](../geo/cpu.lock). The [source inventory](../THIRD_PARTY.md) lists the pinned code, weights and imagery.

- `--smoke` checks the encoder on 16 patches. Both modes use the same 90 input files from five scenes and the same Clay weights. The initial download is about 8.17 GB plus software dependencies.
- `--full` is the default. It encodes 910 patches, writes 15 Parquet shards and saves the 14 nearest matches, excluding the query itself, in `local/geo/artifacts/offline.json`. Complete this step before importing vectors into Milvus.
- Subsequent runs reuse existing results. If you change the imagery, model or encoder, generate a complete set in a fresh working directory so you can compare the two runs.

## 2. Start GeoNeMo services

```bash
bash scripts/bootstrap.sh services
bash scripts/check.sh services
python3 -B geoctl.py doctor
```

The installer uses the upstream `uv.lock` to set up Python dependencies and Skills. It also unpacks PostgreSQL, PostGIS, umoci and Milvus. To use the reference Console, build it before initialization. The build uses Node 22.22.0 and the upstream npm lockfile.

```bash
bash scripts/bootstrap.sh console
```

`init` starts the dedicated databases, applies upstream migrations, imports vectors, registers three development records and writes sample documents and citations to the geographic knowledge base (GKB). The services keep running after initialization.

```bash
python3 -B geoctl.py init
python3 -B geoctl.py status
python3 -B geoctl.py verify --full
python3 -B geoctl.py links
curl --fail --silent --show-error http://127.0.0.1:18102/v1/health/ready
```

| Service | Local address | Purpose |
|---|---|---|
| Toolkit | `http://127.0.0.1:18102/v1` | REST API, service discovery and health checks |
| HTTP MCP | `http://127.0.0.1:18202/mcp` | Eight read-only tools in the `default` project. See the [client example](../geo/live.py) |
| Reference Console | `http://127.0.0.1:13101/` | Browse the upstream UI and the GKB |
| PostgreSQL | `local/geo/run/pg/.s.PGSQL.55434` | Unix socket with installer-generated credentials |
| Milvus | Isolated loopback network | Accessed by the retrieval service |

The HTTP MCP server exposes `catalog_list_collections`, `catalog_search`, `catalog_get_record`, `retrieval_list_corpora`, `retrieval_list_artifacts`, `retrieval_contracts`, `retrieval_search` and `gkb_get_artifact`. The verification script writes reports through a separate local stdio interface. The development profile disables REST authentication. Keep these services on a trusted single-user host.

After initialization, use `stop` and `start` to manage the services. The same `start` command picks up a newly installed Console. Each user has fixed service names and ports, so run one instance at a time.

```bash
python3 -B geoctl.py stop
python3 -B geoctl.py start
python3 -B geoctl.py verify
```

## 3. Run Maritime vessel detection

### Prepare the detectors and full scenes

`prepare` installs both detectors and the report renderer, downloads the remaining bands for the five Sentinel-2 scenes and fetches one Sentinel-1 scene. The [scene manifest](../geo/maritime/locks/scenes.json) lists all six record IDs. For offline detection alone, run `bash scripts/bootstrap.sh services` first. You can skip vector generation and `init`.

```bash
python3 -B maritimectl.py prepare
python3 -B maritimectl.py check
bash scripts/check.sh maritime
python3 -B maritimectl.py pixels
bash scripts/check.sh s1-tile
python3 -B maritimectl.py offline s2-20261024
```

`pixels` checks Sentinel-2 preprocessing against a pinned version of rslearn. `s1-tile` reads a radar GRD product, calibrates it and checks a single dual-polarization tile. Allow a few GiB of scratch space. `offline` runs the detector on a full scene. To process the radar scene, use `python3 -B maritimectl.py offline s1-20261020`.

### Submit a job over MCP

Make sure the services from step 2 are running. `enable` switches this instance to the Maritime API configuration and registers the six SAFE products in the Catalog. `run` submits a job over MCP and checks the result with the SDK. If an offline result exists for the same product and model, it also compares the two runs.

```bash
python3 -B maritimectl.py enable
python3 -B maritimectl.py health
python3 -B maritimectl.py run s2-20261024
python3 -B maritimectl.py status s2-20261024
```

- To submit now and inspect the job later, use `start <record-id>` followed by `watch <record-id>`.
- The same product and `--trial` value reuse the same job. `run` submits the same request key twice to verify that both calls return the same job ID. Append `--trial v2` to request a fresh run.
- To use another MCP client, configure `python3 -B maritimectl.py mcp` as a stdio server. It supports collection queries, detection for both sensors, job status, results, cancellation and reports.

### Export results and stop services

After `verify --full` and the Maritime checks above, export a test summary. Omit `--maritime` for a platform-only check. Wait for all detection jobs to finish before running `disable` to restore the base configuration.

```bash
python3 -B scripts/collect_validation.py --maritime > local/geo/artifacts/summary.json
python3 -B maritimectl.py disable
python3 -B geoctl.py stop
```

## Troubleshooting

| Symptom or goal | What to do |
|---|---|
| Run entirely from cache | Use `CPU_OFFLINE=1 bash scripts/produce.sh --full` or Maritime's `prepare --offline`. Check that you have the source, dependencies, imagery and models |
| The upstream revision or working tree has changed | Check the [revision manifest](../geo/locks/sources.sh). Check out the required commit in a separate directory to preserve your edits |
| A download stops, a checksum fails or a package disappears | Check the source and file size. Restore a cached file with the expected SHA-256, or update the pinned version separately and retest |
| `systemctl --user` or `bwrap` is unavailable | Check the login session and user namespaces. Offline retrieval can run independently |
| A socket path is too long or a port is busy | Use a shorter installation path and free ports 18102, 18202 and 13101 |
| `ready=true` with status `degraded` | Inspect the failing probe. On our host all 12 required components were ready and only the optional Phoenix service was disabled |
| Maritime tools are missing | Run `python3 -B maritimectl.py health` and check that the client connects to the Maritime stdio server |
| Find inputs, outputs and logs | Summaries are in `local/geo/artifacts/`, detection records in `local/geo/maritime/evidence/`, individual jobs in `local/geo/maritime/runs/` and service logs in `local/geo/logs/` |

To view detections overlaid on the imagery, install [GeoNeMo Extensions & Apps](https://github.com/zane-su/geonemo-extensions-apps/blob/main/docs/setup.md) on the same machine.
