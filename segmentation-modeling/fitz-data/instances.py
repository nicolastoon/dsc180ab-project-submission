"""Instance-segmentation targets, decoding and metrics for the three-channel U-Nets.

The networks predict three maps per image (logits, in this order):
  0. foreground: pixel belongs to any organoid
  1. boundary: pixel lies on the edge of an organoid (the cue that separates touching organoids)
  2. distance: distance to the organoid's edge, normalized to 1 at its center, per organoid
Instances are recovered by seeding a watershed at the high-distance, non-boundary interior of each organoid.
"""
import numpy as np
from scipy import ndimage
from skimage.measure import label as connected_components
from skimage.segmentation import find_boundaries, watershed

OUTPUT_CHANNELS = 3


def sigmoid(values):
    return 1 / (1 + np.exp(-values))


def relabel_sequentially(labels, min_area=1):
    """Drop labels smaller than min_area and renumber the rest as 1..n."""
    areas = np.bincount(labels.ravel())
    keep = areas >= min_area
    keep[0] = False
    new_ids = np.cumsum(keep) * keep
    return new_ids[labels].astype(np.int32)


def encode_targets(labels):
    """Turn a label map (H, W; 0 = background, disjoint instances) into float32 targets (3, H, W)."""
    foreground = labels > 0
    boundary = find_boundaries(labels, mode="thick") & foreground
    distance = np.zeros(labels.shape, dtype=np.float32)
    for index, region in enumerate(ndimage.find_objects(labels), start=1):
        if region is None:
            continue
        inside = labels[region] == index
        edge_distance = ndimage.distance_transform_edt(np.pad(inside, 1))[1:-1, 1:-1]
        distance[region][inside] = edge_distance[inside] / edge_distance.max()
    return np.stack([foreground, boundary, distance]).astype(np.float32)


def decode_instances(logits, seed_threshold=0.4, min_seed_area=8, min_area=30):
    """Turn network logits (3, H, W) into a label map (H, W) with instances numbered 1..n."""
    foreground = sigmoid(logits[0]) > 0.5
    boundary = sigmoid(logits[1])
    distance = sigmoid(logits[2])
    seeds = connected_components(foreground & (boundary < 0.5) & (distance > seed_threshold))
    seeds = relabel_sequentially(seeds, min_seed_area)
    instances = watershed(-distance, seeds, mask=foreground)
    return relabel_sequentially(instances, min_area)


def match_instances(predicted, truth, iou_threshold=0.5):
    """Count matches between two sequentially numbered label maps.

    Returns (true_positives, false_positives, false_negatives, matched_ious). Instances are disjoint,
    so an IoU above 0.5 identifies at most one partner on each side.
    """
    predicted_count, truth_count = int(predicted.max()), int(truth.max())
    overlap = np.bincount(
        truth.ravel().astype(np.int64) * (predicted_count + 1) + predicted.ravel(),
        minlength=(truth_count + 1) * (predicted_count + 1),
    ).reshape(truth_count + 1, predicted_count + 1)
    union = overlap.sum(axis=1)[:, None] + overlap.sum(axis=0)[None, :] - overlap
    iou = (overlap / np.maximum(union, 1))[1:, 1:]
    matched = iou > iou_threshold
    true_positives = int(matched.sum())
    return true_positives, predicted_count - true_positives, truth_count - true_positives, iou[matched]


def summarize_matches(true_positives, false_positives, false_negatives, matched_ious):
    """F1, average precision (TP / (TP + FP + FN), as in Cellpose and StarDist) and mean matched IoU."""
    f1 = 2 * true_positives / max(2 * true_positives + false_positives + false_negatives, 1)
    average_precision = true_positives / max(true_positives + false_positives + false_negatives, 1)
    mean_iou = float(np.mean(matched_ious)) if len(matched_ious) else 0.0
    return f1, average_precision, mean_iou
