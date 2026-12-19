import json
from functools import lru_cache

from app.core.config import settings

DEFAULT_TARIFF = {
    "provider": "Demo Distribution Company (example tariff)",
    "currency": "PKR",
    "effective_date": "2026-12-01",
    "fixed_monthly_charge": 200.0,
    "slabs": [
        {"up_to_units": 100, "rate_per_unit": 24.0},
        {"up_to_units": 200, "rate_per_unit": 31.0},
        {"up_to_units": 300, "rate_per_unit": 38.0},
        {"up_to_units": None, "rate_per_unit": 45.0},
    ],
}


@lru_cache(maxsize=1)
def load_tariff() -> dict:
    path = settings.tariff_path
    if path.exists():
        with open(path, "r", encoding="utf-8") as handle:
            return json.load(handle)
    return DEFAULT_TARIFF


def calculate_bill(units: float) -> dict:
    """Apply incremental slab rates plus the fixed monthly charge."""
    tariff = load_tariff()
    remaining = max(0.0, float(units))
    lower_bound = 0.0
    breakdown = []
    energy_charge = 0.0

    for slab in tariff["slabs"]:
        upper = slab["up_to_units"]
        if remaining <= 0:
            break
        if upper is None:
            slab_units = remaining
        else:
            slab_units = min(remaining, upper - lower_bound)
        if slab_units <= 0:
            if upper is not None:
                lower_bound = upper
            continue
        rate = float(slab["rate_per_unit"])
        cost = slab_units * rate
        energy_charge += cost
        breakdown.append(
            {"units": round(slab_units, 2), "rate_per_unit": rate, "cost": round(cost, 2)}
        )
        remaining -= slab_units
        if upper is not None:
            lower_bound = upper

    fixed = float(tariff.get("fixed_monthly_charge", 0.0))
    total = energy_charge + fixed
    return {
        "currency": tariff.get("currency", "PKR"),
        "provider": tariff.get("provider", "Default tariff"),
        "effective_date": tariff.get("effective_date"),
        "energy_charge": round(energy_charge, 2),
        "fixed_monthly_charge": round(fixed, 2),
        "estimated_bill": round(total, 2),
        "breakdown": breakdown,
        "note": "Estimate only; the actual bill may include taxes and other charges.",
    }
