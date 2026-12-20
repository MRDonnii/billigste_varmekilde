"""Automatic heat pump control decisions with hysteresis, safety limits, and manual override."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from .const import (
    DEFAULT_DEFAULT_TARGET_TEMP,
    DEFAULT_LEAD_KELVIN,
    DEFAULT_MANUAL_PAUSE_MINUTES,
    DEFAULT_MAX_TARGET_TEMP,
    DEFAULT_MIN_OFF_DELAY_MINUTES,
    DEFAULT_MIN_ON_DELAY_MINUTES,
    DEFAULT_PREHEAT_KELVIN,
)

UNAVAILABLE_STATES = frozenset({"unavailable", "unknown", ""})
MAX_ROOM_BOOST_K = 1.5
TEMP_UPDATE_THRESHOLD_C = 0.25


@dataclass(frozen=True)
class UnitState:
    """Current observed state of a single heat pump climate unit."""

    entity_id: str
    hvac_mode: str
    current_target_temp: float | None
    room_hvac_mode: str | None = None
    room_target_temp: float | None = None
    door_or_window_open: bool = False


@dataclass(frozen=True)
class ControlConfig:
    """Configuration parameters for automatic heat pump control."""

    min_on_delay_minutes: int = DEFAULT_MIN_ON_DELAY_MINUTES
    min_off_delay_minutes: int = DEFAULT_MIN_OFF_DELAY_MINUTES
    lead_kelvin: float = DEFAULT_LEAD_KELVIN
    preheat_kelvin: float = DEFAULT_PREHEAT_KELVIN
    default_target_temp: float = DEFAULT_DEFAULT_TARGET_TEMP
    max_target_temp: float = DEFAULT_MAX_TARGET_TEMP
    manual_pause_minutes: int = DEFAULT_MANUAL_PAUSE_MINUTES


@dataclass(frozen=True)
class ControlAction:
    """Action to be executed on a heat pump climate entity."""

    entity_id: str
    action: str  # "turn_on" | "set_temperature" | "turn_off"
    target_temp: float | None = None
    reason: str = ""


def round_half_degree(temp: float) -> float:
    """Round a temperature to the nearest 0.5 °C."""
    return round(temp * 2.0) / 2.0


def compute_target_temperature(
    *,
    room_target: float | None,
    default_target: float,
    lead_kelvin: float,
    preheat_kelvin: float,
    preheat_active: bool,
    is_vacation: bool,
    max_target_temp: float,
) -> float:
    """Compute safe heat pump target temperature respecting boost and upper limits."""
    base = room_target if (room_target is not None and room_target > 0) else default_target
    lead = 0.0 if is_vacation else max(0.0, lead_kelvin)
    extra = max(0.0, preheat_kelvin) if (preheat_active and not is_vacation) else 0.0
    raw = base + lead + extra
    capped = min(raw, base + MAX_ROOM_BOOST_K, max_target_temp)
    return round_half_degree(capped)


class HeatPumpController:
    """Tracks ownership, time hysteresis, and per-unit manual pauses."""

    def __init__(self) -> None:
        self._managed_units: set[str] = set()
        self._paused_until: dict[str, datetime] = {}
        self._preference_state: bool | None = None
        self._preference_changed_at: datetime | None = None

    @property
    def managed_units(self) -> frozenset[str]:
        """Entities currently turned on and managed by this integration."""
        return frozenset(self._managed_units)

    def active_pauses(self, now: datetime) -> dict[str, str]:
        """Return currently active pauses as ``{entity_id: iso_until}``."""
        self._prune_expired_pauses(now)
        return {entity_id: until.isoformat() for entity_id, until in self._paused_until.items()}

    def is_paused(self, entity_id: str, now: datetime) -> bool:
        """Return True if the unit is currently in manual override pause."""
        self._prune_expired_pauses(now)
        until = self._paused_until.get(entity_id)
        return until is not None and now < until

    def register_manual_override(self, entity_id: str, now: datetime, pause_minutes: int) -> datetime:
        """Release ownership of a unit and pause automatic control for ``pause_minutes``."""
        self._managed_units.discard(entity_id)
        until = now + timedelta(minutes=max(1, pause_minutes))
        self._paused_until[entity_id] = until
        return until

    def clear_pause(self, entity_id: str | None = None) -> list[str]:
        """Clear pause for a specific entity or all paused entities."""
        if entity_id is not None:
            if entity_id in self._paused_until:
                del self._paused_until[entity_id]
                return [entity_id]
            return []
        cleared = list(self._paused_until.keys())
        self._paused_until.clear()
        return cleared

    def restore_managed_units(self, entities: list[str]) -> None:
        """Restore managed units after restart if persisted."""
        self._managed_units = set(entities)

    def _prune_expired_pauses(self, now: datetime) -> None:
        expired = [eid for eid, until in self._paused_until.items() if now >= until]
        for eid in expired:
            del self._paused_until[eid]

    def _update_preference_timer(self, preferred: bool, now: datetime) -> float:
        """Track how long the current preference state has been stable (seconds)."""
        if self._preference_state is None or self._preference_state != preferred:
            self._preference_state = preferred
            self._preference_changed_at = now
            return 0.0
        if self._preference_changed_at is None:
            self._preference_changed_at = now
            return 0.0
        return max(0.0, (now - self._preference_changed_at).total_seconds())

    def evaluate(
        self,
        *,
        auto_enabled: bool,
        heat_pump_preferred: bool,
        preheat_active: bool,
        is_vacation: bool,
        units: list[UnitState],
        config: ControlConfig,
        now: datetime,
    ) -> list[ControlAction]:
        """Determine which control actions should be executed right now."""
        self._prune_expired_pauses(now)
        pref_age_s = self._update_preference_timer(heat_pump_preferred, now)

        on_delay_s = max(0, config.min_on_delay_minutes) * 60.0
        off_delay_s = max(0, config.min_off_delay_minutes) * 60.0

        can_take = (heat_pump_preferred and pref_age_s >= on_delay_s) or preheat_active
        can_hold = heat_pump_preferred or pref_age_s < off_delay_s or preheat_active

        actions: list[ControlAction] = []

        for unit in units:
            managed = unit.entity_id in self._managed_units

            # Safety block: open door/window or unavailable unit -> do not touch
            if unit.door_or_window_open or unit.hvac_mode in UNAVAILABLE_STATES:
                continue

            # If a room thermostat is linked, it must be heating with a valid setpoint
            room_wants_heat = True
            if unit.room_hvac_mode is not None:
                room_wants_heat = (
                    unit.room_hvac_mode == "heat"
                    and unit.room_target_temp is not None
                    and unit.room_target_temp > 0
                )

            paused = self.is_paused(unit.entity_id, now)
            wanted = (
                auto_enabled
                and (can_hold if managed else can_take)
                and not paused
                and room_wants_heat
            )

            target = compute_target_temperature(
                room_target=unit.room_target_temp,
                default_target=config.default_target_temp,
                lead_kelvin=config.lead_kelvin,
                preheat_kelvin=config.preheat_kelvin,
                preheat_active=preheat_active,
                is_vacation=is_vacation,
                max_target_temp=config.max_target_temp,
            )

            if wanted and not managed and unit.hvac_mode == "off":
                self._managed_units.add(unit.entity_id)
                reason = "forvarmning" if preheat_active else "varmepumpe billigst"
                actions.append(
                    ControlAction(
                        entity_id=unit.entity_id,
                        action="turn_on",
                        target_temp=target,
                        reason=reason,
                    )
                )
            elif wanted and managed and unit.hvac_mode == "heat":
                if (
                    unit.current_target_temp is None
                    or abs(unit.current_target_temp - target) >= TEMP_UPDATE_THRESHOLD_C
                ):
                    actions.append(
                        ControlAction(
                            entity_id=unit.entity_id,
                            action="set_temperature",
                            target_temp=target,
                            reason="opdater måltemperatur",
                        )
                    )
            elif not wanted and managed:
                self._managed_units.discard(unit.entity_id)
                if unit.hvac_mode == "heat":
                    reason = "automatik slået fra" if not auto_enabled else "primær varmekilde billigst"
                    actions.append(
                        ControlAction(
                            entity_id=unit.entity_id,
                            action="turn_off",
                            target_temp=None,
                            reason=reason,
                        )
                    )

        return actions
