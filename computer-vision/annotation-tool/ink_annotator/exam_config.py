"""Load local exam inference options with explicit profile selection."""
from pathlib import Path
import re

from .schema import read_yaml

DEFAULT_CONFIG = Path("configs/exam-inference.yaml")


def inference_options(config, *, profile=None, device=None, batch_size=None):
    path = Path(config).resolve()
    data = read_yaml(path)
    profiles = data.get("recognition_profiles")
    profile = data.get("profile") if profile is None else profile
    if not isinstance(profile, str) or not isinstance(profiles, dict) or profile not in profiles:
        raise ValueError(f"Unknown recognition profile: {profile}")

    def model_path(value, label, required=True):
        if value is None and not required:
            return None
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{label} must be a local path")
        return (path.parent / value).resolve()

    device = data.get("device", "cpu") if device is None else device
    batch_size = data.get("batch_size", 4) if batch_size is None else batch_size
    imgsz = data.get("imgsz", 960)
    if not isinstance(device, str) or not re.fullmatch(r"cpu|auto|cuda(?::[0-9]+)?", device):
        raise ValueError("device must be cpu, auto, cuda or cuda:N")
    if type(batch_size) is not int or batch_size < 1 or type(imgsz) is not int or imgsz < 32:
        raise ValueError("batch_size must be positive and imgsz must be at least 32")
    return {
        "weights": model_path(data.get("weights"), "weights"),
        "model": model_path(profiles[profile], "recognition model"),
        "paddle_det": model_path(data.get("paddle_det"), "paddle_det", required=False),
        "paddle_rec": model_path(data.get("paddle_rec"), "paddle_rec", required=False),
        "device": device, "batch_size": batch_size, "imgsz": imgsz,
    }
