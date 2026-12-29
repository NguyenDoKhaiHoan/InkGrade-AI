"""Read-only cross-project isolation audit. It never grants training approval."""

import argparse
import hashlib
import json
from collections import defaultdict
from pathlib import Path

from .exporters import summarize
from .imaging import fingerprints, read_image
from .quality import BLOCKING, HammingIndex
from .recognition import crop
from .schema import inside
from .store import Project
from .training_quality import GROUP_FIELDS, load_training_context

FIXED_CVL_SHA256 = "2973e52309348ab6abbbbdf61bfc24f735702b0d3c40b5fd34b0f1a91f217e6e"


class ImageIndex:
    def __init__(self):
        self.exact = defaultdict(set)
        self.perceptual = defaultdict(set)
        self.index = HammingIndex()

    def add(self, signature, source):
        digest, dhash = signature
        self.exact[digest].add(source)
        if dhash is not None:
            if dhash not in self.perceptual:
                self.index.add(dhash, dhash)
            self.perceptual[dhash].add(source)

    def compare(self, signature, radius):
        digest, dhash = signature
        exact = self.exact.get(digest, set())
        near = set()
        if dhash is not None:
            for key in self.index.neighbors(dhash, radius):
                near.update(self.perceptual[key])
        return exact, near - exact


def page_images(project, sample):
    for value in dict.fromkeys((sample.image_path, sample.original_path)):
        if value:
            path = (project.root / value).resolve()
            if not path.is_relative_to(project.root):
                raise ValueError(f"Image path outside project: {sample.id}")
            yield read_image(path)[0]


def audit(candidate, reference, manifest_path, expected_sha256=FIXED_CVL_SHA256, radius=3):
    if not 0 <= radius <= 16:
        raise ValueError("dHash radius must be between 0 and 16")
    manifest_path = Path(manifest_path)
    raw = manifest_path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if digest != expected_sha256:
        raise ValueError("Benchmark manifest SHA-256 does not match the expected frozen value")
    reference_project, by_id, held, _ = load_training_context(reference, manifest_path)
    manifest = json.loads(raw)
    pages = ImageIndex()
    crops = ImageIndex()
    keys = defaultdict(set)
    for sample_id in sorted(held):
        sample = by_id[sample_id]
        for field in ("source_id", "writer_id"):
            if value := getattr(sample, field):
                keys[(field, value)].add(sample_id)
        for image in page_images(reference_project, sample):
            pages.add(fingerprints(image), sample_id)
    by_page = defaultdict(list)
    for row in manifest:
        by_page[row["sample_id"]].append(row["box"])
    for sample_id, boxes in by_page.items():
        image = next(page_images(reference_project, by_id[sample_id]))
        for box in boxes:
            if not inside(box, image.shape[1], image.shape[0]):
                raise ValueError(f"Invalid benchmark crop geometry: {sample_id}")
            crops.add(fingerprints(crop(image, box)), sample_id)

    project = Project(Path(candidate))
    samples = project.samples()
    metadata = project.metadata()
    qa = summarize(project, samples)
    rights = metadata.get("provenance", {})
    findings = defaultdict(lambda: defaultdict(set))
    groups = defaultdict(list)
    for sample in samples:
        groups[sample.group_id or sample.id].append(sample.id)
        records = findings[sample.id]
        for field in ("source_id", "writer_id"):
            value = getattr(sample, field)
            records[f"{field}_overlap"].update(keys.get((field, value), ()))
            if not value:
                records[f"missing_{field}"].add(sample.id)
        declaration = rights.get(sample.dataset, {})
        if declaration.get("training_status") != "confirmed_by_operator" or not declaration.get("rights_reference"):
            records["rights_evidence_unconfirmed"].add(sample.dataset or "unknown")
        if declaration.get("synthetic") is not False:
            records["real_data_status_unconfirmed"].add(sample.dataset or "unknown")
        try:
            images = list(page_images(project, sample))
        except OSError:
            records["unreadable_candidate"].add(sample.id)
            continue
        if not images:
            records["missing_candidate"].add(sample.id)
            continue
        processed = images[0]
        signatures = [fingerprints(image) for image in images]
        if not sample.fingerprint or signatures[0][0] != sample.fingerprint:
            records["candidate_fingerprint_mismatch"].add(sample.id)
        for index in (pages, crops):
            part = "page" if index is pages else "crop"
            for signature in signatures:
                exact, near = index.compare(signature, radius)
                records[f"exact_{part}_overlap"].update(exact)
                records[f"near_{part}_candidate"].update(near)
        for box in sample.boxes:
            if inside(box.xyxy, processed.shape[1], processed.shape[0]):
                exact, near = crops.compare(fingerprints(crop(processed, box.xyxy)), radius)
                records["exact_crop_overlap"].update(exact)
                records["near_crop_candidate"].update(near)

    for issue in qa["issues"]:
        if issue["code"] in BLOCKING or issue["code"] == "export_split_leakage":
            findings[issue["sample_id"] or "<project>"]["annotation_qa"].add(issue["code"])
    # Catch inconsistent split metadata independently of the project's group IDs.
    splits = defaultdict(set)
    for sample in samples:
        for field in GROUP_FIELDS:
            if value := getattr(sample, field):
                splits[(field, value)].add(sample.split)
    for sample in samples:
        for field in GROUP_FIELDS:
            if len(splits.get((field, getattr(sample, field)), ())) > 1:
                findings[sample.id]["candidate_split_leakage"].add(field)

    for members in groups.values():
        exposed = {sample_id for sample_id in members if any(
            targets for code, targets in findings[sample_id].items()
            if code.endswith("_overlap") or code.startswith("near_")
        )}
        if exposed:
            for sample_id in set(members) - exposed:
                findings[sample_id]["related_candidate_group"].update(exposed)

    results = {key: {code: sorted(values) for code, values in codes.items() if values}
               for key, codes in findings.items() if any(codes.values())}
    return {
        "status": "blocked_or_review_required" if results else "no_detected_overlap_audit_only",
        "benchmark_manifest_sha256": digest, "benchmark_crops": len(manifest),
        "held_out_reference_pages": len(held), "candidate_images": len(samples), "dhash_radius": radius,
        "affected_candidates": sum(key != "<project>" for key in results), "findings": results,
        "training_approved": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate", type=Path, required=True)
    parser.add_argument("--benchmark-project", type=Path, required=True)
    parser.add_argument("--benchmark-manifest", type=Path, required=True)
    parser.add_argument("--manifest-sha256", default=FIXED_CVL_SHA256)
    parser.add_argument("--dhash-radius", type=int, default=3)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    result = audit(args.candidate, args.benchmark_project, args.benchmark_manifest, args.manifest_sha256, args.dhash_radius)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    with args.report.open("x", encoding="utf-8") as output:
        json.dump(result, output, indent=2, ensure_ascii=False)
    print(result["status"], "-", result["affected_candidates"], "candidate images flagged")
    if result["findings"]:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
