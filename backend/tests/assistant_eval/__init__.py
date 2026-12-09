"""Scenario-based evaluation of the shopping assistant.

``catalog`` seeds a small catalog whose prices and stock are known,
``scenarios`` lists multi-turn conversations with measurable expectations,
and ``harness`` runs them through the real service and scores the replies.
``tests/test_assistant_eval.py`` runs everything under pytest.
"""
