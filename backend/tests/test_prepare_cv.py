import hashlib
import json

import pytest
from dotenv import dotenv_values

from scripts.prepare_cv import configure, digest


def test_config_only_activates_matching_release(tmp_path):
    root = tmp_path / "models #1"
    output = tmp_path / "generated"
    env = tmp_path / ".env"
    env.write_text("OTHER=yes\n", encoding="utf-8")
    path = "C:/inkgrade-models/handwritten_detection/best.pt"
    entry = {"path": path, "bytes": 3, "sha256": hashlib.sha256(b"abc").hexdigest()}
    model = {"checkpoint_path": path, "weight_files": [entry], "configuration_files": []}
    release = {"models": {"handwritten_detection": model}, "written": {}}
    (tmp_path / "cv-release-manifest.example.json").write_text(json.dumps(release), encoding="utf-8")
    (tmp_path / "exam-inference.example.yaml").write_text("weights: " + path, encoding="utf-8")
    with pytest.raises(ValueError, match="best.pt"):
        configure(root, output, env, tmp_path)
    checkpoint = root / "handwritten_detection" / "best.pt"
    checkpoint.parent.mkdir(parents=True)
    checkpoint.write_bytes(b"bad")
    with pytest.raises(ValueError, match="best.pt"):
        configure(root, output, env, tmp_path)
    assert not output.exists()
    assert dotenv_values(env) == {"OTHER": "yes"}
    checkpoint.write_bytes(b"abc")
    manifest = configure(root, output, env, tmp_path)
    assert dotenv_values(env) == {"OTHER": "yes", "INKGRADE_CV_MANIFEST": manifest.as_posix()}
    data = json.loads(manifest.read_text(encoding="utf-8"))
    assert data["models"]["handwritten_detection"]["checkpoint_path"] == checkpoint.as_posix()
    yaml = output / "exam-inference.yaml"
    assert data["written"]["config_sha256"] == digest(yaml)
    assert json.loads(yaml.read_text(encoding="utf-8").split(": ", 1)[1]) == checkpoint.as_posix()
