"""Pick the PyTorch device: an NVIDIA GPU when there is one, otherwise the CPU.

``VEXTRO_DEVICE`` can be ``auto`` (default), ``cpu`` or ``cuda``. Asking for
``cuda`` on a machine without a usable GPU logs a warning and uses the CPU.
"""

from __future__ import annotations

import logging
import os

logger = logging.getLogger(__name__)

DEVICE_ENV = "VEXTRO_DEVICE"
CHOICES = ("auto", "cpu", "cuda")


def select_device(preference: str | None = None):
    """Return a ``torch.device``. PyTorch is imported only when this is called."""

    import torch

    wanted = (preference or os.environ.get(DEVICE_ENV) or "auto").strip().lower()
    if wanted not in CHOICES:
        logger.warning("Unknown %s value %r; using auto.", DEVICE_ENV, wanted)
        wanted = "auto"
    if wanted != "cpu" and torch.cuda.is_available():
        return torch.device("cuda")
    if wanted == "cuda":
        logger.warning("%s=cuda but no NVIDIA GPU is usable; using the CPU.", DEVICE_ENV)
    return torch.device("cpu")


def to_device(model, device):
    """Move a model to ``device``; stay on the CPU if the GPU cannot take it."""

    import torch

    try:
        return model.to(device), device
    except RuntimeError:
        if device.type == "cpu":
            raise
        logger.warning("The GPU could not hold the model; using the CPU.", exc_info=True)
        cpu = torch.device("cpu")
        return model.to(cpu), cpu
