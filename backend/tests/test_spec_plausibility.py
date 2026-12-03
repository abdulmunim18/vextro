"""Spec values cut from the wrong row of a flattened spec sheet are cleaned."""

from app.services.smartphone_normalization import normalize_specifications, plausible_spec_value


def test_values_from_other_rows_are_cut_or_dropped() -> None:
    # Real stored values from 2 Dec 2026 (Galaxy A17, A37, Itel P40, Pixel, ...).
    assert plausible_spec_value("chipset", "Weight (g) CPU") is None
    assert plausible_spec_value("battery_capacity", ": OctaCore") is None
    assert plausible_spec_value(
        "battery_capacity", ": IPS LCD Size : 6.6 inches, 104.6 cm2 Resolution : 720 x 1612"
    ) is None
    assert plausible_spec_value("chipset", "Helio G81-UltraCPU: Cortex-A75+Cortex-A55") == "Helio G81-Ultra"
    assert plausible_spec_value(
        "display", ": 6.78inch AMOLED Resolution: 1224 x 2720 pixels"
    ) == "6.78inch AMOLED"
    assert plausible_spec_value(
        "gpu", ":** Xclipse 920 (International) / Adreno 730 (USA)- **Storage:**"
    ) == "Xclipse 920 (International) / Adreno 730 (USA)"


def test_nfc_and_bluetooth_keep_only_their_answer() -> None:
    assert plausible_spec_value("nfc", ": Yes (Supports Google Pay). USB:") == "Yes"
    assert plausible_spec_value("nfc", "Android Form Factor Accelerometer, Barometer") is None
    assert plausible_spec_value("bluetooth", "Version") is None
    assert plausible_spec_value("bluetooth", ": v5.3+") == "v5.3+"


def test_good_values_and_other_fields_are_untouched() -> None:
    assert plausible_spec_value("battery_capacity", "5000 mAh") == "5000 mAh"
    assert plausible_spec_value("battery_capacity", "Li-Po, non-removable") == "Li-Po, non-removable"
    assert plausible_spec_value("display", '8"') == '8"'
    assert plausible_spec_value("chipset", "SC9863A OctaCore") == "SC9863A OctaCore"
    assert plausible_spec_value("in_the_box", "Weight (g) CPU") == "Weight (g) CPU"
    assert normalize_specifications({"Battery": ": OctaCore", "RAM": "8 GB"}) == {"ram": "8GB"}
