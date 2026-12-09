"""Score the assistant on the evaluation scenarios in tests/assistant_eval.

The model providers are off, so the result is deterministic. Run with ``-s``
to see the score table.
"""

import os

import pytest
from sqlalchemy.orm import Session

from app.services.assistant_nlu_service import AssistantNLUService
from tests.assistant_eval import catalog, harness


@pytest.fixture
def eval_catalog(database_session: Session):
    seeded = catalog.seed(database_session)
    try:
        yield seeded
    finally:
        catalog.remove(database_session, seeded)


def test_assistant_passes_every_evaluation_check(
    database_session: Session,
    eval_catalog,
) -> None:
    report = harness.run(database_session, eval_catalog)
    print("\n" + report.table())
    details = "\n".join(
        f"[{result.category}] {result.scenario}: {result.message!r}\n"
        f"    reply: {result.reply[:300]!r}\n    " + "\n    ".join(result.failures)
        for result in report.failures
    )
    assert not report.failures, details


@pytest.mark.skipif(
    os.getenv("ASSISTANT_EVAL_LIVE") != "1",
    reason="Uses the real Gemini/Qwen keys; set ASSISTANT_EVAL_LIVE=1 to run.",
)
def test_assistant_evaluation_with_live_models(
    database_session: Session,
    eval_catalog,
) -> None:
    """The same scenarios with the configured providers. Prints the scores
    instead of failing, because live model answers vary between runs."""

    report = harness.run(database_session, eval_catalog, nlu_service=AssistantNLUService())
    print("\n" + report.table())
    for result in report.failures:
        print(f"[{result.category}] {result.scenario}: {result.message!r} -> {result.failures}")
