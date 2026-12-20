"""Config flow and Options flow for Billigste Varmekilde."""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.core import callback
from homeassistant.helpers import selector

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
    CONTROL_MODES,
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
    DOMAIN,
    NAME,
    PRICE_RESOLUTIONS,
    PRIMARY_SOURCE_TYPES,
)


def _opt_entity(
    key: str,
    defaults: dict[str, Any],
    domain: str | list[str] | None = None,
    multiple: bool = False,
) -> tuple[Any, Any]:
    """Build an optional entity selector field preserving existing defaults cleanly."""
    cur = defaults.get(key)
    sel_cfg: dict[str, Any] = {"multiple": multiple}
    if domain is not None:
        sel_cfg["domain"] = domain
    if cur:
        return (
            vol.Optional(key, description={"suggested_value": cur}),
            selector.EntitySelector(selector.EntitySelectorConfig(**sel_cfg)),
        )
    return (
        vol.Optional(key),
        selector.EntitySelector(selector.EntitySelectorConfig(**sel_cfg)),
    )


def _sources_schema(defaults: dict[str, Any]) -> vol.Schema:
    """Step 1: Primary heat source, electricity price, and outdoor temperature."""
    fields: dict[Any, Any] = {
        vol.Required(
            CONF_PRIMARY_SOURCE_TYPE,
            default=defaults.get(CONF_PRIMARY_SOURCE_TYPE, DEFAULT_PRIMARY_SOURCE_TYPE),
        ): selector.SelectSelector(
            selector.SelectSelectorConfig(
                options=list(PRIMARY_SOURCE_TYPES),
                translation_key="primary_source_type",
                mode=selector.SelectSelectorMode.DROPDOWN,
            )
        ),
        vol.Required(
            CONF_PRIMARY_FIXED_PRICE,
            default=float(defaults.get(CONF_PRIMARY_FIXED_PRICE, DEFAULT_PRIMARY_FIXED_PRICE)),
        ): selector.NumberSelector(
            selector.NumberSelectorConfig(min=0.0, max=5.0, step=0.01, unit_of_measurement="kr/kWh", mode="box")
        ),
    }

    for key, dom in (
        (CONF_PRIMARY_PRICE_ENTITY, "sensor"),
        (CONF_ELECTRICITY_PRICE_ENTITY, "sensor"),
        (CONF_TOMORROW_PRICE_ENTITY, ["binary_sensor", "sensor"]),
        (CONF_OUTDOOR_TEMP_ENTITY, "sensor"),
        (CONF_OUTDOOR_TEMP_BACKUP_ENTITY, "sensor"),
    ):
        if key in (CONF_ELECTRICITY_PRICE_ENTITY, CONF_OUTDOOR_TEMP_ENTITY):
            cur = defaults.get(key)
            k = vol.Required(key, default=cur) if cur else vol.Required(key)
            fields[k] = selector.EntitySelector(selector.EntitySelectorConfig(domain=dom))
        else:
            k, sel = _opt_entity(key, defaults, domain=dom)
            fields[k] = sel

    fields[
        vol.Required(
            CONF_PRICE_RESOLUTION,
            default=defaults.get(CONF_PRICE_RESOLUTION, DEFAULT_PRICE_RESOLUTION),
        )
    ] = selector.SelectSelector(
        selector.SelectSelectorConfig(
            options=list(PRICE_RESOLUTIONS),
            translation_key="price_resolution",
            mode=selector.SelectSelectorMode.DROPDOWN,
        )
    )
    return vol.Schema(fields)


