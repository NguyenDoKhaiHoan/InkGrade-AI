"""Prepare Hoàn's pinned OCR release from an authorized local model bundle."""
import argparse
import hashlib
import json
from pathlib import Path

from dotenv import set_key

REPO = Path(__file__).resolve().parents[2]
TEMPLATES = REPO / "computer-vision" / "annotation-tool" / "configs"
MODEL_ROOT = REPO / "models" / "inkgrade-cv"
PREFIX = "C:/inkgrade-models/"


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def resolve_release(root, templates=TEMPLATES):
    """Validate the files against the Git release, never a user-supplied digest."""
    root = root.resolve()
    manifest = json.loads((templates / "cv-release-manifest.example.json").read_text(encoding="utf-8"))
    issues = []
    for model in manifest["models"].values():
        checkpoint = root / model["checkpoint_path"].removeprefix(PREFIX)
        model["checkpoint_path"] = checkpoint.as_posix()
        for entry in model["weight_files"] + model["configuration_files"]:
            relative = entry["path"].removeprefix(PREFIX)
            path = root / relative
            if not path.is_file():
                issues.append(f"Thiếu {relative}")
            elif path.stat().st_size != entry["bytes"] or digest(path) != entry["sha256"]:
                issues.append(f"Sai phiên bản hoặc tệp không đầy đủ: {relative}")
            entry["path"] = path.as_posix()
    if issues:
        raise ValueError("\n".join(issues))
    return manifest


def configure(root, output, env_file, templates=TEMPLATES):
    manifest = resolve_release(root, templates)
    # Store generated files separately so the supplied model bundle stays unchanged.
    output.mkdir(parents=True, exist_ok=True)
    config_path = output / "exam-inference.yaml"
    lines = (templates / "exam-inference.example.yaml").read_text(encoding="utf-8").splitlines()
    for i, line in enumerate(lines):
        if PREFIX in line:
            key, relative = line.split(PREFIX, 1)
            lines[i] = key + json.dumps((root.resolve() / relative).as_posix(), ensure_ascii=False)
    config_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    manifest["written"].update(config_path=config_path.as_posix(), config_sha256=digest(config_path))
    manifest_path = output / "CV_RELEASE_MANIFEST.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    set_key(str(env_file), "INKGRADE_CV_MANIFEST", manifest_path.as_posix())
    return manifest_path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, nargs="?", default=MODEL_ROOT)
    parser.add_argument("--check", action="store_true", help="Chỉ đối chiếu các tệp, không thay đổi cấu hình.")
    args = parser.parse_args()
    try:
        if args.check:
            release = resolve_release(args.directory)
            print("Đã xác minh", release["release_id"])
        else:
            path = configure(args.directory, REPO / "models" / "cv-local", REPO / "backend" / ".env")
            print("Đã cấu hình", path)
            print("Khởi động lại backend bằng Python của .venv-cv.")
    except (ValueError, OSError) as exc:
        parser.exit(1, f"{args.directory}\n{exc}\n")


if __name__ == "__main__":
    main()
