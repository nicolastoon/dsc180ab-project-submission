import json
import os
import tempfile
from io import BytesIO
from pathlib import Path

from flask import Flask, abort, jsonify, render_template, request, send_file
from PIL import Image

import crops
import geometry

PROJECT_ROOT = Path(__file__).resolve().parent.parent
IMAGES_ROOT = PROJECT_ROOT / "data" / "images"
ANNOTATIONS_ROOT = PROJECT_ROOT / "data" / "annotations"
CROPS_ROOT = PROJECT_ROOT / "data" / "crops"
IMAGE_SUFFIXES = {".png", ".tif", ".tiff"}
CLASSES = ["organoid", "rosette", "infold"]

app = Flask(__name__)


@app.after_request
def revalidate_static_files(response):
    # Without this, browsers can keep running a stale annotator.js after it is edited.
    if request.path.startswith("/static/") or request.path == "/":
        response.headers["Cache-Control"] = "no-cache"
    return response


def resolve_image(relative_path):
    path = (IMAGES_ROOT / relative_path).resolve()
    inside_images = path.is_relative_to(IMAGES_ROOT.resolve())
    if not (inside_images and path.suffix.lower() in IMAGE_SUFFIXES and path.is_file()):
        abort(404)
    return path


def annotation_file(relative_path):
    return ANNOTATIONS_ROOT / (relative_path + ".json")


def read_annotations(relative_path):
    path = annotation_file(relative_path)
    if not path.is_file():
        return {"reviewed": False, "annotations": []}
    return json.loads(path.read_text())


def validate_annotations(annotations, width, height):
    cleaned = []
    for annotation in annotations:
        if annotation.get("class") not in CLASSES:
            abort(400, "unknown class")
        points = annotation.get("points")
        if not isinstance(points, list) or len(points) < 3:
            abort(400, "polygon needs at least 3 points")
        clamped = []
        for point in points:
            x, y = float(point[0]), float(point[1])
            clamped.append([min(max(x, 0.0), width), min(max(y, 0.0), height)])
        cleaned.append(
            {"id": str(annotation["id"]), "class": annotation["class"], "points": clamped}
        )
    return cleaned


def write_json_atomically(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temp_name = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    with os.fdopen(handle, "w") as temp_file:
        json.dump(data, temp_file)
    os.replace(temp_name, path)


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/images")
def list_images():
    images = []
    for path in sorted(IMAGES_ROOT.rglob("*")):
        if path.suffix.lower() not in IMAGE_SUFFIXES:
            continue
        relative_path = path.relative_to(IMAGES_ROOT).as_posix()
        saved = read_annotations(relative_path)
        images.append(
            {
                "path": relative_path,
                "annotation_count": len(saved["annotations"]),
                "reviewed": saved["reviewed"],
            }
        )
    return jsonify({"classes": CLASSES, "images": images})


@app.route("/image/<path:relative_path>")
def serve_image(relative_path):
    path = resolve_image(relative_path)
    buffer = BytesIO()
    with Image.open(path) as image:
        image.convert("RGB").save(buffer, format="PNG")
    buffer.seek(0)
    return send_file(buffer, mimetype="image/png", max_age=3600)


@app.route("/api/annotations/<path:relative_path>", methods=["GET", "PUT"])
def annotations(relative_path):
    path = resolve_image(relative_path)
    if request.method == "GET":
        return jsonify(read_annotations(relative_path))

    body = request.get_json(force=True)
    with Image.open(path) as image:
        width, height = image.size
    record = {
        "image_path": relative_path,
        "width": width,
        "height": height,
        "reviewed": bool(body.get("reviewed")),
        "annotations": geometry.resolve_organoid_overlaps(
            validate_annotations(body.get("annotations", []), width, height)
        ),
    }
    write_json_atomically(annotation_file(relative_path), record)
    return jsonify({"annotation_count": len(record["annotations"])})


def load_crop_record(relative_path, crop_id):
    if not crops.CROP_ID_PATTERN.match(crop_id):
        abort(404)
    saved = crops.read_json(crops.crop_file(CROPS_ROOT, relative_path, crop_id))
    image_record = read_annotations(relative_path)
    if saved is None:
        saved = crops.derive_record(image_record, crop_id) if image_record["annotations"] else None
    if saved is None:
        abort(404)
    return saved, image_record


@app.route("/api/crops")
def list_crops():
    return jsonify({"classes": crops.CROP_CLASSES, "crops": crops.list_crops(ANNOTATIONS_ROOT, CROPS_ROOT)})


@app.route("/crop-image/<path:relative_path>")
def serve_crop_image(relative_path):
    path = resolve_image(relative_path)
    try:
        left, top, right, bottom = (int(value) for value in request.args["box"].split(","))
    except (KeyError, ValueError):
        abort(400, "box must be left,top,right,bottom")
    with Image.open(path) as image:
        width, height = image.size
        if not (0 <= left < right <= width and 0 <= top < bottom <= height):
            abort(400, "box is outside the image")
        cropped = image.convert("RGB").crop((left, top, right, bottom))
    buffer = BytesIO()
    cropped.save(buffer, format="PNG")
    buffer.seek(0)
    return send_file(buffer, mimetype="image/png", max_age=3600)


@app.route("/api/crop/<crop_id>/<path:relative_path>", methods=["GET", "PUT"])
def crop_annotations(crop_id, relative_path):
    resolve_image(relative_path)
    record, image_record = load_crop_record(relative_path, crop_id)
    if request.method == "GET":
        return jsonify({**record, "outline_changed": crops.outline_changed(record, image_record)})

    body = request.get_json(force=True)
    left, top, right, bottom = record["box"]
    cleaned = validate_annotations(body.get("annotations", []), right - left, bottom - top)
    if any(annotation["class"] not in crops.CROP_CLASSES for annotation in cleaned):
        abort(400, "crops only hold rosettes and infolds")
    record = {**record, "reviewed": bool(body.get("reviewed")), "annotations": cleaned}
    write_json_atomically(crops.crop_file(CROPS_ROOT, relative_path, crop_id), record)
    return jsonify({"annotation_count": len(cleaned)})


@app.route("/api/geometry/resolve", methods=["POST"])
def resolve_overlaps():
    annotations = request.get_json(force=True).get("annotations", [])
    return jsonify({"annotations": geometry.resolve_organoid_overlaps(annotations)})


@app.route("/api/geometry/union", methods=["POST"])
def union_masks():
    polygons = request.get_json(force=True).get("polygons", [])
    if len(polygons) < 2:
        abort(400, "select at least two masks to merge")
    try:
        return jsonify({"polygon": geometry.union_polygons(polygons)})
    except geometry.GeometryError as error:
        return jsonify({"error": str(error)}), 400


@app.route("/api/geometry/split", methods=["POST"])
def split_mask():
    body = request.get_json(force=True)
    try:
        return jsonify({"polygons": geometry.split_polygon(body["polygon"], body["line"])})
    except geometry.GeometryError as error:
        return jsonify({"error": str(error)}), 400


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=False)
