"""CPU radiometry and 20 m to 10 m resampling for Sentinel-2 L2A. Pure NumPy."""

import numpy as np


def corrected(dn, offset, quant, missing):
    scaled = (dn.astype(np.float32) + np.float32(offset)) * np.float32(10000 / quant)
    return np.where(dn == missing, np.float32(0), np.maximum(scaled, np.float32(1)))


def double_grid(halo):
    """2x center-aligned bilinear interpolation. One native pixel of halo on each side."""
    center = halo[1:-1, 1:-1]
    out = np.empty((2 * center.shape[0], 2 * center.shape[1]), dtype=np.float32)
    # Mapped center must be valid. Remove invalid neighbours, renormalize the rest.
    for di, ri in enumerate((slice(None, -2), slice(2, None))):
        for dj, cj in enumerate((slice(None, -2), slice(2, None))):
            a, b, c = halo[ri, 1:-1], halo[1:-1, cj], halo[ri, cj]
            weights = (9 + 3 * (a != 0) + 3 * (b != 0) + (c != 0)).astype(np.float32)
            out[di::2, dj::2] = np.where(center > 0, (center * 9 + a * 3 + b * 3 + c) / weights, 0)
    return out


def check_border():
    # Nodata at the mapped pixel and at each possible neighbour.
    a = np.array([[0, 2, 3, 0], [0, 0, 10, 20], [0, 20, 40, 60], [0, 50, 30, 0]], dtype="float32")
    y = double_grid(a)
    assert np.all(y[:2, :2] == 0)
    assert abs(y[2, 2] - (9 * 40 + 3 * 10 + 3 * 20) / 15) < 1e-4
    assert np.all(double_grid(np.pad(np.ones((2, 2), np.float32) * 5, 1)) == 5)
    assert np.array_equal(
        corrected(np.array([0, 999, 1000, 1001, 2000]), -1000, 10000, 0),
        [0, 1, 1, 1, 1000],
    )
