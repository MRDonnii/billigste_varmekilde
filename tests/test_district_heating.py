"""Unit tests for district heating cooling and reporting logic."""

from __future__ import annotations

from datetime import UTC, datetime

from custom_components.billigste_varmekilde.district_heating import (
    STATUS_ACCEPTABLE,
    STATUS_GOOD,
    STATUS_LOW,
    STATUS_NO_DATA,
    STATUS_NOT_CONFIGURED,
    build_district_heating_snapshot,
    build_period_summary,
    calculate_cooling_delta,
    calculate_weighted_cooling,
    evaluate_cooling_status,
)


def test_cooling_calculations() -> None:
    assert calculate_cooling_delta(65.0, 38.5) == 26.5
    assert calculate_cooling_delta(None, 38.5) is None
    assert calculate_weighted_cooling(1163.0, 30.0) == 33.3
    assert calculate_weighted_cooling(100.0, 0.0) is None


def test_evaluate_cooling_status() -> None:
    assert evaluate_cooling_status(26.0, 25.0) == (True, STATUS_GOOD)
    assert evaluate_cooling_status(22.0, 25.0) == (False, STATUS_ACCEPTABLE)
    assert evaluate_cooling_status(15.0, 25.0) == (False, STATUS_LOW)
    assert evaluate_cooling_status(None, 25.0) == (None, STATUS_NO_DATA)


def test_period_summary_and_snapshot() -> None:
    start = datetime(2026, 11, 1, 0, 0, tzinfo=UTC)
    end = datetime(2026, 11, 11, 0, 0, tzinfo=UTC)

    summary = build_period_summary(
        label="2026-11",
        start=start,
        end=end,
        energy_kwh=450.0,
        volume_m3=12.0,
        hot_water_kwh=50.0,
        avg_supply_temp_c=64.0,
        avg_return_temp_c=32.0,
        avg_outdoor_temp_c=5.0,
        price_per_kwh=0.60,
    )
    assert summary.days == 10.0
    assert summary.weighted_cooling_k == 32.2
    assert summary.degree_days == 120.0
    assert summary.kwh_per_day == 45.0
    assert summary.space_heating_kwh_per_degree_day == 3.33
    assert summary.estimated_cost_kr == 270.0

    snap = build_district_heating_snapshot(
        configured=True,
        supply_temp=65.0,
        return_temp=37.0,
        min_cooling_k=25.0,
        monthly=summary,
        updated_at=end,
    )
    assert snap.cooling_delta_k == 28.0
    assert snap.good_cooling is True
    assert snap.cooling_status == STATUS_GOOD
    assert snap.report_status == STATUS_GOOD

    unconfigured = build_district_heating_snapshot(
        configured=False,
        supply_temp=65.0,
        return_temp=37.0,
        min_cooling_k=25.0,
    )
    assert unconfigured.configured is False
    assert unconfigured.report_status == STATUS_NOT_CONFIGURED
