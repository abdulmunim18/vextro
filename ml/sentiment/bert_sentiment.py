"""Fine-tune bert-base-uncased on the prepared English review split.

The encoder starts from the pretrained checkpoint. Its 3-class classification
head is randomly initialized and is not a sentiment model until fine-tuning
updates it. The targets are the rating-derived weak labels.
"""

from __future__ import annotations

import json
import random
import sys
from pathlib import Path

ML_ROOT = Path(__file__).resolve().parents[1]
LOCAL_DEPS = ML_ROOT.parent / ".pydeps"
if LOCAL_DEPS.exists() and str(LOCAL_DEPS) not in sys.path:
    sys.path.insert(0, str(LOCAL_DEPS))

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import torch
from sklearn.metrics import (
    accuracy_score,
    confusion_matrix,
    precision_recall_fscore_support,
)
from torch import nn
from torch.optim import AdamW
from torch.utils.data import DataLoader, TensorDataset
from transformers import (
    AutoModelForSequenceClassification,
    AutoTokenizer,
    get_linear_schedule_with_warmup,
)

PREPARED_DIR = ML_ROOT / "datasets" / "amazon_cell_phones" / "prepared"
ARTIFACT_DIR = ML_ROOT / "artifacts" / "sentiment_bert"
FIGURE_DIR = ML_ROOT / "figures"

MODEL_NAME = "bert-base-uncased"
LABEL_NAMES = ("negative", "neutral", "positive")
MAX_LENGTH = 128
LEARNING_RATE = 2e-5
WEIGHT_DECAY = 0.01
BATCH_SIZE = 8
EVAL_BATCH_SIZE = 16
GRADIENT_ACCUMULATION_STEPS = 2
MAX_EPOCHS = 3
EARLY_STOPPING_PATIENCE = 1
WARMUP_RATIO = 0.06
MAX_GRAD_NORM = 1.0
SEED = 42


def set_seed(seed: int = SEED) -> None:
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)


def load_split(path: Path) -> pd.DataFrame:
    """Load one prepared split. The text column is the cleaned title plus body."""

    frame = pd.read_csv(path, usecols=["source_row", "model_text", "sentiment_label"])
    if frame["model_text"].isna().any() or frame["sentiment_label"].isna().any():
        raise ValueError(f"{path.name} contains a missing review or label.")
    return frame


def encode_labels(labels: list[str] | pd.Series) -> list[int]:
    mapping = {name: index for index, name in enumerate(LABEL_NAMES)}
    encoded: list[int] = []
    for label in labels:
        if label not in mapping:
            raise ValueError(f"Unknown sentiment label: {label!r}.")
        encoded.append(mapping[label])
    return encoded


def class_weights_from_labels(label_ids: list[int], class_count: int) -> torch.Tensor:
    """Inverse-frequency weights from the training split only.

    weight_c = N / (K * count_c). A frequent class receives a smaller weight.
    """

    counts = torch.bincount(torch.tensor(label_ids), minlength=class_count).float()
    if torch.any(counts == 0):
        raise ValueError("Every sentiment class must appear in the training split.")
    return counts.sum() / (class_count * counts)


def truncation_counts(tokenizer: AutoTokenizer, texts: list[str], max_length: int) -> dict[str, int]:
    """Count reviews whose WordPiece sequence, including special tokens, exceeds the limit."""

    encoded = tokenizer(
        texts,
        add_special_tokens=True,
        truncation=False,
        padding=False,
    )["input_ids"]
    longer = sum(len(item) > max_length for item in encoded)
    return {"reviews": len(texts), "longer_than_max_length": longer, "max_length": max_length}


def make_dataset(
    tokenizer: AutoTokenizer,
    texts: list[str],
    label_ids: list[int],
    max_length: int,
) -> TensorDataset:
    encoded = tokenizer(
        texts,
        padding="max_length",
        truncation=True,
        max_length=max_length,
        return_tensors="pt",
    )
    labels = torch.tensor(label_ids, dtype=torch.long)
    return TensorDataset(encoded["input_ids"], encoded["attention_mask"], labels)


def make_loader(dataset: TensorDataset, batch_size: int, shuffle: bool) -> DataLoader:
    return DataLoader(dataset, batch_size=batch_size, shuffle=shuffle)


