"""Training pipeline for CropStressUNet with spatial split enforcement and IoU/Dice evaluation.

Usage (requires PyTorch and labelled dataset chips):
    python ml_models/training/train_unet.py --manifest data/splits/manifest.json --epochs 25
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import numpy as np

from ml_models.inference.unet import TORCH_AVAILABLE, CropStressUNet

if TORCH_AVAILABLE:
    import torch
    from torch import nn
    from torch.utils.data import DataLoader, Dataset


def compute_segmentation_metrics(pred_mask: np.ndarray, target_mask: np.ndarray) -> dict[str, float]:
    """Compute IoU, Dice/F1, Precision, Recall, and Confusion Matrix counts."""
    pred = pred_mask.astype(bool)
    target = target_mask.astype(bool)

    tp = int(np.logical_and(pred, target).sum())
    fp = int(np.logical_and(pred, ~target).sum())
    fn = int(np.logical_and(~pred, target).sum())
    tn = int(np.logical_and(~pred, ~target).sum())

    iou = tp / (tp + fp + fn) if (tp + fp + fn) > 0 else 1.0
    dice = (2 * tp) / (2 * tp + fp + fn) if (2 * tp + fp + fn) > 0 else 1.0
    precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0

    return {
        "iou": round(float(iou), 4),
        "dice": round(float(dice), 4),
        "precision": round(float(precision), 4),
        "recall": round(float(recall), 4),
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "tn": tn,
    }


def validate_spatial_splits(manifest: dict[str, Any]) -> None:
    """Ensure train, validation, and test splits do not share field IDs (prevents spatial leakage)."""
    train_fields = {item["field_id"] for item in manifest.get("train", [])}
    val_fields = {item["field_id"] for item in manifest.get("val", [])}
    test_fields = {item["field_id"] for item in manifest.get("test", [])}

    if train_fields & val_fields or train_fields & test_fields or val_fields & test_fields:
        raise ValueError("Spatial leakage detected: field_id overlap across train/val/test splits.")


def train_from_manifest(
    manifest_path: Path,
    output_weights_path: Path,
    epochs: int = 20,
    batch_size: int = 8,
    lr: float = 1e-3,
    seed: int = 42,
) -> dict[str, Any]:
    if not TORCH_AVAILABLE:
        raise RuntimeError("PyTorch runtime is not available in this environment.")

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    validate_spatial_splits(manifest)

    torch.manual_seed(seed)
    np.random.seed(seed)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

    class PatchDataset(Dataset):  # type: ignore[misc]
        def __init__(self, entries: list[dict[str, str]]) -> None:
            self.entries = entries

        def __len__(self) -> int:
            return len(self.entries)

        def __getitem__(self, idx: int) -> tuple[torch.Tensor, torch.Tensor]:
            entry = self.entries[idx]
            img = np.load(entry["image_npy"]).astype(np.float32)
            mask = np.load(entry["mask_npy"]).astype(np.int64)
            return torch.from_numpy(img), torch.from_numpy(mask)

    train_loader = DataLoader(PatchDataset(manifest["train"]), batch_size=batch_size, shuffle=True)
    val_loader = DataLoader(PatchDataset(manifest["val"]), batch_size=batch_size, shuffle=False)
    test_loader = DataLoader(PatchDataset(manifest["test"]), batch_size=batch_size, shuffle=False)

    sample_x, _ = next(iter(train_loader))
    model = CropStressUNet(in_channels=sample_x.shape[1], num_classes=2).to(device)
    criterion = nn.CrossEntropyLoss()
    optimizer = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=1e-4)

    best_val_dice = -1.0
    history: list[dict[str, float]] = []

    for epoch in range(1, epochs + 1):
        model.train()
        train_loss = 0.0
        for x, y in train_loader:
            x, y = x.to(device), y.to(device)
            optimizer.zero_grad()
            logits = model(x)
            loss = criterion(logits, y)
            loss.backward()
            optimizer.step()
            train_loss += float(loss.item())

        model.eval()
        val_preds, val_targets = [], []
        with torch.no_grad():
            for x, y in val_loader:
                logits = model(x.to(device))
                preds = torch.argmax(logits, dim=1).cpu().numpy()
                val_preds.append(preds)
                val_targets.append(y.numpy())

        val_metrics = compute_segmentation_metrics(
            np.concatenate(val_preds, axis=0),
            np.concatenate(val_targets, axis=0),
        )
        history.append({"epoch": float(epoch), "train_loss": train_loss / max(len(train_loader), 1), **val_metrics})

        if val_metrics["dice"] >= best_val_dice:
            best_val_dice = val_metrics["dice"]
            output_weights_path.parent.mkdir(parents=True, exist_ok=True)
            torch.save(
                {
                    "state_dict": model.state_dict(),
                    "in_channels": sample_x.shape[1],
                    "num_classes": 2,
                    "val_metrics": val_metrics,
                },
                output_weights_path,
            )

    # Evaluate once on held-out test set using best checkpoint
    ckpt = torch.load(output_weights_path, map_location=device, weights_only=True)
    model.load_state_dict(ckpt["state_dict"])
    model.eval()
    test_preds, test_targets = [], []
    with torch.no_grad():
        for x, y in test_loader:
            logits = model(x.to(device))
            test_preds.append(torch.argmax(logits, dim=1).cpu().numpy())
            test_targets.append(y.numpy())

    test_metrics = compute_segmentation_metrics(
        np.concatenate(test_preds, axis=0),
        np.concatenate(test_targets, axis=0),
    )
    summary_payload = {
        "history": history,
        "best_val_dice": best_val_dice,
        "test_metrics": test_metrics,
        "split_counts": {
            "train_patches": len(manifest.get("train", [])),
            "val_patches": len(manifest.get("val", [])),
            "test_patches": len(manifest.get("test", [])),
        },
        "spatial_leakage_checked": True,
        "epochs": epochs,
        "seed": seed,
    }
    eval_path = output_weights_path.with_suffix(".eval.json")
    eval_path.write_text(json.dumps(summary_payload, indent=2), encoding="utf-8")
    return summary_payload


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Train baseline U-Net crop stress segmentation model")
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=Path("ml_models/weights/unet_crop_stress.pt"))
    parser.add_argument("--epochs", type=int, default=20)
    args = parser.parse_args()
    summary = train_from_manifest(args.manifest, args.output, epochs=args.epochs)
    print(json.dumps(summary, indent=2))
