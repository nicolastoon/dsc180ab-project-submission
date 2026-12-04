"""Import a Label Studio COCO export into this project's annotation format.

Copies images to images/<dataset>/ and writes annotations/<dataset>/<image>.json with reviewed=true.
Only the categories listed in --class-map are imported (as the mapped project class); others are dropped
and left unlabelled. Images with no annotations at all in the export are skipped.
"""
import argparse
import json
import shutil
import uuid
from pathlib import Path

from PIL import Image

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path, help="Folder with result.json and images/")
    parser.add_argument("--dataset", required=True, help="Name for the new images/ and annotations/ subfolder")
    parser.add_argument("--class-map", nargs="+", default=["Intact=organoid"], metavar="CATEGORY=CLASS")
    args = parser.parse_args()

    class_map = dict(pair.split("=") for pair in args.class_map)
    coco = json.loads((args.source / "result.json").read_text())
    category_names = {category["id"]: category["name"] for category in coco["categories"]}

    polygons_by_image = {}
    for annotation in coco["annotations"]:
        polygons_by_image.setdefault(annotation["image_id"], []).append(annotation)

    image_dir = PROJECT_ROOT / "data" / "images" / args.dataset
    annotation_dir = PROJECT_ROOT / "data" / "annotations" / args.dataset
    image_dir.mkdir(parents=True, exist_ok=True)
    annotation_dir.mkdir(parents=True, exist_ok=True)

    imported_images, imported_annotations, skipped_empty = 0, 0, 0
    for image_entry in coco["images"]:
        source_annotations = polygons_by_image.get(image_entry["id"], [])
        if not source_annotations:
            skipped_empty += 1
            continue
        file_name = Path(image_entry["file_name"]).name
        source_path = args.source / "images" / file_name
        width, height = Image.open(source_path).size  # the export's width/height can be null
        shutil.copy2(source_path, image_dir / file_name)

        annotations = []
        for annotation in source_annotations:
            project_class = class_map.get(category_names[annotation["category_id"]])
            if project_class is None:
                continue
            for flat in annotation["segmentation"]:
                points = [[x, y] for x, y in zip(flat[0::2], flat[1::2])]
                annotations.append({"id": str(uuid.uuid4()), "class": project_class, "points": points})
        record = {
            "image_path": f"{args.dataset}/{file_name}",
            "width": width,
            "height": height,
            "reviewed": True,
            "annotations": annotations,
        }
        (annotation_dir / f"{file_name}.json").write_text(json.dumps(record))
        imported_images += 1
        imported_annotations += len(annotations)
    print(f"{imported_images} images, {imported_annotations} annotations imported; {skipped_empty} empty images skipped")


if __name__ == "__main__":
    main()
