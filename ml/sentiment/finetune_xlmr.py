"""Fine-tune XLM-RoBERTa on the multilingual review training split.

Runs on an NVIDIA GPU when one is available, otherwise on the CPU (see
``shared.device``).

The word-embedding matrix and the lowest encoder layers are frozen, batches
group reviews of similar length, and the model is evaluated on the validation
split after every epoch. Only the best epoch is kept. Test data is never read
here; ``evaluate_multilingual`` scores it once.

    python -m sentiment.finetune_xlmr --epochs 2      (from the ml/ folder)
"""

from __future__ import annotations

import argparse
import json
import random
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from sentiment.evaluation_metrics import macro_f1
from sentiment.multilingual_data import ML_ROOT, SEED, build_dataset
from sentiment.xlmr import BASE_MODEL, BASE_WEIGHTS_REVISION, LABELS, XLMRSentiment

OUTPUT_DIR = ML_ROOT / "artifacts" / "sentiment_multilingual" / "xlmr"


def _length_batches(lengths: list[int], batch_size: int, generator: np.random.Generator) -> list[list[int]]:
    """Shuffle, sort inside large chunks by length, then shuffle the batches."""

    order = generator.permutation(len(lengths))
    chunk = batch_size * 50
    batches: list[list[int]] = []
    for start in range(0, len(order), chunk):
        part = sorted(order[start : start + chunk], key=lambda index: lengths[index])
        batches.extend([list(map(int, part[i : i + batch_size])) for i in range(0, len(part), batch_size)])
    generator.shuffle(batches)
    return batches


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m sentiment.finetune_xlmr")
    parser.add_argument("--data-dir", type=Path, default=None)
    parser.add_argument("--output-dir", type=Path, default=OUTPUT_DIR)
    parser.add_argument("--epochs", type=int, default=2)
    parser.add_argument("--batch-size", type=int, default=24)
    parser.add_argument("--lr", type=float, default=2e-5)
    parser.add_argument("--max-length", type=int, default=96)
    parser.add_argument("--frozen-layers", type=int, default=4)
    parser.add_argument("--max-train", type=int, default=0, help="0 uses the whole training split")
    parser.add_argument("--threads", type=int, default=3)
    args = parser.parse_args(argv)

    import torch
    from torch import nn
    from transformers import get_linear_schedule_with_warmup

    random.seed(SEED)
    np.random.seed(SEED)
    torch.manual_seed(SEED)
    torch.set_num_threads(args.threads)

    data = build_dataset(args.data_dir)
    train = data[data["split"] == "train"]
    validation = data[data["split"] == "validation"]
    if args.max_train and len(train) > args.max_train:
        train = train.sample(args.max_train, random_state=SEED)
    texts = train["text"].tolist()
    targets = torch.tensor([LABELS.index(label) for label in train["label"]])

    classifier = XLMRSentiment(BASE_MODEL)
    model, tokenizer = classifier.model, classifier.tokenizer
    for parameter in model.roberta.embeddings.parameters():
        parameter.requires_grad = False
    for layer in model.roberta.encoder.layer[: args.frozen_layers]:
        for parameter in layer.parameters():
            parameter.requires_grad = False
    trainable = [parameter for parameter in model.parameters() if parameter.requires_grad]
    print(
        f"training rows {len(texts)}, validation rows {len(validation)}, "
        f"trainable parameters {sum(p.numel() for p in trainable) / 1e6:.1f}M",
        flush=True,
    )

    lengths = [min(args.max_length, len(ids)) for ids in tokenizer(texts, truncation=False)["input_ids"]]
    steps_per_epoch = int(np.ceil(len(texts) / args.batch_size))
    total_steps = steps_per_epoch * args.epochs
    optimizer = torch.optim.AdamW(trainable, lr=args.lr, weight_decay=0.01)
    scheduler = get_linear_schedule_with_warmup(optimizer, int(0.06 * total_steps), total_steps)
    loss_function = nn.CrossEntropyLoss()

    history: list[float] = []
    epochs: list[dict[str, float]] = []
    best_score = -1.0
    started = time.perf_counter()
    step = 0
    for epoch in range(1, args.epochs + 1):
        model.train()
        generator = np.random.default_rng(SEED + epoch)
        for batch in _length_batches(lengths, args.batch_size, generator):
            encoded = tokenizer(
                [texts[i] for i in batch],
                padding=True,
                truncation=True,
                max_length=args.max_length,
                return_tensors="pt",
            ).to(classifier.device)
            loss = loss_function(model(**encoded).logits, targets[batch].to(classifier.device))
            loss.backward()
            nn.utils.clip_grad_norm_(trainable, 1.0)
            optimizer.step()
            scheduler.step()
            optimizer.zero_grad(set_to_none=True)
            step += 1
            history.append(round(float(loss.item()), 4))
            if step % 50 == 0:
                elapsed = time.perf_counter() - started
                remaining = elapsed / step * (total_steps - step)
                print(
                    f"epoch {epoch} step {step}/{total_steps} loss(avg50)={np.mean(history[-50:]):.4f} "
                    f"elapsed={elapsed / 60:.1f}m remaining~{remaining / 60:.1f}m",
                    flush=True,
                )
        model.eval()
        probabilities = classifier.predict_proba(validation["text"].tolist())
        predictions = [LABELS[i] for i in probabilities.argmax(axis=1)]
        score = macro_f1(validation["label"], predictions)
        epochs.append({"epoch": epoch, "validation_macro_f1": round(score, 4)})
        print(f"epoch {epoch} finished: validation macro-F1 {score:.4f}", flush=True)
        if score > best_score:
            best_score = score
            args.output_dir.mkdir(parents=True, exist_ok=True)
            model.save_pretrained(args.output_dir, safe_serialization=True)
            tokenizer.save_pretrained(args.output_dir)
        (args.output_dir / "training.json").write_text(
            json.dumps(
                {
                    "finished_at": datetime.now(timezone.utc).isoformat(),
                    "base_model": BASE_MODEL,
                    "revision": BASE_WEIGHTS_REVISION,
                    "training_rows": len(texts),
                    "sources": train["source"].value_counts().to_dict(),
                    "epochs_requested": args.epochs,
                    "epochs": epochs,
                    "best_validation_macro_f1": round(best_score, 4),
                    "batch_size": args.batch_size,
                    "learning_rate": args.lr,
                    "max_length": args.max_length,
                    "frozen_layers": args.frozen_layers,
                    "seed": SEED,
                    "train_seconds": round(time.perf_counter() - started, 1),
                    "loss_history": history,
                },
                indent=2,
            ),
            encoding="utf-8",
        )
    print(f"done: best validation macro-F1 {best_score:.4f}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
