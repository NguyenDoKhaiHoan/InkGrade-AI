"""Stream selected members of the public CVL ZIP without storing 4.2 GB."""

import csv
import random
import re
import shutil
import tempfile
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from http.client import IncompleteRead
from io import SEEK_CUR, SEEK_END, SEEK_SET
from pathlib import Path, PurePosixPath
from zipfile import ZipFile

from .acquire import CVL_SIZE, CVL_URL, request
from .exporters import write_json
from .importers import CVL_ENGLISH_PROMPTS


class RemoteZip:
    def __init__(self):
        self.position = 0
        self.prefetched = {}

    def seekable(self):
        return True

    def tell(self):
        return self.position

    def seek(self, offset, origin=SEEK_SET):
        bases = {SEEK_SET: 0, SEEK_CUR: self.position, SEEK_END: CVL_SIZE}
        self.position = bases[origin] + offset
        return self.position

    @staticmethod
    def fetch(offset, length):
        end = offset + length - 1
        for attempt in range(3):
            try:
                with request(CVL_URL, {"Range": f"bytes={offset}-{end}", "Accept-Encoding": "identity"}) as response:
                    if response.status != 206 or response.headers.get("Content-Range") != f"bytes {offset}-{end}/{CVL_SIZE}":
                        raise ValueError("Zenodo did not honor the range for the recorded CVL archive")
                    content = response.read(length + 1)
                    if len(content) != length:
                        raise IncompleteRead(content, length)
                    return content
            except (TimeoutError, IncompleteRead, ConnectionError):
                if attempt == 2:
                    raise

    def read(self, size=-1):
        start = self.position
        actual_size = CVL_SIZE - start if size < 0 else min(size, CVL_SIZE-start)
        if actual_size <= 0:
            return b""
        self.position += actual_size
        for offset, content in tuple(self.prefetched.items()):
            if offset <= start and self.position <= offset+len(content):
                pointer = start-offset
                return content[pointer:pointer+actual_size]
        return self.fetch(start, actual_size)


def candidates(archive):
    pages = defaultdict(list)
    members = archive.namelist()
    available = set(members)
    for name in members:
        path = PurePosixPath(name)
        if len(path.parts) != 4 or path.parts[-2] != "pages" or path.suffix.lower() not in {".tif", ".tiff", ".png", ".jpg"}:
            continue
        if not (match := re.fullmatch(r"(\d+)-(\d+)", path.stem)):
            continue
        writer, prompt = match.groups()
        annotation = (path.parent.parent / "xml" / f"{path.stem}_attributes.xml").as_posix()
        if prompt in CVL_ENGLISH_PROMPTS and annotation in available:
            pages[writer].append((name, annotation))
    return pages


def fetch_subset(destination, limit, seed):
    if limit < 1:
        raise ValueError("CVL subset size must be positive")
    source = RemoteZip()
    with ZipFile(source) as archive, tempfile.TemporaryDirectory(prefix=".ink-cvl-", dir=destination.parent) as tmp:
        pages = candidates(archive)
        if limit > len(pages):
            raise ValueError(f"CVL supports only {len(pages)} distinct English writers for this sampling recipe")
        rng = random.Random(seed)
        selected = [rng.choice(sorted(pages[writer])) for writer in rng.sample(sorted(pages), limit)]
        root = Path(tmp) / "subset"
        (root / "pages").mkdir(parents=True)
        (root / "xml").mkdir()

        def extract(name, folder):
            info = archive.getinfo(name)
            offset = info.header_offset
            # The ZIP reader validates each member's CRC after decompression.
            source.prefetched[offset] = source.fetch(offset, min(info.compress_size + 4096, CVL_SIZE-offset))
            try:
                with archive.open(info) as reader, (root / folder / PurePosixPath(name).name).open("wb") as output:
                    shutil.copyfileobj(reader, output)
            finally:
                source.prefetched.pop(offset, None)

        def fetch(pair):
            page, annotation = pair
            extract(page, "pages")
            extract(annotation, "xml")

        with ThreadPoolExecutor(max_workers=4) as executor:
            for count, _ in enumerate(executor.map(fetch, selected), 1):
                if count % 10 == 0 or count == limit:
                    print(f"CVL {count}/{limit}", flush=True)

        with (root / "metadata.csv").open("w", encoding="utf-8", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(["image_path", "writer_id", "source_id", "language"])
            for page, _ in selected:
                path = PurePosixPath(page)
                writer.writerow([path.name, path.stem.split("-")[0], path.stem, "en"])
        write_json(root / "acquisition.json", {
            "record": "https://zenodo.org/records/1492267", "archive": CVL_URL,
            "terms": "CVL CC BY-NC 3.0, non-commercial research", "seed": seed,
            "images": limit, "sampling": f"one English page per writer; prompt IDs {', '.join(sorted(CVL_ENGLISH_PROMPTS))}",
            "archive_members": selected,
        })
        if destination.exists():
            raise ValueError(f"Choose a new destination: {destination}")
        root.rename(destination)