def _cop_schema(defaults: dict[str, Any]) -> vol.Schema:
    """Step 2: 4-point COP curve, price margin, time hysteresis, and house sizing."""
    return vol.Schema(
        {
            vol.Required(
                CONF_COP_MINUS7, default=float(defaults.get(CONF_COP_MINUS7, DEFAULT_COP_MINUS7))
            ): selector.NumberSelector(selector.NumberSelectorConfig(min=1.5, max=7.0, step=0.1, mode="box")),
            vol.Required(
                CONF_COP_PLUS2, default=float(defaults.get(CONF_COP_PLUS2, DEFAULT_COP_PLUS2))
            ): selector.NumberSelector(selector.NumberSelectorConfig(min=1.5, max=7.0, step=0.1, mode="box")),
            vol.Required(
                CONF_COP_PLUS7, default=float(defaults.get(CONF_COP_PLUS7, DEFAULT_COP_PLUS7))
            ): selector.NumberSelector(selector.NumberSelectorConfig(min=1.5, max=7.0, step=0.1, mode="box")),
            vol.Required(
                CONF_COP_PLUS12, default=float(defaults.get(CONF_COP_PLUS12, DEFAULT_COP_PLUS12))
            ): selector.NumberSelector(selector.NumberSelectorConfig(min=1.5, max=7.0, step=0.1, mode="box")),
            vol.Required(
                CONF_PRICE_MARGIN, default=float(defaults.get(CONF_PRICE_MARGIN, DEFAULT_PRICE_MARGIN))
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(min=0, max=30, step=1, unit_of_measurement="%", mode="slider")
            ),
            vol.Required(
                CONF_MIN_ON_DELAY_MINUTES,
                default=int(defaults.get(CONF_MIN_ON_DELAY_MINUTES, DEFAULT_MIN_ON_DELAY_MINUTES)),
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(min=0, max=120, step=1, unit_of_measurement="min", mode="box")
            ),
            vol.Required(
                CONF_MIN_OFF_DELAY_MINUTES,
                default=int(defaults.get(CONF_MIN_OFF_DELAY_MINUTES, DEFAULT_MIN_OFF_DELAY_MINUTES)),
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(min=0, max=120, step=1, unit_of_measurement="min", mode="box")
            ),
            vol.Required(
                CONF_HEAT_LOSS_W_PER_K,
                default=float(defaults.get(CONF_HEAT_LOSS_W_PER_K, DEFAULT_HEAT_LOSS_W_PER_K)),
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(min=50, max=1000, step=10, unit_of_measurement="W/K", mode="box")
            ),
            vol.Required(
                CONF_HEAT_PUMP_CAPACITY_KW,
                default=float(defaults.get(CONF_HEAT_PUMP_CAPACITY_KW, DEFAULT_HEAT_PUMP_CAPACITY_KW)),
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(min=0.5, max=20.0, step=0.1, unit_of_measurement="kW", mode="box")
            ),
            vol.Required(
                CONF_PREHEAT_HOURS,
                default=float(defaults.get(CONF_PREHEAT_HOURS, DEFAULT_PREHEAT_HOURS)),
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(min=0.5, max=6.0, step=0.5, unit_of_measurement="h", mode="box")
            ),
            vol.Required(
                CONF_PREHEAT_HORIZON_HOURS,
                default=int(defaults.get(CONF_PREHEAT_HORIZON_HOURS, DEFAULT_PREHEAT_HORIZON_HOURS)),
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(min=4, max=36, step=1, unit_of_measurement="h", mode="box")
            ),
            vol.Required(
                CONF_PREHEAT_MAX_OUTDOOR_TEMP,
                default=float(defaults.get(CONF_PREHEAT_MAX_OUTDOOR_TEMP, DEFAULT_PREHEAT_MAX_OUTDOOR_TEMP)),
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(min=0.0, max=25.0, step=0.5, unit_of_measurement="°C", mode="box")
            ),
        }
    )


def _control_schema(defaults: dict[str, Any]) -> vol.Schema:
    """Step 3: Recommendation vs. automatic control, heat pump units, and safety limits."""
    fields: dict[Any, Any] = {
        vol.Required(
            CONF_CONTROL_MODE,
            default=defaults.get(CONF_CONTROL_MODE, DEFAULT_CONTROL_MODE),
        ): selector.SelectSelector(
            selector.SelectSelectorConfig(
                options=list(CONTROL_MODES),
                translation_key="control_mode",
                mode=selector.SelectSelectorMode.DROPDOWN,
            )
        ),
    }

    for key, dom, multi in (
        (CONF_HEAT_PUMP_ENTITIES, "climate", True),
        (CONF_ROOM_THERMOSTAT_ENTITIES, "climate", True),
        (CONF_DOOR_WINDOW_ENTITIES, "binary_sensor", True),
        (CONF_VACATION_ENTITY, ["input_select", "input_boolean", "binary_sensor", "switch"], False),
    ):
        k, sel = _opt_entity(key, defaults, domain=dom, multiple=multi)
        fields[k] = sel

    fields.update(
        {
            vol.Optional(
                CONF_VACATION_STATE,
                default=str(defaults.get(CONF_VACATION_STATE, DEFAULT_VACATION_STATE)),
            ): selector.TextSelector(),
            vol.Required(
                CONF_LEAD_KELVIN, default=float(defaults.get(CONF_LEAD_KELVIN, DEFAULT_LEAD_KELVIN))
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(min=0.0, max=2.0, step=0.5, unit_of_measurement="K", mode="box")
            ),
            vol.Required(
                CONF_PREHEAT_KELVIN, default=float(defaults.get(CONF_PREHEAT_KELVIN, DEFAULT_PREHEAT_KELVIN))
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(min=0.0, max=2.0, step=0.5, unit_of_measurement="K", mode="box")
            ),
            vol.Required(
                CONF_DEFAULT_TARGET_TEMP,
                default=float(defaults.get(CONF_DEFAULT_TARGET_TEMP, DEFAULT_DEFAULT_TARGET_TEMP)),
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(min=15.0, max=25.0, step=0.5, unit_of_measurement="°C", mode="box")
            ),
            vol.Required(
                CONF_MAX_TARGET_TEMP,
                default=float(defaults.get(CONF_MAX_TARGET_TEMP, DEFAULT_MAX_TARGET_TEMP)),
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(min=18.0, max=30.0, step=0.5, unit_of_measurement="°C", mode="box")
            ),
            vol.Required(
                CONF_MANUAL_PAUSE_MINUTES,
                default=int(defaults.get(CONF_MANUAL_PAUSE_MINUTES, DEFAULT_MANUAL_PAUSE_MINUTES)),
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(min=15, max=720, step=15, unit_of_measurement="min", mode="box")
            ),
        }
    )
    return vol.Schema(fields)