def load_classifier(model_name: str = MODEL_NAME) -> tuple[AutoTokenizer, torch.nn.Module]:
    """Load the pretrained encoder and a new 3-class head.

    bert-base-uncased does not contain this head. Transformers initializes
    ``classifier.weight`` and ``classifier.bias`` randomly.
    """

    tokenizer = AutoTokenizer.from_pretrained(model_name)
    model = AutoModelForSequenceClassification.from_pretrained(
        model_name,
        num_labels=len(LABEL_NAMES),
        id2label={index: name for index, name in enumerate(LABEL_NAMES)},
        label2id={name: index for index, name in enumerate(LABEL_NAMES)},
    )
    return tokenizer, model


def probabilities_from_logits(
    logits: torch.Tensor,
    label_names: tuple[str, ...] = LABEL_NAMES,
) -> dict[str, float | str]:
    """Turn one review's logits into a label and three probabilities."""

    probabilities = torch.softmax(logits.float(), dim=-1)
    predicted_index = int(torch.argmax(probabilities).item())
    by_name = {
        name: float(probabilities[index].item())
        for index, name in enumerate(label_names)
    }
    return {
        "predicted_sentiment": label_names[predicted_index],
        "negative_probability": by_name["negative"],
        "neutral_probability": by_name["neutral"],
        "positive_probability": by_name["positive"],
    }


def predict_sentiment(
    text: str,
    model: torch.nn.Module,
    tokenizer: AutoTokenizer,
    device: torch.device,
    max_length: int = MAX_LENGTH,
) -> dict[str, float | str]:
    """Classify one review. The probabilities are a softmax over the three logits."""

    if not text or not str(text).strip():
        raise ValueError("Review text is empty.")
    model.eval()
    encoded = tokenizer(
        str(text),
        padding=True,
        truncation=True,
        max_length=max_length,
        return_tensors="pt",
    )
    encoded = {name: value.to(device) for name, value in encoded.items()}
    with torch.no_grad():
        logits = model(**encoded).logits.squeeze(0)
    return probabilities_from_logits(logits.cpu())


def evaluate_model(
    model: torch.nn.Module,
    loader: DataLoader,
    criterion: nn.Module,
    device: torch.device,
) -> dict[str, object]:
    model.eval()
    losses: list[float] = []
    predictions: list[int] = []
    targets: list[int] = []
    with torch.no_grad():
        for input_ids, attention_mask, labels in loader:
            input_ids = input_ids.to(device)
            attention_mask = attention_mask.to(device)
            labels = labels.to(device)
            logits = model(input_ids=input_ids, attention_mask=attention_mask).logits
            losses.append(float(criterion(logits, labels).item()))
            predictions.extend(torch.argmax(logits, dim=-1).cpu().tolist())
            targets.extend(labels.cpu().tolist())
    return _metric_report(targets, predictions, sum(losses) / len(losses))


def majority_baseline(train_labels: list[str], test_labels: list[str]) -> dict[str, object]:
    """Score the constant predictor that always emits the training majority label."""

    majority = max(set(train_labels), key=train_labels.count)
    encoded_truth = encode_labels(test_labels)
    predicted = [LABEL_NAMES.index(majority)] * len(encoded_truth)
    report = _metric_report(encoded_truth, predicted, None)
    report["majority_label"] = majority
    return report


