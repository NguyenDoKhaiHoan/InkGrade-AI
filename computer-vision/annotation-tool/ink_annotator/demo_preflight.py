"""Check the local demo setup without allocating model weights."""
import importlib.util
import json
from os import environ
from pathlib import Path
from shutil import disk_usage
import sys


def main():
    if sys.version_info[:2] != (3, 11):
        sys.exit("InkGrade CV Demo requires the project's Python 3.11 environment.")
    required = ("streamlit", "pandas", "PIL", "cv2", "numpy", "pymupdf", "torch",
                "ultralytics", "transformers", "paddleocr", "paddle", "jsonschema")
    missing = [name for name in required if importlib.util.find_spec(name) is None]
    if missing:
        sys.exit("Missing Python modules: " + ", ".join(missing))
    import streamlit
    from inspect import signature
    if "on_change" not in signature(streamlit.tabs).parameters:
        sys.exit("This demo needs Streamlit with stateful tabs (tested with 1.69.0).")
    from .demo_workflow import available_devices, model_options, template_catalog

    work = Path(environ["INKGRADE_DEMO_WORK"])
    work.mkdir(parents=True, exist_ok=True)
    free = disk_usage(work).free
    config = Path(environ["INKGRADE_MODEL_CONFIG"])
    dataset = Path(environ["INKGRADE_DATASET"])
    templates = Path(environ["INKGRADE_TEMPLATES"])
    try:
        options = model_options(config, "cpu")
    except (OSError, ValueError, KeyError, TypeError) as error:
        sys.exit(str(error))
    if free < 512 * 1024**2:
        sys.exit("Demo workspace requires at least 512 MiB free for previews and uploads.")
    devices = available_devices()
    print(json.dumps({"python": sys.executable, "version": sys.version.split()[0], "streamlit": streamlit.__version__,
        "model_files": {key: str(options[key]) for key in ("weights", "model", "paddle_det", "paddle_rec")},
        "dataset": str(dataset), "dataset_index": (dataset / "manifests/pages").is_dir(),
        "review_database": (dataset / "project.sqlite3").is_file(), "templates": len(template_catalog(templates)),
        "cuda_available": any(device.startswith("cuda") for device in devices),
        "devices": devices, "work_free_bytes": free}, ensure_ascii=True, indent=2))
    if not (dataset / "manifests/pages").is_dir():
        print("Dataset is not mounted. Upload and local inference remain available.")


if __name__ == "__main__":
    main()
