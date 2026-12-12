"""Move the fine-tuned XLM-R model between machines without Git LFS.

    python -m sentiment.weights pack <zip>       on the machine that has it
    python -m sentiment.weights install <zip>    on the machine that does not

A normal clone gets these files with ``git lfs pull``; this is for copying them
by hand. ``pack`` records every file's SHA-256 in ``xlmr_manifest.json``, which is kept
in git. ``install`` writes only those files and only if each one matches, so a
damaged or different package is refused.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import zipfile
from pathlib import Path

from sentiment.classifier import ARTIFACT_DIR, XLMR_DIR

MANIFEST = ARTIFACT_DIR / "xlmr_manifest.json"
FILES = (
    "config.json",
    "model.safetensors",
    "sentencepiece.bpe.model",
    "special_tokens_map.json",
    "tokenizer.json",
    "tokenizer_config.json",
)


def _digest(handle) -> str:
    digest = hashlib.sha256()
    for block in iter(lambda: handle.read(1 << 20), b""):
        digest.update(block)
    return digest.hexdigest()


def pack(package: Path, source: Path = XLMR_DIR, manifest: Path = MANIFEST) -> None:
    missing = [name for name in FILES if not (source / name).is_file()]
    if missing:
        raise SystemExit(f"{source} does not have: {', '.join(missing)}")
    hashes = {}
    for name in FILES:
        with (source / name).open("rb") as handle:
            hashes[name] = _digest(handle)
    package.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(package, "x", zipfile.ZIP_STORED) as archive:
        for name in FILES:
            archive.write(source / name, name)
    manifest.write_text(json.dumps({"sha256": hashes}, indent=2) + "\n", encoding="utf-8")


def install(package: Path, target: Path = XLMR_DIR, manifest: Path = MANIFEST) -> None:
    hashes = json.loads(manifest.read_text(encoding="utf-8"))["sha256"]
    if target.exists():
        raise SystemExit(f"{target} already exists; move it away first.")
    staging = target.with_name(target.name + ".partial")
    shutil.rmtree(staging, ignore_errors=True)
    staging.mkdir(parents=True)
    try:
        with zipfile.ZipFile(package) as archive:
            for name, expected in hashes.items():
                # Names come from the manifest in git, never from the package.
                with archive.open(name) as source, (staging / name).open("wb") as copy:
                    shutil.copyfileobj(source, copy)
                with (staging / name).open("rb") as handle:
                    if _digest(handle) != expected:
                        raise SystemExit(f"{name} does not match the manifest; nothing was installed.")
        staging.rename(target)
    finally:
        shutil.rmtree(staging, ignore_errors=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m sentiment.weights")
    parser.add_argument("command", choices=("pack", "install"))
    parser.add_argument("package", type=Path)
    args = parser.parse_args(argv)
    {"pack": pack, "install": install}[args.command](args.package)
    print(f"{args.command}: done")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
