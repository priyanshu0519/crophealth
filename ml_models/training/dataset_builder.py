"""Dataset patch builder for CropStressUNet with strict field-level spatial split enforcement."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np


def build_patch_manifest(
    records: list[dict[str, Any]],
    output_dir: Path,
    patch_size: int = 256,
    stride: int = 256,
    val_fraction: float = 0.15,
    test_fraction: float = 0.15,
    seed: int = 42,
) -> Path:
    """Slice georeferenced (C, H, W) imagery and (H, W) masks into aligned NumPy patches split by field_id.

    Args:
        records: List of dicts containing {"field_id": str, "image_npy": Path, "mask_npy": Path}.
        output_dir: Directory where patch .npy files and manifest.json are written.
    """
    unique_fields = sorted({str(r["field_id"]) for r in records})
    if len(unique_fields) < 3:
        raise ValueError("At least 3 distinct field_id values are required to build leak-free train/val/test splits.")

    rng = np.random.default_rng(seed)
    shuffled = list(unique_fields)
    rng.shuffle(shuffled)

    n_test = max(1, int(round(len(shuffled) * test_fraction)))
    n_val = max(1, int(round(len(shuffled) * val_fraction)))
    if n_test + n_val >= len(shuffled):
        n_test = 1
        n_val = 1

    test_fields = set(shuffled[:n_test])
    val_fields = set(shuffled[n_test : n_test + n_val])

    patches_dir = output_dir / "patches"
    patches_dir.mkdir(parents=True, exist_ok=True)

    manifest: dict[str, list[dict[str, str]]] = {"train": [], "val": [], "test": []}
    patch_idx = 0

    for rec in records:
        fid = str(rec["field_id"])
        split = "test" if fid in test_fields else "val" if fid in val_fields else "train"
        img = np.load(rec["image_npy"]).astype(np.float32)
        mask = np.load(rec["mask_npy"]).astype(np.int64)
        if img.ndim != 3 or mask.ndim != 2 or img.shape[1:] != mask.shape:
            raise ValueError(f"Aligned shape mismatch for field {fid}: img={img.shape}, mask={mask.shape}")

        _, h, w = img.shape
        for y0 in range(0, max(1, h - patch_size + 1), stride):
            y1 = min(y0 + patch_size, h)
            for x0 in range(0, max(1, w - patch_size + 1), stride):
                x1 = min(x0 + patch_size, w)
                img_patch = img[:, y0:y1, x0:x1]
                mask_patch = mask[y0:y1, x0:x1]
                if img_patch.shape[1] < patch_size or img_patch.shape[2] < patch_size:
                    pad_h = patch_size - img_patch.shape[1]
                    pad_w = patch_size - img_patch.shape[2]
                    img_patch = np.pad(img_patch, ((0, 0), (0, pad_h), (0, pad_w)), mode="reflect")
                    mask_patch = np.pad(mask_patch, ((0, pad_h), (0, pad_w)), mode="constant", constant_values=0)

                img_out = patches_dir / f"patch_{patch_idx:05d}_img.npy"
                mask_out = patches_dir / f"patch_{patch_idx:05d}_mask.npy"
                np.save(img_out, img_patch)
                np.save(mask_out, mask_patch)
                manifest[split].append(
                    {"field_id": fid, "image_npy": str(img_out), "mask_npy": str(mask_out)}
                )
                patch_idx += 1

    manifest_path = output_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest_path