def train_model(
    model: torch.nn.Module,
    train_loader: DataLoader,
    validation_loader: DataLoader,
    criterion: nn.Module,
    device: torch.device,
    history_path: Path,
    checkpoint_path: Path | None = None,
) -> tuple[torch.nn.Module, list[dict[str, object]], int]:
    """Fine-tune and restore the epoch with the highest validation macro F1."""

    optimizer = AdamW(
        _adamw_groups(model, WEIGHT_DECAY),
        lr=LEARNING_RATE,
    )
    updates_per_epoch = _optimizer_steps(len(train_loader))
    total_updates = updates_per_epoch * MAX_EPOCHS
    scheduler = get_linear_schedule_with_warmup(
        optimizer,
        num_warmup_steps=int(total_updates * WARMUP_RATIO),
        num_training_steps=total_updates,
    )
    scaler = torch.amp.GradScaler("cuda", enabled=device.type == "cuda")
    best_f1 = -1.0
    best_epoch = 0
    best_state: dict[str, torch.Tensor] | None = None
    epochs_without_improvement = 0
    history: list[dict[str, object]] = []

    for epoch in range(1, MAX_EPOCHS + 1):
        train_loss = _train_one_epoch(
            model,
            train_loader,
            criterion,
            optimizer,
            scheduler,
            scaler,
            device,
            epoch,
        )
        validation = evaluate_model(model, validation_loader, criterion, device)
        row = {
            "epoch": epoch,
            "train_loss": train_loss,
            "validation_loss": validation["loss"],
            "validation_accuracy": validation["accuracy"],
            "validation_precision_macro": validation["precision_macro"],
            "validation_recall_macro": validation["recall_macro"],
            "validation_f1_macro": validation["f1_macro"],
            "validation_precision_per_class": validation["precision_per_class"],
            "validation_recall_per_class": validation["recall_per_class"],
            "validation_f1_per_class": validation["f1_per_class"],
        }
        history.append(row)
        _write_json(history_path, history)
        print(
            f"Epoch {epoch}: train_loss {train_loss:.4f} "
            f"validation_loss {validation['loss']:.4f} "
            f"validation_macro_f1 {validation['f1_macro']:.4f}",
            flush=True,
        )
        if validation["f1_macro"] > best_f1:
            best_f1 = float(validation["f1_macro"])
            best_epoch = epoch
            best_state = {
                name: value.detach().cpu().clone()
                for name, value in model.state_dict().items()
            }
            if checkpoint_path is not None:
                checkpoint_path.parent.mkdir(parents=True, exist_ok=True)
                torch.save(
                    {
                        "epoch": best_epoch,
                        "validation_f1_macro": best_f1,
                        "state_dict": best_state,
                    },
                    checkpoint_path,
                )
                print(f"Saved checkpoint for epoch {best_epoch}.", flush=True)
            epochs_without_improvement = 0
        else:
            epochs_without_improvement += 1
            if epochs_without_improvement >= EARLY_STOPPING_PATIENCE:
                print(
                    f"Early stopping after epoch {epoch}. "
                    f"Best validation macro F1 was epoch {best_epoch}.",
                    flush=True,
                )
                break

    if best_state is None:
        raise RuntimeError("Training did not produce a checkpoint.")
    model.load_state_dict(best_state)
    return model, history, best_epoch


