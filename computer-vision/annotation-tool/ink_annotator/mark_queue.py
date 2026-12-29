"""Create a review queue from current OCR/OpenCV MCQ proposals."""
import argparse
from hashlib import sha256
from pathlib import Path
from shutil import copyfile

from .imaging import read_image
from .mark_dataset import SCHEMA, load, save
from .mcq_marks import _bounds


def queue_proposals(image, inference, output, provenance):
    digest = sha256(image.read_bytes()).hexdigest()
    pages = [page for page in inference["pages"] if page.get("image_sha256") == digest]
    if len(pages) != 1 or inference.get("annotation_origin") != "prediction":
        raise ValueError("Queue requires one matching original image and an unedited prediction")
    page = pages[0]
    canvas, orientation = read_image(image)
    if orientation != 1 or canvas.shape[:2] != (page["image_height"], page["image_width"]):
        raise ValueError("Image needs normalized original pixel coordinates")
    mapping = {"circle": "circle_mark", "tick": "tick_mark", "cross_out": "cross_out_mark",
               "underline": "underline_mark", "unknown": "other_mark", "handwritten_note": "other_mark"}
    marks = [(question["question_number"], mark) for question in page["questions"] for mark in question["marks"]]
    marks.extend((None, mark) for mark in page.get("unmapped_marks", []))
    instances = []
    for number, mark in marks:
        box = list(_bounds(mark["bbox"], canvas.shape))
        if box[0] < box[2] and box[1] < box[3]:
            instances.append({"id": f"p-{len(instances)+1}", "class": mapping[mark["kind"]], "bbox": box,
                              "question_id": number, "option_label": mark.get("option_label"),
                              "proposed_kind": mark["kind"], "status": "pending"})
    output.mkdir(parents=True, exist_ok=False)
    name = f"original{image.suffix.lower()}"
    copyfile(image, output/name)
    record = {**provenance, "id": str(provenance.get("id") or digest[:16]), "image": name, "sha256": digest,
              "width": page["image_width"], "height": page["image_height"], "kind": "direct_mcq", "domain": "real",
              "status": "pending", "coverage_complete": False, "instances": instances}
    save(output/"pending.json", {"schema": SCHEMA, "ground_truth": False, "pages": [record]})
    return len(instances)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("image", "prediction", "provenance", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    print(f"Queued {queue_proposals(args.image, load(args.prediction), args.output, load(args.provenance))} proposals")
