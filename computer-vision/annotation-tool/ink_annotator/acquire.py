"""Download verified public datasets or unpack local, authorized archives."""

import argparse
import shutil
import stat
import tarfile
import tempfile
import time
from pathlib import Path, PurePosixPath, PureWindowsPath
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from zipfile import ZipFile

from .exporters import write_json

CVL_URL = "https://zenodo.org/records/1492267/files/cvl-database-1-1.zip?download=1"
CVL_SIZE = 4_216_852_947
CVL_MD5 = "9cf3cdcd177f1ff26ac5c085382e5b4f"
IAM_RECORD = "https://zenodo.org/records/19003721"
IAM_ARCHIVES = {
    "formsA-D.tar": (1_637_365_760, "edd346ed1cd38e59234dd0e8d8ddb82a", "forms/a-d"),
    "formsE-H.tar": (1_481_502_720, "397555204b5ff0989da55a5b422ab008", "forms/e-h"),
    "formsI-Z.tar": (1_506_560_000, "687db7890e18fff1d859e812c44a6d8d", "forms/i-z"),
    "xml.tar": (38_328_320, "a104fb747e15f2cbe23f5887cc21643c", "xml"),
    "ascii.tar": (7_802_880, "67eb823a5204e5924481e15089adbbdd", "ascii"),
    "lines.tar": (683_448_320, "c17111f4c5b685958a1d02e372b377b5", "lines"),
}
IAM_BUNDLES = {
    "pages": ("formsA-D.tar", "formsE-H.tar", "formsI-Z.tar", "xml.tar"),
    "lines": ("lines.tar", "ascii.tar"),
    "annotations": ("xml.tar", "ascii.tar"),
}


def member_path(name):
    path = PurePosixPath(name)
    windows = PureWindowsPath(name)
    if (not path.parts or path.is_absolute() or windows.drive or "\\" in name or
            any(part == ".." or ":" in part or part.endswith((" ", ".")) or PureWindowsPath(part).is_reserved()
                for part in path.parts)):
        raise ValueError(f"Unsafe archive path: {name}")
    return Path(*path.parts)


