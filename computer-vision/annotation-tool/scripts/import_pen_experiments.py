"""Verify and extract named Kaggle experiment ZIPs without trusting member paths."""
import argparse
from hashlib import file_digest
import json
from pathlib import Path, PurePosixPath, PureWindowsPath
from shutil import copyfileobj, disk_usage
import stat
from tempfile import TemporaryDirectory
from zipfile import ZipFile


def fingerprint(path):
    with path.open("rb") as file:
        return file_digest(file, "sha256").hexdigest()


def validated_members(archive, root):
    seen, ordered = {}, []
    for item in archive.infolist():
        filename = item.orig_filename
        parts = filename.rstrip("/").split("/")
        path = PurePosixPath(filename)
        mode = stat.S_IFMT(item.external_attr >> 16)
        if (not filename or path.is_absolute() or any(part in {"", ".", ".."} or part.rstrip(". ") != part
               or any(ord(char) < 32 or char in '\\:<>"|?*' for char in part)
               or PureWindowsPath(part).is_reserved() for part in parts) or mode not in {0, stat.S_IFREG, stat.S_IFDIR}):
            raise ValueError(f"Rejected archive member: {filename!r}")
        key = tuple(part.casefold() for part in parts)
        if key in seen:
            raise ValueError(f"Duplicate case-insensitive path: {filename!r}")
        seen[key] = item.is_dir()
        target = root.joinpath(*parts)
        if not target.resolve().is_relative_to(root.resolve()):
            raise ValueError(f"Path outside extraction root: {filename!r}")
        ordered.append((item, target, key))
    for item, _, key in ordered:
        if any(seen.get(key[:i]) is False for i in range(1, len(key))):
            raise ValueError(f"File used as archive directory: {item.filename!r}")
    return ordered


def extract(path, root):
    archive_hash = fingerprint(path)
    with ZipFile(path) as archive, TemporaryDirectory(prefix="zip-stage-", dir=root.parent) as staging:
        staged = Path(staging)/"contents"
        members = validated_members(archive, staged)
        needed = sum(item.file_size for item, _, _ in members)
        if needed > disk_usage(root.parent).free:
            raise ValueError("ZIP's expanded size exceeds free space on the destination drive")
        bad = archive.testzip()
        if bad is not None:
            raise ValueError(f"ZIP CRC failure: {bad}")
        for item, target, _ in members:
            if item.is_dir():
                target.mkdir(parents=True, exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(item) as source, target.open("xb") as destination:
                    copyfileobj(source, destination)
        if fingerprint(path) != archive_hash:
            raise ValueError("Archive changed during verification")
        checksums = {target.relative_to(staged).as_posix(): {"sha256": fingerprint(target), "bytes": item.file_size}
                     for item, target, _ in members if not item.is_dir()}
        staged.rename(root)
    return {"source": str(path.resolve()), "archive_sha256": archive_hash, "compressed_bytes": path.stat().st_size,
            "expanded_bytes": needed, "zip_crc": "passed", "paths": "passed", "extracted": str(root.resolve()),
            "files": checksums}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("a", type=Path)
    parser.add_argument("b", type=Path)
    parser.add_argument("c", type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    result = {name: extract(path, args.output/name) for name, path in zip("ABC", (args.a, args.b, args.c), strict=True)}
    (args.output/"import-receipt.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    for name, row in result.items():
        print(name, row["archive_sha256"], len(row["files"]), row["expanded_bytes"], flush=True)


if __name__ == "__main__":
    main()
