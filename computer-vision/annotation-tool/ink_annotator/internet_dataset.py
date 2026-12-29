"""Run the local Internet exam collection and review pipeline."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
import sys

from .internet_sources import (
    CAP_BYTES, SEARCH_TERMS, discover, download, download_plan, initialize, read_registry, write_snapshot,
)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("D:/InkAnnotator/internet-exam-dataset"))
    parser.add_argument("--registry", type=Path, default=Path("SOURCE_REGISTRY.csv"))
    parser.add_argument("--artifacts", type=Path, default=Path("configs/internet-collection.yaml"))
    commands = parser.add_subparsers(dest="action", required=True)
    for name in ("discover", "verify-sources", "download", "preprocess", "import-annotations",
                 "auto-label", "validate", "review", "export", "report", "evaluate-auxiliary"):
        command = commands.add_parser(name)
        command.add_argument("--source", action="append", help="Repeat to select multiple source IDs")
        command.add_argument("--dry-run", action="store_true")
        if name in {"preprocess", "auto-label", "evaluate-auxiliary"}:
            command.add_argument("--max-pages", type=int, default=40)
        if name in {"report", "export", "review", "validate", "evaluate-auxiliary"}:
            command.add_argument("--output", type=Path)
    search = commands.choices["discover"]
    search.add_argument("--query", action="append")
    search.add_argument("--provider", choices=("huggingface", "zenodo"), action="append")
    search.add_argument("--limit", type=int, choices=range(1, 21), default=6)
    fetch = commands.choices["download"]
    fetch.add_argument("--max-bytes", type=int, default=CAP_BYTES)
    fetch.add_argument("--retries", type=int, choices=range(6), default=2)
    render = commands.choices["preprocess"]
    render.add_argument("--dpi", type=int, default=200)
    render.add_argument("--enhance", type=Path, help="Optional mapping of existing preprocess options")
    commands.choices["import-annotations"].add_argument("--sidecar", type=Path)
    label = commands.choices["auto-label"]
    label.add_argument("--model-config", type=Path, default=Path("configs/exam-inference.yaml"))
    label.add_argument("--device", default="cpu")
    label.add_argument("--ocr-pages", type=int, default=4)
    label.add_argument("--ocr-lines", type=int, default=6)
    auxiliary = commands.choices["evaluate-auxiliary"]
    auxiliary.add_argument("--model-config", type=Path, default=Path("configs/exam-inference.yaml"))
    auxiliary.add_argument("--device", default="cpu")
    validation = commands.choices["validate"]
    validation.add_argument("--cvl", type=Path, help="Frozen benchmark project root")
    validation.add_argument("--iam-backup", type=Path, help="Compact IAM backup with the page index")
    commands.choices["export"].add_argument("--scope", choices=("pseudo", "verified", "auxiliary"),
                                            default="verified")
    args = parser.parse_args(argv)
    result = execute(args)
    print(json.dumps(result, ensure_ascii=True, indent=2, allow_nan=False))
    return 0


def execute(args):
    root = args.root.resolve()
    registry = read_registry(args.registry)
    selected = set(args.source or registry)
    if selected - registry.keys():
        raise ValueError(f"Unknown source: {sorted(selected - registry.keys())}")
    if args.action == "discover":
        terms = args.query or SEARCH_TERMS
        providers = args.provider or ("huggingface", "zenodo")
        if args.dry_run:
            return {"queries": terms, "providers": providers, "per_query_limit": args.limit}
        result = discover(terms, args.limit, providers)
        initialize(root)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%f")
        path = root / "sources" / f"discovery-{stamp}.json"
        write_snapshot(path, result)
        return {"snapshot": str(path), "candidates": len(result["candidates"]), "errors": result["errors"]}
    if args.action == "verify-sources":
        rows = [registry[key] for key in sorted(selected)]
        if not args.dry_run:
            initialize(root)
            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%f")
            write_snapshot(root / "quarantine" / f"registry-{stamp}.json",
                           [row for row in rows if row["decision"] != "approved"])
        return {"decisions": dict(Counter(row["decision"] for row in rows)), "sources": len(rows)}
    if args.action in {"download", "preprocess"}:
        plan = download_plan(args.artifacts, registry, args.source)
        if args.action == "download":
            return download(root, plan, args.max_bytes, args.retries, args.dry_run)
        from .internet_pipeline import render
        from .schema import read_yaml

        return render(root, plan, registry, args.max_pages, args.dpi,
                      read_yaml(args.enhance) if args.enhance else None, args.dry_run)
    from .internet_pipeline import auto_label, import_annotations, pages

    if args.action == "auto-label":
        return auto_label(root, args.source, args.model_config, args.device, args.max_pages,
                          args.ocr_pages, args.ocr_lines, args.dry_run)
    if args.dry_run:
        return {"action": args.action, "data_root": str(root), "pages_or_crops": len(pages(root, args.source))}
    if args.action == "import-annotations":
        return {"new_imported_boxes": import_annotations(root, args.source, args.sidecar)}
    from .internet_review import evaluate_auxiliary, export, make_review, report, validate

    if args.action == "review":
        return make_review(root, registry, args.source, args.output)
    if args.action == "validate":
        return validate(root, args.source, args.cvl, args.iam_backup, args.output)
    if args.action == "export":
        return export(root, args.scope, args.source, args.output)
    if args.action == "evaluate-auxiliary":
        return evaluate_auxiliary(root, args.source, args.model_config, args.device, args.max_pages, args.output)
    return report(root, registry, args.source, args.output)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError) as error:
        sys.exit(str(error))
