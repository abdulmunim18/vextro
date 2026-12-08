"""One LSTM trained across many price series (a "global" model).

A single product rarely has enough days to train a network, so windows from
many series are pooled. Inputs are scale-free: ``log(price / last price)``, so
a Rs. 900 cable and a Rs. 300,000 laptop look alike. The one scaler (the
standard deviation of those log ratios) is fitted on training windows only and
saved with the weights; ``predict`` applies it and then reverses both steps.

PyTorch is optional: ``is_available()`` is False without it and callers run the
statistical models only.
"""

from __future__ import annotations

import json
import random
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from shared.device import select_device, to_device

MODEL_NAME = "global_lstm"
MODEL_VERSION = "lstm-v3"
PRICE_FLOOR = 0.01


def is_available() -> bool:
    try:
        import torch  # noqa: F401
    except Exception:
        return False
    return True


@dataclass
class LstmConfig:
    window: int = 28
    horizon: int = 30
    hidden_size: int = 48
    num_layers: int = 1
    learning_rate: float = 2e-3
    weight_decay: float = 1e-5
    batch_size: int = 256
    max_epochs: int = 60
    patience: int = 8
    seed: int = 42


@dataclass
class TrainingReport:
    train_windows: int
    validation_windows: int
    epochs_run: int
    best_epoch: int
    best_validation_loss: float
    scale: float
    seconds: float
    trained_at: str
    train_loss: list[float] = field(default_factory=list)
    validation_loss: list[float] = field(default_factory=list)


