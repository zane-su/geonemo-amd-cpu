# AMD CPU test results

**English** | [简体中文](zh-CN/validation.md)

[Home](../README.md) · [Architecture](architecture.md) · [Reproduction steps](setup.md) · [Full results in JSON](../validation/ryzen-ai-max-395.json)

On five Sentinel-2 scenes, FAISS and GeoNeMo's HTTP MCP server returned the same first 14 patches in the same order as the upstream tutorial. In a separate test, two independent runs of the full-scene vessel detector each returned 304 candidates.

**Test environment.** On December 30, 2026, we tested [GeoNeMo `d7d7f93`](https://github.com/NVIDIA/GeoNeMo/tree/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/) on a Ryzen AI Max+ 395 with 128 GB of unified memory, Ubuntu 24.04.5 LTS and Python 3.12.3. We rebuilt the Python environments and databases in a separate directory using verified local copies of the source, packages, weights and imagery.

## Similar patches near the ports

Following [NVIDIA's similar-patch tutorial](https://nvidia.github.io/GeoNeMo/get-started/similar-chips.html), we used Sentinel-2 L2A tile `T11SLT` near the ports of Los Angeles and Long Beach. The query point at 33.673° N, 118.129° W falls in patch `r7296 c9472` on October 4.

After excluding the query itself, the best match was `r7040 c9472` on October 14 with a score of about −0.0355845. Scores are negative squared L2 distances. Values closer to zero indicate closer matches.

| Date | Patches | Matches in the top 14 |
|---|---:|---:|
| 2026-10-04 | 182 | 3 |
| 2026-10-09 | 182 | 0 |
| 2026-10-14 | 182 | 2 |
| 2026-10-19 | 182 | 4 |
| 2026-10-24 | 182 | 5 |
| **Total** | **910** | **14** |

| Stage | Check | Result |
|---|---|---|
| Imagery | Verified the SHA-256 of all 90 SAFE files | 3,007,251,776 bytes |
| Resampling | Compared NumPy and GDAL for all six 20 m bands in each scene using Rasterio 1.5.2 and GDAL 3.12.2 | 30 comparisons, maximum absolute difference 0 |
| Encoding | PyTorch 2.14.1+cpu, Clay v1.5, FP32, 8 threads, batches of 8. Compared single and batched inference on 16 patches | Maximum difference 0. Encoding took 187.204 s, or 196.358 s including program overhead |
| Vectors | Checked L2 norms for 910 vectors of 1,024 dimensions and compared with five existing NPY files | All five SHA-256 values matched. Maximum norm deviation about 1.44 × 10⁻⁷ |
| Offline search | PyArrow 26.0.0 wrote 15 shards. NumPy float64 recomputed every distance returned by FAISS 1.16.1 | Maximum absolute difference about 2.54 × 10⁻⁷. The distance gap between ranks 14 and 15 was about 0.004485 |
| Online search | Compared the upstream script, FAISS and HTTP MCP against the Milvus FLAT dataset `s2-sample-amd` | 910 records. The top 14 were in the same order. Maximum offline vs. online score difference about 3.82 × 10⁻⁹ |
| GKB and Catalog | Checked 15 retrieval references and 2 synthetic record references, then tested repeated writes, read-only permissions and queries without matches | Repeating a write created no duplicate records. Read-only MCP rejected writes. Unmatched queries returned an empty list |

The cloud-cover query used synthetic upstream catalog records to test filters and permissions. For results on real imagery, see the [water extraction experiment](https://github.com/zane-su/geonemo-extensions-apps/blob/main/docs/validation.md).

## Maritime vessel detection

We registered six complete products in the Catalog. The Sentinel-1 scene contained 14 files and each of the five Sentinel-2 scenes contained 95. The table below covers the full-scene test on `s2-20261024`.

### Full Sentinel-2 scene

The detector processed a 10,980 × 10,980 image in 576 tiles of 512 × 512 pixels. A separate preprocessing check used three upstream samples that produced 4, 1 and 1 crops respectively. Pixels and metadata matched in every crop.

| Run | Candidates before merging | Candidates after merging | Worker time | Peak RSS per process |
|---|---:|---:|---:|---:|
| Local offline | 376 | 304 | 360.970 s | 7.36 GiB |
| Submitted over MCP and checked through REST | 376 | 304 | 367.082 s | 7.41 GiB |

Both runs agreed on candidate contents, order and provenance. Two MCP submissions with the same request key returned one job ID. We read both pages at a limit of 200 results per page, compared each result with REST and the job record, and found no duplicate IDs. **304 is the number of model candidates after merging.** Measuring detection accuracy would require human annotations for this scene.

### Sentinel-1 tile

We calibrated and normalized the GRD data for `s1-20261020` and extracted a dual-polarization tile of 2,048 × 2,048 pixels starting at row 7,680 and column 12,288. The CPU loaded 1,016 model state entries in FP32. All five output tensors contained only finite values. A separate [integration test with the extensions](https://github.com/zane-su/geonemo-extensions-apps/blob/main/docs/validation.md) covered full-scene Sentinel-1 merging, geolocation and browser overlays.

## Platform regression tests

| Check | Result |
|---|---|
| `bash scripts/check.sh basic` | 8 passed, covering source files, configuration and scripts |
| `bash scripts/check.sh cpu` | 6 passed, covering GDAL interpolation, missing pixels at boundaries, normalization and self-match exclusion |
| `bash scripts/check.sh services` | 11 passed, covering registration, interfaces, permissions, paths and subprocess environments |
| `bash scripts/check.sh maritime` | 4 passed, covering product binding, duplicate submissions, version and identity |
| Console and services | The reference Console built successfully. With the Console enabled, 10 service units ran. The other 9 could run independently |
| Service lifecycle | Reinitialization, enabling and disabling Maritime, restart and retrieval of completed jobs all passed |
| `/v1/health/ready` | HTTP 200, `ready=true`. All 12 required probes were ready. Optional Phoenix accounted for the aggregate `degraded` status. Enabling Maritime added 4 ready probes |

The four regression suites passed 29 checks. A separate `bash scripts/check.sh s1-tile` run tested inference on real radar data. Timings are single runs on this workstation, where other processes shared CPU and memory. Maritime timings use the worker's `elapsed_seconds` and exclude download and queue time.

## Export your results

After [setup](setup.md), export a summary with [`scripts/collect_validation.py`](../scripts/collect_validation.py). The script checks the encoder, all five NPY files, service status and comparisons with the reference outputs.

```bash
python3 -B scripts/collect_validation.py > local/geo/artifacts/base-summary.json
# Run after the S1 tile check, S2 pixel check and both full-scene S2 runs.
python3 -B scripts/collect_validation.py --maritime > local/geo/artifacts/full-summary.json
```

When comparing your output with the [reference JSON](../validation/ryzen-ai-max-395.json), check the query patch, acquisition dates, vector count and top-14 order before comparing floating-point differences. The CPU, library versions and thread count can affect the last digits. Cache hits also affect timing.
