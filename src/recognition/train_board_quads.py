"""Fit and export the tabletop quadrilateral detector for the browser replay."""

import argparse
from collections import Counter
import json
from pathlib import Path
from time import perf_counter

import cv2
import numpy as np
import torch
from torch import nn
from torch.nn import functional as F

from board_quad_scenes import PROFILES, SPLIT_SEEDS, art_manifest, render, split_art


WIDTH, HEIGHT = 384, 288
STRIDE = 4
CORNER_SCALE = 48
TRAINING_VISIBILITY = .10
SEED = 9801


def convolution(source, target, stride=1):
    return nn.Sequential(nn.Conv2d(source, target, 3, stride, 1, bias=False),
                         nn.BatchNorm2d(target), nn.ReLU(inplace=True))


class QuadDetector(nn.Module):
    """Small feature pyramid with a shared instance, quad and visibility head."""

    def __init__(self):
        super().__init__()
        self.fine = nn.Sequential(convolution(3, 12, 2), convolution(12, 24, 2), convolution(24, 24))
        self.mid = nn.Sequential(convolution(24, 32, 2), convolution(32, 32), convolution(32, 32))
        self.deep = nn.Sequential(convolution(32, 48, 2), convolution(48, 48),
                                  convolution(48, 48), convolution(48, 48))
        self.mid_lateral = nn.Conv2d(32, 24, 1)
        self.deep_lateral = nn.Conv2d(48, 24, 1)
        self.head = nn.Sequential(convolution(24, 24), convolution(24, 24), nn.Conv2d(24, 17, 1))
        with torch.no_grad():
            self.head[-1].bias[0] = -3.1

    def forward(self, x):
        fine = self.fine(x)
        mid = self.mid(fine)
        deep = self.deep(mid)
        middle = self.mid_lateral(mid) + F.interpolate(self.deep_lateral(deep), scale_factor=2, mode="nearest")
        return self.head(fine + F.interpolate(middle, scale_factor=2, mode="nearest"))


def encode(labels, shape):
    width, height = shape
    rows, cols = height // STRIDE, width // STRIDE
    heatmap = np.zeros((rows, cols), np.float32)
    entries = []
    for label in sorted(labels, key=lambda item: -item["visibility"]):
        if label["visibility"] < TRAINING_VISIBILITY:
            continue
        x, y, w, h = label["visible_bounds"]
        if min(w, h) < 3:
            continue
        quad = np.float32(label["quad"])
        cx, cy = label["visible_center"] if label["visibility"] < .83 else quad.mean(axis=0)
        gx, gy = min(cols - 1, max(0, int(cx / STRIDE))), min(rows - 1, max(0, int(cy / STRIDE)))
        # Adjacent free cells preserve small offsets when the centers of fanned cards collide.
        options = ((0, 0), (0, -1), (0, 1), (-1, 0), (1, 0), (-1, -1), (1, 1), (1, -1), (-1, 1))
        available = [(gy + dy, gx + dx) for dy, dx in options
                     if 0 <= gy + dy < rows and 0 <= gx + dx < cols and heatmap[gy + dy, gx + dx] < 1]
        if not available:
            continue
        gy, gx = available[0]
        radius = int(np.clip(round(min(w, h) / STRIDE * .22), 1, 4))
        left, right = max(0, gx - radius), min(cols, gx + radius + 1)
        top, bottom = max(0, gy - radius), min(rows, gy + radius + 1)
        dist = (np.arange(left, right) - gx) ** 2 + (np.arange(top, bottom)[:, None] - gy) ** 2
        patch = heatmap[top:bottom, left:right]
        np.maximum(patch, np.exp(-dist / (2 * (radius / 1.65) ** 2)), out=patch)
        origin = np.float32([(gx + .5) * STRIDE, (gy + .5) * STRIDE])
        entries.append((gy, gx, (quad - origin) / CORNER_SCALE, label["corner_visibility"],
                        (np.float32([x, y, x+w, y+h]) - np.tile(origin, 2)) / CORNER_SCALE))
    return heatmap, entries


