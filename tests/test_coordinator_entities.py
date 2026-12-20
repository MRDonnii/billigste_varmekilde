"""Integration tests for coordinator, entities, services, and automatic control."""

from __future__ import annotations

from homeassistant.core import Context, HomeAssistant, ServiceCall, SupportsResponse
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.billigste_varmekilde.const import (
    CONF_CONTROL_MODE,
    CONF_DH_ENERGY_ENTITY,
    CONF_DH_MIN_COOLING_K,
    CONF_DH_RETURN_TEMP_ENTITY,
    CONF_DH_SUPPLY_TEMP_ENTITY,
    CONF_DH_VOLUME_ENTITY,
    CONF_ELECTRICITY_PRICE_ENTITY,
    CONF_HEAT_PUMP_ENTITIES,
    CONF_MIN_OFF_DELAY_MINUTES,
    CONF_MIN_ON_DELAY_MINUTES,
    CONF_OUTDOOR_TEMP_ENTITY,
    CONF_PRICE_MARGIN,
    CONF_PRIMARY_FIXED_PRICE,
    CONF_PRIMARY_PRICE_ENTITY,
    CONF_PRIMARY_SOURCE_TYPE,
    CONF_ROOM_THERMOSTAT_ENTITIES,
    DOMAIN,
    MODE_AUTOMATIC,
    MODE_RECOMMENDATION,
    SERVICE_CLEAR_PAUSE,
    SERVICE_EVALUATE_NOW,
    SERVICE_GENERATE_REPORT,
    SOURCE_DISTRICT_HEATING,
    SOURCE_HEAT_PUMP,
)


async def _setup_entry(hass: HomeAssistant, data: dict) -> MockConfigEntry:
    entry = MockConfigEntry(domain=DOMAIN, title="Billigste Varmekilde", data=data)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def test_entities_recommendation_mode_and_district_heating(hass: HomeAssistant) -> None:
    hass.states.async_set("sensor.el_price", "1.48")
    hass.states.async_set("sensor.outdoor_temp", "7.0")
    hass.states.async_set("sensor.dh_price", "0.60")
    hass.states.async_set("sensor.dh_supply", "66.0")
    hass.states.async_set("sensor.dh_return", "38.0")

    entry = await _setup_entry(
        hass,
        {
            CONF_PRIMARY_SOURCE_TYPE: SOURCE_DISTRICT_HEATING,
            CONF_PRIMARY_PRICE_ENTITY: "sensor.dh_price",
            CONF_PRIMARY_FIXED_PRICE: 0.60,
            CONF_ELECTRICITY_PRICE_ENTITY: "sensor.el_price",
            CONF_OUTDOOR_TEMP_ENTITY: "sensor.outdoor_temp",
            CONF_PRICE_MARGIN: 10.0,
            CONF_CONTROL_MODE: MODE_RECOMMENDATION,
            CONF_DH_SUPPLY_TEMP_ENTITY: "sensor.dh_supply",
            CONF_DH_RETURN_TEMP_ENTITY: "sensor.dh_return",
            CONF_DH_MIN_COOLING_K: 25.0,
        },
    )

    assert hass.states.get("sensor.billigste_varmekilde").state == SOURCE_HEAT_PUMP
    assert hass.states.get("sensor.billigste_varmekilde_aktuel_cop").state == "3.7"
    assert hass.states.get("sensor.billigste_varmekilde_varmepumpe_pris").state == "0.4"
    assert hass.states.get("sensor.billigste_varmekilde_fjernvarme_pris").state == "0.6"
    assert hass.states.get("sensor.billigste_varmekilde_besparelse_kr_kwh").state == "0.2"
    assert hass.states.get("sensor.billigste_varmekilde_besparelse_procent").state == "33.3"
    assert hass.states.get("binary_sensor.billigste_varmekilde_varmepumpe_billigst").state == "on"

    # District heating cooling Delta-T = 66 - 38 = 28 K >= 25 K -> good
    assert hass.states.get("sensor.billigste_varmekilde_fjernvarme_afkoling").state == "28.0"
    assert hass.states.get("binary_sensor.billigste_varmekilde_god_afkoling").state == "on"
    assert hass.states.get("sensor.billigste_varmekilde_fjernvarme_rapport").state == "god"

    # Live state change: electricity becomes expensive -> primary becomes cheapest
    hass.states.async_set("sensor.el_price", "3.70")
    await hass.async_block_till_done()
    assert hass.states.get("sensor.billigste_varmekilde").state == SOURCE_DISTRICT_HEATING
    assert hass.states.get("binary_sensor.billigste_varmekilde_varmepumpe_billigst").state == "off"

    # Number entities adjust runtime values
    await hass.services.async_call(
        "number",
        "set_value",
        {"entity_id": "number.billigste_varmekilde_pris_margin", "value": 15},
        blocking=True,
    )
    assert hass.states.get("number.billigste_varmekilde_pris_margin").state == "15.0"

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()


