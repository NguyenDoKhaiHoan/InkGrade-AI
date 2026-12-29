"""Materialize locally obtained Teklia IAM-line Parquet as original crop bytes."""

import argparse
import csv
import re
import tempfile
from io import BytesIO
from pathlib import Path

from PIL import Image, UnidentifiedImageError

from .importers import IMAGE_EXTENSIONS, ascii_rows, image_split


def crop_suffix(payload, source):
    suffix = Path(source).suffix.lower()
    if suffix in IMAGE_EXTENSIONS:
        return suffix
    try:
        with Image.open(BytesIO(payload)) as photo:
            suffix = {"JPEG": ".jpg", "TIFF": ".tif"}.get(photo.format, f".{photo.format.lower()}")
    except (UnidentifiedImageError, OSError):
        return ".png"  # The pipeline will record the decoding failure.
    return suffix if suffix in IMAGE_EXTENSIONS else ".png"


def convert(parquets, output, forms=None):
    import pyarrow.parquet as pq

    if output.exists():
        raise ValueError(f"Choose a new output path: {output}")
    writers = {}
    if forms:
        for row in ascii_rows(forms):
            page, writer, *_ = row.split()
            writers[page] = writer
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".ink-teklia-", dir=output.parent) as tmp:
        stage = Path(tmp) / "dataset"
        (stage / "images").mkdir(parents=True)
        count = 0
        with (stage / "metadata.csv").open("w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle)
            writer.writerow(["image_path", "source_id", "writer_id", "split", "language", "ground_truth_text"])
            for path in sorted(parquets):
                split = image_split(Path(path.stem))
                if split is None:
                    raise ValueError(f"Expected train.parquet, validation.parquet or test.parquet: {path}")
                parquet = pq.ParquetFile(path)
                folder = stage / "images" / split
                folder.mkdir(exist_ok=True)
                for batch in parquet.iter_batches(columns=["image", "text"], batch_size=128):
                    for row in batch.to_pylist():
                        image = row["image"]
                        payload = image.get("bytes")
                        if not payload:
                            raise ValueError(f"Parquet row has no embedded image bytes: {path}, row {count}")
                        image_source = image.get("path") or ""
                        file = f"{count:07d}{crop_suffix(payload, image_source)}"
                        source = Path(image_source).stem
                        page = ""
                        if re.fullmatch(r"[a-z]\d{2}-\d+[a-z]?-\d+", source):
                            page = source.rsplit("-", 1)[0]
                        (folder / file).write_bytes(payload)
                        writer.writerow([f"{split}/{file}", page or f"{split}:{count}", writers.get(page, ""),
                                         split, "en", row["text"]])
                        count += 1
        if not count:
            raise ValueError("No Parquet rows were materialized")
        if output.exists():
            raise ValueError(f"Choose a new output path: {output}")
        stage.rename(output)
    return count


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("parquet", nargs="+", type=Path)
    parser.add_argument("--forms", type=Path)
    args = parser.parse_args()
    print(f"Prepared {convert(args.parquet, args.output, args.forms)} recognition crops")


if __name__ == "__main__":
    main()
