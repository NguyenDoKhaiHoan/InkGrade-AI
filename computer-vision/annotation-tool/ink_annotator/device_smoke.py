"""Inspect the device and run small functional forwards and optional backwards."""

import argparse
import importlib.metadata
import json
import platform
import shutil
import subprocess
from pathlib import Path


def smoke(requested, backward=False, precision="fp32"):
    import torch

    result = {"python": platform.python_version(), "requested_device": requested,
              "torch_cuda_runtime": torch.version.cuda, "cuda_available": torch.cuda.is_available(),
              "cuda_device_count": torch.cuda.device_count(), "training_started": False, "functional_only": True,
              "backward_requested": backward, "precision": precision}
    for name in ("torch", "torchvision", "transformers", "accelerate", "ultralytics"):
        try:
            result[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            result[name] = None
    if result["cuda_available"]:
        major, minor = torch.cuda.get_device_capability(0)
        result.update(cuda_name=torch.cuda.get_device_name(0), compute_capability=f"{major}.{minor}",
                      cuda_arch_list=torch.cuda.get_arch_list())
        driver_tool = shutil.which("nvidia-smi")
        if driver_tool:
            details = subprocess.run([driver_tool, "--query-gpu=name,driver_version,memory.total,memory.used",
                                      "--format=csv,noheader,nounits"], capture_output=True, text=True,
                                     timeout=10, check=False)
            if details.returncode == 0:
                result["nvidia_smi_gpu_driver_total_used_mib"] = details.stdout.splitlines()
    if requested == "cuda" and not result["cuda_available"]:
        return {**result, "status": "blocked_no_cuda"}
    device = "cuda:0" if requested != "cpu" and result["cuda_available"] else "cpu"
    result["device"] = device
    if (device == "cpu" and precision == "fp16") or (
            device == "cuda:0" and precision == "bf16" and not torch.cuda.is_bf16_supported(including_emulation=False)):
        return {**result, "status": "precision_unavailable"}
    from torchvision.models import mobilenet_v3_small
    from torchvision.models.vision_transformer import VisionTransformer
    from transformers import (
        TrOCRConfig,
        VisionEncoderDecoderConfig,
        VisionEncoderDecoderModel,
        ViTConfig,
    )

    torch.manual_seed(42)
    torch.set_num_threads(2)
    pixels = torch.rand(1, 3, 32, 32, device=device)
    encoder = ViTConfig(image_size=32, patch_size=8, hidden_size=32,
                        num_hidden_layers=1, num_attention_heads=4, intermediate_size=64)
    decoder = TrOCRConfig(vocab_size=32, d_model=32, decoder_layers=1, decoder_attention_heads=4,
                          decoder_ffn_dim=64, is_decoder=True, add_cross_attention=True)
    models = {
        "mobilenetv3_small": mobilenet_v3_small(weights=None, num_classes=2),
        "small_vit_smoke": VisionTransformer(image_size=32, patch_size=8, num_layers=1, num_heads=4,
                                             hidden_dim=32, mlp_dim=64, num_classes=2),
        "tiny_ocr_smoke": VisionEncoderDecoderModel(config=VisionEncoderDecoderConfig.from_encoder_decoder_configs(
            encoder, decoder)),
    }
    outputs = {}
    if device == "cuda:0":
        torch.cuda.reset_peak_memory_stats()
    dtype = torch.bfloat16 if precision == "bf16" else torch.float16
    with torch.set_grad_enabled(backward):
        tensor_op = (pixels.flatten() @ pixels.flatten()).item()
        for name, model in models.items():
            model = model.to(device).eval()
            with torch.autocast(device.split(":")[0], dtype=dtype, enabled=precision != "fp32"):
                logits = (model(pixel_values=pixels, decoder_input_ids=torch.tensor([[0, 4, 2]], device=device)).logits
                          if name == "tiny_ocr_smoke" else model(pixels))
            outputs[name] = {"shape": list(logits.shape), "finite": bool(torch.isfinite(logits).all())}
            if backward:
                loss = (logits.float() - 1).square().mean()
                loss.backward()
                gradients = [parameter.grad for parameter in model.parameters() if parameter.grad is not None]
                outputs[name].update(loss=loss.item(), gradients_finite=bool(gradients) and
                                     all(bool(torch.isfinite(gradient).all()) for gradient in gradients),
                                     gradients_nonzero=any(bool(gradient.count_nonzero()) for gradient in gradients))
        if device.startswith("cuda"):
            torch.cuda.synchronize()
            result["peak_vram_allocated_bytes"] = torch.cuda.max_memory_allocated()
            result["peak_vram_reserved_bytes"] = torch.cuda.max_memory_reserved()
    result.update(tensor_operation=tensor_op, forwards=outputs,
                  status="passed" if all(info["finite"] and info.get("gradients_finite", True)
                                         and info.get("gradients_nonzero", True)
                                         for info in outputs.values()) else "nonfinite_output")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--device", choices=("auto", "cpu", "cuda"), default="auto")
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--backward", action="store_true")
    parser.add_argument("--precision", choices=("fp32", "fp16", "bf16"), default="fp32")
    args = parser.parse_args()
    result = smoke(args.device, args.backward, args.precision)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    with args.report.open("x", encoding="utf-8") as handle:
        json.dump(result, handle, indent=2)
    print(result["status"], result.get("device"))
    if result["status"] != "passed":
        raise SystemExit(2)


if __name__ == "__main__":
    main()