def save_loss_figure(history: list[dict[str, object]], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    epochs = [int(row["epoch"]) for row in history]
    figure, axis = plt.subplots(figsize=(8, 4.5))
    axis.plot(epochs, [float(row["train_loss"]) for row in history], marker="o", label="Training loss")
    axis.plot(
        epochs,
        [float(row["validation_loss"]) for row in history],
        marker="o",
        label="Validation loss",
    )
    axis.set_xlabel("Epoch")
    axis.set_ylabel("Mean weighted cross-entropy")
    axis.set_title("Fine-tuning loss for bert-base-uncased")
    axis.legend()
    figure.tight_layout()
    figure.savefig(path, dpi=140)
    plt.close(figure)


def save_fine_tuned_model(
    model: torch.nn.Module,
    tokenizer: AutoTokenizer,
    directory: Path,
) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    model.save_pretrained(directory)
    tokenizer.save_pretrained(directory)


def _train_one_epoch(
    model: torch.nn.Module,
    loader: DataLoader,
    criterion: nn.Module,
    optimizer: AdamW,
    scheduler: torch.optim.lr_scheduler.LRScheduler,
    scaler: torch.amp.GradScaler,
    device: torch.device,
    epoch: int,
) -> float:
    model.train()
    optimizer.zero_grad(set_to_none=True)
    total_loss = 0.0
    for step, (input_ids, attention_mask, labels) in enumerate(loader, start=1):
        input_ids = input_ids.to(device)
        attention_mask = attention_mask.to(device)
        labels = labels.to(device)
        with torch.amp.autocast("cuda", enabled=device.type == "cuda"):
            logits = model(input_ids=input_ids, attention_mask=attention_mask).logits
            loss = criterion(logits, labels)
        total_loss += float(loss.item())
        scaled = loss / GRADIENT_ACCUMULATION_STEPS
        scaler.scale(scaled).backward()
        if step % GRADIENT_ACCUMULATION_STEPS == 0 or step == len(loader):
            scaler.unscale_(optimizer)
            torch.nn.utils.clip_grad_norm_(model.parameters(), MAX_GRAD_NORM)
            scaler.step(optimizer)
            scaler.update()
            optimizer.zero_grad(set_to_none=True)
            scheduler.step()
        if step % 500 == 0 or step == len(loader):
            print(
                f"Epoch {epoch} step {step}/{len(loader)} "
                f"mean_train_loss {total_loss / step:.4f}",
                flush=True,
            )
    return total_loss / len(loader)


def _metric_report(
    targets: list[int],
    predictions: list[int],
    loss: float | None,
) -> dict[str, object]:
    labels = list(range(len(LABEL_NAMES)))
    precision, recall, f1, support = precision_recall_fscore_support(
        targets,
        predictions,
        labels=labels,
        average=None,
        zero_division=0,
    )
    precision_macro, recall_macro, f1_macro, _ = precision_recall_fscore_support(
        targets,
        predictions,
        labels=labels,
        average="macro",
        zero_division=0,
    )
    return {
        "loss": None if loss is None else float(loss),
        "accuracy": float(accuracy_score(targets, predictions)),
        "precision_macro": float(precision_macro),
        "recall_macro": float(recall_macro),
        "f1_macro": float(f1_macro),
        "support": {name: int(support[index]) for index, name in enumerate(LABEL_NAMES)},
        "precision_per_class": {
            name: float(precision[index]) for index, name in enumerate(LABEL_NAMES)
        },
        "recall_per_class": {
            name: float(recall[index]) for index, name in enumerate(LABEL_NAMES)
        },
        "f1_per_class": {
            name: float(f1[index]) for index, name in enumerate(LABEL_NAMES)
        },
        "confusion_matrix": confusion_matrix(targets, predictions, labels=labels).tolist(),
        "confusion_matrix_labels": list(LABEL_NAMES),
    }


def _adamw_groups(model: torch.nn.Module, weight_decay: float) -> list[dict[str, object]]:
    decay: list[torch.nn.Parameter] = []
    no_decay: list[torch.nn.Parameter] = []
    for name, parameter in model.named_parameters():
        if not parameter.requires_grad:
            continue
        if name.endswith("bias") or "LayerNorm.weight" in name:
            no_decay.append(parameter)
        else:
            decay.append(parameter)
    return [
        {"params": decay, "weight_decay": weight_decay},
        {"params": no_decay, "weight_decay": 0.0},
    ]


def _optimizer_steps(batch_count: int) -> int:
    return (batch_count + GRADIENT_ACCUMULATION_STEPS - 1) // GRADIENT_ACCUMULATION_STEPS


def _write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def run_sentiment_experiment() -> dict[str, object]:
    """Fine-tune, score the test split once, and save the model."""

    set_seed(SEED)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    print(f"device {device}", flush=True)
    if device.type == "cuda":
        print(torch.cuda.get_device_name(0), flush=True)

    train_frame = load_split(PREPARED_DIR / "reviews_train.csv")
    validation_frame = load_split(PREPARED_DIR / "reviews_validation.csv")
    test_frame = load_split(PREPARED_DIR / "reviews_test.csv")
    print(
        f"train {len(train_frame)} validation {len(validation_frame)} test {len(test_frame)}",
        flush=True,
    )

    tokenizer, model = load_classifier(MODEL_NAME)
    train_lengths = truncation_counts(
        tokenizer,
        train_frame["model_text"].astype(str).tolist(),
        MAX_LENGTH,
    )
    print(f"training reviews longer than {MAX_LENGTH}: {train_lengths}", flush=True)
    train_ids = encode_labels(train_frame["sentiment_label"])
    validation_ids = encode_labels(validation_frame["sentiment_label"])
    test_ids = encode_labels(test_frame["sentiment_label"])

    model.to(device)
    parameter_count = sum(parameter.numel() for parameter in model.parameters())
    print(f"parameters {parameter_count}", flush=True)
    train_dataset = make_dataset(
        tokenizer,
        train_frame["model_text"].astype(str).tolist(),
        train_ids,
        MAX_LENGTH,
    )
    validation_dataset = make_dataset(
        tokenizer,
        validation_frame["model_text"].astype(str).tolist(),
        validation_ids,
        MAX_LENGTH,
    )
    test_dataset = make_dataset(
        tokenizer,
        test_frame["model_text"].astype(str).tolist(),
        test_ids,
        MAX_LENGTH,
    )
    class_weights = class_weights_from_labels(train_ids, len(LABEL_NAMES)).to(device)
    criterion = nn.CrossEntropyLoss(weight=class_weights)
    print(
        "class weights "
        + str({name: float(class_weights[index]) for index, name in enumerate(LABEL_NAMES)}),
        flush=True,
    )

    test_loader = make_loader(test_dataset, EVAL_BATCH_SIZE, shuffle=False)
    majority = majority_baseline(
        train_frame["sentiment_label"].tolist(),
        test_frame["sentiment_label"].tolist(),
    )
    untrained = evaluate_model(model, test_loader, criterion, device)
    print(
        "majority baseline "
        f"{majority['majority_label']} accuracy {majority['accuracy']:.4f} "
        f"macro_f1 {majority['f1_macro']:.4f}",
        flush=True,
    )
    print(
        f"untrained head accuracy {untrained['accuracy']:.4f} "
        f"macro_f1 {untrained['f1_macro']:.4f}",
        flush=True,
    )

    model, history, best_epoch = train_model(
        model,
        make_loader(train_dataset, BATCH_SIZE, shuffle=True),
        make_loader(validation_dataset, EVAL_BATCH_SIZE, shuffle=False),
        criterion,
        device,
        ARTIFACT_DIR / "training_history.json",
        ARTIFACT_DIR / "best_checkpoint.pt",
    )
    fine_tuned = evaluate_model(model, test_loader, criterion, device)
    print(
        f"fine-tuned test accuracy {fine_tuned['accuracy']:.4f} "
        f"macro_precision {fine_tuned['precision_macro']:.4f} "
        f"macro_recall {fine_tuned['recall_macro']:.4f} "
        f"macro_f1 {fine_tuned['f1_macro']:.4f}",
        flush=True,
    )
    print(f"per-class f1 {fine_tuned['f1_per_class']}", flush=True)
    print(f"confusion matrix {fine_tuned['confusion_matrix']}", flush=True)

    predictions: list[dict[str, object]] = []
    for label in LABEL_NAMES:
        row = test_frame.loc[test_frame["sentiment_label"] == label].iloc[0]
        prediction = predict_sentiment(str(row["model_text"]), model, tokenizer, device)
        predictions.append(
            {
                "source_row": int(row["source_row"]),
                "true_sentiment": label,
                "review_excerpt": str(row["model_text"])[:240],
                **prediction,
            }
        )
        print(label, prediction, flush=True)

    ARTIFACT_DIR.mkdir(parents=True, exist_ok=True)
    save_fine_tuned_model(model, tokenizer, ARTIFACT_DIR / "fine_tuned")
    save_loss_figure(history, FIGURE_DIR / "sentiment_bert_loss.png")
    label_mapping = {name: index for index, name in enumerate(LABEL_NAMES)}
    config = {
        "model_name": MODEL_NAME,
        "fine_tuned": True,
        "pretrained_checkpoint_has_sentiment_head": False,
        "max_length": MAX_LENGTH,
        "learning_rate": LEARNING_RATE,
        "weight_decay": WEIGHT_DECAY,
        "weight_decay_excluded": ["bias", "LayerNorm.weight"],
        "optimizer": "AdamW",
        "batch_size": BATCH_SIZE,
        "gradient_accumulation_steps": GRADIENT_ACCUMULATION_STEPS,
        "effective_batch_size": BATCH_SIZE * GRADIENT_ACCUMULATION_STEPS,
        "max_epochs": MAX_EPOCHS,
        "best_epoch": best_epoch,
        "early_stopping_patience": EARLY_STOPPING_PATIENCE,
        "early_stopping_metric": "validation_macro_f1",
        "warmup_ratio": WARMUP_RATIO,
        "max_grad_norm": MAX_GRAD_NORM,
        "mixed_precision": "fp16" if device.type == "cuda" else "off",
        "class_weights": {
            name: float(class_weights[index]) for index, name in enumerate(LABEL_NAMES)
        },
        "seed": SEED,
        "device": device.type,
        "gpu": torch.cuda.get_device_name(0) if device.type == "cuda" else None,
        "parameter_count": parameter_count,
        "train_rows": len(train_frame),
        "validation_rows": len(validation_frame),
        "test_rows": len(test_frame),
        "training_reviews_longer_than_max_length": train_lengths,
        "label_source": "rating_1_2_negative_3_neutral_4_5_positive",
    }
    results = {
        "majority_class_baseline": majority,
        "pretrained_encoder_untrained_head": untrained,
        "fine_tuned_best_checkpoint": fine_tuned,
        "best_epoch": best_epoch,
        "note": (
            "The untrained head uses the pretrained bert-base-uncased encoder and a randomly "
            "initialized 3-class layer. It was evaluated before any optimizer step. The fine-tuned "
            "numbers are the checkpoint with the best validation macro F1, scored once on the test split. "
            "Both scores measure agreement with rating-derived labels."
        ),
    }
    _write_json(ARTIFACT_DIR / "label_mapping.json", label_mapping)
    _write_json(ARTIFACT_DIR / "model_config.json", config)
    _write_json(ARTIFACT_DIR / "results.json", results)
    _write_json(ARTIFACT_DIR / "sample_predictions.json", predictions)
    print(f"saved {ARTIFACT_DIR}", flush=True)
    return results


if __name__ == "__main__":
    run_sentiment_experiment()
