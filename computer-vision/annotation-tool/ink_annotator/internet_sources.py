"""Metadata discovery and bounded, verified downloads for approved sources."""
from datetime import datetime, timezone
import csv
import hashlib
import json
from pathlib import Path
import re
from shutil import disk_usage
from time import sleep
from urllib.parse import urlsplit
import zipfile

import requests

from .schema import read_yaml

CAP_BYTES = 5_000_000_000
RESERVE_BYTES = 2 * 1024**3
ROOT_DIRECTORIES = (
    "sources", "raw", "processed", "templates", "annotations/imported", "annotations/auto",
    "annotations/reviewed", "annotations/rejected", "crops/printed", "crops/handwritten",
    "crops/mixed", "crops/unknown", "exports/yolo", "exports/coco", "exports/ocr",
    "exports/exam_json", "splits", "previews", "quarantine", "manifests", "reports",
)
SEARCH_TERMS = (
    "handwritten exam", "completed English worksheet", "student handwritten answers",
    "mixed printed handwritten form", "handwritten answer extraction", "question answer form understanding",
    "English examination OCR", "handwritten reading comprehension answers",
    "scanned student examination papers", "English grammar worksheet", "fill in the blanks handwriting",
    "annotated student exam scripts", "exam paper layout analysis", "completed answer sheets",
)


def initialize(root):
    for directory in ROOT_DIRECTORIES:
        (root / directory).mkdir(parents=True, exist_ok=True)


def read_registry(path):
    with Path(path).open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    records = {row["source_id"]: row for row in rows}
    if len(records) != len(rows):
        raise ValueError("Source registry contains duplicate IDs")
    return records


def append_log(path, record):
    value = {"utc": datetime.now(timezone.utc).isoformat(), **record}
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(value, ensure_ascii=False, allow_nan=False) + "\n")


def write_snapshot(path, content):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(content, stream, ensure_ascii=False, indent=2, allow_nan=False)


def discover(terms, limit, providers=("huggingface", "zenodo")):
    """Search public catalog metadata. It never requests dataset images or opens access gates."""
    found, errors = {}, []
    for provider in providers:
        for term in terms:
            try:
                if provider == "huggingface":
                    payload = requests.get("https://huggingface.co/api/datasets",
                                           params={"search": term, "limit": limit}, timeout=20)
                    payload.raise_for_status()
                    rows = ({"provider": provider, "identifier": row["id"],
                             "source_url": f"https://huggingface.co/datasets/{row['id']}",
                             "version": row.get("sha"), "access": row.get("gated"),
                             "license_hint": next((tag[8:] for tag in row.get("tags", []) if tag.startswith("license:")),
                                                  None)} for row in payload.json())
                else:
                    payload = requests.get("https://zenodo.org/api/records",
                                           params={"q": f'"{term}"', "size": limit, "type": "dataset"}, timeout=20)
                    payload.raise_for_status()
                    rows = ({"provider": provider, "identifier": str(row["id"]),
                             "source_url": row.get("links", {}).get("html") or f"https://zenodo.org/records/{row['id']}",
                             "title": row["metadata"].get("title"), "version": row["metadata"].get("version"),
                             "access": row["metadata"].get("access_right"),
                             "license_hint": row["metadata"].get("license")} for row in payload.json()["hits"]["hits"]
                            if "id" in row and isinstance(row.get("metadata"), dict))
                for result in rows:
                    key = (provider, result["identifier"])
                    found.setdefault(key, {**result, "queries": [], "download_approved": False})["queries"].append(term)
            except (requests.RequestException, ValueError, KeyError) as error:
                errors.append({"provider": provider, "query": term, "error": type(error).__name__})
                if getattr(getattr(error, "response", None), "status_code", None) in {401, 403, 429}:
                    break
    return {"candidates": list(found.values()), "errors": errors}


def download_plan(config, registry, identifiers=None):
    artifacts = read_yaml(Path(config))["artifacts"]
    selected = set(identifiers or [row["source_id"] for row in artifacts])
    approved = []
    for row in artifacts:
        source_id = row["source_id"]
        if source_id not in selected:
            continue
        record = registry.get(source_id)
        if (not record or record["decision"] != "approved" or not record["rights_evidence"]
                or not record["privacy_evidence"] or record["access"] != "public"):
            raise ValueError(f"Source is not approved for automated acquisition: {source_id}")
        endpoint = record["download_url"]
        matches_url = row["url"] == endpoint or (endpoint.endswith("/") and
                       re.fullmatch(re.escape(endpoint) + r"[0-9a-f-]{36}/file_downloaded", row["url"]))
        if (not re.fullmatch(r"[a-z0-9][-a-z0-9_]*", source_id)
                or not re.fullmatch(r"[a-zA-Z0-9][-.a-zA-Z0-9_]*", row["filename"])
                or urlsplit(row["url"]).scheme != "https" or row["bytes"] <= 0
                or not matches_url):
            raise ValueError(f"Invalid or unregistered artifact: {source_id}")
        if not re.fullmatch(r"(sha256:[0-9a-f]{64}|md5:[0-9a-f]{32})", row["upstream_checksum"]):
            raise ValueError(f"Artifact needs a publisher checksum: {source_id}")
        approved.append(row)
    missing = selected - {row["source_id"] for row in approved}
    if missing:
        raise ValueError(f"No approved artifact for: {', '.join(sorted(missing))}")
    return approved


