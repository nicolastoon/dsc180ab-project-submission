"""Segment organoid instances in one image and save an overlay with a translucent fill and solid outline per instance.

Usage: python predict.py <image> --checkpoint <path.pt> [--out overlay.png]
"""
import argparse
import colorsys
from pathlib import Path

import numpy as np
import torch
from PIL import Image
from scipy.ndimage import binary_dilation
from skimage.segmentation import find_boundaries

from instances import decode_instances
from train import IMAGENET_MEAN, IMAGENET_STD, build_model

Image.MAX_IMAGE_PIXELS = None
GOLDEN_RATIO_CONJUGATE = 0.618034


def instance_colors(count):
    hues = (np.arange(count) * GOLDEN_RATIO_CONJUGATE) % 1
    return np.array([colorsys.hsv_to_rgb(hue, 0.85, 1.0) for hue in hues]) * 255


@torch.no_grad()
def predict_instances(model, size, image, **decode_arguments):
    """Return an int32 label map at the original image size (0 = background, instances 1..n)."""
    height, width = size
    resized = np.asarray(image.resize((width, height), Image.BILINEAR)).copy()
    tensor = torch.from_numpy(resized).permute(2, 0, 1).float() / 255
    tensor = ((tensor - IMAGENET_MEAN) / IMAGENET_STD).unsqueeze(0).to(next(model.parameters()).device)
    logits = model(tensor)[0].float().cpu().numpy()
    labels = decode_instances(logits, **decode_arguments)
    return np.asarray(Image.fromarray(labels).resize(image.size, Image.NEAREST))


def draw_overlay(image, labels, fill_opacity=0.3):
    overlay = np.asarray(image).astype(float)
    colors = instance_colors(int(labels.max()))
    pixel_colors = np.concatenate([[[0, 0, 0]], colors])[labels]
    inside = labels > 0
    overlay[inside] = (1 - fill_opacity) * overlay[inside] + fill_opacity * pixel_colors[inside]
    border = binary_dilation(find_boundaries(labels, mode="inner"), iterations=1)
    overlay[border] = pixel_colors[border]
    return Image.fromarray(overlay.astype(np.uint8))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("image", type=Path)
    parser.add_argument("--checkpoint", type=Path, required=True)
    parser.add_argument("--out", type=Path, default=Path("overlay.png"))
    parser.add_argument("--seed-threshold", type=float, default=0.4)
    parser.add_argument("--min-area", type=int, default=30)
    args = parser.parse_args()

    device = "cuda" if torch.cuda.is_available() else "cpu"
    checkpoint = torch.load(args.checkpoint, map_location="cpu")
    model = build_model(checkpoint["model"], pretrained=False)
    model.load_state_dict(checkpoint["state_dict"])
    model.eval().to(device)

    image = Image.open(args.image).convert("RGB")
    labels = predict_instances(
        model, checkpoint["size"], image, seed_threshold=args.seed_threshold, min_area=args.min_area
    )
    draw_overlay(image, labels).save(args.out)
    print(f"{int(labels.max())} instances -> {args.out}")


if __name__ == "__main__":
    main()
