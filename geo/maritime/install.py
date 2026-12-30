"""Rebuild the three isolated runtimes; no sudo and no writes to the vendor checkout."""

from __future__ import annotations

import argparse
import hashlib
import os
import subprocess
import tarfile
from pathlib import Path
from tempfile import TemporaryDirectory

from geonemo.packs.maritime.vessel_detection.runtime_profiles import S1, S2
from geonemo.packs.maritime.vessel_detection.runtime_s1_bundle import SOURCE_TREE, _git_tree

from . import BASE, LOCKS, PACK, REVISION, ROOT
from .profile import renderer
from .s1 import CONFIG_SHA, TENSOR_SHA

UV = ROOT / "local/geo/bin/uv"
CPU_INDEX = "https://download.pytorch.org/whl/cpu"
ARTIFACTS = {
    "best.ckpt": (
        "https://storage.googleapis.com/ai2-rslearn-projects-data/projects/sentinel2_vessels/data_20250213_02_all_bands/best.ckpt",
        S2.checkpoint_sha256,
    ),
    "xview3.pth": (
        "https://github.com/BloodAxe/xView3-The-First-Place-Solution/releases/download/1.0/211125_23_57_b5_unet_s2_full_4fold_circlenet_loss_flips_light_medium_fold0.pth",
        S1.checkpoint_sha256,
    ),
    "xview3.tar.gz": (
        "https://codeload.github.com/BloodAxe/xView3-The-First-Place-Solution/tar.gz/c0cb66bffaf7f02a42710d5251e716b3e78511b8",
        "5d3392c0810f515f0b46a12959cbe383e4396fc5cd2ccf983a8ecb6a0f522940",
    ),
    "pytorch-toolbelt.tar.gz": (
        "https://codeload.github.com/BloodAxe/pytorch-toolbelt/tar.gz/e52fbed6cca16151423c4ae396256308696dfc8f",
        "4bc8d9a831d009e080eb35e3fe131e621fef94bbe06d0dbcfc0f2c3e9a1123e5",
    ),
}


def verify(path, checksum):
    if path.is_symlink() or not path.is_file():
        raise FileNotFoundError(str(path))
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != checksum:
            raise ValueError("Hash mismatch for " + path.name)


def fetch(path, url, checksum, offline):
    if not path.exists() and not offline:
        with TemporaryDirectory(dir=path.parent) as d:
            target = Path(d) / path.name
            subprocess.run(
                [
                    "curl",
                    "-q",
                    "--proto",
                    "=https",
                    "--proto-redir",
                    "=https",
                    "-fsSL",
                    "--retry",
                    "3",
                    "--connect-timeout",
                    "25",
                    "--max-time",
                    "2400",
                    "-o",
                    target,
                    url,
                ],
                check=True,
            )
            verify(target, checksum)
            target.rename(path)
    verify(path, checksum)
    print("SHA256 verified", path.name, flush=True)


def environment(which, root, check_only=False):
    folder = root / (which + "-venv")
    python = folder / "bin/python"
    lock = LOCKS / (which + ".txt")
    pinned = lock.read_text()
    if folder.is_symlink():
        raise ValueError("Unexpected virtual environment link")
    if not python.exists() and not check_only:
        if folder.exists():
            raise ValueError("Incomplete virtual environment " + str(folder))
        subprocess.run([UV, "venv", "--python", "/usr/bin/python3.12", folder], check=True)
    install = [UV, "pip", "install", "--python", python]
    check = [UV, "pip", "check", "--python", python]
    frozen = root / (which + "-frozen.txt")
    if not check_only and not frozen.exists():
        if which == "render":
            for s in (1, 2):
                verify(
                    Path(str(renderer(s)) + ".lock"),
                    "503d807b1c655697e0c6a1078ecdfe89f1db3a110b75b3da6001c2fe0e92b30e",
                )
            hashes = root / "renderer-hashes.txt"
            subprocess.run(
                [
                    UV,
                    "export",
                    "--script",
                    renderer(2),
                    "--offline",
                    "--frozen",
                    "--quiet",
                    "--no-header",
                    "--no-annotate",
                    "--output-file",
                    hashes,
                ],
                check=True,
            )
            subprocess.run(
                install + ["--require-hashes", "--only-binary=:all:", "-r", hashes], check=True
            )
        else:
            rows = dict(line.split("==", 1) for line in pinned.splitlines())
            torch = [k + "==" + rows.pop(k) for k in ("torch", "torchvision")]
            subprocess.run(install + ["--no-deps", "--index-url", CPU_INDEX, *torch], check=True)
            if which == "s1":
                rows.pop("pytorch-toolbelt")
                desktop_cv = rows.pop("opencv-python")
            deps = [k + "==" + v for k, v in rows.items()]
            subprocess.run(install + ["--no-deps", *deps], check=True)
            if which == "s1":
                subprocess.run(
                    install
                    + ["--no-build-isolation", "--no-deps", root / "pytorch-toolbelt.tar.gz"],
                    check=True,
                )
                subprocess.run(install + ["--no-deps", "opencv-python==" + desktop_cv], check=True)
    subprocess.run(check, check=True)
    code = """
import sys,importlib.metadata as meta
assert sys.version_info[:2]==(3,12)
for spec in open(sys.argv[1]):
    key,version=spec.strip().split("==")
    if meta.version(key)!=version:
        raise RuntimeError(key+" version differs from the pinned installation")
"""
    subprocess.run([python, "-B", "-c", code, lock], check=True)
    if not check_only and not frozen.exists():
        frozen.write_bytes(lock.read_bytes())
    if frozen.read_bytes() != lock.read_bytes():
        raise RuntimeError("Runtime lock changed: " + which)
    print("Verified runtime", which, len(pinned.splitlines()), flush=True)


