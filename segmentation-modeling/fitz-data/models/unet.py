import torch
import torch.nn as nn
import torch.nn.functional as F
import torchvision


class DoubleConv(nn.Sequential):
    def __init__(self, in_channels, out_channels):
        super().__init__(
            nn.Conv2d(in_channels, out_channels, 3, padding=1, bias=False),
            nn.BatchNorm2d(out_channels),
            nn.ReLU(inplace=True),
            nn.Conv2d(out_channels, out_channels, 3, padding=1, bias=False),
            nn.BatchNorm2d(out_channels),
            nn.ReLU(inplace=True),
        )


class UpBlock(nn.Module):
    """Upsample, concatenate the skip connection, then convolve."""

    def __init__(self, in_channels, skip_channels, out_channels):
        super().__init__()
        self.conv = DoubleConv(in_channels + skip_channels, out_channels)

    def forward(self, x, skip):
        x = F.interpolate(x, size=skip.shape[-2:], mode="bilinear", align_corners=False)
        return self.conv(torch.cat([x, skip], dim=1))


class SmallUNet(nn.Module):
    """Plain U-Net with four downsampling stages (~490k parameters by default)."""

    def __init__(self, in_channels=3, num_classes=1, base_channels=8):
        super().__init__()
        c = base_channels
        widths = [c, 2 * c, 4 * c, 8 * c, 16 * c]
        self.stem = DoubleConv(in_channels, widths[0])
        self.down = nn.ModuleList(
            nn.Sequential(nn.MaxPool2d(2), DoubleConv(widths[i], widths[i + 1]))
            for i in range(4)
        )
        self.up = nn.ModuleList(
            UpBlock(widths[i + 1], widths[i], widths[i]) for i in reversed(range(4))
        )
        self.head = nn.Conv2d(widths[0], num_classes, 1)

    def forward(self, x):
        skips = [self.stem(x)]
        for down in self.down:
            skips.append(down(skips[-1]))
        x = skips.pop()
        for up in self.up:
            x = up(x, skips.pop())
        return self.head(x)


class ResNetUNet(nn.Module):
    """U-Net with a torchvision ResNet encoder.

    Output is at input resolution. Input height and width should be divisible by 32.
    """

    ENCODER_CHANNELS = {
        "resnet18": [64, 64, 128, 256, 512],
        "resnet34": [64, 64, 128, 256, 512],
        "resnet50": [64, 256, 512, 1024, 2048],
    }

    def __init__(self, num_classes=1, backbone="resnet34", pretrained=True, in_channels=3):
        super().__init__()
        weights = "DEFAULT" if pretrained else None
        encoder = getattr(torchvision.models, backbone)(weights=weights)
        if in_channels != 3:
            encoder.conv1 = nn.Conv2d(in_channels, 64, 7, stride=2, padding=3, bias=False)
        self.stem = nn.Sequential(encoder.conv1, encoder.bn1, encoder.relu)  # 1/2
        self.pool = encoder.maxpool  # 1/4
        self.stages = nn.ModuleList([encoder.layer1, encoder.layer2, encoder.layer3, encoder.layer4])

        ch = self.ENCODER_CHANNELS[backbone]  # [1/2, 1/4, 1/8, 1/16, 1/32]
        self.up = nn.ModuleList([
            UpBlock(ch[4], ch[3], 256),
            UpBlock(256, ch[2], 128),
            UpBlock(128, ch[1], 64),
            UpBlock(64, ch[0], 32),
        ])
        self.final_up = DoubleConv(32, 16)
        self.head = nn.Conv2d(16, num_classes, 1)

    def forward(self, x):
        size = x.shape[-2:]
        features = [self.stem(x)]
        x = self.pool(features[0])
        for stage in self.stages:
            x = stage(x)
            features.append(x)
        x = features.pop()
        for up in self.up:
            x = up(x, features.pop())
        x = F.interpolate(x, size=size, mode="bilinear", align_corners=False)
        return self.head(self.final_up(x))


def count_parameters(model):
    return sum(p.numel() for p in model.parameters())


if __name__ == "__main__":
    batch = torch.randn(2, 3, 256, 256)
    for name, model in [
        ("SmallUNet", SmallUNet()),
        ("ResNetUNet(resnet34)", ResNetUNet(pretrained=False)),
    ]:
        print(f"{name}: {count_parameters(model):,} params, output {tuple(model(batch).shape)}")