def _district_heating_schema(defaults: dict[str, Any]) -> vol.Schema:
    """Step 4: Optional district heating efficiency and reporting sensors."""
    fields: dict[Any, Any] = {}
    for key in (
        CONF_DH_SUPPLY_TEMP_ENTITY,
        CONF_DH_RETURN_TEMP_ENTITY,
        CONF_DH_ENERGY_ENTITY,
        CONF_DH_VOLUME_ENTITY,
        CONF_DH_HOT_WATER_ENERGY_ENTITY,
    ):
        k, sel = _opt_entity(key, defaults, domain="sensor")
        fields[k] = sel

    fields[
        vol.Required(
            CONF_DH_MIN_COOLING_K,
            default=float(defaults.get(CONF_DH_MIN_COOLING_K, DEFAULT_DH_MIN_COOLING_K)),
        )
    ] = selector.NumberSelector(
        selector.NumberSelectorConfig(min=5.0, max=50.0, step=1.0, unit_of_measurement="K", mode="box")
    )
    return vol.Schema(fields)


class BilligsteVarmekildeConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a multi-step config flow for Billigste Varmekilde."""

    VERSION = 1

    def __init__(self) -> None:
        self._data: dict[str, Any] = {}

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Step 1: Sources and price/temperature sensors."""
        if self._async_current_entries():
            return self.async_abort(reason="single_instance_allowed")

        if user_input is not None:
            self._data.update(user_input)
            return await self.async_step_cop()

        return self.async_show_form(step_id="user", data_schema=_sources_schema(self._data))

    async def async_step_cop(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Step 2: COP curve and hysteresis settings."""
        if user_input is not None:
            self._data.update(user_input)
            return await self.async_step_control()

        return self.async_show_form(step_id="cop", data_schema=_cop_schema(self._data))

    async def async_step_control(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Step 3: Control mode, heat pumps, and safety limits."""
        if user_input is not None:
            self._data.update(user_input)
            return await self.async_step_district_heating()

        return self.async_show_form(step_id="control", data_schema=_control_schema(self._data))

    async def async_step_district_heating(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Step 4: Optional district heating sensors."""
        if user_input is not None:
            self._data.update(user_input)
            return self.async_create_entry(title=NAME, data=self._data)

        return self.async_show_form(
            step_id="district_heating",
            data_schema=_district_heating_schema(self._data),
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> BilligsteVarmekildeOptionsFlow:
        """Return the options flow handler."""
        return BilligsteVarmekildeOptionsFlow(config_entry)


class BilligsteVarmekildeOptionsFlow(OptionsFlow):
    """Handle options flow with menu sections."""

    def __init__(self, config_entry: ConfigEntry) -> None:
        self._entry = config_entry

    def _current(self) -> dict[str, Any]:
        return {**self._entry.data, **self._entry.options}

    def _save_section(self, updated: dict[str, Any], optional_keys: tuple[str, ...] = ()) -> ConfigFlowResult:
        merged = dict(self._entry.options)
        for key in optional_keys:
            if key not in updated:
                merged[key] = None
        merged.update(updated)
        return self.async_create_entry(title="", data=merged)

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Show options menu."""
        return self.async_show_menu(
            step_id="init",
            menu_options=["sources", "cop", "control", "district_heating"],
        )

    async def async_step_sources(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Edit primary source, electricity price, and outdoor sensors."""
        if user_input is not None:
            return self._save_section(
                user_input,
                optional_keys=(
                    CONF_PRIMARY_PRICE_ENTITY,
                    CONF_TOMORROW_PRICE_ENTITY,
                    CONF_OUTDOOR_TEMP_BACKUP_ENTITY,
                ),
            )
        return self.async_show_form(step_id="sources", data_schema=_sources_schema(self._current()))

    async def async_step_cop(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Edit COP curve and hysteresis settings."""
        if user_input is not None:
            return self._save_section(user_input)
        return self.async_show_form(step_id="cop", data_schema=_cop_schema(self._current()))

    async def async_step_control(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Edit control mode, heat pumps, and safety limits."""
        if user_input is not None:
            return self._save_section(
                user_input,
                optional_keys=(
                    CONF_HEAT_PUMP_ENTITIES,
                    CONF_ROOM_THERMOSTAT_ENTITIES,
                    CONF_DOOR_WINDOW_ENTITIES,
                    CONF_VACATION_ENTITY,
                ),
            )
        return self.async_show_form(step_id="control", data_schema=_control_schema(self._current()))

    async def async_step_district_heating(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Edit optional district heating sensors."""
        if user_input is not None:
            return self._save_section(
                user_input,
                optional_keys=(
                    CONF_DH_SUPPLY_TEMP_ENTITY,
                    CONF_DH_RETURN_TEMP_ENTITY,
                    CONF_DH_ENERGY_ENTITY,
                    CONF_DH_VOLUME_ENTITY,
                    CONF_DH_HOT_WATER_ENERGY_ENTITY,
                ),
            )
        return self.async_show_form(
            step_id="district_heating",
            data_schema=_district_heating_schema(self._current()),
        )