def model(root, check_only=False):
    dest = root / "s1-model"
    dest.mkdir(exist_ok=True)
    tree = dest / "xview3"
    if not tree.exists() and not check_only:
        with TemporaryDirectory(dir=root) as d:
            with tarfile.open(root / "xview3.tar.gz") as archive:
                if any(not (entry.isdir() or entry.isfile()) for entry in archive):
                    raise ValueError("Unexpected source member type")
                archive.extractall(d, filter="data")
            (source,) = Path(d).iterdir()
            if _git_tree(source) != SOURCE_TREE:
                raise ValueError("Unexpected upstream Git tree")
            source.rename(tree)
    if _git_tree(tree) != SOURCE_TREE:
        raise ValueError("xView3 source changed")
    files = {"model.safetensors": TENSOR_SHA, "model-config.json": CONFIG_SHA}
    if not check_only and not any((dest / f).exists() for f in files):
        with TemporaryDirectory(dir=root) as d:
            temp = Path(d)
            subprocess.run(
                [
                    root / "s1-venv/bin/python",
                    "-B",
                    PACK / "scripts/convert-s1-checkpoint.py",
                    "--source",
                    root / "xview3.pth",
                    "--weights-output",
                    temp / "model.safetensors",
                    "--config-output",
                    temp / "model-config.json",
                ],
                check=True,
            )
            for name, sha in files.items():
                verify(temp / name, sha)
            for name in files:
                (temp / name).rename(dest / name)
    for name, sha in files.items():
        verify(dest / name, sha)
    print("Verified xView3 source tree and both converted files", flush=True)


def setup(offline=False, check_only=False):
    if (
        subprocess.check_output(
            ["git", "-C", ROOT / "geonemo", "rev-parse", "HEAD"], text=True
        ).strip()
        != REVISION
    ):
        raise ValueError("Unexpected upstream commit")
    if not UV.exists():
        raise FileNotFoundError("Existing project uv is required")
    BASE.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.environ.update(
        UV_CACHE_DIR=str(ROOT / "local/geo/cache/uv"),
        UV_HTTP_TIMEOUT="240",
        UV_HTTP_RETRIES="4",
        UV_PYTHON_DOWNLOADS="never",
        UV_NO_CONFIG="1",
        UV_NO_PROGRESS="1",
        UV_CONCURRENT_DOWNLOADS="4",
        PYTHONDONTWRITEBYTECODE="1",
    )
    if offline or check_only:
        os.environ["UV_OFFLINE"] = "1"
    for name, (url, sha) in ARTIFACTS.items():
        fetch(BASE / name, url, sha, offline or check_only)
    for which in ("s1", "s2", "render"):
        environment(which, BASE, check_only)
    model(BASE, check_only)


if __name__ == "__main__":
    os.umask(0o077)
    p = argparse.ArgumentParser()
    p.add_argument("--offline", action="store_true")
    p.add_argument("--verify", action="store_true")
    opts = p.parse_args()
    setup(opts.offline, opts.verify)
