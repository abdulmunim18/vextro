"""The one-off review repair scripts change only what they should."""

from scripts.strip_daraz_review_labels import strip_labels
from scripts.strip_store_replies import split_store_reply

REPLY = (
    "Dear Valued Customer, We're glad to hear you had a smooth and satisfying "
    "experience with your Product. Looking forward to serving you again at PriceOye!"
)


def test_reply_after_customer_text_is_split_off() -> None:
    customer, reply = split_store_reply(f"I'm satisfied but delivery is slow {REPLY}")

    assert customer == "I'm satisfied but delivery is slow"
    assert reply == REPLY


def test_other_salutations_and_signature_only_replies() -> None:
    sorry = "Dear Customer, We're sorry to hear about your experience. Team PriceOye"
    assert split_store_reply(f"Battery drains fast {sorry}") == ("Battery drains fast", sorry)

    thanks = "Thank you for sharing your feedback. Your feedback has been noted. Team PriceOye."
    assert split_store_reply(f"Late due to rain, phone okay {thanks}") == (
        "Late due to rain, phone okay",
        thanks,
    )


def test_customer_wording_is_not_mistaken_for_a_reply() -> None:
    for text in (
        "Asalamoalikom Dear sir. It is a very good product. Thanks (priceOYE) team.",
        "Mashallah zabardast Quality best product nice packaging Thanks team priceoye",
        "Thank you for your fast delivery, thanks team priceoye",
        "Dear customers, buy this phone, it is great",
        None,
        "",
    ):
        assert split_store_reply(text) is None


def test_repeated_reviews_keep_the_oldest_row() -> None:
    from datetime import datetime, timezone
    from types import SimpleNamespace

    from scripts.merge_repeated_reviews import find_repeats

    def row(identifier, day, name="Asif Sami", text="Good", rating=5, external=None):
        return SimpleNamespace(
            id=identifier, product_listing_id=1, external_review_id=external,
            reviewer_display_name=name, rating=rating, review_text=text,
            reviewed_at=datetime(2026, 10, day, tzinfo=timezone.utc),
        )

    reviews = [
        row(1, 12), row(5, 14), row(7, 15),    # one review shown on three dates
        row(9, 20),                           # same words, eight days later
        row(2, 12, name="Saad"),              # another reviewer
        row(3, 12, rating=4),                 # another rating
        row(4, 13, external="po-1"),          # store gives an ID: not ours to merge
    ]
    assert [(kept.id, copy.id) for kept, copy in find_repeats(reviews)] == [(1, 5), (1, 7)]


def test_daraz_form_labels_are_removed_and_answers_kept() -> None:
    assert strip_labels("Content:good Subcategory:good Depth:good bohot acha") == "good good good bohot acha"
    assert strip_labels("box was fine. Content: 4/5 Subcategory: 4/5 Depth: 4/5") == "box was fine. 4/5 4/5 4/5"
    assert strip_labels("Content: Subcategory: Depth:") is None


def test_buyer_wording_is_not_mistaken_for_daraz_labels() -> None:
    for text in ("Original: 100% best", "I am content: yes", "fast delivery", None, ""):
        assert strip_labels(text) == text