def unpack(archive, root, max_bytes=30_000_000_000):
    with tempfile.TemporaryDirectory(prefix=".ink-unpack-", dir=root.resolve().parent) as temp:
        stage = Path(temp) / "data"
        stage.mkdir()
        seen = set()
        total = 0

        def add(name, size, directory, opener):
            nonlocal total
            relative = member_path(name)
            key = relative.as_posix().casefold()
            if key in seen:
                raise ValueError(f"Duplicate archive member: {name}")
            seen.add(key)
            total += size
            if total > max_bytes:
                raise ValueError("Archive exceeds the configured unpack size limit")
            target = stage / relative
            if directory:
                target.mkdir(parents=True, exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                with opener() as source, target.open("xb") as output:
                    shutil.copyfileobj(source, output)

        if archive.suffix.lower() == ".zip":
            with ZipFile(archive) as zipped:
                for info in zipped.infolist():
                    if stat.S_ISLNK(info.external_attr >> 16):
                        raise ValueError(f"Archive contains a symbolic link: {info.filename}")
                    add(info.filename, info.file_size, info.is_dir(), lambda item=info: zipped.open(item))
        else:
            with tarfile.open(archive, "r:*") as tar:
                for info in tar:
                    if not (info.isfile() or info.isdir()):
                        raise ValueError(f"Archive contains an unsupported entry: {info.name}")
                    # GNU tar archives often contain a root entry named '.'.
                    if info.isdir() and PurePosixPath(info.name) == PurePosixPath("."):
                        continue
                    add(info.name, info.size, info.isdir(), lambda item=info: tar.extractfile(item))

        if root.exists():
            raise ValueError(f"Choose a new destination: {root}")
        stage.rename(root)


def request(url, headers=None):
    headers = {"User-Agent": "InkAnnotator/1.1 research dataset preparation", **(headers or {})}
    for attempt in range(4):
        try:
            return urlopen(Request(url, headers=headers), timeout=45)
        except HTTPError as error:
            if error.code not in {429, 500, 502, 503, 504} or attempt == 3:
                raise
        except (URLError, TimeoutError):
            if attempt == 3:
                raise
        time.sleep(2**attempt)


def fetch_archive(archive, url, size, checksum, source):
    import hashlib

    if archive.exists():
        raise ValueError(f"Choose a new archive path: {archive}")
    digest = hashlib.md5(usedforsecurity=False)
    with tempfile.TemporaryDirectory(prefix=".ink-download-", dir=archive.parent) as tmp:
        path = Path(tmp) / archive.name
        with request(url) as response, path.open("wb") as output:
            for block in iter(lambda: response.read(2**20), b""):
                digest.update(block)
                output.write(block)
        if path.stat().st_size != size or digest.hexdigest() != checksum:
            raise ValueError(f"{source} archive length or Zenodo checksum does not match")
        if archive.exists():
            raise ValueError(f"Choose a new archive path: {archive}")
        path.rename(archive)


def fetch_cvl(archive):
    fetch_archive(archive, CVL_URL, CVL_SIZE, CVL_MD5, "CVL")


def acquire_iam(output, bundle):
    with tempfile.TemporaryDirectory(prefix=".ink-iam-", dir=output.parent) as tmp:
        stage = Path(tmp) / "data"
        stage.mkdir()
        archives = []
        for filename in IAM_BUNDLES[bundle]:
            size, checksum, subdir = IAM_ARCHIVES[filename]
            url = f"{IAM_RECORD}/files/{filename}?download=1"
            archive = Path(tmp) / filename
            fetch_archive(archive, url, size, checksum, f"IAM {filename}")
            destination = stage / subdir
            destination.parent.mkdir(parents=True, exist_ok=True)
            unpack(archive, destination)
            archive.unlink()
            archives.append({"url": url, "archive_bytes": size, "archive_md5": checksum, "output": subdir})
        write_json(stage / "acquisition.json", {
            "record": IAM_RECORD, "license": "CC BY-NC 4.0", "bundle": bundle,
            "attribution": "Urs-Viktor Marti and Horst Bunke", "archives": archives,
        })
        if output.exists():
            raise ValueError(f"Choose a new destination: {output}")
        stage.rename(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subcommands = parser.add_subparsers(dest="action", required=True)
    extract = subcommands.add_parser("unpack")
    extract.add_argument("archive", type=Path)
    extract.add_argument("output", type=Path)
    cvl = subcommands.add_parser("cvl")
    cvl.add_argument("output", type=Path)
    cvl.add_argument("--limit", type=int, help="Fetch a reproducible subset of English full pages by HTTP range")
    cvl.add_argument("--accept-cvl-noncommercial", action="store_true", required=True)
    cvl.add_argument("--seed", type=int, default=42)
    iam = subcommands.add_parser("iam", help="Download IAM 3.0 from the public Zenodo release")
    iam.add_argument("output", type=Path)
    iam.add_argument("--bundle", choices=IAM_BUNDLES, default="pages")
    iam.add_argument("--accept-iam-noncommercial", action="store_true", required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Choose a new output path")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    if args.action == "unpack":
        unpack(args.archive, args.output)
    elif args.action == "iam":
        acquire_iam(args.output, args.bundle)
    elif args.limit is not None:
        from .cvl_subset import fetch_subset

        fetch_subset(args.output, args.limit, args.seed)
    else:
        with tempfile.TemporaryDirectory(prefix=".ink-cvl-", dir=args.output.parent) as tmp:
            archive = Path(tmp) / "cvl.zip"
            fetch_cvl(archive)
            unpack(archive, args.output)
        write_json(args.output / "acquisition.json", {
            "record": "https://zenodo.org/records/1492267", "archive": CVL_URL,
            "archive_md5": CVL_MD5, "terms": "CVL CC BY-NC 3.0, non-commercial research",
        })


if __name__ == "__main__":
    main()
