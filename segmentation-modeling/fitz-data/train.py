"""Train an organoid instance-segmentation U-Net on reviewed annotations.

The network predicts foreground, boundary and distance maps (see instances.py); organoid instances are
recovered from them by watershed. Only images marked reviewed are used; reviewed images with no organoids
are negatives. Images are split into train/validation by group (same sample, different day) to limit
leakage between near-duplicate time-lapse frames.
"""
import argparse
import datetime
import json
import random
import re
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image
from skimage.draw import polygon as rasterize_polygon
from torch.utils.data import DataLoader, Dataset

from instances import (
    OUTPUT_CHANNELS,
    decode_instances,
    encode_targets,
    match_instances,
    relabel_sequentially,
    summarize_matches,
)
from models.unet import ResNetUNet, SmallUNet, count_parameters

PROJECT_ROOT = Path(__file__).resolve().parent
DATA_ROOT = PROJECT_ROOT / "data"
IMAGENET_MEAN = torch.tensor([0.485, 0.456, 0.406]).view(3, 1, 1)
IMAGENET_STD = torch.tensor([0.229, 0.224, 0.225]).view(3, 1, 1)
DISTANCE_LOSS_WEIGHT = 5.0
Image.MAX_IMAGE_PIXELS = None


def load_reviewed_records(annotations_root):
    records = []
    for path in sorted(annotations_root.rglob("*.json")):
        record = json.loads(path.read_text())
        if record["reviewed"]:
            records.append(record)
    return records


def group_name(image_path):
    stem = Path(image_path).stem
    return re.sub(r"_(D|Day)\d+$", "", stem)


def split_by_group(records, validation_fraction, seed):
    groups = sorted({group_name(r["image_path"]) for r in records})
    if len(groups) < 2:
        raise SystemExit(f"Need at least 2 groups of reviewed images to split; found {len(groups)}.")
    random.Random(seed).shuffle(groups)
    validation_count = max(1, round(len(groups) * validation_fraction))
    validation_groups = set(groups[:validation_count])
    train = [r for r in records if group_name(r["image_path"]) not in validation_groups]
    validation = [r for r in records if group_name(r["image_path"]) in validation_groups]
    return train, validation


def render_example(record, images_root, size):
    """Load an image and rasterize its organoid polygons into a label map, both resized to size=(height, width)."""
    image = Image.open(images_root / record["image_path"]).convert("RGB")
    labels = np.zeros((record["height"], record["width"]), dtype=np.int32)
    organoids = [a for a in record["annotations"] if a["class"] == "organoid"]
    for index, annotation in enumerate(organoids, start=1):
        points = np.array(annotation["points"])
        rows, columns = rasterize_polygon(points[:, 1], points[:, 0], shape=labels.shape)
        labels[rows, columns] = index
    height, width = size
    image = image.resize((width, height), Image.BILINEAR)
    labels = np.asarray(Image.fromarray(labels).resize((width, height), Image.NEAREST))
    labels = relabel_sequentially(labels)
    image = torch.from_numpy(np.asarray(image).copy()).permute(2, 0, 1).float() / 255
    targets = torch.from_numpy(encode_targets(labels))
    return image, targets, torch.from_numpy(labels).unsqueeze(0)


class OrganoidDataset(Dataset):
    """Yields (normalized image, targets (3, H, W), instance labels (1, H, W))."""

    def __init__(self, records, images_root, size, augment):
        self.examples = [render_example(r, images_root, size) for r in records]
        self.augment = augment

    def __len__(self):
        return len(self.examples)

    def __getitem__(self, index):
        image, targets, labels = self.examples[index]
        if self.augment:
            if random.random() < 0.5:
                image, targets, labels = image.flip(-1), targets.flip(-1), labels.flip(-1)
            if random.random() < 0.5:
                image, targets, labels = image.flip(-2), targets.flip(-2), labels.flip(-2)
            contrast = random.uniform(0.8, 1.2)
            brightness = random.uniform(-0.1, 0.1)
            image = ((image - 0.5) * contrast + 0.5 + brightness).clamp(0, 1)
        return (image - IMAGENET_MEAN) / IMAGENET_STD, targets, labels


def dice_loss(logits, target):
    probabilities = torch.sigmoid(logits)
    intersection = (probabilities * target).sum(dim=(1, 2, 3))
    total = probabilities.sum(dim=(1, 2, 3)) + target.sum(dim=(1, 2, 3))
    return (1 - (2 * intersection + 1) / (total + 1)).mean()


def loss_function(logits, targets):
    """BCE + Dice on foreground and boundary, weighted MSE on the sigmoid of the distance channel."""
    loss = 0
    for channel in (0, 1):
        channel_logits, channel_target = logits[:, channel : channel + 1], targets[:, channel : channel + 1]
        loss = loss + F.binary_cross_entropy_with_logits(channel_logits, channel_target)
        loss = loss + dice_loss(channel_logits, channel_target)
    distance_error = F.mse_loss(torch.sigmoid(logits[:, 2:3]), targets[:, 2:3])
    return loss + DISTANCE_LOSS_WEIGHT * distance_error


