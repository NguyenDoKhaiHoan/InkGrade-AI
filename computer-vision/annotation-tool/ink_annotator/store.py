import json
import sqlite3
from contextlib import closing
from pathlib import Path

from .schema import Sample, finite_sample


class Project:
    def __init__(self, root: Path):
        self.root = root.resolve()
        self.db = self.root / "project.sqlite3"
        if not self.db.is_file():
            raise ValueError(f"Project does not exist: {self.root}")

    @staticmethod
    def _serialize(sample):
        return json.dumps(finite_sample(sample), ensure_ascii=False, allow_nan=False)

    @staticmethod
    def _load(payload):
        data = json.loads(payload)
        for box in data["boxes"]:
            box["xyxy"] = [x if x is not None else float("nan") for x in box["xyxy"]]
        return Sample.from_dict(data)

    @classmethod
    def create(cls, root, metadata, samples):
        with closing(sqlite3.connect(root / "project.sqlite3")) as conn, conn:
            conn.execute("CREATE TABLE metadata (payload TEXT NOT NULL)")
            conn.execute("CREATE TABLE samples (id TEXT PRIMARY KEY, revision INTEGER NOT NULL, payload TEXT NOT NULL)")
            conn.execute("INSERT INTO metadata VALUES (?)", (json.dumps(metadata, ensure_ascii=False),))
            conn.executemany("INSERT INTO samples VALUES (?, ?, ?)", (
                (sample.id, sample.revision, cls._serialize(sample)) for sample in samples
            ))
        return cls(root)

    def metadata(self):
        with closing(sqlite3.connect(self.db)) as conn:
            return json.loads(conn.execute("SELECT payload FROM metadata").fetchone()[0])

    def samples(self):
        with closing(sqlite3.connect(self.db)) as conn:
            rows = conn.execute("SELECT payload FROM samples ORDER BY id").fetchall()
        return [self._load(row[0]) for row in rows]

    def add_samples(self, samples):
        with closing(sqlite3.connect(self.db)) as conn, conn:
            conn.executemany("INSERT OR IGNORE INTO samples VALUES (?, ?, ?)", (
                (sample.id, sample.revision, self._serialize(sample)) for sample in samples
            ))

    def update(self, sample):
        expected = sample.revision
        sample.revision += 1
        try:
            with closing(sqlite3.connect(self.db)) as conn, conn:
                cursor = conn.execute("UPDATE samples SET payload = ?, revision = ? WHERE id = ? AND revision = ?", (
                    self._serialize(sample), sample.revision, sample.id, expected
                ))
                if cursor.rowcount != 1:
                    raise ValueError("Ảnh đã được cập nhật trong phiên khác. Hãy mở lại dự án.")
        except Exception:
            sample.revision = expected
            raise
