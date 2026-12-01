"""Keep the API installable on a new computer and in Docker.

The API imports ml/ when it starts. It once worked only on computers where
the machine-learning packages had been installed by hand, and the Docker
image had no ml/ folder.
"""

import ast
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ML_PACKAGES = {
    "demand_forecasting",
    "personalization",
    "price_forecasting",
    "sentiment",
    "shared",
}
# Only review sentiment (torch, transformers) and the scripts that train or
# evaluate models use these. The API starts without them.
OPTIONAL_PACKAGES = {"huggingface_hub", "torch", "transformers"}
# Where the name to install differs from the name to import.
INSTALL_NAMES = {"sklearn": "scikit-learn"}


def imported_packages() -> set[str]:
    """Return the third-party packages that the code in ml/ imports."""

    names: set[str] = set()

    for package in ML_PACKAGES:
        for path in (ROOT / "ml" / package).glob("*.py"):
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if isinstance(node, ast.Import):
                    names.update(alias.name for alias in node.names)
                elif isinstance(node, ast.ImportFrom) and not node.level:
                    names.add(node.module or "")

    return (
        {name.split(".")[0] for name in names}
        - set(sys.stdlib_module_names)
        - ML_PACKAGES
        - OPTIONAL_PACKAGES
    )


def test_requirements_include_every_package_the_models_need() -> None:
    requirements = (ROOT / "backend" / "requirements.txt").read_text(
        encoding="utf-8"
    )
    pinned = {
        name.lower()
        for name in re.findall(r"^([\w.-]+)==", requirements, re.MULTILINE)
    }
    needed = {INSTALL_NAMES.get(name, name) for name in imported_packages()}

    assert "pandas" in needed
    assert needed - pinned == set()


def test_docker_image_keeps_the_models_beside_the_backend() -> None:
    dockerfile = (ROOT / "backend" / "Dockerfile").read_text(encoding="utf-8")
    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")

    assert "WORKDIR /app/backend" in dockerfile
    assert "COPY ml /app/ml" in dockerfile
    assert re.search(
        r"context: \.\s+dockerfile: backend/Dockerfile",
        compose,
    )


def test_docker_receives_only_the_listed_files() -> None:
    """The image is built from a folder with secrets and database files."""

    lines = (ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines()
    rules = [line for line in lines if line and not line.startswith("#")]

    assert rules[0] == "*"
    assert {rule for rule in rules if rule.startswith("!")} == {
        "!backend/requirements.txt",
        "!backend/alembic.ini",
        "!backend/migrations",
        "!backend/app",
        "!ml",
    }
    assert {"**/.env", "**/*.env"} <= set(rules)
