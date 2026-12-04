"""Pre-annotate `organoid` polygons with classical image processing.

Organoids are darker (and more textured) than the background. Results are written in the
annotator's JSON format with reviewed=false, so they show up for correction in the UI and
are excluded from export until marked reviewed. Images that already have an annotation
file are skipped unless --overwrite is given.
"""
import argparse
import json
import uuid
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage
from skimage import filters, measure, morphology, segmentation

PROJECT_ROOT = Path(__file__).resolve().parent.parent
IMAGE_SUFFIXES = {".png", ".tif", ".tiff"}
WORKING_LONG_SIDE = 1000
BLACK_FIELD_LEVEL = 12
MIN_AREA_FRACTION = 0.0004
BACKGROUND_PERCENTILE = 90
BACKGROUND_WINDOW = 75
MAX_RIM_PX = 45
MIN_TEXTURE_RATIO = 0.6
MIN_SOLIDITY = 0.75
SPLIT_HEIGHT_PX = 2.0
SIMPLIFY_TOLERANCE_PX = 1.5


def load_gray(path):
    with Image.open(path) as image:
        original_size = image.size
        gray = image.convert("L")
        scale = WORKING_LONG_SIDE / max(gray.size)
        if scale < 1:
            gray = gray.resize((round(gray.width * scale), round(gray.height * scale)), Image.LANCZOS)
    return np.asarray(gray, dtype=float) / 255.0, original_size


def valid_field(gray):
    """Exclude the black region outside circular microscope fields (touching the border)."""
    black = gray < BLACK_FIELD_LEVEL / 255.0
    labels, _ = ndimage.label(black)
    border_labels = np.unique(np.concatenate([labels[0], labels[-1], labels[:, 0], labels[:, -1]]))
    outside = np.isin(labels, border_labels[border_labels > 0])
    outside = morphology.remove_small_objects(outside, max_size=0.02 * gray.size)
    return ~ndimage.binary_dilation(outside, iterations=4)


def flatten_background(gray, valid):
    """Divide by a bright-percentile background estimate so uneven illumination cancels out."""
    factor = 4
    small = gray[::factor, ::factor]
    filled = np.where(valid[::factor, ::factor], small, np.nan)
    filled = np.where(np.isnan(filled), np.nanmax(filled), filled)
    background = ndimage.percentile_filter(filled, BACKGROUND_PERCENTILE, size=BACKGROUND_WINDOW, mode="nearest")
    background = ndimage.zoom(background, factor, order=1)[: gray.shape[0], : gray.shape[1]]
    background = np.pad(background, ((0, gray.shape[0] - background.shape[0]), (0, gray.shape[1] - background.shape[1])), mode="edge")
    return gray / np.maximum(filters.gaussian(background, sigma=8), 0.05)


def dark_cores(flat, valid):
    smooth = filters.gaussian(flat, sigma=1.5)
    mask = (smooth < filters.threshold_otsu(smooth[valid])) & valid
    mask = ndimage.binary_opening(mask, morphology.disk(2))
    mask = ndimage.binary_fill_holes(mask)
    return morphology.remove_small_objects(mask, max_size=MIN_AREA_FRACTION * flat.size)


def split_touching(mask):
    distance = ndimage.distance_transform_edt(mask)
    distance = filters.gaussian(distance, sigma=1.5)
    peaks = morphology.h_maxima(distance, SPLIT_HEIGHT_PX)
    markers, _ = ndimage.label(peaks)
    return segmentation.watershed(-distance, markers, mask=mask)


def local_texture(gray, window=7):
    smooth = filters.gaussian(gray, sigma=1)
    mean = ndimage.uniform_filter(smooth, window)
    variance = ndimage.uniform_filter(smooth**2, window) - mean**2
    return np.sqrt(np.clip(variance, 0, None))


def drop_background_regions(gray, labels):
    """Remove smooth, irregular regions: background patches mistaken for organoids."""
    texture = local_texture(gray)
    props = measure.regionprops(labels, intensity_image=texture)
    typical = np.median([prop.intensity_mean for prop in props]) if props else 0
    cleaned = labels.copy()
    for prop in props:
        too_smooth = prop.intensity_mean < MIN_TEXTURE_RATIO * typical
        too_irregular = prop.solidity < MIN_SOLIDITY
        if too_smooth or too_irregular:
            cleaned[labels == prop.label] = 0
    return cleaned


def grow_to_edges(gray, cores, seeds, valid):
    """Grow each core outward to the organoid's outer edge (pale translucent rims)."""
    core_markers = seeds * ndimage.binary_erosion(cores, morphology.disk(3))
    background = ~ndimage.binary_dilation(cores, morphology.disk(MAX_RIM_PX)) | ~valid
    markers = core_markers.copy()
    background_label = seeds.max() + 1
    markers[background & (markers == 0)] = background_label
    gradient = filters.sobel(filters.gaussian(gray, sigma=1.5))
    grown = segmentation.watershed(gradient, markers)
    grown[grown == background_label] = 0
    out = np.zeros_like(grown)
    for label in range(1, background_label):
        region = ndimage.binary_fill_holes(grown == label)
        region = ndimage.binary_opening(region, morphology.disk(3))
        out[region & (out == 0)] = label
    return out


def polygons_from_labels(labels, scale_x, scale_y, min_area):
    polygons = []
    for label in range(1, labels.max() + 1):
        region = labels == label
        if region.sum() < min_area:
            continue
        padded = np.pad(region, 1)
        contours = measure.find_contours(padded.astype(float), 0.5)
        contour = max(contours, key=len) - 1
        contour = measure.approximate_polygon(contour, SIMPLIFY_TOLERANCE_PX)[:-1]
        if len(contour) < 3:
            continue
        polygons.append([[float(x * scale_x), float(y * scale_y)] for y, x in contour])
    return polygons


def segment_image(path):
    gray, (width, height) = load_gray(path)
    valid = valid_field(gray)
    flat = flatten_background(gray, valid)
    cores = dark_cores(flat, valid)
    seeds = split_touching(cores)
    labels = drop_background_regions(gray, grow_to_edges(gray, cores, seeds, valid))
    scale_x, scale_y = width / gray.shape[1], height / gray.shape[0]
    polygons = polygons_from_labels(labels, scale_x, scale_y, MIN_AREA_FRACTION * gray.size)
    return width, height, polygons


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--images", type=Path, default=PROJECT_ROOT / "data" / "images")
    parser.add_argument("--out", type=Path, default=PROJECT_ROOT / "data" / "annotations")
    parser.add_argument("--only", nargs="*", help="relative image paths to process (default: all)")
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args()

    if args.only:
        paths = [args.images / relative for relative in args.only]
    else:
        paths = sorted(p for p in args.images.rglob("*") if p.suffix.lower() in IMAGE_SUFFIXES)

    for path in paths:
        relative = path.relative_to(args.images).as_posix()
        target = args.out / (relative + ".json")
        if target.exists() and not args.overwrite:
            print("skip (exists)", relative)
            continue
        width, height, polygons = segment_image(path)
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
        print(f"{len(polygons):3d} organoids  {relative}")


if __name__ == "__main__":
    main()
