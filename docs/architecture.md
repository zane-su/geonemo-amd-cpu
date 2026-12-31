# How GeoNeMo runs on AMD CPUs

**English** | [简体中文](zh-CN/architecture.md)

[Home](../README.md) · [Installation](setup.md) · [Test results](validation.md) · [Sources and licenses](../THIRD_PARTY.md)

A harbor image can serve two purposes. To find similar views, Clay encodes each patch as a vector and the retrieval service ranks the patches by distance. To locate vessels, Maritime reads a full scene, runs a detector on overlapping tiles and merges candidates across tile boundaries. Both workflows use the same GeoNeMo service interfaces. Each has its own inputs, models and outputs.

```mermaid
flowchart TB
  subgraph IO["Upstream interfaces"]
    Console["Reference Console (optional)"] --> API["Toolkit REST /v1"]
    MCP["MCP tools and Skills"] --> API
    Client["Typed client"] --> API
  end
  subgraph Search["Sentinel-2 patches and embeddings"]
    SAFE["Selected files from 5 L2A scenes"] --> CPU["Rasterio / GDAL / pyproj / NumPy"]
    CPU --> Clay["Upstream ClayEncoder · PyTorch CPU FP32"]
    Clay --> Table["PyArrow · Parquet shards and manifest"]
    Table --> Ref["Offline checks with FAISS and NumPy"]
  end
  subgraph Know["Upstream Knowledge services"]
    Table --> Import["Upstream registration and import tools"]
    Import --> MV["Milvus · CPU FLAT"]
    API --> Retrieval["Embedding Retrieval"]
    Retrieval --> MV
    API --> GKB["GKB documents and evidence references"]
    API --> Catalog["Catalog and metadata"]
    GKB --> PG["PostgreSQL / PostGIS"]
    Catalog --> PG
  end
  subgraph Maritime["Optional Maritime CPU worker"]
    API --> Control["Upstream vessel controller"]
    Control --> Job["Local job scheduler and CPU subprocess"]
    Full["Full Sentinel-1 or Sentinel-2 SAFE product"] --> Job
    Job --> Det["CircleNet or AllenAI detector"]
    Det --> Result["Upstream result contract and storage"]
    Result --> PG
  end
```

## What comes from upstream

