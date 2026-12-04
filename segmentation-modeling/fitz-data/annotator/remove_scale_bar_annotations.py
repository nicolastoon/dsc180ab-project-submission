"""Delete annotations that overlap the burned-in scale bar (bar plus label) in the bottom-right corner.

Dry run by default; pass --apply to rewrite the annotation files.
The bar sits at a fixed relative position within each dataset, so the region is a fixed fraction
of the image size, per dataset (checked visually against the images).
"""
import argparse
import json
from pathlib import Path

import numpy as np
from skimage.draw import polygon as rasterize_polygon

PROJECT_ROOT = Path(__file__).resolve().parent.parent

# (x_min, y_min, x_max, y_max) as fractions of image width and height.
SCALE_REGIONS = {
    "KOLF-022026-batch": (0.80, 0.93, 1.0, 1.0),
    "3-protocols-images": (0.55, 0.885, 0.985, 0.97),
}


def touches_region(points, region):
    x_min, y_min, x_max, y_max = (int(round(value)) for value in region)
    points = np.array(points) - [x_min, y_min]
    rows, columns = rasterize_polygon(points[:, 1], points[:, 0], shape=(y_max - y_min, x_max - x_min))
    return len(rows) > 0


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--annotations", type=Path, default=PROJECT_ROOT / "data" / "annotations")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()

    removed_total, files_changed = 0, 0
    for path in sorted(args.annotations.rglob("*.json")):
        record = json.loads(path.read_text())
        fractions = SCALE_REGIONS[record["image_path"].split("/")[0]]
        width, height = record["width"], record["height"]
        region = (fractions[0] * width, fractions[1] * height, fractions[2] * width, fractions[3] * height)
        kept = [a for a in record["annotations"] if not touches_region(a["points"], region)]
        removed = len(record["annotations"]) - len(kept)
        if removed == 0:
            continue
        removed_total += removed
        files_changed += 1
        if args.apply:
            record["annotations"] = kept
            path.write_text(json.dumps(record))
    verb = "Removed" if args.apply else "Would remove"
    print(f"{verb} {removed_total} annotations across {files_changed} files")


if __name__ == "__main__":
    main()
