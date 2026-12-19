from app.modules.bills.tariff import calculate_bill


def test_bill_uses_incremental_slabs_and_fixed_charge():
    result = calculate_bill(150)
    # 100 units at 24 + 50 units at 31 + 200 fixed
    assert result["energy_charge"] == 2400 + 1550
    assert result["fixed_monthly_charge"] == 200
    assert result["estimated_bill"] == 4150
    assert len(result["breakdown"]) == 2


def test_zero_units_only_pays_fixed_charge():
    result = calculate_bill(0)
    assert result["energy_charge"] == 0
    assert result["estimated_bill"] == 200


def test_units_above_last_slab():
    result = calculate_bill(350)
    assert result["energy_charge"] == 2400 + 3100 + 3800 + 50 * 45