async def test_automatic_control_and_manual_override_service(hass: HomeAssistant) -> None:
    climate_calls: list[tuple[str, dict]] = []

    async def _fake_set_temp(call: ServiceCall) -> None:
        climate_calls.append(("set_temperature", dict(call.data)))
        hass.states.async_set(
            call.data["entity_id"],
            call.data.get("hvac_mode", "heat"),
            {"temperature": call.data["temperature"]},
        )

    async def _fake_turn_off(call: ServiceCall) -> None:
        climate_calls.append(("turn_off", dict(call.data)))
        hass.states.async_set(call.data["entity_id"], "off", {"temperature": 21.0})

    hass.services.async_register("climate", "set_temperature", _fake_set_temp)
    hass.services.async_register("climate", "turn_off", _fake_turn_off)

    hass.states.async_set("sensor.el_price", "1.11")
    hass.states.async_set("sensor.outdoor_temp", "7.0")
    hass.states.async_set("climate.hp_demo", "off", {"temperature": 20.0})
    hass.states.async_set("climate.room_demo", "heat", {"temperature": 21.0, "current_temperature": 20.5})

    await _setup_entry(
        hass,
        {
            CONF_PRIMARY_SOURCE_TYPE: SOURCE_DISTRICT_HEATING,
            CONF_PRIMARY_FIXED_PRICE: 0.60,
            CONF_ELECTRICITY_PRICE_ENTITY: "sensor.el_price",
            CONF_OUTDOOR_TEMP_ENTITY: "sensor.outdoor_temp",
            CONF_CONTROL_MODE: MODE_AUTOMATIC,
            CONF_HEAT_PUMP_ENTITIES: ["climate.hp_demo"],
            CONF_ROOM_THERMOSTAT_ENTITIES: ["climate.room_demo"],
            CONF_MIN_ON_DELAY_MINUTES: 0,
            CONF_MIN_OFF_DELAY_MINUTES: 0,
        },
    )

    assert hass.states.get("switch.billigste_varmekilde_auto_skift").state == "on"

    # Trigger evaluation -> turns on climate.hp_demo to 21.5 °C
    await hass.services.async_call(DOMAIN, SERVICE_EVALUATE_NOW, {}, blocking=True)
    await hass.async_block_till_done()
    assert any(name == "set_temperature" and data["temperature"] == 21.5 for name, data in climate_calls)

    # Simulate manual user change on climate.hp_demo -> triggers manual pause
    hass.states.async_set(
        "climate.hp_demo",
        "off",
        {"temperature": 20.0},
        context=Context(user_id="test_user_id"),
    )
    await hass.async_block_till_done()

    # Clear pause via service
    res = await hass.services.async_call(
        DOMAIN,
        SERVICE_CLEAR_PAUSE,
        {"entity_id": "climate.hp_demo"},
        blocking=True,
        return_response=True,
    )
    assert res == {"ryddede_pauser": ["climate.hp_demo"]}


async def test_generate_report_service_with_recorder_mock(hass: HomeAssistant) -> None:
    async def _fake_get_stats(call: ServiceCall) -> dict:
        return {
            "statistics": {
                "sensor.dh_energy": [{"change": 350.0}],
                "sensor.dh_volume": [{"change": 10.0}],
                "sensor.dh_supply": [{"mean": 65.0}],
                "sensor.dh_return": [{"mean": 35.0}],
                "sensor.outdoor_temp": [{"mean": 4.0}],
            }
        }

    hass.services.async_register(
        "recorder",
        "get_statistics",
        _fake_get_stats,
        supports_response=SupportsResponse.ONLY,
    )

    hass.states.async_set("sensor.el_price", "2.00")
    hass.states.async_set("sensor.outdoor_temp", "4.0")
    hass.states.async_set("sensor.dh_supply", "65.0")
    hass.states.async_set("sensor.dh_return", "35.0")

    await _setup_entry(
        hass,
        {
            CONF_PRIMARY_SOURCE_TYPE: SOURCE_DISTRICT_HEATING,
            CONF_PRIMARY_FIXED_PRICE: 0.60,
            CONF_ELECTRICITY_PRICE_ENTITY: "sensor.el_price",
            CONF_OUTDOOR_TEMP_ENTITY: "sensor.outdoor_temp",
            CONF_DH_SUPPLY_TEMP_ENTITY: "sensor.dh_supply",
            CONF_DH_RETURN_TEMP_ENTITY: "sensor.dh_return",
            CONF_DH_ENERGY_ENTITY: "sensor.dh_energy",
            CONF_DH_VOLUME_ENTITY: "sensor.dh_volume",
        },
    )

    report = await hass.services.async_call(
        DOMAIN,
        SERVICE_GENERATE_REPORT,
        {},
        blocking=True,
        return_response=True,
    )
    assert report["konfigureret"] is True
    assert report["afkoeling_nu_k"] == 30.0
    assert report["maaned"]["energi_kwh"] == 350.0
    assert report["maaned"]["vaegtet_afkoeling_k"] == 30.1
