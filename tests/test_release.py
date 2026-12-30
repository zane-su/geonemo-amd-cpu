"""Fast, standard-library-only release checks. These never start services."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit

from geo import runtime, settings
from geo.maritime import LOCKS as MARITIME_LOCKS
from geo.maritime import REVISION
from geo.settings import ROOT

LOCKS = ROOT / "geo/locks"


class Release(unittest.TestCase):
    def test_pinned_sources(self):
        variables = dict(
            row.split("=", 1)
            for row in (LOCKS / "sources.sh").read_text().splitlines()
            if row and not row.startswith("#")
        )
        self.assertEqual(settings.REV, variables["REV"])
        self.assertEqual(settings.REV, REVISION)
        for field in ("REV", "CLAY_REV", "WEIGHT_REV"):
            self.assertRegex(variables[field], r"^[a-f0-9]{40}$")
        self.assertRegex(variables["WEIGHT_SHA"], r"^[a-f0-9]{64}$")

    def test_safe_locks_and_full_products(self):
        rows = json.loads((LOCKS / "sentinel-inputs.json").read_text())
        keys = [row["path"] for row in rows]
        self.assertEqual(len(set(keys)), 90)
        self.assertEqual(sum(row["size"] for row in rows), 3007251776)
        hashes = (LOCKS / "SAFE.sha256").read_text().splitlines()
        self.assertEqual([line.split("  ")[1] for line in hashes], keys)
        scenes = json.loads((MARITIME_LOCKS / "scenes.json").read_text())
        self.assertEqual(len(scenes), 6)
        self.assertEqual(scenes["s1-20261020"]["files"], 14)
        for name, scene in scenes.items():
            self.assertRegex(scene["sha256"], r"^[0-9a-f]{64}$")
            if name.startswith("s2-"):
                self.assertEqual(scene["files"], 95)
                self.assertEqual(sum(k.startswith(scene["filename"] + "/") for k in keys), 18)
        for row, line in zip(rows, hashes, strict=True):
            self.assertRegex(line[:64], r"^[0-9a-f]{64}$")
            self.assertRegex(row["md5"], r"^[0-9a-f]{32}$")
            self.assertNotIn("..", Path(row["path"]).parts)
            self.assertFalse(Path(row["path"]).is_absolute())
            url = urlsplit(row["url"])
            self.assertEqual(
                (url.scheme, url.netloc, url.query), ("https", "storage.googleapis.com", "")
            )
            self.assertTrue(url.path.endswith("/" + row["path"]))

    def test_package_locks(self):
        packages = json.loads((LOCKS / "postgres.json").read_text())
        packages.append(json.loads((LOCKS / "umoci.json").read_text()))
        self.assertEqual(len({p["file"] for p in packages}), len(packages))
        for row in packages:
            self.assertTrue(row["file"].startswith("pool/"))
            self.assertNotIn("..", Path(row["file"]).parts)
            self.assertRegex(row["sha256"], r"^[a-f0-9]{64}$")
            self.assertGreater(row["size"], 0)

    def test_local_scopes(self):
        for endpoint in (settings.API, settings.MCP, settings.UI):
            self.assertEqual(urlsplit(endpoint).hostname, "127.0.0.1")
        self.assertEqual(len(set(settings.READ_TOOLS)), 8)
        self.assertFalse(set(settings.READ_TOOLS) & {"gkb_publish", "vessel_detection_cancel"})
        self.assertEqual(len(runtime.REQUIRED), 12)
        self.assertNotIn("phoenix", runtime.REQUIRED)

    def test_child_environment(self):
        with patch.dict(
            os.environ,
            {
                "GEONEMO_SERVICES_TOKEN": "test",
                "HTTP_PROXY": "test",
                "PYTHONPATH": "test",
                "HOME": "test",
            },
        ):
            clean = settings.basic()
        self.assertNotIn("GEONEMO_SERVICES_TOKEN", clean)
        self.assertNotIn("HTTP_PROXY", clean)
        self.assertNotIn("PYTHONPATH", clean)
        self.assertNotEqual(clean["HOME"], "test")
        self.assertEqual(clean["PROJ_NETWORK"], "OFF")

    def test_save_is_atomic_and_private(self):
        with tempfile.TemporaryDirectory() as d:
            file = Path(d) / "private.json"
            settings.save(file, {"value": 42})
            with self.assertRaises(ValueError):
                settings.save(file, {"value": float("nan")})
            self.assertEqual([file], list(Path(d).iterdir()))
            self.assertEqual(json.loads(file.read_text()), {"value": 42})
            self.assertEqual(file.stat().st_mode & 0o077, 0)

    def test_cli_help_and_shell_syntax(self):
        for script in sorted((ROOT / "scripts").glob("*.sh")):
            subprocess.run(["bash", "-n", script], check=True)
        for launcher in (
            "geoctl.py",
            "maritimectl.py",
            "scripts/bootstrap.sh",
            "scripts/produce.sh",
        ):
            exe = [sys.executable, "-B"] if launcher.endswith(".py") else ["bash"]
            out = subprocess.run([*exe, ROOT / launcher, "--help"], check=True, capture_output=True)
            self.assertTrue(out.stdout)

    def test_offline_rejects_missing_source(self):
        with tempfile.TemporaryDirectory() as d:
            # The shell fragment is run in an empty temporary directory, never the live checkout.
            base = Path(d)
            (base / "geo").mkdir()
            (base / "geo/locks").symlink_to(LOCKS, target_is_directory=True)
            proc = subprocess.run(
                [
                    "bash",
                    "-c",
                    'source "$1"; geonemo_checkout "$PWD/upstream" invalid "$REV"',
                    "test",
                    ROOT / "scripts/shared.sh",
                ],
                cwd=d,
                capture_output=True,
                env={**os.environ, "CPU_OFFLINE": "1"},
            )
            self.assertNotEqual(proc.returncode, 0)
            if os.geteuid() != 0:
                self.assertIn(b"Offline input missing", proc.stderr)
            self.assertFalse((base / "upstream").exists())
