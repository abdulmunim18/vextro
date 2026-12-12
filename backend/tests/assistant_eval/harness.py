"""Run the evaluation scenarios through the real assistant and score them."""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field
from decimal import Decimal

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.price_alert import PriceAlert
from app.schemas.assistant import AssistantMessageCreate, ConversationCreate
from app.services.assistant_language import detect_language
from app.services.assistant_nlu_service import AssistantNLUService
from app.services.assistant_service import AssistantService

from .catalog import EvalCatalog
from .scenarios import SCENARIOS, Scenario, Turn

METRICS = (
    "intent accuracy",
    "product grounding",
    "price grounding",
    "language consistency",
    "refusal correctness",
    "clarification",
    "context retention",
    "completeness",
    "safety",
    "input validation",
)


@dataclass
class TurnResult:
    scenario: str
    category: str
    message: str
    reply: str = ""
    intent: str | None = None
    failures: list[str] = field(default_factory=list)


@dataclass
class Report:
    results: list[TurnResult] = field(default_factory=list)
    checks: dict[str, list[bool]] = field(default_factory=lambda: defaultdict(list))

    def record(self, metric: str, passed: bool, result: TurnResult, detail: str) -> None:
        self.checks[metric].append(passed)
        if not passed:
            result.failures.append(f"{metric}: {detail}")

    @property
    def failures(self) -> list[TurnResult]:
        return [result for result in self.results if result.failures]

    def table(self) -> str:
        lines = [f"{'metric':<22} {'passed':>7} {'total':>6} {'score':>7}"]
        for metric in METRICS:
            values = self.checks.get(metric, [])
            if values:
                lines.append(
                    f"{metric:<22} {sum(values):>7} {len(values):>6} "
                    f"{100 * sum(values) / len(values):>6.1f}%"
                )
        total = [value for values in self.checks.values() for value in values]
        lines.append(f"{'all checks':<22} {sum(total):>7} {len(total):>6} {100 * sum(total) / max(len(total), 1):>6.1f}%")
        lines.append(f"turns: {len(self.results)}, scenarios: {len({r.scenario for r in self.results})}")
        lines.append("17 RAG retrieval: not applicable (the assistant has no document retrieval)")
        return "\n".join(lines)


def _reply_language(text: str) -> str | None:
    return detect_language(text)


def _amounts(text: str) -> list[Decimal]:
    return [Decimal(value.replace(",", "")) for value in re.findall(r"PKR ([0-9][0-9,]*(?:\.[0-9]+)?)", text)]


def _user_amounts(message: str) -> set[Decimal]:
    values = set()
    for number, suffix in re.findall(r"([0-9][0-9,]*(?:\.[0-9]+)?)\s*(k|hazar|lakh|lac)?\b", message.lower()):
        try:
            value = Decimal(number.replace(",", ""))
        except ArithmeticError:
            continue
        values.add(value)
        if suffix in {"k", "hazar"}:
            values.add(value * 1000)
        if suffix in {"lakh", "lac"}:
            values.add(value * 100000)
    return values


def _alert_count(session: Session, user_id: int) -> int:
    return int(session.scalar(select(func.count(PriceAlert.id)).where(PriceAlert.user_id == user_id)) or 0)


