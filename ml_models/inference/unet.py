"""Modular U-Net architecture for crop stress / disease-region segmentation."""
from __future__ import annotations

try:
    import torch
    import torch.nn.functional as F
    from torch import nn

    TORCH_AVAILABLE = True
except (ImportError, OSError):
    torch = None  # type: ignore[assignment]
    nn = None  # type: ignore[assignment]
    F = None  # type: ignore[assignment]
    TORCH_AVAILABLE = False


if TORCH_AVAILABLE:

    class DoubleConv(nn.Module):
        """Two 3x3 convolutions with BatchNorm and ReLU."""

        def __init__(self, in_channels: int, out_channels: int) -> None:
            super().__init__()
            self.block = nn.Sequential(
                nn.Conv2d(in_channels, out_channels, kernel_size=3, padding=1, bias=False),
                nn.BatchNorm2d(out_channels),
                nn.ReLU(inplace=True),
                nn.Conv2d(out_channels, out_channels, kernel_size=3, padding=1, bias=False),
                nn.BatchNorm2d(out_channels),
                nn.ReLU(inplace=True),
            )

        def forward(self, x: torch.Tensor) -> torch.Tensor:
            return self.block(x)


    class Down(nn.Module):
        """Downscaling with maxpool then DoubleConv."""

        def __init__(self, in_channels: int, out_channels: int) -> None:
            super().__init__()
            self.pool_conv = nn.Sequential(
                nn.MaxPool2d(2),
                DoubleConv(in_channels, out_channels),
            )

        def forward(self, x: torch.Tensor) -> torch.Tensor:
            return self.pool_conv(x)


    class Up(nn.Module):
        """Upscaling then DoubleConv with skip connection."""

        def __init__(self, in_channels: int, out_channels: int) -> None:
            super().__init__()
            self.up = nn.ConvTranspose2d(in_channels, in_channels // 2, kernel_size=2, stride=2)
            self.conv = DoubleConv(in_channels, out_channels)

        def forward(self, x1: torch.Tensor, x2: torch.Tensor) -> torch.Tensor:
            x1 = self.up(x1)
            diff_y = x2.size()[2] - x1.size()[2]
            diff_x = x2.size()[3] - x1.size()[3]
            if diff_y != 0 or diff_x != 0:
                x1 = F.pad(x1, [diff_x // 2, diff_x - diff_x // 2, diff_y // 2, diff_y - diff_y // 2])
            x = torch.cat([x2, x1], dim=1)
            return self.conv(x)


    class CropStressUNet(nn.Module):
        """Baseline U-Net for pixel-wise binary crop stress/affected-region segmentation."""

        def __init__(self, in_channels: int = 4, num_classes: int = 2, base_features: int = 32) -> None:
            super().__init__()
            self.in_channels = in_channels
            self.num_classes = num_classes

            self.inc = DoubleConv(in_channels, base_features)
            self.down1 = Down(base_features, base_features * 2)
            self.down2 = Down(base_features * 2, base_features * 4)
            self.down3 = Down(base_features * 4, base_features * 8)
            self.down4 = Down(base_features * 8, base_features * 16)

            self.up1 = Up(base_features * 16, base_features * 8)
            self.up2 = Up(base_features * 8, base_features * 4)
            self.up3 = Up(base_features * 4, base_features * 2)
            self.up4 = Up(base_features * 2, base_features)
            self.outc = nn.Conv2d(base_features, num_classes, kernel_size=1)

        def forward(self, x: torch.Tensor) -> torch.Tensor:
            x1 = self.inc(x)
            x2 = self.down1(x1)
            x3 = self.down2(x2)
            x4 = self.down3(x3)
            x5 = self.down4(x4)
            x = self.up1(x5, x4)
            x = self.up2(x, x3)
            x = self.up3(x, x2)
            x = self.up4(x, x1)
            return self.outc(x)
else:
    CropStressUNet = None  # type: ignore[misc,assignment]
