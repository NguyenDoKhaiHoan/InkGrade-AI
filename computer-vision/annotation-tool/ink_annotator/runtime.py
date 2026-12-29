import warnings


def torch_device(requested):
    if requested == "cpu":
        return "cpu"
    import torch
    available = torch.cuda.is_available()
    index = int(requested.split(":")[-1]) if ":" in requested else 0
    if available and 0 <= index < torch.cuda.device_count():
        return f"cuda:{index}"
    if requested != "auto":
        warnings.warn(f"{requested} unavailable in PyTorch; using CPU", stacklevel=2)
    return "cpu"


def paddle_device(requested):
    import paddle

    if requested == "cpu":
        return "cpu"
    index = int(requested.split(":")[-1]) if ":" in requested else 0
    if paddle.device.is_compiled_with_cuda() and paddle.device.cuda.device_count() > index >= 0:
        return f"gpu:{index}"
    if requested != "auto":
        warnings.warn(f"{requested} unavailable in Paddle; using CPU", stacklevel=2)
    return "cpu"


def is_gpu_error(error):
    message = str(error).lower()
    return any(word in message for word in ("cuda", "cudnn", "cublas", "gpu", "out of memory"))


class Inference:
    def __init__(self, make_model, device):
        self.make_model = make_model
        self.device = device
        self.model = None
        self.used_cpu_fallback = False

    def run(self, predict):
        try:
            return self._run(predict)
        except (RuntimeError, OSError, ValueError) as error:
            if self.device == "cpu" or not is_gpu_error(error):
                raise
            warnings.warn(f"Inference on {self.device} failed; retrying on CPU: {error}", stacklevel=2)
        self.model = None
        self.device = "cpu"
        self.used_cpu_fallback = True
        return self._run(predict)

    def _run(self, predict):
        if self.model is None:
            self.model = self.make_model(self.device)
        return predict(self.model, self.device)
