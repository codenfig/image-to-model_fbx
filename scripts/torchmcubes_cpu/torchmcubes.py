# SPDX-License-Identifier: GPL-3.0-or-later
"""Stand-in for the compiled `torchmcubes` package, on scikit-image's marching cubes.

TripoSR needs one function from torchmcubes, whose build wants a C++ compiler and, with
a CUDA PyTorch, NVIDIA's toolkit. This does the same job on the CPU with nothing to compile.
scripts/setup_engine.py copies it into TripoSR's own environment.
"""
import numpy as np
import torch
from skimage.measure import marching_cubes as _marching_cubes


def marching_cubes(volume, threshold):
    """Vertices (x, y, z in voxel units, x along the last axis) and triangles, as tensors."""
    values = volume.detach().cpu().numpy().astype(np.float32)
    if not values.min() < threshold < values.max():
        return (torch.zeros((0, 3), dtype=torch.float32, device=volume.device),
                torch.zeros((0, 3), dtype=torch.long, device=volume.device))
    vertices, faces, _, _ = _marching_cubes(values, level=float(threshold), gradient_direction="ascent")
    return (torch.from_numpy(vertices[:, ::-1].copy()).to(volume.device),
            torch.from_numpy(faces.astype(np.int64).copy()).to(volume.device))
