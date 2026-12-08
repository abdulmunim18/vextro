"""Module 6.9: the weather ablation can find an effect and cannot see the future."""

from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd

from demand_forecasting.benchmark import HORIZON, weather_adjustment

START = date(2020, 1, 1)
ORIGIN = 400


def _weather(seed: int = 1) -> pd.DataFrame:
    days = pd.date_range(START, periods=ORIGIN + HORIZON, freq="D")
    random = np.random.default_rng(seed)
    return pd.DataFrame(
        {"temp_max_c": random.normal(20, 6, len(days)), "precipitation_mm": random.gamma(1, 2, len(days))},
        index=days,
    )


def test_a_real_temperature_effect_is_recovered() -> None:
    weather = _weather()
    sales = 100 + 3 * weather["temp_max_c"].to_numpy()

    added = weather_adjustment(START, sales[:ORIGIN], ORIGIN, weather, observed=True)

    recent = sales[ORIGIN - 28 : ORIGIN].mean()
    assert np.abs(recent + added - sales[ORIGIN:]).mean() < 0.2 * np.abs(recent - sales[ORIGIN:]).mean()


def test_expected_weather_ignores_the_days_being_forecast() -> None:
    weather = _weather()
    sales = 100 + 3 * weather["temp_max_c"].to_numpy()
    changed = weather.copy()
    changed.iloc[ORIGIN:] += 25

    assert np.allclose(
        weather_adjustment(START, sales[:ORIGIN], ORIGIN, weather),
        weather_adjustment(START, sales[:ORIGIN], ORIGIN, changed),
    )