def make_windows(values: np.ndarray, window: int, horizon: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Raw (history, future) price windows and the index of each window's last target day."""

    values = np.maximum(np.asarray(values, dtype=float), PRICE_FLOOR)
    ends = range(window, len(values) - horizon + 1)
    if not ends:
        return np.zeros((0, window)), np.zeros((0, horizon)), np.zeros(0, dtype=int)
    history = np.stack([values[end - window : end] for end in ends])
    future = np.stack([values[end : end + horizon] for end in ends])
    last_target = np.asarray([end + horizon - 1 for end in ends])
    return history, future, last_target


def _log_ratios(history: np.ndarray, future: np.ndarray | None = None):
    anchor = history[:, -1:]
    x = np.log(history / anchor)
    y = None if future is None else np.log(future / anchor)
    return x, y


def _network(config: LstmConfig):
    from torch import nn

    class Network(nn.Module):
        def __init__(self) -> None:
            super().__init__()
            self.lstm = nn.LSTM(1, config.hidden_size, config.num_layers, batch_first=True)
            self.head = nn.Linear(config.hidden_size, config.horizon)

        def forward(self, x):
            output, _ = self.lstm(x.unsqueeze(-1))
            return self.head(output[:, -1, :])

    return Network()


class GlobalLstm:
    def __init__(self, config: LstmConfig | None = None) -> None:
        if not is_available():
            raise RuntimeError("PyTorch is not installed, so the LSTM is unavailable.")
        self.config = config or LstmConfig()
        self.scale = 1.0
        self.network = None
        self.report: TrainingReport | None = None
        self.metadata: dict[str, object] = {}

    def fit(
        self,
        train: tuple[np.ndarray, np.ndarray],
        validation: tuple[np.ndarray, np.ndarray],
        *,
        verbose: bool = False,
    ) -> TrainingReport:
        """Train on ``(history, future)`` windows; stop early on validation windows."""

        import torch
        from torch import nn

        config = self.config
        random.seed(config.seed)
        np.random.seed(config.seed)
        torch.manual_seed(config.seed)
        started = time.perf_counter()

        x_train, y_train = _log_ratios(*train)
        x_validation, y_validation = _log_ratios(*validation)
        if len(x_train) < 50 or len(x_validation) < 10:
            raise ValueError("The LSTM needs at least 50 training and 10 validation windows.")
        self.scale = float(max(np.std(x_train), 1e-3))  # fitted on training windows only

        def tensor(array: np.ndarray):
            return torch.from_numpy((array / self.scale).astype(np.float32))

        network, device = to_device(_network(config), select_device())
        inputs, targets = tensor(x_train).to(device), tensor(y_train).to(device)
        check_inputs, check_targets = tensor(x_validation).to(device), tensor(y_validation).to(device)
        optimizer = torch.optim.Adam(
            network.parameters(), lr=config.learning_rate, weight_decay=config.weight_decay
        )
        loss_function = nn.SmoothL1Loss(beta=0.5)
        generator = torch.Generator().manual_seed(config.seed)
        best_state, best_loss, best_epoch, stale = None, float("inf"), 0, 0
        train_history: list[float] = []
        validation_history: list[float] = []

        for epoch in range(1, config.max_epochs + 1):
            network.train()
            order = torch.randperm(len(inputs), generator=generator)
            total = 0.0
            for start in range(0, len(order), config.batch_size):
                batch = order[start : start + config.batch_size]
                optimizer.zero_grad()
                loss = loss_function(network(inputs[batch]), targets[batch])
                loss.backward()
                nn.utils.clip_grad_norm_(network.parameters(), 1.0)
                optimizer.step()
                total += float(loss.item()) * len(batch)
            network.eval()
            with torch.no_grad():
                validation_loss = float(loss_function(network(check_inputs), check_targets).item())
            train_history.append(round(total / len(inputs), 6))
            validation_history.append(round(validation_loss, 6))
            if verbose:
                print(f"lstm epoch {epoch}: train {train_history[-1]:.4f} validation {validation_loss:.4f}", flush=True)
            if validation_loss < best_loss - 1e-6:
                best_loss, best_epoch, stale = validation_loss, epoch, 0
                best_state = {key: value.detach().clone() for key, value in network.state_dict().items()}
            else:
                stale += 1
                if stale >= config.patience:
                    break

        if best_state is not None:
            network.load_state_dict(best_state)
        network.eval()
        self.network = network
        self.report = TrainingReport(
            train_windows=int(len(inputs)),
            validation_windows=int(len(check_inputs)),
            epochs_run=len(train_history),
            best_epoch=best_epoch,
            best_validation_loss=round(best_loss, 6),
            scale=self.scale,
            seconds=round(time.perf_counter() - started, 1),
            trained_at=datetime.now(timezone.utc).isoformat(),
            train_loss=train_history,
            validation_loss=validation_history,
        )
        return self.report

    def predict_many(self, histories: list[np.ndarray], horizon: int) -> np.ndarray:
        """Forecast several histories at once; recursive beyond the trained horizon."""

        import torch

        if self.network is None:
            raise RuntimeError("The LSTM has not been trained or loaded.")
        window = self.config.window
        buffers = []
        for history in histories:
            values = np.maximum(np.asarray(history, dtype=float), PRICE_FLOOR)
            if len(values) < window:
                values = np.concatenate([np.repeat(values[0], window - len(values)), values])
            buffers.append(values)
        outputs = np.zeros((len(histories), 0))
        while outputs.shape[1] < horizon:
            batch = np.stack([buffer[-window:] for buffer in buffers])
            x, _ = _log_ratios(batch)
            inputs = torch.from_numpy((x / self.scale).astype(np.float32))
            device = next(self.network.parameters()).device
            with torch.no_grad():
                scaled = self.network(inputs.to(device)).cpu().numpy()
            step = batch[:, -1:] * np.exp(scaled * self.scale)  # inverse of both transforms
            outputs = np.concatenate([outputs, step], axis=1)
            buffers = [np.concatenate([buffer, row]) for buffer, row in zip(buffers, step)]
        return np.maximum(outputs[:, :horizon], PRICE_FLOOR)

    def predict(self, history: np.ndarray, horizon: int) -> np.ndarray:
        return self.predict_many([history], horizon)[0]

    def save(self, directory: Path, metadata: dict[str, object] | None = None) -> None:
        import torch

        if self.network is None:
            raise RuntimeError("Train the model before saving it.")
        directory.mkdir(parents=True, exist_ok=True)
        torch.save(self.network.state_dict(), directory / "model.pt")
        payload = {
            "model_name": MODEL_NAME,
            "model_version": MODEL_VERSION,
            "config": asdict(self.config),
            "scale": self.scale,
            "training": asdict(self.report) if self.report else None,
            "metadata": metadata or {},
        }
        (directory / "model.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")

    @classmethod
    def load(cls, directory: Path) -> "GlobalLstm":
        import torch

        payload = json.loads((directory / "model.json").read_text(encoding="utf-8"))
        if payload.get("model_version") != MODEL_VERSION:
            raise ValueError(f"Unsupported LSTM version: {payload.get('model_version')}")
        instance = cls(LstmConfig(**payload["config"]))
        instance.scale = float(payload["scale"])
        network = _network(instance.config)
        # weights_only=True: never unpickle arbitrary objects.
        # map_location: weights saved on a GPU must still load on a CPU-only machine.
        state = torch.load(directory / "model.pt", map_location="cpu", weights_only=True)
        network.load_state_dict(state)
        network, _device = to_device(network, select_device())
        network.eval()
        instance.network = network
        instance.metadata = payload.get("metadata") or {}
        return instance
