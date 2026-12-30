"""Small deterministic CPU checks, no scenes or model checkpoints required."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

from geo import kernels, table
from geo.embed import norm_error, torch
from geo.settings import SRC


class Cpu(unittest.TestCase):
    def test_cpu_build(self):
        self.assertIsNone(torch.version.cuda)
        self.assertIsNone(torch.version.hip)
        self.assertFalse(torch.cuda.is_available())

    def test_radiometry(self):
        raw = np.array([[0, 990, 1000, 1050, 4000]], np.uint16)
        result = kernels.corrected(raw, -1000, 20000, 0)
        self.assertEqual(result.dtype, np.float32)
        np.testing.assert_array_equal(result, [[0, 1, 1, 25, 1500]])

    def test_upstream_twofold_gdal_fixture(self):
        path = SRC / "packs/sentinel/pipelines/ingest/tests/data/bilinear_edges.json"
        fixtures = json.loads(path.read_text())
        self.assertEqual(fixtures["gdal_release"], "3.8.4")
        sample = next(c for c in fixtures["cases"] if c["name"] == "upsample_2x2")
        self.assertEqual(sample["transform"], [0, 0.5, 0, 0, 0, 0.5])
        raw = np.array(sample["source"], np.float32).reshape(sample["source_shape"])
        ref = np.array(sample["values"], np.float32).reshape(sample["destination_shape"])
        np.testing.assert_array_equal(kernels.double_grid(np.pad(raw, 1)), ref)

    def test_invalid_embeddings_are_rejected(self):
        for v in (
            np.ones((2, 1024), np.float32),
            np.ones((2, 1023), np.float32),
            np.full((1, 1024), np.nan, np.float32),
            np.ones((1, 1024), np.float64),
        ):
            with self.assertRaises(ValueError):
                norm_error(v)

    def test_interpolation_against_scalar_reference(self):
        rng = np.random.default_rng(57)
        halo = rng.integers(1, 2048, size=(6, 8)).astype(np.float32)
        halo[rng.random(halo.shape) < 0.35] = 0
        actual = kernels.double_grid(halo)
        expected = np.zeros((8, 12), np.float64)
        for row, col in np.ndindex(expected.shape):
            i, j = 1 + row // 2, 1 + col // 2
            if halo[i, j] == 0:
                continue
            dr, dc = (row % 2) * 2 - 1, (col % 2) * 2 - 1
            cells = [
                (9, halo[i, j]),
                (3, halo[i + dr, j]),
                (3, halo[i, j + dc]),
                (1, halo[i + dr, j + dc]),
            ]
            expected[row, col] = sum(w * float(v) for w, v in cells) / sum(w for w, v in cells if v)
        self.assertEqual(actual.dtype, np.float32)
        np.testing.assert_allclose(actual, expected, rtol=1e-7)
        kernels.check_border()

    def test_exact_reference_excludes_query(self):
        data = np.random.default_rng(11).standard_normal((910, 1024), dtype=np.float32)
        data /= np.linalg.norm(data, axis=1, keepdims=True)
        self.assertLess(norm_error(data), 1e-6)
        date, row, col = table.QUERY
        rows = [
            dict(
                chip_id=str(i),
                sensing_time=date,
                chip_row=row + i,
                chip_col=col,
                center_lat=33,
                center_lon=-118,
                metadata_json='{"product_uri":"test"}',
            )
            for i in range(len(data))
        ]
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(table, "ART", Path(folder)),
            patch("builtins.print"),
        ):
            table.offline(data, rows)
            result = json.loads((Path(folder) / "offline.json").read_text())
        expected = np.argsort(np.linalg.norm(data.astype(np.float64) - data[0], axis=1))[1:15]
        self.assertEqual([int(x["chip_id"]) for x in result["matches"]], expected.tolist())
        self.assertTrue(all(x["score"] <= 0 for x in result["matches"]))
        self.assertGreater(result["next_gap"], 0)
