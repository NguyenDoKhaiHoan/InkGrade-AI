from math import ceil, floor

import cv2
from PIL import Image

from .runtime import Inference, torch_device

MODELS = {"microsoft/trocr-base-handwritten", "microsoft/trocr-small-handwritten"}


def crop(image, xyxy):
    x0, y0, x1, y1 = xyxy
    return image[floor(y0):ceil(y1), floor(x0):ceil(x1)]


class TrOCR:
    def __init__(self, options, device):
        import torch

        self.torch = torch
        self.model_path = options.get("model_path") or options.get("model", "microsoft/trocr-small-handwritten")
        if not options.get("model_path") and self.model_path not in MODELS:
            raise ValueError("Choose a supported Microsoft TrOCR model or a local model_path")
        self.offline = not options.get("allow_model_download", False)
        self.engine = Inference(self._load, torch_device(device))
        self.batch_size = options.get("batch_size")
        self.fp32 = options.get("fp32", False)
        self.max_new_tokens = int(options.get("max_new_tokens", 128))
        if self.max_new_tokens < 1:
            raise ValueError("TrOCR max_new_tokens must be positive")
        if self.batch_size is not None and int(self.batch_size) < 1:
            raise ValueError("TrOCR batch_size must be positive")

    def _load(self, device):
        from transformers import TrOCRProcessor, VisionEncoderDecoderModel

        processor = TrOCRProcessor.from_pretrained(self.model_path, local_files_only=self.offline, use_fast=False)
        dtype = self.torch.float16 if device.startswith("cuda") and not self.fp32 else self.torch.float32
        model = VisionEncoderDecoderModel.from_pretrained(self.model_path, local_files_only=self.offline,
                                                          dtype=dtype).to(device).eval()
        return processor, model, dtype

    def _predict(self, bundle, device, images, max_new_tokens):
        processor, model, dtype = bundle
        output = []
        default_size = 2
        if device.startswith("cuda"):
            vram = self.torch.cuda.get_device_properties(device).total_memory / 1024**3
            default_size = 8 if vram >= 14 else 4
        batch_size = int(self.batch_size or default_size)
        for start in range(0, len(images), batch_size):
            pixels = processor(images=images[start:start+batch_size], return_tensors="pt").pixel_values
            with self.torch.inference_mode():
                generated = model.generate(pixels.to(device=device, dtype=dtype), max_new_tokens=max_new_tokens,
                                           num_beams=1, return_dict_in_generate=True, output_scores=True)
                log_probs = model.compute_transition_scores(generated.sequences, generated.scores, normalize_logits=True)
            texts = processor.batch_decode(generated.sequences, skip_special_tokens=True, clean_up_tokenization_spaces=False)
            tokens = generated.sequences[:, -log_probs.shape[1]:]
            special = set(processor.tokenizer.all_special_ids)
            for text, row, token_row in zip(texts, log_probs.tolist(), tokens.tolist()):
                scores = [value for value, token in zip(row, token_row) if token not in special]
                output.append((text, float(self.torch.tensor(scores).mean().exp()) if scores else None))
        return output

    def recognize_crops(self, images, *, max_new_tokens=None):
        pil_images = [Image.fromarray(cv2.cvtColor(image, cv2.COLOR_BGR2RGB)) for image in images]
        limit = self.max_new_tokens if max_new_tokens is None else min(self.max_new_tokens, max_new_tokens)
        return self.engine.run(lambda model, on: self._predict(model, on, pil_images, limit)) if pil_images else []

    def __call__(self, image, boxes):
        for box, (text, score) in zip(boxes, self.recognize_crops([crop(image, box.xyxy) for box in boxes])):
            box.recognized_text = text
            box.text_confidence = score