def dataset(cards, count, split, independent, black_targets=False, corner_focus=False):
    frames, heatmaps, targets = [], [], []
    black = [card for card in cards if card.border == "black"]
    for i in range(count):
        profile = PROFILES[i % len(PROFILES)]
        pool = black if corner_focus and split == "train" and i % 3 != 2 else cards
        frame, labels = render(pool, SPLIT_SEEDS[split] + i, profile, (WIDTH, HEIGHT), independent=independent)
        if black_targets:
            labels = [label for label in labels if label["border"] == "black"]
        # Hard negatives reuse the board texture but leave the table empty.
        if split == "train" and i % 19 == 18:
            frame = cv2.resize(frame[:35], (WIDTH, HEIGHT), interpolation=cv2.INTER_LINEAR)
            labels = []
        heatmap, entries = encode(labels, (WIDTH, HEIGHT))
        frames.append(frame[..., ::-1].transpose(2, 0, 1))
        heatmaps.append(heatmap)
        targets.append(entries)
    return torch.from_numpy(np.stack(frames)), torch.from_numpy(np.stack(heatmaps)), targets


def loss(output, heatmap, targets, corner_focus=False):
    logits = output[:, 0]
    probability = logits.sigmoid()
    positive = heatmap.eq(1)
    total = positive.sum().clamp(min=1)
    positives = -F.logsigmoid(logits) * (1 - probability).square() * positive
    negatives = -F.logsigmoid(-logits) * probability.square() * (1 - heatmap).pow(4)
    detection = (positives.sum() + negatives.sum()) / total
    rows = [(i, *target) for i, group in enumerate(targets) for target in group]
    if not rows:
        return detection
    batch, y, x, quads, visibility, visible_boxes = zip(*rows, strict=True)
    prediction = output[batch, 1:, y, x]
    corners = torch.from_numpy(np.stack(quads)).to(output.device)
    visible = torch.tensor(visibility, device=output.device, dtype=output.dtype)
    boxes = torch.from_numpy(np.stack(visible_boxes)).to(output.device)
    # Cyclic matching removes the discontinuity as a rotated card crosses the top corner.
    alternatives = torch.stack([corners.roll(i, dims=1) for i in range(4)], dim=1)
    vis_options = torch.stack([visible.roll(i, dims=1) for i in range(4)], dim=1)
    point_error = F.smooth_l1_loss(prediction[:, None, :8].reshape(-1, 1, 4, 2).expand_as(alternatives),
                                  alternatives, beta=.10, reduction="none").mean(dim=3)
    quad_error = point_error.mean(dim=2)
    if corner_focus:
        quad_error = quad_error + .35*point_error.amax(dim=2) + .35*(point_error*(1-vis_options)).mean(dim=2)
    closest = quad_error.argmin(dim=1)
    vis_error = F.binary_cross_entropy_with_logits(prediction[:, 8:12], vis_options[
        torch.arange(len(rows), device=output.device), closest])
    region_error = F.smooth_l1_loss(prediction[:, 12:16], boxes, beta=.10)
    return detection + 8 * quad_error.min(dim=1).values.mean() + .55 * vis_error + 2 * region_error


