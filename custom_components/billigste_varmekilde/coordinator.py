"""Central coordinator for Billigste Varmekilde."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import STATE_ON, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import Event, HomeAssistant, State, callback
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import (
    async_track_state_change_event,
    async_track_time_interval,
)
from homeassistant.util import dt as dt_util

from .const import (
    CONF_CONTROL_MODE,
    CONF_COP_MINUS7,
    CONF_COP_PLUS2,
    CONF_COP_PLUS7,
    CONF_COP_PLUS12,
    CONF_DEFAULT_TARGET_TEMP,
    CONF_DH_ENERGY_ENTITY,
    CONF_DH_HOT_WATER_ENERGY_ENTITY,
    CONF_DH_MIN_COOLING_K,
    CONF_DH_RETURN_TEMP_ENTITY,
    CONF_DH_SUPPLY_TEMP_ENTITY,
    CONF_DH_VOLUME_ENTITY,
    CONF_DOOR_WINDOW_ENTITIES,
    CONF_ELECTRICITY_PRICE_ENTITY,
    CONF_HEAT_LOSS_W_PER_K,
    CONF_HEAT_PUMP_CAPACITY_KW,
    CONF_HEAT_PUMP_ENTITIES,
    CONF_LEAD_KELVIN,
    CONF_MANUAL_PAUSE_MINUTES,
    CONF_MAX_TARGET_TEMP,
    CONF_MIN_OFF_DELAY_MINUTES,
    CONF_MIN_ON_DELAY_MINUTES,
    CONF_OUTDOOR_TEMP_BACKUP_ENTITY,
    CONF_OUTDOOR_TEMP_ENTITY,
    CONF_PREHEAT_HORIZON_HOURS,
    CONF_PREHEAT_HOURS,
    CONF_PREHEAT_KELVIN,
    CONF_PREHEAT_MAX_OUTDOOR_TEMP,
    CONF_PRICE_MARGIN,
    CONF_PRICE_RESOLUTION,
    CONF_PRIMARY_FIXED_PRICE,
    CONF_PRIMARY_PRICE_ENTITY,
    CONF_PRIMARY_SOURCE_TYPE,
    CONF_ROOM_THERMOSTAT_ENTITIES,
    CONF_TOMORROW_PRICE_ENTITY,
    CONF_VACATION_ENTITY,
    CONF_VACATION_STATE,
    DEFAULT_CONTROL_MODE,
    DEFAULT_COP_MINUS7,
    DEFAULT_COP_PLUS2,
    DEFAULT_COP_PLUS7,
    DEFAULT_COP_PLUS12,
    DEFAULT_DEFAULT_TARGET_TEMP,
    DEFAULT_DH_MIN_COOLING_K,
    DEFAULT_HEAT_LOSS_W_PER_K,
    DEFAULT_HEAT_PUMP_CAPACITY_KW,
    DEFAULT_LEAD_KELVIN,
    DEFAULT_MANUAL_PAUSE_MINUTES,
    DEFAULT_MAX_TARGET_TEMP,
    DEFAULT_MIN_OFF_DELAY_MINUTES,
    DEFAULT_MIN_ON_DELAY_MINUTES,
    DEFAULT_PREHEAT_HORIZON_HOURS,
    DEFAULT_PREHEAT_HOURS,
    DEFAULT_PREHEAT_KELVIN,
    DEFAULT_PREHEAT_MAX_OUTDOOR_TEMP,
    DEFAULT_PRICE_MARGIN,
    DEFAULT_PRICE_RESOLUTION,
    DEFAULT_PRIMARY_FIXED_PRICE,
    DEFAULT_PRIMARY_SOURCE_TYPE,
    DEFAULT_VACATION_STATE,
    EVAL_INTERVAL_SECONDS,
    MODE_AUTOMATIC,
    REPORT_REFRESH_INTERVAL_SECONDS,
    SIGNAL_UPDATE,
)
from .controller import ControlAction, ControlConfig, HeatPumpController, UnitState
from .cop import (
    CopCurve,
    EconomySnapshot,
    calculate_economy,
    extract_price_slots,
)
from .district_heating import (
    DistrictHeatingSnapshot,
    PeriodSummary,
    build_district_heating_snapshot,
    build_period_summary,
)

_LOGGER = logging.getLogger(__name__)


def _state_float(state: State | None) -> float | None:
    """Parse a numeric HA state safely."""
    if state is None or state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN, ""):
        return None
    try:
        return float(state.state)
    except (TypeError, ValueError):
        return None


def _attr_float(state: State | None, attr: str) -> float | None:
    """Parse a numeric HA state attribute safely."""
    if state is None:
        return None
    val = state.attributes.get(attr)
    if val is None or isinstance(val, bool):
        return None
    try:
        return float(val)
    except (TypeError, ValueError):
        return None


class BilligsteVarmekildeCoordinator:
    """Central runtime engine for Billigste Varmekilde."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self.controller = HeatPumpController()

        self._unsubs: list[Any] = []
        self._internal_command_until: dict[str, datetime] = {}

        # Runtime adjustable controls (backed by switch & number entities)
        self._auto_enabled: bool = self.get_config(CONF_CONTROL_MODE, DEFAULT_CONTROL_MODE) == MODE_AUTOMATIC
        self._price_margin: float = float(self.get_config(CONF_PRICE_MARGIN, DEFAULT_PRICE_MARGIN))
        self._fixed_primary_price: float = float(
            self.get_config(CONF_PRIMARY_FIXED_PRICE, DEFAULT_PRIMARY_FIXED_PRICE)
        )

        # Cached snapshots
        self.economy: EconomySnapshot = calculate_economy(
            outdoor_temp=None,
            outdoor_source=None,
            electricity_price=None,
            primary_price=self._fixed_primary_price,
            primary_source_type=self.primary_source_type,
            cop_curve=self.cop_curve,
            margin_percent=self._price_margin,
            was_preferred=False,
            indoor_temp=DEFAULT_DEFAULT_TARGET_TEMP,
            heat_loss_w_per_k=DEFAULT_HEAT_LOSS_W_PER_K,
            heat_pump_capacity_kw=DEFAULT_HEAT_PUMP_CAPACITY_KW,
            slots=[],
            preheat_hours=DEFAULT_PREHEAT_HOURS,
            preheat_max_outdoor_temp=DEFAULT_PREHEAT_MAX_OUTDOOR_TEMP,
            is_vacation=False,
            now=dt_util.now(),
        )
        self.district_heating: DistrictHeatingSnapshot = build_district_heating_snapshot(
            configured=self.dh_configured,
            supply_temp=None,
            return_temp=None,
            min_cooling_k=self.dh_min_cooling_k,
        )
        self._last_report_refresh: datetime | None = None
        self._daily_summary: PeriodSummary | None = None
        self._monthly_summary: PeriodSummary | None = None
        self._previous_month_summary: PeriodSummary | None = None
        self._last_actions: list[ControlAction] = []

    def get_config(self, key: str, default: Any = None) -> Any:
        """Read config option with fallback to initial entry data."""
        if key in self.entry.options:
            return self.entry.options[key]
        return self.entry.data.get(key, default)

    @property
    def signal_name(self) -> str:
        """Dispatcher signal name for this config entry."""
        return f"{SIGNAL_UPDATE}_{self.entry.entry_id}"

    @property
    def primary_source_type(self) -> str:
        """Configured primary heat source type (e.g. fjernvarme, gas, olie, andet)."""
        return str(self.get_config(CONF_PRIMARY_SOURCE_TYPE, DEFAULT_PRIMARY_SOURCE_TYPE))

    @property
    def control_mode(self) -> str:
        """Configured operating mode: anbefaling or automatisk."""
        return str(self.get_config(CONF_CONTROL_MODE, DEFAULT_CONTROL_MODE))

    @property
    def auto_enabled(self) -> bool:
        """Whether automatic heat pump switching is currently enabled."""
        return self._auto_enabled

    @property
    def price_margin(self) -> float:
        """Current price hysteresis margin in percent."""
        return self._price_margin

    @property
    def fixed_primary_price(self) -> float:
        """Current fixed/fallback primary heat price in kr/kWh."""
        return self._fixed_primary_price

    @property
    def cop_curve(self) -> CopCurve:
        """Current 4-point COP curve."""
        return CopCurve(
            cop_minus7=float(self.get_config(CONF_COP_MINUS7, DEFAULT_COP_MINUS7)),
            cop_plus2=float(self.get_config(CONF_COP_PLUS2, DEFAULT_COP_PLUS2)),
            cop_plus7=float(self.get_config(CONF_COP_PLUS7, DEFAULT_COP_PLUS7)),
            cop_plus12=float(self.get_config(CONF_COP_PLUS12, DEFAULT_COP_PLUS12)),
        )

    @property
    def dh_min_cooling_k(self) -> float:
        """Configured minimum good cooling Delta-T in Kelvin."""
        return float(self.get_config(CONF_DH_MIN_COOLING_K, DEFAULT_DH_MIN_COOLING_K))

    @property
    def dh_configured(self) -> bool:
        """Return True if at least one district heating sensor is configured."""
        return any(
            bool(self.get_config(key))
            for key in (
                CONF_DH_SUPPLY_TEMP_ENTITY,
                CONF_DH_RETURN_TEMP_ENTITY,
                CONF_DH_ENERGY_ENTITY,
                CONF_DH_VOLUME_ENTITY,
            )
        )

    @property
    def last_actions(self) -> list[ControlAction]:
        """Most recent control actions taken."""
        return list(self._last_actions)

    async def async_set_auto_enabled(self, enabled: bool) -> None:
        """Toggle automatic heat pump switching."""
        self._auto_enabled = enabled
        await self.async_evaluate(allow_control=True)

    async def async_set_price_margin(self, value: float) -> None:
        """Update price margin (%) and re-evaluate."""
        self._price_margin = max(0.0, min(50.0, float(value)))
        await self.async_evaluate(allow_control=True)

    async def async_set_fixed_primary_price(self, value: float) -> None:
        """Update fixed/fallback primary heat price (kr/kWh) and re-evaluate."""
        self._fixed_primary_price = max(0.0, min(10.0, float(value)))
        await self.async_evaluate(allow_control=True)

    async def async_start(self) -> None:
        """Register state listeners and periodic timers, then run initial evaluation."""
        watched = self._collect_watched_entities()
        if watched:
            self._unsubs.append(
                async_track_state_change_event(self.hass, sorted(watched), self._handle_state_change)
            )

        self._unsubs.append(
            async_track_time_interval(
                self.hass,
                self._handle_periodic_tick,
                timedelta(seconds=EVAL_INTERVAL_SECONDS),
            )
        )

        await self.async_refresh_district_heating_report(force=True)
        await self.async_evaluate(allow_control=False)

    async def async_stop(self) -> None:
        """Clean up all listeners and timers."""
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()

    def _collect_watched_entities(self) -> set[str]:
        """Collect all entity IDs whose changes should trigger re-evaluation."""
        entities: set[str] = set()
        single_keys = (
            CONF_PRIMARY_PRICE_ENTITY,
            CONF_ELECTRICITY_PRICE_ENTITY,
            CONF_TOMORROW_PRICE_ENTITY,
            CONF_OUTDOOR_TEMP_ENTITY,
            CONF_OUTDOOR_TEMP_BACKUP_ENTITY,
            CONF_VACATION_ENTITY,
            CONF_DH_SUPPLY_TEMP_ENTITY,
            CONF_DH_RETURN_TEMP_ENTITY,
            CONF_DH_ENERGY_ENTITY,
            CONF_DH_VOLUME_ENTITY,
            CONF_DH_HOT_WATER_ENERGY_ENTITY,
        )
        for key in single_keys:
            eid = self.get_config(key)
            if isinstance(eid, str) and eid:
                entities.add(eid)

        list_keys = (
            CONF_HEAT_PUMP_ENTITIES,
            CONF_ROOM_THERMOSTAT_ENTITIES,
            CONF_DOOR_WINDOW_ENTITIES,
        )
        for key in list_keys:
            items = self.get_config(key) or []
            if isinstance(items, list):
                entities.update(eid for eid in items if isinstance(eid, str) and eid)

        return entities

    @callback
    def _handle_state_change(self, event: Event) -> None:
        """Handle state changes on watched entities, including manual override detection."""
        entity_id = event.data.get("entity_id")
        old_state: State | None = event.data.get("old_state")
        new_state: State | None = event.data.get("new_state")

        heat_pumps = self.get_config(CONF_HEAT_PUMP_ENTITIES) or []
        if entity_id in heat_pumps and self._auto_enabled and self.control_mode == MODE_AUTOMATIC:
            self._detect_manual_override(entity_id, old_state, new_state)

        self.hass.async_create_task(self.async_evaluate(allow_control=True))

    def _detect_manual_override(
        self, entity_id: str, old_state: State | None, new_state: State | None
    ) -> None:
        """Detect manual user changes or external turn-off on a heat pump unit."""
        if old_state is None or new_state is None:
            return
        invalid = (STATE_UNAVAILABLE, STATE_UNKNOWN)
        if old_state.state in invalid or new_state.state in invalid:
            return

        now = dt_util.now()
        user_triggered = new_state.context.user_id is not None
        ignore_until = self._internal_command_until.get(entity_id)
        is_internal = ignore_until is not None and now < ignore_until

        externally_turned_off = (
            not is_internal
            and old_state.state == "heat"
            and new_state.state == "off"
            and entity_id in self.controller.managed_units
        )
        if user_triggered or externally_turned_off:
            pause_min = int(self.get_config(CONF_MANUAL_PAUSE_MINUTES, DEFAULT_MANUAL_PAUSE_MINUTES))
            until = self.controller.register_manual_override(entity_id, now, pause_min)
            _LOGGER.info(
                "Manuel ændring på %s — automatisk styring sat på pause til %s",
                entity_id,
                until.isoformat(),
            )

    async def _handle_periodic_tick(self, _now: datetime) -> None:
        """Run periodic evaluation and refresh district heating report when due."""
        now = dt_util.now()
        if self.dh_configured and (
            self._last_report_refresh is None
            or (now - self._last_report_refresh).total_seconds() >= REPORT_REFRESH_INTERVAL_SECONDS
        ):
            await self.async_refresh_district_heating_report(force=False)
        await self.async_evaluate(allow_control=True)

    def _read_outdoor_temp(self) -> tuple[float | None, str | None]:
        """Read outdoor temperature from primary entity with optional backup fallback."""
        primary_eid = self.get_config(CONF_OUTDOOR_TEMP_ENTITY)
        if primary_eid:
            val = _state_float(self.hass.states.get(primary_eid))
            if val is not None:
                return val, primary_eid

        backup_eid = self.get_config(CONF_OUTDOOR_TEMP_BACKUP_ENTITY)
        if backup_eid:
            val = _state_float(self.hass.states.get(backup_eid))
            if val is not None:
                return val, backup_eid

        return None, None

    def _read_primary_price(self) -> float | None:
        """Read primary heat source price from sensor or fixed/fallback value."""
        price_eid = self.get_config(CONF_PRIMARY_PRICE_ENTITY)
        if price_eid:
            val = _state_float(self.hass.states.get(price_eid))
            if val is not None:
                return val
        return self._fixed_primary_price

    def _read_indoor_temp(self) -> float:
        """Compute average indoor temperature across configured room thermostats."""
        room_eids: list[str] = self.get_config(CONF_ROOM_THERMOSTAT_ENTITIES) or []
        temps: list[float] = []
        for eid in room_eids:
            state = self.hass.states.get(eid)
            val = _attr_float(state, "current_temperature")
            if val is None:
                val = _state_float(state)
            if val is not None:
                temps.append(val)
        if temps:
            return sum(temps) / len(temps)
        return float(self.get_config(CONF_DEFAULT_TARGET_TEMP, DEFAULT_DEFAULT_TARGET_TEMP))

    def _is_vacation(self) -> bool:
        """Return True if vacation mode entity matches configured vacation state."""
        vac_eid = self.get_config(CONF_VACATION_ENTITY)
        if not vac_eid:
            return False
        state = self.hass.states.get(vac_eid)
        if state is None:
            return False
        target_state = str(self.get_config(CONF_VACATION_STATE, DEFAULT_VACATION_STATE))
        if vac_eid.startswith(("input_boolean.", "binary_sensor.", "switch.")):
            return state.state == STATE_ON
        return state.state.lower() == target_state.lower()

    def _build_unit_states(self) -> list[UnitState]:
        """Build UnitState objects for all configured heat pump climate entities."""
        hp_eids: list[str] = self.get_config(CONF_HEAT_PUMP_ENTITIES) or []
        room_eids: list[str] = self.get_config(CONF_ROOM_THERMOSTAT_ENTITIES) or []
        door_eids: list[str] = self.get_config(CONF_DOOR_WINDOW_ENTITIES) or []

        any_door_open = any(
            (st := self.hass.states.get(eid)) is not None and st.state == STATE_ON
            for eid in door_eids
        )

        units: list[UnitState] = []
        for idx, hp_eid in enumerate(hp_eids):
            hp_state = self.hass.states.get(hp_eid)
            hvac_mode = hp_state.state if hp_state is not None else STATE_UNAVAILABLE
            cur_target = _attr_float(hp_state, "temperature")

            room_mode: str | None = None
            room_target: float | None = None
            room_window_open = False
            if idx < len(room_eids):
                room_state = self.hass.states.get(room_eids[idx])
                if room_state is not None:
                    room_mode = room_state.state
                    room_target = _attr_float(room_state, "temperature")
                    room_window_open = bool(room_state.attributes.get("window_open"))

            door_open = room_window_open
            if idx < len(door_eids):
                door_state = self.hass.states.get(door_eids[idx])
                if door_state is not None and door_state.state == STATE_ON:
                    door_open = True
            elif door_eids and len(door_eids) != len(hp_eids):
                door_open = door_open or any_door_open

            units.append(
                UnitState(
                    entity_id=hp_eid,
                    hvac_mode=hvac_mode,
                    current_target_temp=cur_target,
                    room_hvac_mode=room_mode,
                    room_target_temp=room_target,
                    door_or_window_open=door_open,
                )
            )
        return units

    async def async_evaluate(self, *, allow_control: bool = True) -> None:
        """Recompute economy + district heating snapshots and execute control actions."""
        now = dt_util.now()
        outdoor_temp, outdoor_source = self._read_outdoor_temp()

        el_eid = self.get_config(CONF_ELECTRICITY_PRICE_ENTITY)
        el_state = self.hass.states.get(el_eid) if el_eid else None
        el_price = _state_float(el_state)

        tomorrow_eid = self.get_config(CONF_TOMORROW_PRICE_ENTITY)
        tomorrow_state = self.hass.states.get(tomorrow_eid) if tomorrow_eid else None

        horizon_h = float(self.get_config(CONF_PREHEAT_HORIZON_HOURS, DEFAULT_PREHEAT_HORIZON_HOURS))
        resolution = str(self.get_config(CONF_PRICE_RESOLUTION, DEFAULT_PRICE_RESOLUTION))

        slots = extract_price_slots(
            today_attrs=dict(el_state.attributes) if el_state is not None else None,
            tomorrow_attrs=dict(tomorrow_state.attributes) if tomorrow_state is not None else None,
            now=now,
            horizon_hours=horizon_h,
            resolution=resolution,
        )

        primary_price = self._read_primary_price()
        is_vacation = self._is_vacation()

        self.economy = calculate_economy(
            outdoor_temp=outdoor_temp,
            outdoor_source=outdoor_source,
            electricity_price=el_price,
            primary_price=primary_price,
            primary_source_type=self.primary_source_type,
            cop_curve=self.cop_curve,
            margin_percent=self._price_margin,
            was_preferred=self.economy.heat_pump_preferred,
            indoor_temp=self._read_indoor_temp(),
            heat_loss_w_per_k=float(self.get_config(CONF_HEAT_LOSS_W_PER_K, DEFAULT_HEAT_LOSS_W_PER_K)),
            heat_pump_capacity_kw=float(
                self.get_config(CONF_HEAT_PUMP_CAPACITY_KW, DEFAULT_HEAT_PUMP_CAPACITY_KW)
            ),
            slots=slots,
            preheat_hours=float(self.get_config(CONF_PREHEAT_HOURS, DEFAULT_PREHEAT_HOURS)),
            preheat_max_outdoor_temp=float(
                self.get_config(CONF_PREHEAT_MAX_OUTDOOR_TEMP, DEFAULT_PREHEAT_MAX_OUTDOOR_TEMP)
            ),
            is_vacation=is_vacation,
            now=now,
        )

        # Update live district heating snapshot
        supply_eid = self.get_config(CONF_DH_SUPPLY_TEMP_ENTITY)
        return_eid = self.get_config(CONF_DH_RETURN_TEMP_ENTITY)
        supply_temp = _state_float(self.hass.states.get(supply_eid)) if supply_eid else None
        return_temp = _state_float(self.hass.states.get(return_eid)) if return_eid else None

        self.district_heating = build_district_heating_snapshot(
            configured=self.dh_configured,
            supply_temp=supply_temp,
            return_temp=return_temp,
            min_cooling_k=self.dh_min_cooling_k,
            daily=self._daily_summary,
            monthly=self._monthly_summary,
            previous_month=self._previous_month_summary,
            updated_at=self._last_report_refresh,
        )

        # Execute automatic control if configured or if releasing previously managed units
        self._last_actions = []
        if allow_control:
            effective_auto = self.control_mode == MODE_AUTOMATIC and self._auto_enabled
            if effective_auto or self.controller.managed_units:
                units = self._build_unit_states()
                control_cfg = ControlConfig(
                    min_on_delay_minutes=int(
                        self.get_config(CONF_MIN_ON_DELAY_MINUTES, DEFAULT_MIN_ON_DELAY_MINUTES)
                    ),
                    min_off_delay_minutes=int(
                        self.get_config(CONF_MIN_OFF_DELAY_MINUTES, DEFAULT_MIN_OFF_DELAY_MINUTES)
                    ),
                    lead_kelvin=float(self.get_config(CONF_LEAD_KELVIN, DEFAULT_LEAD_KELVIN)),
                    preheat_kelvin=float(self.get_config(CONF_PREHEAT_KELVIN, DEFAULT_PREHEAT_KELVIN)),
                    default_target_temp=float(
                        self.get_config(CONF_DEFAULT_TARGET_TEMP, DEFAULT_DEFAULT_TARGET_TEMP)
                    ),
                    max_target_temp=float(self.get_config(CONF_MAX_TARGET_TEMP, DEFAULT_MAX_TARGET_TEMP)),
                    manual_pause_minutes=int(
                        self.get_config(CONF_MANUAL_PAUSE_MINUTES, DEFAULT_MANUAL_PAUSE_MINUTES)
                    ),
                )
                actions = self.controller.evaluate(
                    auto_enabled=effective_auto,
                    heat_pump_preferred=self.economy.heat_pump_preferred,
                    preheat_active=self.economy.preheat_active,
                    is_vacation=is_vacation,
                    units=units,
                    config=control_cfg,
                    now=now,
                )
                await self._execute_actions(actions, now)
                self._last_actions = actions

        async_dispatcher_send(self.hass, self.signal_name)

    async def _execute_actions(self, actions: list[ControlAction], now: datetime) -> None:
        """Call Home Assistant climate services for decided control actions."""
        for act in actions:
            self._internal_command_until[act.entity_id] = now + timedelta(seconds=10)
            try:
                if act.action == "turn_on":
                    await self.hass.services.async_call(
                        "climate",
                        "set_temperature",
                        {
                            "entity_id": act.entity_id,
                            "hvac_mode": "heat",
                            "temperature": act.target_temp,
                        },
                        blocking=True,
                    )
                elif act.action == "set_temperature":
                    await self.hass.services.async_call(
                        "climate",
                        "set_temperature",
                        {
                            "entity_id": act.entity_id,
                            "temperature": act.target_temp,
                        },
                        blocking=True,
                    )
                elif act.action == "turn_off":
                    await self.hass.services.async_call(
                        "climate",
                        "turn_off",
                        {"entity_id": act.entity_id},
                        blocking=True,
                    )
            except Exception:
                _LOGGER.exception("Fejl ved styring af %s (%s)", act.entity_id, act.action)

    async def async_refresh_district_heating_report(self, *, force: bool = False) -> dict[str, Any]:
        """Compute daily, monthly, and previous-month district heating summaries."""
        now = dt_util.now()
        self._last_report_refresh = now

        if not self.dh_configured:
            self._daily_summary = None
            self._monthly_summary = None
            self._previous_month_summary = None
            return {"konfigureret": False}

        today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        month_start = today_start.replace(day=1)
        prev_month_end = month_start
        prev_month_start = (month_start - timedelta(days=1)).replace(day=1)

        price = self._read_primary_price()

        self._daily_summary = await self._query_period_summary(
            label=today_start.strftime("%Y-%m-%d"),
            start=today_start,
            end=now,
            period="day",
            price_per_kwh=price,
        )
        self._monthly_summary = await self._query_period_summary(
            label=month_start.strftime("%Y-%m"),
            start=month_start,
            end=now,
            period="month",
            price_per_kwh=price,
        )
        self._previous_month_summary = await self._query_period_summary(
            label=prev_month_start.strftime("%Y-%m"),
            start=prev_month_start,
            end=prev_month_end,
            period="month",
            price_per_kwh=price,
        )

        if force:
            supply_eid = self.get_config(CONF_DH_SUPPLY_TEMP_ENTITY)
            return_eid = self.get_config(CONF_DH_RETURN_TEMP_ENTITY)
            self.district_heating = build_district_heating_snapshot(
                configured=True,
                supply_temp=_state_float(self.hass.states.get(supply_eid)) if supply_eid else None,
                return_temp=_state_float(self.hass.states.get(return_eid)) if return_eid else None,
                min_cooling_k=self.dh_min_cooling_k,
                daily=self._daily_summary,
                monthly=self._monthly_summary,
                previous_month=self._previous_month_summary,
                updated_at=now,
            )
            async_dispatcher_send(self.hass, self.signal_name)

        return {
            "konfigureret": True,
            "opdateret": now.isoformat(),
            "afkoeling_nu_k": self.district_heating.cooling_delta_k,
            "afkoeling_status": self.district_heating.cooling_status,
            "dag": self._daily_summary.as_dict() if self._daily_summary else None,
            "maaned": self._monthly_summary.as_dict() if self._monthly_summary else None,
            "forrige_maaned": self._previous_month_summary.as_dict() if self._previous_month_summary else None,
        }

    async def _query_period_summary(
        self,
        *,
        label: str,
        start: datetime,
        end: datetime,
        period: str,
        price_per_kwh: float | None,
    ) -> PeriodSummary:
        """Query HA recorder statistics for a period, falling back cleanly if unavailable."""
        energy_eid = self.get_config(CONF_DH_ENERGY_ENTITY)
        volume_eid = self.get_config(CONF_DH_VOLUME_ENTITY)
        hw_eid = self.get_config(CONF_DH_HOT_WATER_ENERGY_ENTITY)
        supply_eid = self.get_config(CONF_DH_SUPPLY_TEMP_ENTITY)
        return_eid = self.get_config(CONF_DH_RETURN_TEMP_ENTITY)
        outdoor_eid = self.get_config(CONF_OUTDOOR_TEMP_ENTITY)

        stat_ids = [
            eid for eid in (energy_eid, volume_eid, hw_eid, supply_eid, return_eid, outdoor_eid) if eid
        ]

        stats: dict[str, list[dict[str, Any]]] = {}
        if stat_ids and self.hass.services.has_service("recorder", "get_statistics"):
            try:
                response = await self.hass.services.async_call(
                    "recorder",
                    "get_statistics",
                    {
                        "start_time": start.isoformat(),
                        "end_time": end.isoformat(),
                        "period": period,
                        "types": ["mean", "change"],
                        "statistic_ids": stat_ids,
                    },
                    blocking=True,
                    return_response=True,
                )
                if isinstance(response, dict) and isinstance(response.get("statistics"), dict):
                    stats = response["statistics"]
            except Exception:
                _LOGGER.debug("Recorder-statistik ikke tilgængelig for periode %s", label, exc_info=True)

        def _sum_change(eid: str | None) -> float | None:
            if not eid or eid not in stats:
                return None
            vals = [row["change"] for row in stats[eid] if isinstance(row.get("change"), (int, float))]
            return sum(vals) if vals else None

        def _avg_mean(eid: str | None) -> float | None:
            if not eid or eid not in stats:
                return None
            vals = [row["mean"] for row in stats[eid] if isinstance(row.get("mean"), (int, float))]
            return (sum(vals) / len(vals)) if vals else None

        return build_period_summary(
            label=label,
            start=start,
            end=end,
            energy_kwh=_sum_change(energy_eid),
            volume_m3=_sum_change(volume_eid),
            hot_water_kwh=_sum_change(hw_eid),
            avg_supply_temp_c=_avg_mean(supply_eid),
            avg_return_temp_c=_avg_mean(return_eid),
            avg_outdoor_temp_c=_avg_mean(outdoor_eid),
            price_per_kwh=price_per_kwh,
        )
