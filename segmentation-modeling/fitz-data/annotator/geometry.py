"""Polygon union and line-split used by the annotator's merge and split tools."""
import uuid

from shapely.geometry import LineString, Polygon
from shapely.ops import nearest_points, split, unary_union

BRIDGE_GAP_PX = 1.0
SIMPLIFY_TOLERANCE_PX = 0.5
CUT_LINE_SIMPLIFY_PX = 2.0
MIN_PIECE_FRACTION = 0.01
MIN_REMAINING_AREA_PX = 4.0
SLIT_WIDTH_PX = 0.1
SLIT_OVERSHOOT_PX = 1.0
# A trimmed mask stays this far from the mask that won, so no pixel centre can fall inside both.
PIXEL_GAP_PX = 0.5
RETRIM_BELOW_PX = 0.25
TRIMMED_SIMPLIFY_PX = 0.1
ORGANOID = "organoid"


class GeometryError(ValueError):
    pass


def to_points(polygon, tolerance=SIMPLIFY_TOLERANCE_PX):
    simplified = polygon.simplify(tolerance) if tolerance else polygon
    if simplified.is_empty or simplified.geom_type != "Polygon":
        simplified = polygon
    return [[x, y] for x, y in simplified.exterior.coords[:-1]]


def union_polygons(polygons_points):
    shapes = [Polygon(points).buffer(0) for points in polygons_points]
    # Closing by 1 px bridges masks that touch along an edge but have a hairline gap.
    merged = unary_union([shape.buffer(BRIDGE_GAP_PX) for shape in shapes]).buffer(-BRIDGE_GAP_PX)
    if merged.geom_type != "Polygon":
        raise GeometryError("The selected masks don't overlap or touch, so they can't be merged.")
    return to_points(merged)


def extend_line_ends(coordinates, length):
    def extension(inner, end):
        dx, dy = end[0] - inner[0], end[1] - inner[1]
        norm = (dx * dx + dy * dy) ** 0.5 or 1.0
        return (end[0] + dx / norm * length, end[1] + dy / norm * length)

    reach = min(3, len(coordinates) - 1)
    start = extension(coordinates[reach], coordinates[0])
    end = extension(coordinates[-1 - reach], coordinates[-1])
    return [start, *coordinates, end]


def split_polygon(polygon_points, line_points):
    polygon = Polygon(polygon_points).buffer(0)
    if len(line_points) < 2:
        raise GeometryError("Trace a line through the mask to split it.")
    line = LineString(line_points).simplify(CUT_LINE_SIMPLIFY_PX)
    if line.geom_type != "LineString" or len(line.coords) < 2:
        raise GeometryError("Trace a longer line to split the mask.")
    min_x, min_y, max_x, max_y = polygon.bounds
    reach = 2 * ((max_x - min_x) ** 2 + (max_y - min_y) ** 2) ** 0.5
    cutter = LineString(extend_line_ends(list(line.coords), reach))

    pieces = [piece for piece in split(polygon, cutter).geoms if piece.geom_type == "Polygon" and piece.area > 0]
    if len(pieces) < 2:
        raise GeometryError("The line doesn't cut through the mask.")

    # A wobbly line can shave off tiny slivers; fold them back into the neighbour they share most boundary with.
    big = [piece for piece in pieces if piece.area >= MIN_PIECE_FRACTION * polygon.area]
    small = [piece for piece in pieces if piece.area < MIN_PIECE_FRACTION * polygon.area]
    if len(big) < 2:
        raise GeometryError("The line doesn't divide the mask into two substantial parts.")
    for sliver in small:
        shared = [sliver.buffer(0.5).intersection(piece).area for piece in big]
        index = shared.index(max(shared))
        big[index] = unary_union([big[index], sliver]).buffer(0)
    return [to_points(piece) for piece in big if piece.geom_type == "Polygon"]


def polygon_parts(geometry):
    if geometry.is_empty:
        return []
    if geometry.geom_type == "Polygon":
        return [geometry]
    return [part for part in getattr(geometry, "geoms", []) if part.geom_type == "Polygon"]


def without_holes(polygon):
    """Annotations can't have holes, so connect each hole to the outside with a hairline slit."""
    for _ in range(len(polygon.interiors)):
        if not polygon.interiors:
            break
        hole = Polygon(polygon.interiors[0])
        start, end = nearest_points(hole, polygon.exterior)
        dx, dy = end.x - start.x, end.y - start.y
        norm = (dx * dx + dy * dy) ** 0.5 or 1.0
        unit = (dx / norm, dy / norm)
        # Overshoot both ends so the slit fully severs the ring instead of just touching it.
        line = LineString([
            (start.x - unit[0] * SLIT_OVERSHOOT_PX, start.y - unit[1] * SLIT_OVERSHOOT_PX),
            (end.x + unit[0] * SLIT_OVERSHOOT_PX, end.y + unit[1] * SLIT_OVERSHOOT_PX),
        ])
        parts = polygon_parts(polygon.difference(line.buffer(SLIT_WIDTH_PX / 2, cap_style="flat")))
        polygon = max(parts, key=lambda part: part.area)
    return polygon


def resolve_organoid_overlaps(annotations):
    """Make organoid masks disjoint. Later annotations in the list win over earlier ones.

    Rosettes and infolds are left alone: they are meant to sit inside an organoid.
    """
    organoid_indices = [i for i, annotation in enumerate(annotations) if annotation["class"] == ORGANOID]
    claimed = None
    replacement = {}
    for index in reversed(organoid_indices):
        annotation = annotations[index]
        shape = Polygon(annotation["points"]).buffer(0)
        too_close = claimed is not None and shape.distance(claimed) < RETRIM_BELOW_PX
        if too_close:
            remaining = shape.difference(claimed.buffer(PIXEL_GAP_PX))
            parts = []
            for part in polygon_parts(remaining):
                if part.area < MIN_REMAINING_AREA_PX:
                    continue
                has_hole = bool(part.interiors)
                part = without_holes(part)
                parts.append(to_points(part, tolerance=None if has_hole else TRIMMED_SIMPLIFY_PX))
            replacement[index] = parts
        claimed = shape if claimed is None else claimed.union(shape)

    resolved = []
    for index, annotation in enumerate(annotations):
        if index not in replacement:
            resolved.append(annotation)
            continue
        for part_number, points in enumerate(replacement[index]):
            part_id = annotation["id"] if part_number == 0 else str(uuid.uuid4())
            resolved.append({**annotation, "id": part_id, "points": points})
    return resolved
