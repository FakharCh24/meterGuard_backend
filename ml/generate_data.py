"""Synthetic household electricity data used to bootstrap the initial models.

The generator produces realistic monthly consumption with seasonality (summer
peak), a mild per-household trend, and random noise. Real data recorded by users
is merged on top of this during retraining.
"""
from __future__ import annotations

import csv
import math
import random
from pathlib import Path

from app.modules.ml.features import month_from_ordinal, month_ordinal


def generate_synthetic_households(
    n_households: int = 60,
    months: int = 36,
    start_month: str = "2024-01",
    seed: int = 42,
) -> list[dict]:
    rng = random.Random(seed)
    start_ordinal = month_ordinal(start_month)
    households = []
    for h in range(n_households):
        size = rng.choice([2, 3, 3, 4, 4, 4, 5, 6, 7])
        base = rng.uniform(90, 170) + size * rng.uniform(18, 32)
        amplitude = rng.uniform(0.15, 0.42)
        peak_month = rng.choice([6, 7]) if rng.random() < 0.7 else rng.choice([1, 12])
        trend = rng.uniform(-0.002, 0.006)
        rows = []
        for t in range(months):
            month = month_from_ordinal(start_ordinal + t)
            mon = int(month[5:])
            seasonal = 1.0 + amplitude * math.cos(2 * math.pi * (mon - peak_month) / 12)
            value = base * seasonal * (1 + trend * t)
            value *= rng.gauss(1.0, 0.045)
            rows.append(
                {
                    "household_id": f"H{h + 1:03d}",
                    "month": month,
                    "units": round(max(10.0, value), 1),
                    "household_size": size,
                }
            )
        households.append({"household_id": f"H{h + 1:03d}", "household_size": size, "rows": rows})
    return households


def write_csv(rows: list[dict], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(
            handle, fieldnames=["household_id", "month", "units", "household_size"]
        )
        writer.writeheader()
        writer.writerows(rows)


def flatten(households: list[dict]) -> list[dict]:
    return [row for household in households for row in household["rows"]]


def read_csv(path: Path) -> list[dict]:
    rows = []
    with open(path, "r", newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            rows.append(
                {
                    "household_id": row["household_id"],
                    "month": row["month"],
                    "units": float(row["units"]),
                    "household_size": int(float(row["household_size"])),
                }
            )
    return rows
