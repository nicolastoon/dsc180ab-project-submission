"""Export saved annotations to COCO JSON and per-image label masks.

Mask pixel values: 0 background, 1 organoid, 2 rosette, 3 infold.
Only images marked reviewed are exported (unreviewed images are unlabelled, not negative).
Rosettes and infolds come from crop files (crops/) marked reviewed, shifted back into image coordinates.
Organoids in a reviewed image whose crop is not reviewed have no rosette/infold labels (unlabelled, not negative).
"""
import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image
from skimage.draw import polygon as rasterize_polygon

CLASSES = ["organoid", "rosette", "infold"]
PROJECT_ROOT = Path(__file__).resolve().parent.parent


def shoelace_area(points):
    xs, ys = np.array(points).T
    return 0.5 * abs(np.dot(xs, np.roll(ys, 1)) - np.dot(ys, np.roll(xs, 1)))


def reviewed_crop_annotations(crops_root, relative_path):
    annotations = []
    for path in sorted((crops_root / relative_path).glob("*.json")):
        crop = json.loads(path.read_text())
        if not crop["reviewed"]:
            continue
        left, top = crop["box"][:2]
        for annotation in crop["annotations"]:
            points = [[x + left, y + top] for x, y in annotation["points"]]
            annotations.append({**annotation, "points": points})
    return annotations


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--annotations", type=Path, default=PROJECT_ROOT / "data" / "annotations")
    parser.add_argument("--crops", type=Path, default=PROJECT_ROOT / "data" / "crops")
    parser.add_argument("--out", type=Path, default=PROJECT_ROOT / "data" / "exports")
    args = parser.parse_args()

    mask_dir = args.out / "masks"
    mask_dir.mkdir(parents=True, exist_ok=True)
    coco = {
        "images": [],
        "annotations": [],
        "categories": [{"id": index + 1, "name": name} for index, name in enumerate(CLASSES)],
    }
    annotation_id = 1

    for json_path in sorted(args.annotations.rglob("*.json")):
        record = json.loads(json_path.read_text())
        if not record["reviewed"]:
            continue
        image_id = len(coco["images"]) + 1
        width, height = record["width"], record["height"]
        coco["images"].append(
            {"id": image_id, "file_name": record["image_path"], "width": width, "height": height}
        )

        mask = np.zeros((height, width), dtype=np.uint8)
        # Draw organoid first so rosettes/infolds on top are not overwritten.
        all_annotations = record["annotations"] + reviewed_crop_annotations(args.crops, record["image_path"])
        ordered = sorted(all_annotations, key=lambda item: CLASSES.index(item["class"]))
        for annotation in ordered:
            points = np.array(annotation["points"])
            rows, columns = rasterize_polygon(points[:, 1], points[:, 0], shape=mask.shape)
            mask[rows, columns] = CLASSES.index(annotation["class"]) + 1
            x_min, y_min = points.min(axis=0)
            x_max, y_max = points.max(axis=0)
            coco["annotations"].append(
                {
                    "id": annotation_id,
                    "image_id": image_id,
                    "category_id": CLASSES.index(annotation["class"]) + 1,
                    "segmentation": [points.flatten().tolist()],
                    "area": float(shoelace_area(points)),
                    "bbox": [float(x_min), float(y_min), float(x_max - x_min), float(y_max - y_min)],
                    "iscrowd": 0,
                }
            )
            annotation_id += 1

        mask_name = record["image_path"].replace("/", "__") + ".png"
        Image.fromarray(mask).save(mask_dir / mask_name)

    (args.out / "coco.json").write_text(json.dumps(coco))
    print(f"{len(coco['images'])} images, {len(coco['annotations'])} annotations -> {args.out}")


if __name__ == "__main__":
    main()
