# GeoNeMo AMD CPU

[中文首页](README.md) · [Architecture and source map](docs/architecture.md) · [Setup](docs/setup.md) · [Validation data](validation/ryzen-ai-max-395.json)

This independent community project runs two [NVIDIA GeoNeMo](https://github.com/NVIDIA/GeoNeMo/tree/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/) workloads on an x86_64 CPU. It was tested on an AMD Ryzen AI Max+ 395 with 128 GB of unified memory and Ubuntu 24.04.5. The GPU is available to other applications. No ROCm, NVIDIA GPU, local LLM or Docker daemon is required for these paths.

| Component | Reused upstream | Local implementation |
|---|---|---|
| Sentinel-2 L2A | SAFE metadata and the Clay v1.5 encoder | Windowed JPEG2000 reads with GDAL/Rasterio, pyproj coordinates, NumPy radiometry and resampling, FP32 PyTorch CPU execution |
| Similar chips | GeoNeMo retrieval contracts, dataset CLI and Milvus | PyArrow snapshot, offline FAISS exact L2 check, online CPU FLAT configuration |
| Toolkit | REST, MCP, Skills, Catalog, GKB, database migrations, optional reference Console | Private PostgreSQL/PostGIS installation, user services, loopback namespaces and acceptance checks |
| Optional Maritime | Vessel controller, sensors, worker contracts, store, REST and MCP | Local subprocess jobs and CPU adaptations of the S1 CircleNet and S2 AllenAI model paths |

## Quick start

Run as a regular user in a short directory path. The first check only needs Python 3.12 and Bash. The CPU producer also needs Git, curl, flock, sha256sum, a filesystem supporting hard links, software packages and about 8.17 GB of source imagery and weights.

```bash
bash scripts/check.sh basic
bash scripts/bootstrap.sh cpu
bash scripts/check.sh cpu
bash scripts/produce.sh --full
```

Read `local/geo/artifacts/offline.json`. To run the upstream Toolkit, use a systemd user session with bubblewrap, network namespaces and dpkg-deb. Allow extra space for the dependency cache, databases, unpacked OCI layers and any full-scene processing. We recommend 60 GiB free for the full example.

```bash
python3 -B geoctl.py doctor
bash scripts/bootstrap.sh services
bash scripts/check.sh services
# Optional upstream web UI
bash scripts/bootstrap.sh console
python3 -B geoctl.py init
python3 -B geoctl.py verify --full
python3 -B geoctl.py links
```

The local API listens at `127.0.0.1:18102/v1`, the read-only MCP endpoint at `127.0.0.1:18202/mcp` and the optional Console at `127.0.0.1:13101`. REST authentication is disabled in this development profile. Keep it on a trusted single-user machine. Use `python3 -B geoctl.py stop` and `python3 -B geoctl.py start` to manage it.

The optional Maritime check fetches more data and two additional models. Start with an initialized Toolkit.

```bash
python3 -B maritimectl.py prepare
bash scripts/check.sh maritime
python3 -B maritimectl.py pixels
bash scripts/check.sh s1-tile
python3 -B maritimectl.py offline s2-20261024
python3 -B maritimectl.py enable
python3 -B maritimectl.py run s2-20261024
python3 -B scripts/collect_validation.py --maritime
python3 -B maritimectl.py disable
python3 -B geoctl.py stop
```

## Scope and results

With pinned, cached inputs we regenerated 910 normalized 1,024-dimensional vectors from five Sentinel-2 scenes. The first 14 matches were identical in order across the upstream tour, FAISS and HTTP MCP. Maximum online/offline score difference was 3.82 × 10⁻⁹. The CPU FLAT path here covers fewer than 1,024 rows under the selected upstream configuration generator. Larger releases require separate index work.

Two independent runs on one complete Sentinel-2 scene each returned 304 vessel candidates. We ran one calibrated Sentinel-1 tile through CircleNet. These checks do not measure detection accuracy or prove CUDA equivalence. All 12 required service probes passed. The upstream aggregate status remained `degraded` because the optional Phoenix service was absent. External downloads from a completely empty cache were not tested.

Original contributions use [MIT](LICENSE). The two modified NVIDIA model adapters retain [Apache-2.0](LICENSES/Apache-2.0.txt). See [NOTICE](NOTICE) and [third-party sources](THIRD_PARTY.md). Source checkouts, datasets, model files, databases and credentials are excluded from this repository.
