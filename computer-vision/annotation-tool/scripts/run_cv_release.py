"""Run the unified release pipeline from local files or the development demo catalog."""
import argparse
import json
from pathlib import Path

import cv2
import torch

from ink_annotator.cv_release import MODES, ReleaseRequest, ReleaseService
from ink_annotator.demo_workflow import image_from_bytes
from ink_annotator.imaging import write_image
from ink_annotator.mark_dataset import load, save
from ink_annotator.release_demo_support import demo_request, document_from_path, load_catalog, overlay


def persist(root, run):
    root.mkdir(parents=True, exist_ok=False)
    save(root/"result.json", run["result"])
    for page in run["result"]["pages"]:
        number = page["page_number"]
        previews = run["previews"][number]
        for key, data in previews.items():
            if data:
                write_image(root/f"page-{number}-{key}.png", image_from_bytes(data))
        if previews.get("submission"):
            write_image(root/f"page-{number}-overlay.png",
                        cv2.cvtColor(overlay(previews["submission"], page), cv2.COLOR_RGB2BGR))
        bundle = run.get("traces", {}).get(number)
        if bundle:
            trace = bundle["trace"]
            save(root/f"trace-{number}.json", trace)
            crops = root/f"page-{number}-ocr"
            crops.mkdir()
            for kind, field in (("line", "crop_files"), ("number", "prefix_crop_files"),
                                ("answer", "answer_text_crop_files")):
                for line_id, name in trace.get(field, {}).items():
                    (crops/Path(name).name).write_bytes(bundle["crops"][f"{kind}:{line_id}"])


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--manifest", type=Path, default=Path("CV_RELEASE_MANIFEST.json"))
    ap.add_argument("--artifacts", type=Path, default=Path("D:/InkAnnotator"))
    ap.add_argument("--output", type=Path, required=True)
    ap.add_argument("--demo")
    ap.add_argument("--diagnostics", action="store_true", help="Save handwritten routing traces and OCR crops")
    ap.add_argument("--mode", choices=MODES)
    ap.add_argument("--exam-id")
    ap.add_argument("--submission", type=Path, action="append", help="Repeat for each upload in page order")
    for field in ("original", "metadata", "reference"):
        ap.add_argument(f"--{field}", type=Path)
    args = ap.parse_args()
    torch.set_num_threads(3)
    cv2.setNumThreads(2)
    service = ReleaseService(load(args.manifest), args.artifacts/"cv-release-rc1"/"work")
    if args.demo:
        catalog = load_catalog(args.artifacts)
        if args.demo != "all" and args.demo not in catalog:
            ap.error("Unknown or unavailable demo")
        choices = catalog if args.demo == "all" else {args.demo: catalog[args.demo]}
        summaries = []
        for key, case in choices.items():
            run = service.run(demo_request(case), diagnostics=args.diagnostics)
            persist(args.output/key, run)
            result = run["result"]
            row = {"case": key, "mode": result["document_type"], "status": result["status"], "pages": len(result["pages"]),
                   "questions": sum(len(p["questions"]) for p in result["pages"]),
                   "ocr_lines": sum(len(p["ocr_lines"])+len(p.get("original_ocr_lines", ())) for p in result["pages"]),
                   "errors": result["processing_errors"]+[e for p in result["pages"] for e in p["processing_errors"]],
                   "time_ms": result["processing_time_ms"]}
            summaries.append(row)
            print(json.dumps(row), flush=True)
        save(args.output/"smoke-summary.json", summaries)
    else:
        if not (args.submission and args.mode and args.exam_id):
            ap.error("--submission, --mode and --exam-id are required for uploaded documents")
        metadata = load(args.metadata) if args.metadata else None
        submissions = tuple(document_from_path(path) for path in args.submission)
        run = service.run(ReleaseRequest(args.exam_id, args.mode, submissions,
                                        document_from_path(args.original), metadata, document_from_path(args.reference)),
                          diagnostics=args.diagnostics)
        persist(args.output, run)
        print(run["result"]["status"], flush=True)


if __name__ == "__main__":
    main()
