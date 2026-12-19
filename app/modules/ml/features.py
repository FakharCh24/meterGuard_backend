"""Feature engineering shared by training and inference.

Keeping one implementation guarantees that the features a model was trained on
are computed the same way when the API serves a prediction.
"""
from __future__ import annotations

import math
from statistics import mean, pstdev

MIN_TRAIN_HISTORY = 4
MIN_ANOMALY_HISTORY = 3

CONSUMPTION_FEATURE_NAMES = [
    "lag_1",
    "lag_2",
    "lag_3",
    "ma_3",
    "ma_6",
    "ma_12",
    "month_sin",
    "month_cos",
    "trend_months",
    "household_size",
]

ANOMALY_FEATURE_NAMES = [
    "units",
    "deviation_from_rolling3",
    "deviation_ratio",
    "seasonal_residual_ratio",
    "zscore",
    "month_sin",
    "month_cos",
]


def parse_month(month: str) -> tuple[int, int]:
    year_str, month_str = month.split("-")
    year, mon = int(year_str), int(month_str)
    if mon < 1 or mon > 12:
        raise ValueError(f"Invalid month: {month}")
    return year, mon


def next_month(month: str) -> str:
    year, mon = parse_month(month)
    if mon == 12:
        return f"{year + 1}-01"
    return f"{year}-{mon + 1:02d}"


def month_ordinal(month: str) -> int:
    year, mon = parse_month(month)
    return year * 12 + (mon - 1)


def month_from_ordinal(ordinal: int) -> str:
    year, mon0 = divmod(ordinal, 12)
    return f"{year}-{mon0 + 1:02d}"


def month_label(month: str) -> str:
    year, mon = parse_month(month)
    names = [
        "January", "February", "March", "April", "May", "June",
        "July", "August", "September", "October", "November", "December",
    ]
    return f"{names[mon - 1]} {year}"


def fill_month_series(pairs: list[tuple[str, float]]) -> list[tuple[str, float]]:
    """Return a gap-free monthly series sorted ascending.

    Missing months between two known readings are linearly interpolated; leading
    and trailing gaps take the nearest known value.
    """
    if not pairs:
        return []
    ordered = sorted(pairs, key=lambda p: month_ordinal(p[0]))
    deduped: dict[int, float] = {}
    for month, units in ordered:
        deduped[month_ordinal(month)] = float(units)

    start, end = min(deduped), max(deduped)
    known = sorted(deduped.items())
    result: list[tuple[str, float]] = []
    for ordinal in range(start, end + 1):
        if ordinal in deduped:
            value = deduped[ordinal]
        else:
            left = max((k for k, _ in known if k < ordinal), default=None)
            right = min((k for k, _ in known if k > ordinal), default=None)
            if left is None:
                value = deduped[right]  # type: ignore[index]
            elif right is None:
                value = deduped[left]
            else:
                span = right - left
                weight = (ordinal - left) / span
                value = deduped[left] + (deduped[right] - deduped[left]) * weight
        result.append((month_from_ordinal(ordinal), round(value, 3)))
    return result


def _mean_or(values: list[float], fallback: float) -> float:
    return sum(values) / len(values) if values else fallback


def build_consumption_features(
    history_units: list[float],
    target_month: str,
    household_size: int,
) -> list[float]:
    """Feature vector for predicting ``target_month`` from prior monthly units."""
    if not history_units:
        raise ValueError("history_units must not be empty")
    overall = mean(history_units)

    def lag(n: int) -> float:
        return history_units[-n] if len(history_units) >= n else _mean_or(history_units[-n:], overall)

    def moving_average(window: int) -> float:
        return _mean_or(history_units[-window:], overall)

    _, mon = parse_month(target_month)
    angle = 2 * math.pi * (mon - 1) / 12
    return [
        lag(1),
        lag(2),
        lag(3),
        moving_average(3),
        moving_average(6),
        moving_average(12),
        round(math.sin(angle), 6),
        round(math.cos(angle), 6),
        float(len(history_units)),
        float(household_size),
    ]


def build_consumption_training_rows(
    months: list[str],
    units: list[float],
    household_size: int,
) -> list[dict]:
    rows = []
    for t in range(MIN_TRAIN_HISTORY, len(units)):
        rows.append(
            {
                "month": months[t],
                "month_ordinal": month_ordinal(months[t]),
                "household_size": int(household_size),
                "features": build_consumption_features(units[:t], months[t], household_size),
                "target": float(units[t]),
                "persistence": float(units[t - 1]),
            }
        )
    return rows


def compute_seasonal_factors(series_list: list[list[tuple[str, float]]]) -> dict[str, float]:
    totals: dict[int, list[float]] = {m: [] for m in range(1, 13)}
    all_units: list[float] = []
    for series in series_list:
        for month, units in series:
            _, mon = parse_month(month)
            totals[mon].append(units)
            all_units.append(units)
    overall = mean(all_units) if all_units else 1.0
    factors: dict[str, float] = {}
    for mon in range(1, 13):
        month_mean = mean(totals[mon]) if totals[mon] else overall
        factors[str(mon)] = round(month_mean / overall if overall else 1.0, 6)
    return factors


def anomaly_feature_row(
    months: list[str],
    units: list[float],
    index: int,
    seasonal_factors: dict[str, float],
) -> list[float] | None:
    if index < MIN_ANOMALY_HISTORY:
        return None
    history = units[:index]
    rolling3 = mean(units[index - 3 : index])
    current = units[index]
    deviation = current - rolling3
    ratio = deviation / (rolling3 + 1e-6)
    _, mon = parse_month(months[index])
    factor = float(seasonal_factors.get(str(mon), 1.0))
    expected = rolling3 * factor
    seasonal_residual_ratio = (current - expected) / (expected + 1e-6)
    zscore = (current - mean(history)) / (pstdev(history) + 1e-6)
    angle = 2 * math.pi * (mon - 1) / 12
    return [
        current,
        deviation,
        ratio,
        seasonal_residual_ratio,
        zscore,
        round(math.sin(angle), 6),
        round(math.cos(angle), 6),
    ]


def build_anomaly_rows(
    months: list[str],
    units: list[float],
    seasonal_factors: dict[str, float],
) -> list[tuple[int, list[float]]]:
    rows = []
    for index in range(len(units)):
        features = anomaly_feature_row(months, units, index, seasonal_factors)
        if features is not None:
            rows.append((index, features))
    return rows


def describe_anomaly(month: str, units: float, rolling3: float, zscore: float) -> str:
    change = 0.0
    if rolling3 > 0:
        change = ((units - rolling3) / rolling3) * 100
    direction = "above" if change >= 0 else "below"
    return (
        f"{month_label(month)}: {units:.0f} units is {abs(change):.0f}% {direction} the "
        f"3-month average of {rolling3:.0f} units (z-score {zscore:.1f}). "
        "This month's usage is statistically unusual for this household and may be "
        "worth checking; it is not proof of a fault, meter issue or tampering."
    )