@torch.no_grad()
def evaluate(model, loader, device):
    """Return validation loss, foreground Dice, and instance F1 / AP / mean matched IoU at IoU 0.5."""
    model.eval()
    total_loss, count = 0.0, 0
    intersection, prediction_sum, target_sum = 0.0, 0.0, 0.0
    true_positives = false_positives = false_negatives = 0
    matched_ious = []
    for images, targets, labels in loader:
        logits = model(images.to(device)).float()
        total_loss += loss_function(logits, targets.to(device)).item() * len(images)
        count += len(images)
        predictions = (logits[:, 0] > 0).float().cpu()
        intersection += (predictions * targets[:, 0]).sum().item()
        prediction_sum += predictions.sum().item()
        target_sum += targets[:, 0].sum().item()
        for image_logits, image_labels in zip(logits.cpu().numpy(), labels[:, 0].numpy()):
            tp, fp, fn, ious = match_instances(decode_instances(image_logits), image_labels)
            true_positives, false_positives, false_negatives = (
                true_positives + tp, false_positives + fp, false_negatives + fn,
            )
            matched_ious.extend(ious)
    dice = 2 * intersection / max(prediction_sum + target_sum, 1)
    f1, average_precision, mean_iou = summarize_matches(
        true_positives, false_positives, false_negatives, matched_ious
    )
    return {
        "loss": total_loss / count, "dice": dice, "f1": f1, "ap": average_precision, "match_iou": mean_iou,
    }


def build_model(name, pretrained):
    if name == "small":
        return SmallUNet(num_classes=OUTPUT_CHANNELS)
    return ResNetUNet(num_classes=OUTPUT_CHANNELS, backbone=name, pretrained=pretrained)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", choices=["small", "resnet18", "resnet34", "resnet50"], default="resnet34")
    parser.add_argument("--no-pretrained", action="store_true")
    parser.add_argument("--annotations", type=Path, default=DATA_ROOT / "annotations")
    parser.add_argument("--images", type=Path, default=DATA_ROOT / "images")
    parser.add_argument("--out", type=Path, default=PROJECT_ROOT / "models" / "runs")
    parser.add_argument("--height", type=int, default=384)
    parser.add_argument("--width", type=int, default=512)
    parser.add_argument("--epochs", type=int, default=1000, help="upper limit; training normally stops earlier via --patience")
    parser.add_argument("--patience", type=int, default=30, help="stop after this many epochs without validation F1 improving")
    parser.add_argument("--batch-size", type=int, default=8)
    parser.add_argument("--learning-rate", type=float, default=1e-3)
    parser.add_argument("--weight-decay", type=float, default=1e-4)
    parser.add_argument("--validation-fraction", type=float, default=0.2)
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args()

    random.seed(args.seed)
    torch.manual_seed(args.seed)
    device = "cuda" if torch.cuda.is_available() else "cpu"

    records = load_reviewed_records(args.annotations)
    train_records, validation_records = split_by_group(records, args.validation_fraction, args.seed)
    print(f"{len(train_records)} train / {len(validation_records)} validation images")

    size = (args.height, args.width)
    train_loader = DataLoader(
        OrganoidDataset(train_records, args.images, size, augment=True),
        batch_size=args.batch_size, shuffle=True, drop_last=len(train_records) > args.batch_size,
    )
    validation_loader = DataLoader(
        OrganoidDataset(validation_records, args.images, size, augment=False), batch_size=args.batch_size
    )

    model = build_model(args.model, pretrained=not args.no_pretrained).to(device)
    print(f"{args.model}: {count_parameters(model):,} parameters on {device}")
    optimizer = torch.optim.AdamW(model.parameters(), lr=args.learning_rate, weight_decay=args.weight_decay)
    scheduler = torch.optim.lr_scheduler.ReduceLROnPlateau(
        optimizer, mode="max", factor=0.5, patience=max(1, args.patience // 3)
    )

    args.out.mkdir(parents=True, exist_ok=True)
    start_time = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    checkpoint_path = None
    best_f1 = -1.0
    epochs_without_improvement = 0
    for epoch in range(1, args.epochs + 1):
        model.train()
        epoch_loss = 0.0
        for images, targets, _ in train_loader:
            images, targets = images.to(device), targets.to(device)
            optimizer.zero_grad()
            with torch.autocast(device_type=device, dtype=torch.bfloat16, enabled=device == "cuda"):
                logits = model(images)
            loss = loss_function(logits.float(), targets)
            loss.backward()
            optimizer.step()
            epoch_loss += loss.item() * len(images)

        metrics = evaluate(model, validation_loader, device)
        print(
            f"epoch {epoch:3d}  train_loss {epoch_loss / len(train_loader.dataset):.4f}  "
            f"val_loss {metrics['loss']:.4f}  val_dice {metrics['dice']:.4f}  val_f1 {metrics['f1']:.4f}  "
            f"val_ap {metrics['ap']:.4f}  val_match_iou {metrics['match_iou']:.4f}"
        )
        scheduler.step(metrics["f1"])
        if metrics["f1"] > best_f1:
            best_f1 = metrics["f1"]
            epochs_without_improvement = 0
            if checkpoint_path is not None:
                checkpoint_path.unlink()
            checkpoint_path = args.out / f"{args.model}_{start_time}_epoch{epoch}.pt"
            torch.save(
                {
                    "model": args.model,
                    "state_dict": model.state_dict(),
                    "size": size,
                    "f1": metrics["f1"],
                    "dice": metrics["dice"],
                    "epoch": epoch,
                    "started": start_time,
                },
                checkpoint_path,
            )
        else:
            epochs_without_improvement += 1
            if epochs_without_improvement >= args.patience:
                print(f"no improvement for {args.patience} epochs, stopping")
                break
    print(f"best val f1 {best_f1:.4f} -> {checkpoint_path}")


if __name__ == "__main__":
    main()
