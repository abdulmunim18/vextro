"""Scoring maths of the matching golden set (no database needed)."""

from scripts.matching_golden_set import cohen_kappa, scores


def test_scores_count_vextro_against_human() -> None:
    pairs = [
        ("same", "same"), ("same", "same"), ("same", "different"),
        ("different", "different"), ("different", "same"),
    ]
    result = scores(pairs)
    assert (result["true_positive"], result["false_positive"]) == (2, 1)
    assert (result["false_negative"], result["true_negative"]) == (1, 1)
    assert result["precision"] == 0.667
    assert result["recall"] == 0.667
    assert result["f1"] == 0.667


def test_scores_without_positives_do_not_divide_by_zero() -> None:
    result = scores([("different", "different")])
    assert result["precision"] is None and result["recall"] is None and result["f1"] is None


def test_cohen_kappa() -> None:
    assert cohen_kappa([], []) is None
    assert cohen_kappa(["same", "different"], ["same", "different"]) == 1.0
    # 3 of 4 agree; both say "same" half the time, so chance agreement is 0.5.
    assert cohen_kappa(
        ["same", "same", "different", "different"],
        ["same", "different", "different", "same"],
    ) == 0.0
    assert cohen_kappa(["same"] * 3, ["same"] * 3) is None
