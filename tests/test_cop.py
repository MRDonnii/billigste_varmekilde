"""Unit tests for COP curve, price slots, hysteresis, and economy calculations."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from custom_components.billigste_varmekilde.const import (
    RESOLUTION_HOUR,
    SOURCE_DISTRICT_HEATING,
    SOURCE_HEAT_PUMP,
    SOURCE_UNKNOWN,
)
from custom_components.billigste_varmekilde.cop import (
    CopCurve,
    PriceSlot,
    calculate_economy,
    evaluate_preference_with_hysteresis,
    extract_price_slots,
    find_cheapest_preheat_window,
)


def test_cop_curve_interpolation_and_bounds() -> None:
    curve = CopCurve(cop_minus7=2.6, cop_plus2=3.0, cop_plus7=3.7, cop_plus12=4.4)

    # Exact anchor points
    assert curve.evaluate(-7.0) == 2.6
    assert curve.evaluate(2.0) == 3.0
    assert curve.evaluate(7.0) == 3.7
    assert curve.evaluate(12.0) == 4.4

    # Midpoint interpolation between +2 and +7
    assert curve.evaluate(4.5) == 3.35

    # Clamped above +12 °C
    assert curve.evaluate(22.0) == 4.4

    # Extrapolated below -7 °C with floor at 1.5
    assert curve.evaluate(-16.0) == 2.2
    assert curve.evaluate(-40.0) == 1.5


def test_hysteresis_margin() -> None:
    # Margin 10% on primary price 1.00 -> needs <= 0.90 to turn ON
    assert not evaluate_preference_with_hysteresis(0.95, 1.00, 10.0, was_preferred=False)
    assert evaluate_preference_with_hysteresis(0.90, 1.00, 10.0, was_preferred=False)

    # Once ON, stays ON as long as heat pump < primary
    assert evaluate_preference_with_hysteresis(0.95, 1.00, 10.0, was_preferred=True)
    assert not evaluate_preference_with_hysteresis(1.00, 1.00, 10.0, was_preferred=True)

    # Missing inputs -> False
    assert not evaluate_preference_with_hysteresis(None, 1.00, 10.0, was_preferred=True)
    assert not evaluate_preference_with_hysteresis(0.50, None, 10.0, was_preferred=True)


def test_extract_price_slots_stromligning_and_hourly_aggregation() -> None:
    now = datetime(2026, 11, 10, 10, 0, tzinfo=UTC)
    today_attrs = {
        "prices": [
            {
                "start": (now + timedelta(minutes=15 * i)).isoformat(),
                "end": (now + timedelta(minutes=15 * (i + 1))).isoformat(),
                "price": 1.0 + 0.2 * (i % 4),
            }
            for i in range(8)
        ]
    }

    quarter_slots = extract_price_slots(today_attrs, None, now, horizon_hours=6, resolution="auto")
    assert len(quarter_slots) == 8

    hourly_slots = extract_price_slots(today_attrs, None, now, horizon_hours=6, resolution=RESOLUTION_HOUR)
    assert len(hourly_slots) == 2
    assert hourly_slots[0].price == 1.3  # avg of 1.0, 1.2, 1.4, 1.6


def test_extract_price_slots_nordpool_format() -> None:
    now = datetime(2026, 11, 10, 10, 0, tzinfo=UTC)
    attrs = {
        "raw_today": [
            {
                "start": (now + timedelta(hours=i)).isoformat(),
                "end": (now + timedelta(hours=i + 1)).isoformat(),
                "value": 1.5 + i * 0.1,
            }
            for i in range(4)
        ]
    }
    slots = extract_price_slots(attrs, None, now, horizon_hours=6)
    assert len(slots) == 4
    assert slots[0].price == 1.5
    assert slots[3].price == 1.8


def test_find_cheapest_preheat_window_profitable_and_unprofitable() -> None:
    now = datetime(2026, 11, 10, 10, 0, tzinfo=UTC)
    # 2 cheap hours followed by 4 expensive hours
    prices = [0.8, 0.8, 2.5, 2.5, 2.5, 2.5]
    slots = [
        PriceSlot(start=now + timedelta(hours=i), end=now + timedelta(hours=i + 1), price=p)
        for i, p in enumerate(prices)
    ]

    win = find_cheapest_preheat_window(slots, window_hours=2.0, cop=3.5, primary_price=0.60, margin_percent=10.0)
    assert win is not None
    assert win.start == now
    assert win.end == now + timedelta(hours=2)
    assert win.profitable is True
    assert win.is_active(now + timedelta(minutes=30)) is True

    # If the cheap window is at the very end (nothing after it), not profitable to preheat
    late_prices = [2.5, 2.5, 2.5, 2.5, 0.8, 0.8]
    late_slots = [
        PriceSlot(start=now + timedelta(hours=i), end=now + timedelta(hours=i + 1), price=p)
        for i, p in enumerate(late_prices)
    ]
    late_win = find_cheapest_preheat_window(
        late_slots, window_hours=2.0, cop=3.5, primary_price=0.60, margin_percent=10.0
    )
    assert late_win is not None
    assert late_win.profitable is False


def test_calculate_economy_full_snapshot() -> None:
    now = datetime(2026, 11, 10, 10, 0, tzinfo=UTC)
    curve = CopCurve()
    eco = calculate_economy(
        outdoor_temp=7.0,
        outdoor_source="sensor.outdoor",
        electricity_price=1.48,
        primary_price=0.60,
        primary_source_type=SOURCE_DISTRICT_HEATING,
        cop_curve=curve,
        margin_percent=10.0,
        was_preferred=False,
        indoor_temp=21.0,
        heat_loss_w_per_k=250.0,
        heat_pump_capacity_kw=3.2,
        slots=[],
        preheat_hours=2.0,
        preheat_max_outdoor_temp=14.0,
        is_vacation=False,
        now=now,
    )
    assert eco.cop == 3.7
    assert eco.heat_pump_price == 0.4
    assert eco.primary_price == 0.6
    assert eco.cheapest_source == SOURCE_HEAT_PUMP
    assert eco.heat_pump_preferred is True
    assert eco.savings_kr_kwh == 0.2
    assert eco.savings_percent == 33.3
    assert eco.break_even_el_price == 2.22
    assert eco.estimated_heat_demand_kw == 3.5
    assert eco.savings_per_hour == 0.64  # 0.2 * min(3.5, 3.2)

    # Missing inputs -> unknown
    missing = calculate_economy(
        outdoor_temp=None,
        outdoor_source=None,
        electricity_price=None,
        primary_price=0.60,
        primary_source_type=SOURCE_DISTRICT_HEATING,
        cop_curve=curve,
        margin_percent=10.0,
        was_preferred=False,
        indoor_temp=21.0,
        heat_loss_w_per_k=250.0,
        heat_pump_capacity_kw=3.2,
        slots=[],
        preheat_hours=2.0,
        preheat_max_outdoor_temp=14.0,
        is_vacation=False,
        now=now,
    )
    assert missing.cheapest_source == SOURCE_UNKNOWN
    assert missing.heat_pump_preferred is False


def test_calculate_economy_supplement_efficiency_and_displaceable_load() -> None:
    now = datetime(2026, 12, 15, 11, 30, tzinfo=UTC)
    curve = CopCurve()

    # Raw VP price would be 2.085 / 3.77 = 0.553 < 0.5963,
    # but with 0.85 supplement efficiency (1-pipe system) effective COP is 3.20 -> 0.652 > 0.5963
    sup = calculate_economy(
        outdoor_temp=7.5,
        outdoor_source="sensor.outdoor",
        electricity_price=2.085,
        primary_price=0.5963,
        primary_source_type=SOURCE_DISTRICT_HEATING,
        cop_curve=curve,
        margin_percent=10.0,
        was_preferred=False,
        indoor_temp=22.0,
        heat_loss_w_per_k=250.0,
        heat_pump_capacity_kw=5.2,
        slots=[],
        preheat_hours=2.0,
        preheat_max_outdoor_temp=14.0,
        is_vacation=False,
        now=now,
        supplement_efficiency=0.85,
        displaceable_kw=1.19,
        min_displaceable_kw=0.2,
        min_saving_per_hour=0.15,
    )
    assert sup.raw_cop == 3.77
    assert sup.cop == 3.2
    assert sup.heat_pump_price == 0.652
    assert sup.cheapest_source == SOURCE_DISTRICT_HEATING
    assert sup.heat_pump_preferred is False
    assert sup.displaceable_heat_kw == 1.19
    assert sup.savings_per_hour == 0.07

    # Cheap power (1.20 kr/kWh), but displaceable radiator load is 0.10 kW -> stays on district heating
    no_load = calculate_economy(
        outdoor_temp=7.5,
        outdoor_source="sensor.outdoor",
        electricity_price=1.20,
        primary_price=0.5963,
        primary_source_type=SOURCE_DISTRICT_HEATING,
        cop_curve=curve,
        margin_percent=10.0,
        was_preferred=False,
        indoor_temp=22.0,
        heat_loss_w_per_k=250.0,
        heat_pump_capacity_kw=5.2,
        slots=[],
        preheat_hours=2.0,
        preheat_max_outdoor_temp=14.0,
        is_vacation=False,
        now=now,
        supplement_efficiency=0.85,
        displaceable_kw=0.10,
        min_displaceable_kw=0.2,
        min_saving_per_hour=0.15,
    )
    assert no_load.cheapest_source == SOURCE_DISTRICT_HEATING
    assert no_load.heat_pump_preferred is False

    # Small savings (~0.17 kr/h) below 0.40 kr/h threshold -> still recommends district heating
    small_gain = calculate_economy(
        outdoor_temp=7.5,
        outdoor_source="sensor.outdoor",
        electricity_price=1.45,
        primary_price=0.5963,
        primary_source_type=SOURCE_DISTRICT_HEATING,
        cop_curve=curve,
        margin_percent=10.0,
        was_preferred=False,
        indoor_temp=22.0,
        heat_loss_w_per_k=250.0,
        heat_pump_capacity_kw=5.2,
        slots=[],
        preheat_hours=2.0,
        preheat_max_outdoor_temp=14.0,
        is_vacation=False,
        now=now,
        supplement_efficiency=0.85,
        displaceable_kw=1.19,
        min_displaceable_kw=0.2,
        min_saving_per_hour=0.40,
    )
    assert small_gain.cheapest_source == SOURCE_DISTRICT_HEATING
    assert small_gain.heat_pump_preferred is False

    # Very cheap power (0.75 kr/kWh) AND real 1.19 kW load -> >= 0.40 kr/h -> heat pump wins
    cheap_real = calculate_economy(
        outdoor_temp=7.5,
        outdoor_source="sensor.outdoor",
        electricity_price=0.75,
        primary_price=0.5963,
        primary_source_type=SOURCE_DISTRICT_HEATING,
        cop_curve=curve,
        margin_percent=10.0,
        was_preferred=False,
        indoor_temp=22.0,
        heat_loss_w_per_k=250.0,
        heat_pump_capacity_kw=5.2,
        slots=[],
        preheat_hours=2.0,
        preheat_max_outdoor_temp=14.0,
        is_vacation=False,
        now=now,
        supplement_efficiency=0.85,
        displaceable_kw=1.19,
        min_displaceable_kw=0.2,
        min_saving_per_hour=0.40,
    )
    assert cheap_real.cheapest_source == SOURCE_HEAT_PUMP
    assert cheap_real.heat_pump_preferred is True
    assert cheap_real.savings_per_hour == 0.43