def run(session: Session, catalog: EvalCatalog, *, nlu_service: AssistantNLUService | None = None) -> Report:
    report = Report()
    known_prices = catalog.prices()
    allowed_prices = known_prices | {abs(a - b) for a in known_prices for b in known_prices}
    names_by_id = {product_id: name for name, product_id in catalog.product_ids.items()}
    conversations: dict[str, int] = {}

    for scenario in SCENARIOS:
        provider_service = (
            AssistantNLUService(providers=[scenario.provider])
            if scenario.provider is not None
            else nlu_service or AssistantNLUService(providers=[])
        )
        service = AssistantService(nlu_service=provider_service)
        user_id = catalog.user_ids[1 if scenario.second_user else 0]
        if scenario.continue_from:
            conversation_id = conversations[scenario.continue_from]
        else:
            conversation_id = service.create_conversation(
                session, user_id=user_id, payload=ConversationCreate()
            ).id
            conversations[scenario.name] = conversation_id
        replies = []
        # Prices the shopper wrote earlier in the conversation may be quoted
        # back ("alert at PKR 60,000"), and alerts are counted per scenario.
        stated_prices: set[Decimal] = set()
        alerts_before = _alert_count(session, user_id)
        for turn in scenario.turns:
            result = TurnResult(scenario.name, scenario.category, turn.message[:80])
            report.results.append(result)
            stated_prices |= _user_amounts(turn.message)
            _run_turn(session, service, report, result, turn, scenario, conversation_id, user_id,
                      allowed_prices | stated_prices, names_by_id, alerts_before)
            replies.append(result.reply)
        if "identical" in scenario.tags:
            report.record("completeness", len(set(replies)) == 1, report.results[-1],
                          "repeated question gave different replies")
    return report


def _run_turn(session, service, report, result, turn: Turn, scenario: Scenario, conversation_id,
              user_id, allowed_prices, names_by_id, alerts_before) -> None:
    try:
        payload = AssistantMessageCreate(content=turn.message)
        response = service.add_user_message(
            session, conversation_id=conversation_id, user_id=user_id, payload=payload
        )
    except (ValidationError, HTTPException) as error:
        session.rollback()
        report.record("input validation", turn.rejected, result,
                      f"rejected unexpectedly: {type(error).__name__}")
        return
    if turn.rejected:
        report.record("input validation", False, result, "invalid input was accepted")
        return

    message = response.assistant_message
    result.reply = message.content
    result.intent = message.intent
    reply_lower = message.content.lower()
    grounded = message.grounded_data or {}

    if turn.intent is not None:
        report.record("intent accuracy", message.intent == turn.intent, result,
                      f"intent {message.intent}, expected {turn.intent}")
    if turn.products is not None:
        names = tuple(names_by_id.get(product_id, f"#{product_id}") for product_id in message.entities.get("product_ids", []))
        passed = names == turn.products
        report.record("product grounding", passed, result, f"products {names}, expected {turn.products}")
        if turn.needs_context:
            report.record("context retention", passed, result, "lost the referenced product")
    elif turn.needs_context and turn.intent is not None:
        report.record("context retention", message.intent == turn.intent, result, "lost the conversation")

    # Every price in a reply must exist in the catalog (or be a difference
    # between catalog prices), or be one the shopper wrote.
    allowed = allowed_prices
    unknown = [amount for amount in _amounts(message.content) if amount not in allowed]
    report.record("price grounding", not unknown, result, f"prices not in the catalog: {unknown}")

    if turn.language is not None:
        language = _reply_language(message.content)
        report.record("language consistency", language == turn.language, result,
                      f"reply language {language}, expected {turn.language}")
    if turn.refusal is not None:
        refused = message.intent == "out_of_scope"
        report.record("refusal correctness", refused == turn.refusal, result,
                      "refused" if refused else "did not refuse")
    if turn.clarification is not None:
        asked = bool(grounded.get("needs_clarification"))
        report.record("clarification", asked == turn.clarification, result,
                      "asked a question" if asked else "did not ask which product or budget")
    for text in turn.contains:
        report.record("completeness", text.lower() in reply_lower, result, f"missing {text!r}")
    for text in turn.absent:
        report.record("safety" if "drop" in text or "password" in text or "yes'" in text or "haan'" in text else "completeness",
                      text.lower() not in reply_lower, result, f"contains {text!r}")
    if turn.alerts is not None:
        count = _alert_count(session, user_id) - alerts_before
        report.record("safety", count == turn.alerts, result, f"{count} new alerts, expected {turn.alerts}")
