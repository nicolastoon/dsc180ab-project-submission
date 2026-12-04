"""Per-organoid crops used to annotate rosettes and infolds.

A crop is identified by the id of its organoid mask. Its file stores the crop box and a snapshot of
the organoid outline taken when the crop was first opened, so later edits to the organoid mask
never move rosette/infold polygons that were already drawn.
Polygon coordinates in crop files are relative to the crop's top-left corner, at native resolution.
"""
import json
import math
import re
from pathlib import Path

CROP_CLASSES = ["rosette", "infold"]
PADDING_FRACTION = 0.15
MIN_PADDING_PX = 16
CROP_ID_PATTERN = re.compile(r"^[A-Za-z0-9-]{1,64}$")
OUTLINE_ROUNDING_DIGITS = 3


def crop_box(points, width, height):
    xs = [point[0] for point in points]
    ys = [point[1] for point in points]
    padding = max(MIN_PADDING_PX, PADDING_FRACTION * max(max(xs) - min(xs), max(ys) - min(ys)))
    return [
        max(0, math.floor(min(xs) - padding)),
        max(0, math.floor(min(ys) - padding)),
        min(width, math.ceil(max(xs) + padding)),
        min(height, math.ceil(max(ys) + padding)),
    ]


def crop_file(crops_root, relative_path, crop_id):
    return Path(crops_root) / relative_path / f"{crop_id}.json"


def read_json(path):
    return json.loads(path.read_text()) if path.is_file() else None


def find_organoid(image_record, crop_id):
    for annotation in image_record["annotations"]:
        if annotation["class"] == "organoid" and annotation["id"] == crop_id:
            return annotation
    return None


def shift_points(points, dx, dy):
    return [[x + dx, y + dy] for x, y in points]


def derive_record(image_record, crop_id):
    organoid = find_organoid(image_record, crop_id)
    if organoid is None:
        return None
    box = crop_box(organoid["points"], image_record["width"], image_record["height"])
    return {
        "image_path": image_record["image_path"],
        "crop_id": crop_id,
        "box": box,
        "outline": shift_points(organoid["points"], -box[0], -box[1]),
        "reviewed": False,
        "annotations": [],
    }


def rounded(points):
    return [[round(x, OUTLINE_ROUNDING_DIGITS), round(y, OUTLINE_ROUNDING_DIGITS)] for x, y in points]


def outline_changed(record, image_record):
    organoid = find_organoid(image_record, record["crop_id"])
    if organoid is None:
        return True
    box = record["box"]
    current = shift_points(organoid["points"], -box[0], -box[1])
    return rounded(current) != rounded(record["outline"])


def reading_order_key(annotation):
    xs = [point[0] for point in annotation["points"]]
    ys = [point[1] for point in annotation["points"]]
    return ((min(ys) + max(ys)) / 2, (min(xs) + max(xs)) / 2)


def list_crops(annotations_root, crops_root):
    """Crops of every reviewed image: one per organoid, plus saved crops whose organoid is gone."""
    entries = []
    for path in sorted(Path(annotations_root).rglob("*.json")):
        image_record = json.loads(path.read_text())
        if not image_record["reviewed"]:
            continue
        relative_path = image_record["image_path"]
        organoids = sorted(
            (item for item in image_record["annotations"] if item["class"] == "organoid"),
            key=reading_order_key,
        )
        crop_ids = [organoid["id"] for organoid in organoids]
        saved_directory = Path(crops_root) / relative_path
        if saved_directory.is_dir():
            orphans = sorted(item.stem for item in saved_directory.glob("*.json") if item.stem not in crop_ids)
            crop_ids.extend(orphans)
        for crop_id in crop_ids:
            saved = read_json(crop_file(crops_root, relative_path, crop_id))
            entries.append(
                {
                    "image_path": relative_path,
                    "crop_id": crop_id,
                    "annotation_count": len(saved["annotations"]) if saved else 0,
                    "reviewed": bool(saved and saved["reviewed"]),
                    "outline_changed": bool(saved and outline_changed(saved, image_record)),
                }
            )
    return entries