def digests(path, publisher):
    algorithm = publisher.split(":", 1)[0]
    sha = hashlib.sha256()
    original = hashlib.new(algorithm, usedforsecurity=False)
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            sha.update(block)
            original.update(block)
    return sha.hexdigest(), f"{algorithm}:{original.hexdigest()}"


def validate_file(path, artifact):
    if path.stat().st_size != artifact["bytes"]:
        raise ValueError("Download length does not match the pinned artifact")
    sha, published = digests(path, artifact["upstream_checksum"])
    if published != artifact["upstream_checksum"]:
        raise ValueError("Download checksum mismatch. Existing files have been retained.")
    if artifact["filename"].lower().endswith(".zip"):
        with zipfile.ZipFile(path) as archive:
            if archive.testzip() is not None:
                raise ValueError("Archive member CRC failed")
    return sha


def transfer(artifact, destination, retries, log_path):
    part = destination.with_suffix(destination.suffix + ".part")
    if destination.exists():
        return validate_file(destination, artifact), "existing_verified"
    if part.exists() and part.stat().st_size == artifact["bytes"]:
        sha = validate_file(part, artifact)
        part.rename(destination)
        return sha, "resumed_existing_part"
    for attempt in range(retries + 1):
        offset = part.stat().st_size if part.exists() else 0
        if offset > artifact["bytes"]:
            raise ValueError("Oversized partial download needs review")
        try:
            with requests.get(artifact["url"], headers={"Range": f"bytes={offset}-"} if offset else {},
                              stream=True, timeout=(12, 45)) as result:
                result.raise_for_status()
                if urlsplit(result.url).scheme != "https" or result.status_code not in {200, 206}:
                    raise ValueError("Unexpected download endpoint")
                if result.status_code == 206:
                    expected = f"bytes {offset}-{artifact['bytes'] - 1}/{artifact['bytes']}"
                    if result.headers.get("Content-Range") != expected:
                        raise ValueError("Range response disagrees with the pinned artifact")
                else:
                    offset = 0
                size = offset
                with part.open("ab" if offset else "wb") as stream:
                    for block in result.iter_content(1 << 20):
                        size += len(block)
                        if size > artifact["bytes"]:
                            raise ValueError("Download exceeded its pinned budget")
                        stream.write(block)
                if size != artifact["bytes"]:
                    raise requests.exceptions.ChunkedEncodingError("Partial response")
            sha = validate_file(part, artifact)
            part.rename(destination)
            return sha, "downloaded"
        except requests.RequestException as error:
            status = getattr(getattr(error, "response", None), "status_code", None)
            append_log(log_path, {"event": "download_error", "source_id": artifact["source_id"],
                                  "attempt": attempt + 1, "error": type(error).__name__, "status": status})
            if attempt == retries or status in {400, 401, 403, 404, 416, 429}:
                raise
            sleep(min(8, 2**attempt))


def download(root, plan, max_bytes=CAP_BYTES, retries=2, dry_run=False):
    total = sum(row["bytes"] for row in plan)
    if not 0 < max_bytes <= CAP_BYTES or total > max_bytes:
        raise ValueError("Artifact plan exceeds the first-pilot byte cap")
    ancestor = next(path for path in (root, *root.parents) if path.exists())
    free = disk_usage(ancestor).free
    pending = sum(row["bytes"] for row in plan
                  if not (root / "raw" / row["source_id"] / row["filename"]).is_file())
    if free < pending + RESERVE_BYTES:
        raise ValueError("Insufficient space with the configured disk reserve")
    if dry_run:
        return {"dry_run": True, "planned_bytes": total, "free_bytes": free, "artifacts": plan}
    initialize(root)
    records = []
    for row in plan:
        path = root / "raw" / row["source_id"] / row["filename"]
        path.parent.mkdir(parents=True, exist_ok=True)
        sha, status = transfer(row, path, retries, root / "reports" / "downloads.jsonl")
        record = {**row, "path": path.relative_to(root).as_posix(), "sha256": sha, "event": status}
        records.append(record)
        append_log(root / "reports" / "downloads.jsonl", record)
        print(f"{row['source_id']} {status} {row['bytes']} bytes")
    return {"planned_bytes": total, "free_bytes_before": free, "artifacts": records}
