"""Pre-annotate `organoid` polygons with SAM 2's automatic mask generator.

Writes the annotator's JSON format with reviewed=false. Images that already have a file marked
reviewed=true are never overwritten. Existing unreviewed drafts are overwritten only with --overwrite.
"""
import argparse
import json
import uuid
from pathlib import Path

import numpy as np
import torch
from PIL import Image
from scipy import ndimage
from skimage import measure, morphology
from sam2.build_sam import build_sam2
from sam2.automatic_mask_generator import SAM2AutomaticMaskGenerator

PROJECT_ROOT = Path(__file__).resolve().parent.parent
IMAGE_SUFFIXES = {".png", ".tif", ".tiff"}
MODEL_CONFIG = "configs/sam2.1/sam2.1_hiera_s.yaml"
CHECKPOINT = PROJECT_ROOT / "models" / "checkpoints" / "sam2.1_hiera_small.pt"
WORKING_LONG_SIDE = 1360
MIN_AREA_FRACTION = 0.0004
MAX_AREA_FRACTION = 0.6
MIN_SOLIDITY = 0.88
MIN_DARKER_THAN_RING = 0.02
RING_WIDTH_PX = 8
MAX_OVERLAP_WITH_ACCEPTED = 0.3
CONTAINED_FRACTION = 0.8
SUBSTANTIAL_CHILD_FRACTION = 0.3
SIMPLIFY_TOLERANCE_PX = 1.5


def load_image(path):
    with Image.open(path) as image:
        original_size = image.size
        rgb = image.convert("RGB")
        scale = WORKING_LONG_SIDE / max(rgb.size)
        if scale < 1:
            rgb = rgb.resize((round(rgb.width * scale), round(rgb.height * scale)), Image.LANCZOS)
    return np.asarray(rgb), original_size


def make_generator():
    model = build_sam2(MODEL_CONFIG, str(CHECKPOINT), device="cuda", apply_postprocessing=False)
    return SAM2AutomaticMaskGenerator(
        model,
        points_per_side=32,
        points_per_batch=32,
        pred_iou_thresh=0.8,
        stability_score_thresh=0.9,
        min_mask_region_area=100,
    )


def contrast_against_ring(mask, gray):
    ring = ndimage.binary_dilation(mask, iterations=RING_WIDTH_PX) & ~mask
    if ring.sum() == 0:
        return 0.0
    return float(gray[ring].mean() - gray[mask].mean())


def filter_masks(raw_masks, gray):
    total = gray.size
    candidates = []
    for item in raw_masks:
        mask = item["segmentation"]
        area = int(mask.sum())
        if not (MIN_AREA_FRACTION * total <= area <= MAX_AREA_FRACTION * total):
            continue
        mask = ndimage.binary_fill_holes(mask)
        props = measure.regionprops(mask.astype(np.uint8))[0]
        if props.solidity < MIN_SOLIDITY:
            continue
        if contrast_against_ring(mask, gray) < MIN_DARKER_THAN_RING:
            continue
        candidates.append(mask)

    # Drop masks that merge several organoids: they contain 2+ substantial other candidates.
    kept = []
    for mask in candidates:
        area = mask.sum()
        children = 0
        for other in candidates:
            if other is mask or other.sum() < SUBSTANTIAL_CHILD_FRACTION * area or other.sum() >= area:
                continue
            if (other & mask).sum() >= CONTAINED_FRACTION * other.sum():
                children += 1
        if children < 2:
            kept.append(mask)

    # Prefer the outermost mask of nested ones (whole organoid over its core).
    kept.sort(key=lambda mask: -mask.sum())
    accepted, occupied = [], np.zeros(gray.shape, dtype=bool)
    for mask in kept:
        if (mask & occupied).sum() <= MAX_OVERLAP_WITH_ACCEPTED * mask.sum():
            accepted.append(mask)
            occupied |= mask
    return accepted


def polygon_from_mask(mask, scale_x, scale_y):
    padded = np.pad(mask, 1)
    contours = measure.find_contours(padded.astype(float), 0.5)
    contour = max(contours, key=len) - 1
    contour = measure.approximate_polygon(contour, SIMPLIFY_TOLERANCE_PX)[:-1]
    if len(contour) < 3:
        return None
    return [[float(x * scale_x), float(y * scale_y)] for y, x in contour]


def segment_image(generator, path):
    rgb, (width, height) = load_image(path)
    gray = rgb.mean(axis=2) / 255.0
    with torch.inference_mode(), torch.autocast("cuda", dtype=torch.bfloat16):
        raw_masks = generator.generate(rgb)
    masks = filter_masks(raw_masks, gray)
    scale_x, scale_y = width / rgb.shape[1], height / rgb.shape[0]
    polygons = [polygon_from_mask(mask, scale_x, scale_y) for mask in masks]
    return width, height, [polygon for polygon in polygons if polygon]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--images", type=Path, default=PROJECT_ROOT / "data" / "images")
    parser.add_argument("--out", type=Path, default=PROJECT_ROOT / "data" / "annotations")
    parser.add_argument("--only", nargs="*", help="relative image paths (default: all)")
    parser.add_argument("--overwrite", action="store_true", help="replace existing unreviewed drafts")
    args = parser.parse_args()

    if args.only:
        paths = [args.images / relative for relative in args.only]
    else:
        paths = sorted(p for p in args.images.rglob("*") if p.suffix.lower() in IMAGE_SUFFIXES)

    generator = make_generator()
    for path in paths:
        relative = path.relative_to(args.images).as_posix()
        target = args.out / (relative + ".json")
        if target.exists():
            if json.loads(target.read_text()).get("reviewed"):
                print("skip (reviewed)", relative, flush=True)
                continue
            if not args.overwrite:
                print("skip (exists)", relative, flush=True)
                continue
        width, height, polygons = segment_image(generator, path)
        record = {
            "image_path": relative,
            "width": width,
            "height": height,
            "reviewed": False,
            "annotations": [
                {"id": str(uuid.uuid4()), "class": "organoid", "points": points} for points in polygons
            ],
        }
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(record))
        print(f"{len(polygons):3d} organoids  {relative}", flush=True)


if __name__ == "__main__":
    main()