The table follows the [GeoNeMo architecture at `d7d7f93`](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/docs/architecture/index.md). The [online documentation](https://nvidia.github.io/GeoNeMo/architecture/index.html) tracks the upstream main branch. Source links below point to the revision we tested.

| GeoNeMo component | Upstream implementation | What this project adds |
|---|---|---|
| Applications | Next.js [reference Console](https://github.com/NVIDIA/GeoNeMo/tree/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/reference/application/console) | [Build and run the original Console locally](../scripts/console.sh) with the upstream copyright notices |
| Toolkit | [Core services](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/docs/architecture/core.md), [Knowledge](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/docs/architecture/knowledge.md), [GKB](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/docs/architecture/gkb.md), [tools](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/docs/architecture/tools.md), [Skills](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/docs/architecture/skills.md), SDK and database migrations | [Access configuration](../geo/settings.py), [process management](../geo/runtime.py), [data import](../geo/publish.py) and [query verification](../geo/verify.py) |
| Packs | [Sentinel SAFE parsing](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/packs/sentinel/pipelines/ingest/safe.py), [ClayEncoder](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/packs/sentinel/pipelines/ingest/clay_embed.py), [Maritime](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/packs/maritime/README.md) model definitions and postprocessing | Raster processing, encoding and retrieval on the CPU, plus a local vessel detection worker |
| Agent orchestration | An [optional component](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/docs/architecture/orchestration.md) upstream | The platform exposes MCP. The [extensions project](https://github.com/zane-su/geonemo-extensions-apps) provides Pi's tool selection and chat UI |
| Contracts | [REST, MCP tool catalog and typed clients](https://github.com/NVIDIA/GeoNeMo/tree/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/contracts), plus vessel job input and output types | The platform validates data, requests and results with these types and configures addresses and permissions per working directory |

## CPU implementations of CUDA operations

| Upstream operation | CPU implementation | Scope |
|---|---|---|
| JPEG 2000 decoding and raster operations with [cuGeo Raster and nvJPEG2000](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/packs/sentinel/pipelines/ingest/README.md) | [`geo/sentinel.py`](../geo/sentinel.py) reads JP2 windows with Rasterio. GDAL provides an independent resampling reference. [`geo/kernels.py`](../geo/kernels.py) uses NumPy for radiometric correction and bilinear interpolation | The 10 m and 20 m bands in the Sentinel-2 L2A example |
| Projection with cuGeo Proj | pyproj converts the area of interest and patch centers between WGS84 and the source projection. Rasterio supplies the affine transform | Aligned L2A grids |
| GPU actor and mixed-precision Clay inference | [`geo/embed.py`](../geo/embed.py) passes CPU tensor batches to the upstream `ClayEncoder`. Parameters, DLPack inputs and outputs stay on the CPU | The ingestion pipeline uses `device="cpu"`, `impl="pytorch"` and `precision="fp32"`. Upstream also provides a separate [Clay Pack service](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/packs/clay/part.py) |
| [CuPy and cuVS brute-force search or CAGRA indexing](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/packs/sentinel/pipelines/ingest/vectorstore/cuvs_store.py) | [`geo/table.py`](../geo/table.py) writes the table with PyArrow, runs exact FAISS `IndexFlatL2` search and recomputes distances in NumPy float64 | One batch of 910 vectors |
| [Embedding Retrieval](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/docs/architecture/retrieval.md) with the [Milvus backend](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/knowledge/embedding_retrieval/milvus.py) | The [local publisher](../geo/publish.py) calls the [upstream configuration generator](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/packs/sentinel/examples/l1b-similarity/retrieval_config.py) and imports the data with the upstream CLI | These 910 vectors have 1,024 dimensions each and use CPU FLAT. The upstream generator switches to AISAQ at **1,024 vectors** |
| Remote Maritime GPU jobs | The [local registration module](../geo/maritime/part.py) dispatches jobs to [LocalJobs](../geo/maritime/jobs.py), which launches a [CPU subprocess](../geo/maritime/worker.py) | The dual-sensor development profile starts one process per job |
| Deployment in the [upstream runtime](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/docs/architecture/runtime.md) | [User-level systemd](../geo/runtime.py) manages the services, including a [dedicated PostgreSQL instance](../geo/postgres_install.py). Milvus runs in an [isolated loopback network](../geo/network.py) with [socket forwarding](../geo/bridge.py) | The installer unpacks the Milvus OCI image locally. The image includes GPU libraries. Indexing and queries run on the CPU |

On the Ryzen AI Max+ 395, NumPy processes arrays, PyArrow builds the vector table and PyTorch runs inference on the CPU. The Radeon 8060S shares memory with the CPU and remains available for other workloads. Before porting another Pack, check for calls to cuDF or other CUDA-X APIs. Each such operation needs its own CPU implementation.

## From SAFE products to similar patches

1. **Read the inputs.** The [loader](../geo/fetch_safe.py) follows the [upstream example's source rules](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/packs/sentinel/examples/similar-chips/fetch-scenes.py) to fetch 18 files per scene. It checks each SHA-256 against the [manifest](../geo/locks/sentinel-inputs.json) and uses `SafeProduct.from_dir` and `sensing_timestamp` for product parsing and acquisition time.
2. **Align the bands.** For the area `[-118.29, 33.63, -118.10, 33.78]`, read B02, B03, B04, B05, B06, B07, B08, B8A, B11 and B12 in that order. Apply the product offsets and quantification factor. Reserve 0 for missing data and clamp valid values to at least 1. For the 20 m bands, read an extra pixel on each side and interpolate to 10 m with weights 9, 3, 3 and 1. A missing center produces 0. Exclude other missing neighbors when normalizing the weights. Each scene yields 182 non-overlapping 128 × 128 patches.
3. **Encode the patches.** Clay v1.5 uses spectral, spatial and temporal information. The upstream method names are still `prepare_cuda_batch` and `encode_cuda_batch`. The adapter checks the PyTorch build, model parameters and output device. Each patch produces one normalized 1,024-dimensional FP32 vector.
4. **Share one vector table.** The 15 Parquet shards record patch IDs, longitude, latitude, row, column, acquisition time, product and encoder configuration. FAISS and NumPy cross-check the offline results. Milvus serves online queries. The configuration generator lives in a directory named `l1b-similarity` and its configuration logic also works with these L2A products.
5. **[Check the ranking](../geo/verify.py).** Exclude the query patch and compare the first 14 results and scores from the [upstream example](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/docs/examples/similar_chips_tour.py), FAISS and read-only MCP. The [GKB](../geo/reports.py) stores the Markdown report and citations. PostgreSQL and PostGIS supply the catalog, projections and metadata.

## How Maritime schedules a full scene

1. [`profile.py`](../geo/maritime/profile.py) builds a local configuration from the [upstream `parts.yaml`](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/deploy/development/parts.yaml). `_LocalBinding` calls the [upstream registration function](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/packs/maritime/vessel_detection/part.py) and replaces only runtime hooks and probes. The upstream routes, tools and data types stay in place.
2. [ManifestCollectionResolver](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/packs/sentinel/resolver.py) resolves the product. [ProductionVesselController](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/packs/maritime/vessel_detection/controller.py) manages leases, job state and cancellation using [Postgres storage](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/packs/maritime/vessel_detection/postgres_store.py) and [VesselWorkerInput](https://github.com/NVIDIA/GeoNeMo/blob/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81/packs/maritime/vessel_detection/runtime_contract.py). The local scheduler validates the job ID, starts a subprocess and reads its status. The identifier `local-cpu/…@sha256` captures the local code and dependency revision.

The sensor determines which detector runs.

- **Sentinel-1** uses [`s1.py`](../geo/maritime/s1.py) for GRD radiometric calibration, VH/VV normalization and geolocation. CircleNet runs on 2,048-pixel tiles with a 1,536-pixel stride. The adjustment to CUDA synchronization applies only inside the local processing function.
- **Sentinel-2** uses [`s2.py`](../geo/maritime/s2.py). The AllenAI/rslearn nine-band network processes 512 × 512 tiles in FP32 with a 51-pixel overlap. Input preparation and postprocessing use the upstream code.

The upstream controller commits the results. The service exposes status, paginated results and reports. [`detect.py`](../geo/maritime/detect.py) submits the same request key twice to check idempotency, then compares REST, MCP and local job outputs.

## Connecting the extensions

[GeoNeMo Extensions & Apps](https://github.com/zane-su/geonemo-extensions-apps/blob/main/docs/architecture.md) reads the verified GeoNeMo source, Python environments, patches and selected SAFE products on the same machine. It queries the catalog and job results through REST, read-only HTTP MCP and Maritime stdio MCP. Patch IDs, record IDs and job IDs link samples to their overlays.

The CPU platform runs independently. The extensions project manages sample versions, five experimental models, Pi, specialized reports and the task center. Each project has its own startup scripts and Console.
