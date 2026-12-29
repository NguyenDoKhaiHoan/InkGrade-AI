"""Train or evaluate an experimental MobileNetV3 option-state classifier."""
import argparse
from collections import Counter
from functools import lru_cache
import json
from pathlib import Path
from time import perf_counter

import cv2
import numpy as np
import torch
from torch import nn
from torch.utils.data import DataLoader, Dataset
from torchvision.models import mobilenet_v3_small

from ink_annotator.imaging import read_image
from ink_annotator.mark_dataset import file_in, load, save, validate_v2


STATES = ("selected", "unselected", "crossed_out", "ambiguous")


def option_state(q, label):
    for state, key in (("ambiguous", "ambiguous_options"), ("crossed_out", "canceled_options"),
                       ("selected", "selected_options")):
        if label in q.get(key, []):
            return state
    return "unselected"


def crop_bounds(option, width, height):
    x, y, r, b = option["bbox"]
    label = option["label_bbox"]
    unit = max(5, label[3]-label[1])
    return max(0, x-unit), max(0, y-unit//2), min(width, r+unit//2), min(height, b+unit//2)


def pixels(image, box, size):
    x, y, r, b = box
    crop = image[y:b, x:r]
    h, w = crop.shape[:2]
    scale = min(size/w, size/h)
    resized = cv2.resize(crop, (max(1, round(w*scale)), max(1, round(h*scale))), interpolation=cv2.INTER_LINEAR)
    canvas = np.full((size, size, 3), 248, dtype=np.uint8)
    top, left = (size-resized.shape[0])//2, (size-resized.shape[1])//2
    canvas[top:top+resized.shape[0], left:left+resized.shape[1]] = resized[:, :, ::-1]
    return torch.from_numpy(canvas.transpose(2, 0, 1).copy()).float().div_(127.5).sub_(1.)


class Options(Dataset):
    def __init__(self, manifest, root, split, size, cap):
        self.size = size
        self.rows, self.keys = [], []
        for page in manifest["pages"]:
            if page["split"] != split:
                continue
            source = file_in(root, page["image"])
            for q in page["questions"]:
                for option in q["options"]:
                    state = STATES.index(option_state(q, option["label"]))
                    box = crop_bounds(option, page["width"], page["height"])
                    self.rows.append((source, box, state))
                    self.keys.append((page["id"], q["question_id"], option["label"],
                                      q["answer_state"], tuple(q["selected_options"])))
        if cap:
            rng = np.random.default_rng(42)
            selected = []
            for state in range(len(STATES)):
                items = [i for i, row in enumerate(self.rows) if row[2] == state]
                selected.extend(rng.permutation(items)[:cap//len(STATES)])
            self.rows = [self.rows[i] for i in selected]
            self.keys = [self.keys[i] for i in selected]
        if not self.rows:
            raise ValueError(f"No eligible options in split {split}")

    @staticmethod
    @lru_cache(maxsize=18)
    def image(path):
        return read_image(path)[0]

    def __len__(self):
        return len(self.rows)

    def __getitem__(self, index):
        source, box, target = self.rows[index]
        return pixels(self.image(source), box, self.size), target


def metrics(matrix):
    class_metrics = {}
    for i, name in enumerate(STATES):
        true = int(matrix[i].sum())
        predicted = int(matrix[:, i].sum())
        tp = int(matrix[i, i])
        class_metrics[name] = {"support": true, "predicted": predicted, "tp": tp,
                               "f1": 2*tp/(true+predicted) if true+predicted else None}
    present = [item["f1"] for item in class_metrics.values() if item["support"]]
    return {"count": int(matrix.sum()), "correct": int(np.trace(matrix)), "macro_f1": sum(present)/len(present),
            "confusion_true_pred": matrix.tolist(), "classes": class_metrics}


def validate(model, loader, device, *, collect_answers=False):
    model.eval()
    matrix = np.zeros((4, 4), dtype=np.int64)
    started = perf_counter()
    records = []
    with torch.inference_mode():
        for inputs, labels in loader:
            probs = model(inputs.to(device)).softmax(dim=1)
            confidence, ids = probs.max(dim=1)
            output = ids.cpu().numpy()
            np.add.at(matrix, (labels.numpy(), output), 1)
            if collect_answers:
                records.extend(zip(output.tolist(), confidence.cpu().tolist(), strict=True))
    report = {**metrics(matrix), "elapsed_ms": 1000*(perf_counter()-started)}
    if collect_answers:
        groups = {}
        for (page, qid, label, expected, choices), (state, conf) in zip(loader.dataset.keys, records, strict=True):
            group = groups.setdefault((page, qid), {"expected_state": expected, "expected_options": list(choices),
                                                   "options": {}})
            group["options"][label] = {"state": STATES[state], "confidence": conf}
        rows = []
        for (page, qid), group in groups.items():
            options = group["options"]
            if set(options) != set("ABCD"):
                continue
            selected = sorted(label for label, option in options.items()
                              if option["state"] == "selected" and option["confidence"] >= .55)
            if any(option["state"] == "ambiguous" and option["confidence"] >= .55 for option in options.values()):
                status, selected = "ambiguous", []
            elif selected:
                status = "answered" if len(selected) == 1 else "multiple_selected"
            else:
                status = "unknown"
            rows.append({"page_id": page, "question_id": qid, **group, "status": status, "selected_options": selected,
                         "correct": status == group["expected_state"] and selected == group["expected_options"],
                         "requires_review": True})
        correct = sum(item["correct"] for item in rows)
        report.update(answer_scope="provided_option_boxes_not_OCR_end_to_end", answer_correct=correct,
                      answer_questions=len(rows), answer_accuracy=correct/len(rows) if rows else None,
                      automatic_acceptance_coverage=0. if rows else None, answers=rows)
    return report


def run(args):
    torch.manual_seed(42)
    torch.set_num_threads(3)
    torch.use_deterministic_algorithms(True, warn_only=True)
    manifest = load(args.manifest)
    root = args.manifest.parent
    gate = validate_v2(manifest, root)
    if gate["status"] != "passed":
        raise ValueError("Quality gate blocked option training: " + "; ".join(gate["errors"][:10]))
    device = torch.device(args.device)
    if device.type == "cuda" and not torch.cuda.is_available():
        raise ValueError("Requested CUDA is unavailable")
    if device.type == "cpu" and not args.cap and args.checkpoint is None:
        raise ValueError("Use a bounded --cap for CPU smoke training")
    batch = args.batch or (min(128, max(16, int(torch.cuda.mem_get_info(device)[0]/1024**3)*4))
                           if device.type == "cuda" else 24)
    amp = device.type == "cuda"
    args.output.mkdir(parents=True, exist_ok=False)
    model = mobilenet_v3_small(weights=None, num_classes=len(STATES)).to(device)
    if amp:
        torch.cuda.reset_peak_memory_stats(device)
    if args.checkpoint:
        state = torch.load(args.checkpoint, map_location=device, weights_only=True)
        model.load_state_dict(state["weights"])
        loader = DataLoader(Options(manifest, root, args.split, state["resolution"], args.cap), batch_size=batch)
        result = validate(model, loader, device, collect_answers=True)
        save(args.output/"metrics.json", {**result, "split": args.split, "cap": args.cap,
                                          "peak_vram_bytes": torch.cuda.max_memory_allocated(device) if amp else None})
        return
    train = Options(manifest, root, "train", args.resolution, args.cap)
    val = Options(manifest, root, "val", args.resolution, args.cap)
    if len(train) < 2:
        raise ValueError("Insufficient training crops")
    counts = Counter(row[2] for row in train.rows)
    weights = torch.tensor([1/max(1, counts[i]) for i in range(4)], dtype=torch.float32, device=device)
    loss_fn = nn.CrossEntropyLoss(weight=weights/weights.mean())
    train_loader = DataLoader(train, batch_size=batch, shuffle=True, drop_last=len(train) % batch == 1)
    val_loader = DataLoader(val, batch_size=batch)
    optimizer = torch.optim.AdamW(model.parameters(), lr=.001)
    scaler = torch.amp.GradScaler("cuda", enabled=amp)
    config = {"profile": "experimental_pen_marks", "model": "MobileNetV3-Small", "resolution": args.resolution,
              "seed": 42, "epochs": args.epochs, "patience": 15, "device": str(device), "batch": batch, "amp": amp,
              "train_crops": len(train), "val_crops": len(val), "cap": args.cap, "horizontal_flip": False}
    save(args.output/"configuration.json", config)
    best, best_epoch = -1., 0
    history = []
    for epoch in range(1, args.epochs+1):
        model.train()
        loss_sum = 0.
        seen = 0
        for inputs, target in train_loader:
            optimizer.zero_grad(set_to_none=True)
            with torch.autocast(device.type, enabled=amp):
                loss = loss_fn(model(inputs.to(device)), target.to(device))
            scaler.scale(loss).backward()
            scaler.step(optimizer)
            scaler.update()
            loss_sum += float(loss.detach())*len(target)
            seen += len(target)
        result = validate(model, val_loader, device)
        history.append({"epoch": epoch, "train_loss": loss_sum/seen, "validation": result})
        print(epoch, loss_sum/seen, result["macro_f1"], flush=True)
        if result["macro_f1"] > best:
            best, best_epoch = result["macro_f1"], epoch
            torch.save({"weights": model.state_dict(), "resolution": args.resolution, "classes": STATES},
                       args.output/"best.pt")
        if epoch-best_epoch >= 15:
            break
    save(args.output/"metrics.json", {"history": history, "best_epoch": best_epoch,
                                      "peak_vram_bytes": torch.cuda.max_memory_allocated(device) if amp else None})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--device", default="cuda:0")
    parser.add_argument("--batch", type=int, default=0)
    parser.add_argument("--epochs", type=int, default=100)
    parser.add_argument("--resolution", type=int, choices=(96, 128, 160), default=128)
    parser.add_argument("--cap", type=int, default=0)
    parser.add_argument("--checkpoint", type=Path)
    parser.add_argument("--split", choices=("val", "test"), default="test")
    args = parser.parse_args()
    if not 1 <= args.epochs <= 100 or args.batch < 0 or (args.cap and args.cap < 16):
        parser.error("Choose 1 to 100 epochs, valid batch size and an optional crop cap of at least 16")
    run(args)