def epoch(model, data, batch_size, optimizer=None, corner_focus=False):
    images, heatmaps, targets = data
    indices = torch.randperm(len(images)) if optimizer else torch.arange(len(images))
    sum_loss = 0.
    model.train(optimizer is not None)
    for index in indices.split(batch_size):
        frames = images[index].to(dtype=torch.float32).div_(255)
        heatmap = heatmaps[index]
        entries = [targets[int(i)] for i in index]
        with torch.set_grad_enabled(optimizer is not None):
            value = loss(model(frames), heatmap, entries, corner_focus)
            if optimizer:
                optimizer.zero_grad(set_to_none=True)
                value.backward()
                nn.utils.clip_grad_norm_(model.parameters(), 10.)
                optimizer.step()
        sum_loss += value.item() * len(index)
    return sum_loss / len(images)


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True, help="Checkout holding the local Scryfall cache")
    parser.add_argument("--extra-art", type=Path, help="Optional additional cache from supplement_art")
    parser.add_argument("--corpus-manifest", type=Path, help="Use the locally indexed corner artwork corpus")
    parser.add_argument("--border-policy", choices=("black","mixed"), default="mixed")
    parser.add_argument("--black-targets", action="store_true", help="Train black borders as positives and other prints as negatives")
    parser.add_argument("--corner-focus", action="store_true", help="Emphasize worst and hidden corners on mostly black-only scenes")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--variant", choices=("shared", "independent"), required=True)
    parser.add_argument("--train-scenes", type=int, default=672)
    parser.add_argument("--dev-scenes", type=int, default=70)
    parser.add_argument("--epochs", type=int, default=18)
    parser.add_argument("--batch-size", type=int, default=12)
    parser.add_argument("--threads", type=int, default=4)
    args = parser.parse_args()
    if min(args.train_scenes, args.dev_scenes, args.epochs, args.batch_size, args.threads) <= 0:
        parser.error("All training sizes and counts must be positive")
    if args.black_targets and (not args.corpus_manifest or args.border_policy != "mixed"):
        parser.error("--black-targets requires a mixed corpus manifest so other borders can serve as negatives")
    if args.corner_focus and not args.black_targets:
        parser.error("--corner-focus requires --black-targets")

    torch.manual_seed(SEED)
    torch.set_num_threads(args.threads)
    torch.set_num_interop_threads(1)
    cv2.setNumThreads(1)
    output = args.out.resolve()
    output.mkdir(parents=True, exist_ok=True)
    source = args.source.resolve()
    if args.corpus_manifest:
        from prepare_corner_artwork import training_manifest
        parts = training_manifest(args.corpus_manifest, args.border_policy)
    else:
        if args.border_policy != "mixed":
            parser.error("--border-policy black requires --corpus-manifest")
        parts = split_art(source, args.extra_art.resolve() if args.extra_art else None)
    # Select both checkpoints on the same development distribution.
    train = dataset(parts["train"], args.train_scenes, "train", args.variant == "independent",
                    args.black_targets, args.corner_focus)
    dev = dataset(parts["dev"], args.dev_scenes, "dev", False, args.black_targets)
    write_json(output / "artwork.json", art_manifest(parts, source))
    model = QuadDetector()
    optimizer = torch.optim.AdamW(model.parameters(), lr=.0015, weight_decay=.0005)
    schedule = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, args.epochs, eta_min=.00015)
    metadata = {
        "variant": args.variant, "border_policy": args.border_policy, "black_targets": args.black_targets,
        "corner_focus": args.corner_focus,
        "model_seed": SEED, "scene_seeds": SPLIT_SEEDS,
        "input": [WIDTH, HEIGHT], "stride": STRIDE, "corner_scale": CORNER_SCALE,
        "training_visibility": TRAINING_VISIBILITY, "torch": str(torch.__version__),
        "train_scenes": args.train_scenes, "dev_scenes": args.dev_scenes,
        "batch_size": args.batch_size, "threads": args.threads,
        "artwork_counts": {part: dict(Counter(card.kind for card in cards)) for part, cards in parts.items()},
        "parameters": sum(weight.numel() for weight in model.parameters()), "history": [],
    }
    best = float("inf")
    for step in range(args.epochs):
        start = perf_counter()
        train_loss = epoch(model, train, args.batch_size, optimizer, args.corner_focus)
        dev_loss = epoch(model, dev, args.batch_size, corner_focus=args.corner_focus)
        schedule.step()
        row = {"epoch": step + 1, "train_loss": train_loss, "dev_loss": dev_loss,
               "seconds": perf_counter() - start}
        metadata["history"].append(row)
        if dev_loss < best:
            best = dev_loss
            metadata["selected_epoch"] = step + 1
            torch.save(model.state_dict(), output / "weights.pt")
        write_json(output / "training.json", metadata)
        print(f"{args.variant} epoch {step+1:02d} train {train_loss:.4f} dev {dev_loss:.4f} "
              f"seconds {row['seconds']:.1f}", flush=True)

    model.load_state_dict(torch.load(output / "weights.pt", map_location="cpu", weights_only=True))
    model.eval()
    model_file = output / "board-quads.onnx"
    with torch.no_grad():
        torch.onnx.export(model, torch.zeros(1, 3, HEIGHT, WIDTH), model_file, opset_version=13,
                          input_names=["pixels"], output_names=["predictions"], dynamo=False)
    metadata["onnx_bytes"] = model_file.stat().st_size
    write_json(output / "training.json", metadata)


if __name__ == "__main__":
    main()
