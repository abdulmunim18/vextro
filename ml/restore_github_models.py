"""Join the GitHub-sized pieces of the large trained files.

GitHub rejects one file over 100 MB. The fine-tuned sentiment weights, the
sentiment training checkpoint, and the retail parquet are stored as pieces
under ml/github_parts/parts/. This script writes those pieces back to the
paths the modules already load.

    python ml/restore_github_models.py

The command does not train a model and does not change a file whose bytes
already match the saved checksum. Packing is only for rebuilding the pieces
from the original files on this machine:

    python ml/restore_github_models.py --pack
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PARTS_ROOT = ROOT / "ml" / "github_parts"
MANIFEST_PATH = PARTS_ROOT / "manifest.json"
PART_BYTES = 40 * 1024 * 1024

LARGE_FILES = (
    "ml/artifacts/sentiment_bert/fine_tuned/model.safetensors",
    "ml/artifacts/sentiment_bert/best_checkpoint.pt",
    "ml/datasets/base_retail_gb_snappy.parquet",
)


def main() -> None:
    """Pack, check, or restore the large model and dataset files."""

    parser = argparse.ArgumentParser(description="Restore trained files split for GitHub.")
    parser.add_argument(
        "--pack",
        action="store_true",
        help="Rebuild the GitHub pieces from the original files.",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Check piece checksums without writing the original files.",
    )
    args = parser.parse_args()
    if args.pack:
        manifest = pack_large_files()
        MANIFEST_PATH.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        print(f"Wrote {MANIFEST_PATH.relative_to(ROOT)}")
    elif args.check:
        check_parts(load_manifest())
    else:
        restore_large_files(load_manifest())


def pack_large_files() -> dict[str, object]:
    """Split each large original into 40 MB pieces and record their checksums."""

    files: list[dict[str, object]] = []
    for relative in LARGE_FILES:
        source = ROOT / relative
        if not source.is_file():
            raise SystemExit(f"Missing original file: {relative}")
        files.append(pack_one(relative, source))
    return {
        "part_bytes": PART_BYTES,
        "note": (
            "These pieces are the original bytes. "
            "python ml/restore_github_models.py joins them. It does not train."
        ),
        "files": files,
    }


def pack_one(relative: str, source: Path) -> dict[str, object]:
    """Write the pieces for one original file."""

    slug = relative.replace("/", "__").replace("\\", "__").replace(".", "_")
    part_dir = PARTS_ROOT / "parts" / slug
    if part_dir.exists():
        for old in part_dir.glob("part-*"):
            old.unlink()
    part_dir.mkdir(parents=True, exist_ok=True)

    whole = hashlib.sha256()
    parts: list[dict[str, object]] = []
    index = 1
    with source.open("rb") as handle:
        while True:
            chunk = handle.read(PART_BYTES)
            if not chunk:
                break
            name = f"part-{index:03d}"
            destination = part_dir / name
            destination.write_bytes(chunk)
            whole.update(chunk)
            parts.append(
                {
                    "path": destination.relative_to(ROOT).as_posix(),
                    "size": len(chunk),
                    "sha256": hashlib.sha256(chunk).hexdigest(),
                }
            )
            index += 1
    if not parts:
        raise SystemExit(f"Original file is empty: {relative}")
    largest = max(int(part["size"]) for part in parts)
    if largest > 50 * 1024 * 1024:
        raise SystemExit(f"A piece of {relative} is still over 50 MB.")
    print(
        f"Packed {relative}: {source.stat().st_size} bytes, {len(parts)} pieces",
        flush=True,
    )
    return {
        "path": relative.replace("\\", "/"),
        "size": source.stat().st_size,
        "sha256": whole.hexdigest(),
        "parts": parts,
    }


def load_manifest() -> dict[str, object]:
    """Read the piece list. A missing list means the pieces were not packed."""

    if not MANIFEST_PATH.is_file():
        raise SystemExit(
            "ml/github_parts/manifest.json is missing. "
            "The split model files are not in this copy."
        )
    loaded = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    if not isinstance(loaded, dict) or not isinstance(loaded.get("files"), list):
        raise SystemExit("ml/github_parts/manifest.json is not a file list.")
    return loaded


def check_parts(manifest: dict[str, object]) -> None:
    """Confirm every piece matches the manifest, and the original when it exists."""

    for entry in manifest["files"]:
        if not isinstance(entry, dict):
            raise SystemExit("A manifest entry is not an object.")
        digest = hashlib.sha256()
        total = 0
        parts = entry.get("parts")
        if not isinstance(parts, list) or not parts:
            raise SystemExit(f"No pieces listed for {entry.get('path')}")
        for part in parts:
            if not isinstance(part, dict):
                raise SystemExit(f"A piece entry for {entry.get('path')} is not an object.")
            path = ROOT / str(part["path"])
            if not path.is_file():
                raise SystemExit(f"Missing piece: {part['path']}")
            chunk = path.read_bytes()
            piece_hash = hashlib.sha256(chunk).hexdigest()
            if len(chunk) != int(part["size"]) or piece_hash != part["sha256"]:
                raise SystemExit(f"Piece checksum failed: {part['path']}")
            digest.update(chunk)
            total += len(chunk)
        if total != int(entry["size"]) or digest.hexdigest() != entry["sha256"]:
            raise SystemExit(f"Joined checksum failed: {entry['path']}")
        original = ROOT / str(entry["path"])
        if original.is_file():
            if sha256_file(original) != entry["sha256"]:
                raise SystemExit(f"Original file does not match the pieces: {entry['path']}")
            print(f"Checked {entry['path']} against the original", flush=True)
        else:
            print(f"Checked {entry['path']} pieces", flush=True)
    print("Piece check passed.", flush=True)


def restore_large_files(manifest: dict[str, object]) -> None:
    """Write each original path when the saved file is missing or different."""

    for entry in manifest["files"]:
        if not isinstance(entry, dict):
            raise SystemExit("A manifest entry is not an object.")
        relative = str(entry["path"])
        destination = ROOT / relative
        if destination.is_file() and sha256_file(destination) == entry["sha256"]:
            print(f"Already present: {relative}", flush=True)
            continue
        restore_one(entry, destination)
        print(f"Restored {relative}", flush=True)
    print("Large trained files are in place. No model was trained.", flush=True)


def restore_one(entry: dict[str, object], destination: Path) -> None:
    """Join one file through a temporary name, then keep it only if the checksum matches."""

    parts = entry.get("parts")
    if not isinstance(parts, list) or not parts:
        raise SystemExit(f"No pieces listed for {entry.get('path')}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_name(destination.name + ".restoring")
    digest = hashlib.sha256()
    finished = False
    try:
        with temporary.open("wb") as handle:
            for part in parts:
                if not isinstance(part, dict):
                    raise SystemExit(f"A piece entry for {entry.get('path')} is not an object.")
                path = ROOT / str(part["path"])
                if not path.is_file():
                    raise SystemExit(f"Missing piece: {part['path']}")
                chunk = path.read_bytes()
                if len(chunk) != int(part["size"]) or hashlib.sha256(chunk).hexdigest() != part["sha256"]:
                    raise SystemExit(f"Piece checksum failed: {part['path']}")
                handle.write(chunk)
                digest.update(chunk)
        if temporary.stat().st_size != int(entry["size"]) or digest.hexdigest() != entry["sha256"]:
            raise SystemExit(f"Joined checksum failed: {entry['path']}")
        os.replace(temporary, destination)
        finished = True
    finally:
        if not finished and temporary.exists():
            temporary.unlink()


def sha256_file(path: Path) -> str:
    """Hash a file in 1 MB reads."""

    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            block = handle.read(1024 * 1024)
            if not block:
                break
            digest.update(block)
    return digest.hexdigest()


if __name__ == "__main__":
    try:
        main()
    except BrokenPipeError:
        sys.exit(0)
