"""COP curve, heat price calculation, hysteresis, and preheat window logic."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from .const import (
    DEFAULT_COP_MINUS7,
    DEFAULT_COP_PLUS2,
    DEFAULT_COP_PLUS7,
    DEFAULT_COP_PLUS12,
    DEFAULT_MIN_COP,
    RESOLUTION_HOUR,
    SOURCE_HEAT_PUMP,
    SOURCE_UNKNOWN,
)

COP_TEMP_POINTS: tuple[float, float, float, float] = (-7.0, 2.0, 7.0, 12.0)


@dataclass(frozen=True)
class CopCurve:
    """Four-point piecewise linear COP curve as a function of outdoor temperature."""

    cop_minus7: float = DEFAULT_COP_MINUS7
    cop_plus2: float = DEFAULT_COP_PLUS2
    cop_plus7: float = DEFAULT_COP_PLUS7
    cop_plus12: float = DEFAULT_COP_PLUS12
    min_cop: float = DEFAULT_MIN_COP

    def evaluate(self, outdoor_temp: float) -> float:
        """Return interpolated COP for the given outdoor temperature in °C.

        - Piecewise linear between -7, +2, +7, and +12 °C.
        - Linearly extrapolated below -7 °C with a floor of ``min_cop`` (default 1.5).
        - Clamped flat above +12 °C.
        """
        xs = COP_TEMP_POINTS
        ys = (self.cop_minus7, self.cop_plus2, self.cop_plus7, self.cop_plus12)

        if outdoor_temp >= xs[3]:
            cop = ys[3]
        else:
            if outdoor_temp < xs[1]:
                idx = 0
            elif outdoor_temp < xs[2]:
                idx = 1
            else:
                idx = 2
            cop = ys[idx] + (outdoor_temp - xs[idx]) * (ys[idx + 1] - ys[idx]) / (xs[idx + 1] - xs[idx])

        return round(max(cop, self.min_cop), 2)

    def as_summary(self) -> str:
        """Human-readable summary of the configured COP curve."""
        return (
            f"−7 °C: {self.cop_minus7:.1f} · +2 °C: {self.cop_plus2:.1f} · "
            f"+7 °C: {self.cop_plus7:.1f} · +12 °C: {self.cop_plus12:.1f}"
        )


@dataclass(frozen=True)
class PriceSlot:
    """Normalized electricity price slot."""

    start: datetime
    end: datetime
    price: float

    @property
    def duration_seconds(self) -> float:
        """Duration of the slot in seconds."""
        return max(0.0, (self.end - self.start).total_seconds())


@dataclass(frozen=True)
class PreheatWindow:
    """Cheapest contiguous preheat window within the lookahead horizon."""

    start: datetime
    end: datetime
    avg_electricity_price: float
    heat_pump_price_kwh: float
    heat_pump_after_kwh: float | None
    later_cheapest_kwh: float
    advantage_kwh: float
    profitable: bool

    def is_active(self, now: datetime) -> bool:
        """Return True if ``now`` is inside this window and the window is profitable."""
        return self.profitable and self.start <= now < self.end

    def as_dict(self) -> dict[str, Any]:
        """Serialize window for entity attributes."""
        return {
            "start": self.start.isoformat(),
            "slut": self.end.isoformat(),
            "elpris_snit": round(self.avg_electricity_price, 3),
            "varmepumpe_kr_kwh": round(self.heat_pump_price_kwh, 3),
            "varmepumpe_efter_kr_kwh": (
                round(self.heat_pump_after_kwh, 3) if self.heat_pump_after_kwh is not None else None
            ),
            "senere_billigste_kr_kwh": round(self.later_cheapest_kwh, 3),
            "fordel_kr_kwh": round(self.advantage_kwh, 3),
            "loensom": self.profitable,
        }


@dataclass(frozen=True)
class EconomySnapshot:
    """Computed heating economy metrics at a single point in time."""

    outdoor_temp: float | None
    outdoor_source: str | None
    cop: float | None
    electricity_price: float | None
    heat_pump_price: float | None
    primary_price: float | None
    cheapest_source: str
    heat_pump_preferred: bool
    savings_kr_kwh: float | None
    savings_percent: float | None
    cheapest_savings_percent: float | None
    break_even_el_price: float | None
    estimated_heat_demand_kw: float | None
    savings_per_hour: float | None
    preheat_window: PreheatWindow | None
    preheat_active: bool
    raw_cop: float | None = None
    supplement_efficiency: float = 1.0
    displaceable_heat_kw: float | None = None


def _parse_datetime(value: Any) -> datetime | None:
    """Parse an ISO string or datetime object."""
    if isinstance(value, datetime):
        return value
    if isinstance(value, str):
        try:
            return datetime.fromisoformat(value)
        except ValueError:
            return None
    return None


def _parse_float(value: Any) -> float | None:
    """Safely convert a value to float."""
    if value is None or isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def extract_price_slots(
    today_attrs: dict[str, Any] | None,
    tomorrow_attrs: dict[str, Any] | None,
    now: datetime,
    horizon_hours: float,
    resolution: str = "auto",
) -> list[PriceSlot]:
    """Extract normalized electricity price slots from common HA price integrations.

    Supports:
    - Strømligning format: ``prices`` list of ``{"start", "end", "price"}``
    - Nord Pool / Energi Data Service format: ``raw_today`` / ``raw_tomorrow`` with
      ``{"start", "end", "value"}`` or ``{"hour", "price"}``
    """
    raw_items: list[dict[str, Any]] = []
    for attrs in (today_attrs, tomorrow_attrs):
        if not isinstance(attrs, dict):
            continue
        for key in ("prices", "raw_today", "raw_tomorrow"):
            entries = attrs.get(key)
            if isinstance(entries, list):
                raw_items.extend(item for item in entries if isinstance(item, dict))

    parsed: list[PriceSlot] = []
    for item in raw_items:
        start = _parse_datetime(item.get("start") or item.get("hour"))
        if start is None:
            continue
        end = _parse_datetime(item.get("end"))
        if end is None:
            end = start + timedelta(hours=1)
        price = _parse_float(item.get("price") if "price" in item else item.get("value"))
        if price is None or end <= start:
            continue
        # Ensure timezone compatibility with `now`
        if start.tzinfo is None and now.tzinfo is not None:
            start = start.replace(tzinfo=now.tzinfo)
            end = end.replace(tzinfo=now.tzinfo)
        elif start.tzinfo is not None and now.tzinfo is None:
            start = start.replace(tzinfo=None)
            end = end.replace(tzinfo=None)
        parsed.append(PriceSlot(start=start, end=end, price=price))

    if not parsed:
        return []

    parsed.sort(key=lambda slot: slot.start)

    # Deduplicate identical start timestamps
    deduped: list[PriceSlot] = []
    seen_starts: set[datetime] = set()
    for slot in parsed:
        if slot.start not in seen_starts:
            seen_starts.add(slot.start)
            deduped.append(slot)

    limit = now + timedelta(hours=max(1.0, horizon_hours))
    aggregate_hourly = resolution == RESOLUTION_HOUR

    if not aggregate_hourly:
        return [slot for slot in deduped if slot.end > now and slot.start < limit]

    # Aggregate sub-hourly slots into hourly averages
    hourly: list[PriceSlot] = []
    bucket_key: datetime | None = None
    bucket_start: datetime | None = None
    bucket_end: datetime | None = None
    weighted_sum = 0.0
    total_dur = 0.0

    for slot in deduped:
        hour_start = slot.start.replace(minute=0, second=0, microsecond=0)
        shown_end = hour_start + timedelta(hours=1)
        if shown_end <= now or slot.start >= limit:
            continue
        dur = slot.duration_seconds
        if dur <= 0:
            continue
        if bucket_key is not None and bucket_key != hour_start:
            if bucket_start is not None and bucket_end is not None and total_dur > 0:
                hourly.append(
                    PriceSlot(
                        start=bucket_start,
                        end=bucket_end,
                        price=round(weighted_sum / total_dur, 4),
                    )
                )
            bucket_start = None
            bucket_end = None
            weighted_sum = 0.0
            total_dur = 0.0
        bucket_key = hour_start
        if bucket_start is None:
            bucket_start = slot.start
        bucket_end = slot.end
        weighted_sum += slot.price * dur
        total_dur += dur

    if bucket_start is not None and bucket_end is not None and total_dur > 0:
        hourly.append(
            PriceSlot(
                start=bucket_start,
                end=bucket_end,
                price=round(weighted_sum / total_dur, 4),
            )
        )

    return hourly


def find_cheapest_preheat_window(
    slots: list[PriceSlot],
    window_hours: float,
    cop: float | None,
    primary_price: float | None,
    margin_percent: float,
) -> PreheatWindow | None:
    """Find the cheapest contiguous preheat window and determine profitability."""
    if not slots or cop is None or cop <= 0 or primary_price is None:
        return None

    target_seconds = max(0.5, window_hours) * 3600.0
    best_avg: float | None = None
    best_i = 0
    best_j = 0

    for i in range(len(slots)):
        dur = 0.0
        weighted_sum = 0.0
        j = i
        for k in range(i, len(slots)):
            if dur < target_seconds - 1.0:
                slot_dur = slots[k].duration_seconds
                dur += slot_dur
                weighted_sum += slots[k].price * slot_dur
                j = k
            else:
                break
        if dur >= target_seconds - 1.0:
            avg = weighted_sum / dur
            if best_avg is None or avg < best_avg:
                best_avg = avg
                best_i = i
                best_j = j

    if best_avg is None:
        return None

    after_dur = 0.0
    after_sum = 0.0
    for k in range(best_j + 1, len(slots)):
        slot_dur = slots[k].duration_seconds
        after_dur += slot_dur
        after_sum += slots[k].price * slot_dur

    margin_factor = 1.0 + max(0.0, margin_percent) / 100.0
    vp_window = best_avg / cop
    vp_after = (after_sum / after_dur / cop) if after_dur > 0 else None
    later_cheapest = min(primary_price, vp_after) if vp_after is not None else primary_price
    advantage = later_cheapest - vp_window * margin_factor
    profitable = after_dur > 0 and (vp_window * margin_factor < later_cheapest)

    return PreheatWindow(
        start=slots[best_i].start,
        end=slots[best_j].end,
        avg_electricity_price=best_avg,
        heat_pump_price_kwh=vp_window,
        heat_pump_after_kwh=vp_after,
        later_cheapest_kwh=later_cheapest,
        advantage_kwh=advantage,
        profitable=profitable,
    )


def evaluate_preference_with_hysteresis(
    heat_pump_price: float | None,
    primary_price: float | None,
    margin_percent: float,
    was_preferred: bool,
) -> bool:
    """Apply price margin hysteresis to avoid rapid switching between heat sources.

    - Switches ON when ``heat_pump_price <= primary_price * (1 - margin/100)``.
    - Stays ON while ``heat_pump_price < primary_price``.
    - Switches OFF once ``heat_pump_price >= primary_price`` or inputs are missing.
    """
    if heat_pump_price is None or primary_price is None or primary_price <= 0:
        return False
    margin = max(0.0, margin_percent) / 100.0
    if was_preferred:
        return heat_pump_price < primary_price
    return heat_pump_price <= primary_price * (1.0 - margin)


def calculate_economy(
    *,
    outdoor_temp: float | None,
    outdoor_source: str | None,
    electricity_price: float | None,
    primary_price: float | None,
    primary_source_type: str,
    cop_curve: CopCurve,
    margin_percent: float,
    was_preferred: bool,
    indoor_temp: float,
    heat_loss_w_per_k: float,
    heat_pump_capacity_kw: float,
    slots: list[PriceSlot],
    preheat_hours: float,
    preheat_max_outdoor_temp: float,
    is_vacation: bool,
    now: datetime,
    supplement_efficiency: float = 1.0,
    displaceable_kw: float | None = None,
    min_displaceable_kw: float = 0.0,
    min_saving_per_hour: float = 0.0,
) -> EconomySnapshot:
    """Compute a complete heating economy snapshot."""
    eff = max(0.1, min(1.0, supplement_efficiency))
    raw_cop = cop_curve.evaluate(outdoor_temp) if outdoor_temp is not None else None
    cop = round(max(raw_cop * eff, cop_curve.min_cop), 2) if raw_cop is not None else None

    effective_el = electricity_price
    if slots and slots[0].start <= now < slots[0].end:
        effective_el = slots[0].price

    heat_pump_price = round(effective_el / cop, 3) if (effective_el is not None and cop) else None
    rounded_primary = round(primary_price, 4) if primary_price is not None else None

    demand_kw: float | None = None
    covered_kw: float | None = None
    if outdoor_temp is not None:
        demand_kw = round(max(0.0, heat_loss_w_per_k * (indoor_temp - outdoor_temp) / 1000.0), 2)
    if displaceable_kw is not None:
        covered_kw = round(min(max(0.0, displaceable_kw), max(0.0, heat_pump_capacity_kw)), 2)
    elif demand_kw is not None:
        covered_kw = round(min(demand_kw, max(0.0, heat_pump_capacity_kw)), 2)

    enough_load = covered_kw is None or covered_kw >= max(0.0, min_displaceable_kw)
    vp_saving_per_hour = (
        (rounded_primary - heat_pump_price) * covered_kw
        if (covered_kw is not None and heat_pump_price is not None and rounded_primary is not None)
        else None
    )
    enough_saving = (
        min_saving_per_hour <= 0.0
        or vp_saving_per_hour is None
        or vp_saving_per_hour >= min_saving_per_hour
    )

    if heat_pump_price is None or rounded_primary is None:
        cheapest_source = SOURCE_UNKNOWN
    elif heat_pump_price < rounded_primary and enough_load and enough_saving:
        cheapest_source = SOURCE_HEAT_PUMP
    else:
        cheapest_source = primary_source_type

    preferred = evaluate_preference_with_hysteresis(
        heat_pump_price=heat_pump_price,
        primary_price=rounded_primary,
        margin_percent=margin_percent,
        was_preferred=was_preferred,
    )
    keep_saving = min_saving_per_hour * 0.5 if was_preferred else min_saving_per_hour
    if preferred and covered_kw is not None and (
        covered_kw < max(0.0, min_displaceable_kw)
        or (
            keep_saving > 0.0
            and vp_saving_per_hour is not None
            and vp_saving_per_hour < keep_saving
        )
    ):
        preferred = False

    savings_kr_kwh: float | None = None
    savings_percent: float | None = None
    cheapest_savings_percent: float | None = None
    if heat_pump_price is not None and rounded_primary is not None:
        savings_kr_kwh = round(rounded_primary - heat_pump_price, 3)
        if rounded_primary > 0:
            savings_percent = round(((rounded_primary - heat_pump_price) / rounded_primary) * 100.0, 1)
        higher = max(rounded_primary, heat_pump_price)
        if higher > 0:
            cheapest_savings_percent = round((abs(rounded_primary - heat_pump_price) / higher) * 100.0, 1)

    break_even_el = round(rounded_primary * cop, 2) if (rounded_primary is not None and cop) else None

    savings_per_hour: float | None = None
    if covered_kw is not None and heat_pump_price is not None and rounded_primary is not None:
        savings_per_hour = round(abs(rounded_primary - heat_pump_price) * covered_kw, 2)

    preheat_window = find_cheapest_preheat_window(
        slots=slots,
        window_hours=preheat_hours,
        cop=cop,
        primary_price=rounded_primary,
        margin_percent=margin_percent,
    )
    preheat_active = bool(
        preheat_window is not None
        and preheat_window.is_active(now)
        and outdoor_temp is not None
        and outdoor_temp < preheat_max_outdoor_temp
        and not is_vacation
    )

    return EconomySnapshot(
        outdoor_temp=round(outdoor_temp, 1) if outdoor_temp is not None else None,
        outdoor_source=outdoor_source,
        cop=cop,
        electricity_price=round(effective_el, 4) if effective_el is not None else None,
        heat_pump_price=heat_pump_price,
        primary_price=rounded_primary,
        cheapest_source=cheapest_source,
        heat_pump_preferred=preferred,
        savings_kr_kwh=savings_kr_kwh,
        savings_percent=savings_percent,
        cheapest_savings_percent=cheapest_savings_percent,
        break_even_el_price=break_even_el,
        estimated_heat_demand_kw=demand_kw,
        savings_per_hour=savings_per_hour,
        preheat_window=preheat_window,
        preheat_active=preheat_active,
        raw_cop=raw_cop,
        supplement_efficiency=eff,
        displaceable_heat_kw=covered_kw,
    )
