"""Module 6.5: the large model moves between machines only intact."""

from __future__ import annotations

import zipfile
from pathlib import Path

import pytest

from sentiment.weights import FILES, install, pack


def _packed(tmp_path: Path) -> tuple[Path, Path]:
    source = tmp_path / "xlmr"
    source.mkdir()
    for name in FILES:
        (source / name).write_bytes(name.encode())
    package, manifest = tmp_path / "xlmr.zip", tmp_path / "manifest.json"
    pack(package, source, manifest)
    return package, manifest


def test_a_package_installs_the_same_files(tmp_path: Path) -> None:
    package, manifest = _packed(tmp_path)

    install(package, tmp_path / "installed", manifest)

    assert {path.name: path.read_bytes() for path in (tmp_path / "installed").iterdir()} == {
        name: name.encode() for name in FILES
    }


def test_a_changed_package_installs_nothing(tmp_path: Path) -> None:
    package, manifest = _packed(tmp_path)
    changed = tmp_path / "changed.zip"
    with zipfile.ZipFile(changed, "w") as archive:
        for name in FILES:
            archive.writestr(name, "other")

    with pytest.raises(SystemExit, match="does not match"):
        install(changed, tmp_path / "installed", manifest)
    assert not (tmp_path / "installed").exists()
    assert not (tmp_path / "installed.partial").exists()
