"""Run NVIDIA's unchanged offline S2 pixel and crop-metadata comparison on CPU."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import tarfile
from pathlib import Path
from tempfile import TemporaryDirectory

from geo.settings import save

from . import BASE, LOCKS, PACK, ROOT
from .dispatch import worker_env
from .install import UV, fetch

PROJECT = "3da8944d69adb33db34b9bd8a30c361cefcc18ce"
ARCHIVE_SHA256 = "a40d0884836c10e90f1e36fdd619a09f7c948f3c2702e1b1177acf38f01d1caa"
SCRIPT = PACK / "scripts/verify-s2-prepared-pixels.py"
PYTHON = BASE / "s2-venv/bin/python"
LOCK = LOCKS / "pixel-test.txt"


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def run():
    os.umask(0o077)
    work = BASE / "parity"
    work.mkdir(mode=0o700, exist_ok=True)
    archive = work / "source.tar.gz"
    extra = work / "extra"
    if work.resolve() != work or extra.is_symlink():
        raise RuntimeError("Unexpected QA path")
    fetch(
        archive,
        "https://codeload.github.com/allenai/rslearn_projects/tar.gz/" + PROJECT,
        ARCHIVE_SHA256,
        os.environ.get("CPU_OFFLINE") == "1",
    )
    if not extra.exists():
        with TemporaryDirectory(dir=work) as d:
            temp = Path(d) / "target"
            subprocess.run(
                [
                    UV,
                    "pip",
                    "install",
                    "--python",
                    PYTHON,
                    "--target",
                    temp,
                    "--no-config",
                    "--only-binary=:all:",
                    "--no-deps",
                    "-r",
                    LOCK,
                ],
                env=dict(
                    os.environ,
                    UV_CACHE_DIR=str(ROOT / "local/geo/cache/uv"),
                    UV_PYTHON_DOWNLOADS="never",
                ),
                check=True,
            )
            temp.rename(extra)
    # Append optional GCP imports *after* the unchanged worker environment.
    # The parity program only reads GeoTIFF fixtures made in the temporary directory.
    wrapper = """
import sys,runpy,importlib.metadata
from pathlib import Path
src,extra,lock,script = sys.argv[1:]
sys.path.insert(0,src)
installed = {d.name.lower().replace("_","-")+"=="+d.version for d in importlib.metadata.distributions(path=[extra])}
if installed != set(Path(lock).read_text().splitlines()):
    raise RuntimeError("Reference import versions differ")
sys.path.append(extra)
runpy.run_path(script,run_name="__main__")
"""
    with TemporaryDirectory(dir=work) as d:
        root = Path(d)
        with tarfile.open(archive) as src:
            src.extractall(root, filter="data")
        folder = root / ("rslearn_projects-" + PROJECT)
        if not (folder / "rslp/__init__.py").is_file():
            raise RuntimeError("Missing pinned AllenAI sources")
        env = dict(worker_env(root), RSLP_PREFIX=str(root), CLOUDSDK_CONFIG=str(root))
        log = work / "pixel-check.log"
        with log.open("wb") as file:
            proc = subprocess.run(
                [PYTHON, "-B", "-c", wrapper, folder, extra, LOCK, SCRIPT],
                cwd=root,
                env=env,
                stdout=file,
                stderr=subprocess.STDOUT,
                timeout=240,
            )
        if proc.returncode:
            raise RuntimeError(log.read_text()[-1200:])
        result = json.loads(log.read_text().strip().splitlines()[-1])
        if not result["all_pixels_and_metadata_equal"] or [
            case["crops"] for case in result["cases"]
        ] != [
            4,
            1,
            1,
        ]:
            raise RuntimeError("Pixel parity failed")
        result.update(
            script_sha256=digest(SCRIPT),
            project=PROJECT,
            project_archive_sha256=ARCHIVE_SHA256,
            reference_dependencies_sha256=digest(LOCK),
        )
        save(work / "result.json", result)
        print(json.dumps(result))


if __name__ == "__main__":
    run()
