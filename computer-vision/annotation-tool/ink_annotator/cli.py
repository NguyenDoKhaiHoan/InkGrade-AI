import argparse
import json
import sys
from pathlib import Path

import yaml

from .exporters import EXPORTS, export_project, summarize, validate_roboflow
from .pipeline import resolve_config, run_pipeline
from .schema import read_yaml
from .store import Project


def progress(done, total, name):
    if done == 0 or done == total or done % 25 == 0:
        print(f"[{done}/{total}] {name}", file=sys.stderr, flush=True)


def add_export_flags(parser):
    parser.add_argument("--formats", choices=EXPORTS, nargs="+", default=EXPORTS)
    parser.add_argument("--include-pending", action="store_true")
    parser.add_argument("--preview-limit", type=int, default=20)


def main():
    parser = argparse.ArgumentParser(description="Prepare and review handwriting datasets.")
    sub = parser.add_subparsers(dest="action", required=True)
    for action in ("run", "build"):
        command = sub.add_parser(action)
        command.add_argument("config", type=Path)
        command.add_argument("project", type=Path)
        if action == "run":
            command.add_argument("output", type=Path)
            add_export_flags(command)
    export = sub.add_parser("export")
    export.add_argument("project", type=Path)
    export.add_argument("output", type=Path)
    add_export_flags(export)
    sub.add_parser("report").add_argument("project", type=Path)
    scoped = sub.add_parser("export-tasks")
    scoped.add_argument("project", type=Path)
    scoped.add_argument("output", type=Path)
    sub.add_parser("verify-roboflow").add_argument("zip", type=Path)
    args = parser.parse_args()
    try:
        if args.action == "verify-roboflow":
            result = validate_roboflow(args.zip)
        else:
            if args.action in {"run", "build"}:
                config = resolve_config(read_yaml(args.config), args.config.resolve().parent)
                project = run_pipeline(config, args.project, progress)
            else:
                project = Project(args.project)
            if args.action in {"run", "export"}:
                result = export_project(project, args.output, args.formats, args.include_pending, args.preview_limit)
            elif args.action == "export-tasks":
                from .task_exports import export_tasks

                result = export_tasks(project, args.output)
            else:
                result = summarize(project)
        print(json.dumps({key: value for key, value in result.items() if key != "issues"}, indent=2))
    except (ValueError, TypeError, ImportError, OSError, KeyError, RuntimeError, yaml.YAMLError) as error:
        parser.exit(1, f"Error: {error}\n")


if __name__ == "__main__":
    main()
