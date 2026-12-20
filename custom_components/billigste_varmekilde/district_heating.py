"""District heating cooling (Delta-T) and periodic report calculations."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from .const import (
    DEFAULT_DH_MIN_COOLING_K,
    DEGREE_DAY_BASE_TEMP_C,
    DH_ACCEPTABLE_COOLING_OFFSET_K,
    DH_WATER_HEAT_CAPACITY_KWH_PER_M3_K,
)

STATUS_NOT_CONFIGURED = "ikke_konfigureret"
STATUS_GOOD = "god"
STATUS_ACCEPTABLE = "acceptabel"
STATUS_LOW = "lav"
STATUS_NO_DATA = "ingen_data"


@dataclass(frozen=True)
class PeriodSummary:
    """Aggregated district heating metrics for a single period (day or month)."""

    label: str
    start: str
    end: str
    days: float
    energy_kwh: float | None = None
    volume_m3: float | None = None
    hot_water_kwh: float | None = None
    weighted_cooling_k: float | None = None
    avg_supply_temp_c: float | None = None
    avg_return_temp_c: float | None = None
    avg_outdoor_temp_c: float | None = None
    degree_days: float | None = None
    kwh_per_day: float | None = None
    space_heating_kwh_per_degree_day: float | None = None
    estimated_cost_kr: float | None = None

    def as_dict(self) -> dict[str, Any]:
        """Serialize summary to a clean dictionary."""
        return {
            "periode": self.label,
            "start": self.start,
            "slut": self.end,
            "dage": round(self.days, 2),
            "energi_kwh": self.energy_kwh,
            "volumen_m3": self.volume_m3,
            "varmt_vand_kwh": self.hot_water_kwh,
            "vaegtet_afkoeling_k": self.weighted_cooling_k,
            "fremloeb_snit_c": self.avg_supply_temp_c,
            "retur_snit_c": self.avg_return_temp_c,
            "udetemp_snit_c": self.avg_outdoor_temp_c,
            "graddage": self.degree_days,
            "kwh_pr_dag": self.kwh_per_day,
            "rumvarme_pr_graddag_kwh": self.space_heating_kwh_per_degree_day,
            "estimeret_pris_kr": self.estimated_cost_kr,
        }


@dataclass(frozen=True)
class DistrictHeatingSnapshot:
    """Live and periodic district heating efficiency status."""

    configured: bool
    supply_temp: float | None = None
    return_temp: float | None = None
    cooling_delta_k: float | None = None
    min_cooling_k: float = DEFAULT_DH_MIN_COOLING_K
    good_cooling: bool | None = None
    cooling_status: str = STATUS_NOT_CONFIGURED
    report_status: str = STATUS_NOT_CONFIGURED
    daily: PeriodSummary | None = None
    monthly: PeriodSummary | None = None
    previous_month: PeriodSummary | None = None
    updated_at: datetime | None = None
    extra: dict[str, Any] = field(default_factory=dict)


def calculate_cooling_delta(supply_temp: float | None, return_temp: float | None) -> float | None:
    """Calculate live Delta-T = supply - return in Kelvin."""
    if supply_temp is None or return_temp is None:
        return None
    return round(supply_temp - return_temp, 1)


def calculate_weighted_cooling(energy_kwh: float | None, volume_m3: float | None) -> float | None:
    """Calculate energy-weighted cooling: kWh / (m3 * 1.163)."""
    if energy_kwh is None or volume_m3 is None or volume_m3 <= 0:
        return None
    return round(energy_kwh / (volume_m3 * DH_WATER_HEAT_CAPACITY_KWH_PER_M3_K), 1)


def evaluate_cooling_status(cooling_k: float | None, min_cooling_k: float) -> tuple[bool | None, str]:
    """Classify cooling performance against the configured minimum Delta-T."""
    if cooling_k is None:
        return None, STATUS_NO_DATA
    if cooling_k >= min_cooling_k:
        return True, STATUS_GOOD
    if cooling_k >= max(0.0, min_cooling_k - DH_ACCEPTABLE_COOLING_OFFSET_K):
        return False, STATUS_ACCEPTABLE
    return False, STATUS_LOW


def build_period_summary(
    *,
    label: str,
    start: datetime,
    end: datetime,
    energy_kwh: float | None = None,
    volume_m3: float | None = None,
    hot_water_kwh: float | None = None,
    avg_supply_temp_c: float | None = None,
    avg_return_temp_c: float | None = None,
    avg_outdoor_temp_c: float | None = None,
    price_per_kwh: float | None = None,
) -> PeriodSummary:
    """Build a PeriodSummary with derived metrics (degree days, weighted cooling, cost)."""
    days = max(0.01, (end - start).total_seconds() / 86400.0)
    weighted_cooling = calculate_weighted_cooling(energy_kwh, volume_m3)
    if weighted_cooling is None and avg_supply_temp_c is not None and avg_return_temp_c is not None:
        weighted_cooling = round(avg_supply_temp_c - avg_return_temp_c, 1)

    degree_days: float | None = None
    if avg_outdoor_temp_c is not None:
        degree_days = round(max(0.0, (DEGREE_DAY_BASE_TEMP_C - avg_outdoor_temp_c) * days), 1)

    kwh_per_day = round(energy_kwh / days, 1) if energy_kwh is not None else None

    space_heating_per_dd: float | None = None
    if energy_kwh is not None and degree_days is not None and degree_days > days:
        space_energy = max(0.0, energy_kwh - (hot_water_kwh or 0.0))
        space_heating_per_dd = round(space_energy / degree_days, 2)

    estimated_cost = (
        round(energy_kwh * price_per_kwh, 2)
        if energy_kwh is not None and price_per_kwh is not None
        else None
    )

    return PeriodSummary(
        label=label,
        start=start.isoformat(),
        end=end.isoformat(),
        days=days,
        energy_kwh=round(energy_kwh, 1) if energy_kwh is not None else None,
        volume_m3=round(volume_m3, 3) if volume_m3 is not None else None,
        hot_water_kwh=round(hot_water_kwh, 1) if hot_water_kwh is not None else None,
        weighted_cooling_k=weighted_cooling,
        avg_supply_temp_c=round(avg_supply_temp_c, 1) if avg_supply_temp_c is not None else None,
        avg_return_temp_c=round(avg_return_temp_c, 1) if avg_return_temp_c is not None else None,
        avg_outdoor_temp_c=round(avg_outdoor_temp_c, 1) if avg_outdoor_temp_c is not None else None,
        degree_days=degree_days,
        kwh_per_day=kwh_per_day,
        space_heating_kwh_per_degree_day=space_heating_per_dd,
        estimated_cost_kr=estimated_cost,
    )


def build_district_heating_snapshot(
    *,
    configured: bool,
    supply_temp: float | None,
    return_temp: float | None,
    min_cooling_k: float,
    daily: PeriodSummary | None = None,
    monthly: PeriodSummary | None = None,
    previous_month: PeriodSummary | None = None,
    updated_at: datetime | None = None,
) -> DistrictHeatingSnapshot:
    """Combine live temperatures and periodic summaries into a snapshot."""
    if not configured:
        return DistrictHeatingSnapshot(
            configured=False,
            min_cooling_k=min_cooling_k,
            cooling_status=STATUS_NOT_CONFIGURED,
            report_status=STATUS_NOT_CONFIGURED,
        )

    delta_k = calculate_cooling_delta(supply_temp, return_temp)
    effective_cooling = delta_k
    if effective_cooling is None and monthly is not None:
        effective_cooling = monthly.weighted_cooling_k
    if effective_cooling is None and daily is not None:
        effective_cooling = daily.weighted_cooling_k

    good_cooling, cooling_status = evaluate_cooling_status(effective_cooling, min_cooling_k)

    # Report status summarizes overall efficiency based on monthly/daily weighted cooling or live delta
    report_cooling = (
        monthly.weighted_cooling_k
        if monthly is not None and monthly.weighted_cooling_k is not None
        else effective_cooling
    )
    _, report_status = evaluate_cooling_status(report_cooling, min_cooling_k)

    return DistrictHeatingSnapshot(
        configured=True,
        supply_temp=round(supply_temp, 1) if supply_temp is not None else None,
        return_temp=round(return_temp, 1) if return_temp is not None else None,
        cooling_delta_k=delta_k,
        min_cooling_k=min_cooling_k,
        good_cooling=good_cooling,
        cooling_status=cooling_status,
        report_status=report_status,
        daily=daily,
        monthly=monthly,
        previous_month=previous_month,
        updated_at=updated_at,
    )
