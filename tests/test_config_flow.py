"""Tests for Billigste Varmekilde Config Flow and Options Flow."""

from __future__ import annotations

from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.billigste_varmekilde.const import (
    CONF_CONTROL_MODE,
    CONF_COP_MINUS7,
    CONF_COP_PLUS2,
    CONF_COP_PLUS7,
    CONF_COP_PLUS12,
    CONF_DH_MIN_COOLING_K,
    CONF_ELECTRICITY_PRICE_ENTITY,
    CONF_OUTDOOR_TEMP_ENTITY,
    CONF_PRICE_MARGIN,
    CONF_PRIMARY_FIXED_PRICE,
    CONF_PRIMARY_SOURCE_TYPE,
    DOMAIN,
    MODE_AUTOMATIC,
    MODE_RECOMMENDATION,
    SOURCE_DISTRICT_HEATING,
    SOURCE_GAS,
)


async def test_full_config_flow_and_single_instance(hass: HomeAssistant) -> None:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"

    # Step 1: sources
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_PRIMARY_SOURCE_TYPE: SOURCE_DISTRICT_HEATING,
            CONF_PRIMARY_FIXED_PRICE: 0.62,
            CONF_ELECTRICITY_PRICE_ENTITY: "sensor.el_price",
            CONF_OUTDOOR_TEMP_ENTITY: "sensor.outdoor_temp",
        },
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "cop"

    # Step 2: COP & hysteresis
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_COP_MINUS7: 2.5,
            CONF_COP_PLUS2: 3.1,
            CONF_COP_PLUS7: 3.8,
            CONF_COP_PLUS12: 4.5,
            CONF_PRICE_MARGIN: 12,
        },
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "control"

    # Step 3: control mode
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_CONTROL_MODE: MODE_RECOMMENDATION,
        },
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "district_heating"

    # Step 4: district heating (optional)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_DH_MIN_COOLING_K: 26.0,
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Billigste Varmekilde"
    assert result["data"][CONF_PRIMARY_FIXED_PRICE] == 0.62
    assert result["data"][CONF_COP_PLUS7] == 3.8
    assert result["data"][CONF_DH_MIN_COOLING_K] == 26.0

    # Second instance must abort
    result2 = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result2["type"] is FlowResultType.ABORT
    assert result2["reason"] == "single_instance_allowed"


async def test_options_flow_sections(hass: HomeAssistant) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Billigste Varmekilde",
        data={
            CONF_PRIMARY_SOURCE_TYPE: SOURCE_DISTRICT_HEATING,
            CONF_PRIMARY_FIXED_PRICE: 0.60,
            CONF_ELECTRICITY_PRICE_ENTITY: "sensor.el_price",
            CONF_OUTDOOR_TEMP_ENTITY: "sensor.outdoor_temp",
            CONF_CONTROL_MODE: MODE_RECOMMENDATION,
        },
    )
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    # Open options menu -> sources
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.MENU
    assert result["step_id"] == "init"

    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "sources"}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "sources"

    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            CONF_PRIMARY_SOURCE_TYPE: SOURCE_GAS,
            CONF_PRIMARY_FIXED_PRICE: 0.95,
            CONF_ELECTRICITY_PRICE_ENTITY: "sensor.el_price",
            CONF_OUTDOOR_TEMP_ENTITY: "sensor.outdoor_temp",
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options[CONF_PRIMARY_SOURCE_TYPE] == SOURCE_GAS
    assert entry.options[CONF_PRIMARY_FIXED_PRICE] == 0.95

    # Open options menu -> control
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "control"}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {CONF_CONTROL_MODE: MODE_AUTOMATIC},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options[CONF_CONTROL_MODE] == MODE_AUTOMATIC
