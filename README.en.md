# GeoNeMo AMD CPU

[中文](README.md) · [Setup](docs/setup.md) · [Architecture](docs/architecture.md) · [Test results](docs/validation.md)

Run two [NVIDIA GeoNeMo](https://github.com/NVIDIA/GeoNeMo/tree/d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81) examples on an x86-64 CPU. **Clay** retrieves similar patches from five Sentinel-2 scenes. **Maritime** detects vessel candidates in Sentinel-1 radar or Sentinel-2 optical imagery.

We tested both on an AMD Ryzen AI Max+ 395 with 128 GB of unified memory. The CPU handles image processing and inference, leaving the integrated GPU available for a local language model. Existing clients can use GeoNeMo's REST, MCP, geographic knowledge base (GKB) and reference Console.

## Find similar harbor images

The sample covers the ports of Los Angeles and Long Beach. Clay v1.5 encodes 910 patches of 128 × 128 pixels each. FAISS runs the exact nearest-neighbor search on the CPU and returns 14 matches for a reference patch. See [how the CPU adapters handle cuGeo and cuVS operations](docs/architecture.md#cuda-相关操作如何在-cpu-上运行).

Use a regular account on Ubuntu 24.04 x86-64 with Python 3.12, Bash, Git, curl, flock and sha256sum. The first run downloads about 3.01 GB of imagery and 5.16 GB of weights in addition to software packages.

```bash
git clone https://github.com/swooshzq1012/geonemo-amd-cpu.git
cd geonemo-amd-cpu
bash scripts/check.sh basic
bash scripts/bootstrap.sh cpu
bash scripts/check.sh cpu
bash scripts/produce.sh --full
```

Stop after `basic` for a source-only check. After a full run, inspect the closest match in `local/geo/artifacts/offline.json`.

```bash
python3 - <<'PY'
import json
from pathlib import Path

result = json.loads(Path("local/geo/artifacts/offline.json").read_text())
hit = result["matches"][0]
print(hit["date"], hit["chip"], round(hit["score"], 7))
PY
```

For `r7296 c9472` on October 4, 2026, the [recorded result](validation/ryzen-ai-max-395.json) was `2026-10-14 r7040 c9472 -0.0355845`. The score is the negative squared Euclidean distance. Values closer to zero indicate more similar patches. The upstream example, FAISS and the local MCP service ranked the same 14 patches in the same order.

## Run the services

The services require a systemd user session, bubblewrap, dpkg-deb and support for both user and network namespaces. Allow about 60 GiB of free space for the full example. The installer uses a private PostgreSQL database and unpacks Milvus locally.

```bash
python3 -B geoctl.py doctor
bash scripts/bootstrap.sh services
bash scripts/check.sh services
# Optional reference Console
bash scripts/bootstrap.sh console
python3 -B geoctl.py init
python3 -B geoctl.py verify --full
python3 -B geoctl.py links
```

REST listens at `127.0.0.1:18102/v1`, read-only MCP at `127.0.0.1:18202/mcp` and the optional Console at `127.0.0.1:13101`. Keep these services on loopback. This development profile disables REST authentication. The sample's 910 vectors use Milvus CPU FLAT. The upstream configuration switches to AISAQ at 1,024 rows. This threshold counts vectors, independently of their 1,024 dimensions.

## Detect vessels

Maritime needs full SAFE products and separate model weights. Run these commands after initializing the services. The last two commands restore the default profile and stop the platform.

```bash
python3 -B maritimectl.py prepare
python3 -B maritimectl.py check
bash scripts/check.sh maritime
python3 -B maritimectl.py pixels
bash scripts/check.sh s1-tile
python3 -B maritimectl.py offline s2-20261024
python3 -B maritimectl.py enable
python3 -B maritimectl.py run s2-20261024
python3 -B maritimectl.py disable
python3 -B geoctl.py stop
```

The offline and MCP runs each returned 304 vessel candidates for the same Sentinel-2 scene. See the [Maritime results](docs/validation.md) for timings and the companion [GeoNeMo Extensions & Apps](https://github.com/swooshzq1012/geonemo-extensions-apps) for the full radar run, image overlays and Pi integration.

## Help and license

This is a community project. For installation questions, open an [issue](https://github.com/swooshzq1012/geonemo-amd-cpu/issues) with the command, OS version and a redacted error. See [security](SECURITY.md) and [contributing](CONTRIBUTING.md) for details.

Original contributions use [MIT](LICENSE). The two modified NVIDIA inference files retain [Apache-2.0](LICENSES/Apache-2.0.txt). See [NOTICE](NOTICE) and [third-party sources](THIRD_PARTY.md).
