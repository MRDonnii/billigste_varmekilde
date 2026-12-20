"""Sensor entities for Billigste Varmekilde."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import PERCENTAGE, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from .const import DOMAIN, SOURCE_HEAT_PUMP, SOURCE_UNKNOWN
from .coordinator import BilligsteVarmekildeCoordinator
from .entity import BilligsteVarmekildeEntity

TEMP_DELTA_CLASS = getattr(SensorDeviceClass, "TEMPERATURE_DELTA", None)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Billigste Varmekilde sensors."""
    coordinator: BilligsteVarmekildeCoordinator = hass.data[DOMAIN][entry.entry_id]
    entities: list[SensorEntity] = [
        CheapestSourceSensor(coordinator),
        HeatPumpPriceSensor(coordinator),
        PrimaryHeatPriceSensor(coordinator),
        CurrentCopSensor(coordinator),
        SavingsPercentSensor(coordinator),
        SavingsPerKwhSensor(coordinator),
        SavingsPerHourSensor(coordinator),
        CheapestWindowSensor(coordinator),
        DistrictHeatingCoolingSensor(coordinator),
        DistrictHeatingReportSensor(coordinator),
    ]
    async_add_entities(entities)


class CheapestSourceSensor(BilligsteVarmekildeEntity, SensorEntity):
    """Primary sensor showing the currently cheapest heat source."""

    def __init__(self, coordinator: BilligsteVarmekildeCoordinator) -> None:
        super().__init__(coordinator, "billigste_varmekilde", "sensor")

    @property
    def native_value(self) -> str:
        return self.coordinator.economy.cheapest_source

    @property
    def icon(self) -> str:
        val = self.coordinator.economy.cheapest_source
        if val == SOURCE_HEAT_PUMP:
            return "mdi:heat-pump"
        if val == SOURCE_UNKNOWN:
            return "mdi:help-circle-outline"
        return "mdi:radiator"

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        eco = self.coordinator.economy
        now = dt_util.now()
        return {
            "varmepumpe_kr_kwh": eco.heat_pump_price,
            "primaer_kr_kwh": eco.primary_price,
            "primaer_kilde": self.coordinator.primary_source_type,
            "forskel_kr_kwh": eco.savings_kr_kwh,
            "besparelse_procent": eco.savings_percent,
            "elpris_hvor_lige": eco.break_even_el_price,
            "varmepumpe_foretrukket": eco.heat_pump_preferred,
            "forvarmning_aktiv": eco.preheat_active,
            "driftstilstand": self.coordinator.control_mode,
            "auto_skift": self.coordinator.auto_enabled,
            "styrede_enheder": sorted(self.coordinator.controller.managed_units),
            "pausede_enheder": self.coordinator.controller.active_pauses(now),
        }


class HeatPumpPriceSensor(BilligsteVarmekildeEntity, SensorEntity):
    """Effective heat pump heating price in kr/kWh heat delivered."""

    _attr_icon = "mdi:heat-pump"
    _attr_native_unit_of_measurement = "kr/kWh"
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 3

    def __init__(self, coordinator: BilligsteVarmekildeCoordinator) -> None:
        super().__init__(coordinator, "varmepumpe_pris", "sensor")

    @property
    def native_value(self) -> float | None:
        return self.coordinator.economy.heat_pump_price

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        eco = self.coordinator.economy
        return {
            "elpris_kr_kwh": eco.electricity_price,
            "cop": eco.cop,
            "udetemperatur_c": eco.outdoor_temp,
        }


class PrimaryHeatPriceSensor(BilligsteVarmekildeEntity, SensorEntity):
    """Effective price for primary heat source (district heating/gas/oil) in kr/kWh."""

    _attr_icon = "mdi:radiator"
    _attr_native_unit_of_measurement = "kr/kWh"
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 3

    def __init__(self, coordinator: BilligsteVarmekildeCoordinator) -> None:
        super().__init__(coordinator, "fjernvarme_pris", "sensor")

    @property
    def native_value(self) -> float | None:
        return self.coordinator.economy.primary_price

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {
            "kilde_type": self.coordinator.primary_source_type,
            "fast_fallback_kr_kwh": self.coordinator.fixed_primary_price,
        }


class CurrentCopSensor(BilligsteVarmekildeEntity, SensorEntity):
    """Current heat pump COP evaluated from the configured 4-point curve."""

    _attr_icon = "mdi:heat-pump-outline"
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 2

    def __init__(self, coordinator: BilligsteVarmekildeCoordinator) -> None:
        super().__init__(coordinator, "aktuel_cop", "sensor")

    @property
    def native_value(self) -> float | None:
        return self.coordinator.economy.cop

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        eco = self.coordinator.economy
        return {
            "udetemperatur_c": eco.outdoor_temp,
            "udetemperatur_kilde": eco.outdoor_source,
            "kurve": self.coordinator.cop_curve.as_summary(),
        }


class SavingsPercentSensor(BilligsteVarmekildeEntity, SensorEntity):
    """Percentage savings of heat pump compared to primary heat source."""

    _attr_icon = "mdi:percent-outline"
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 1

    def __init__(self, coordinator: BilligsteVarmekildeCoordinator) -> None:
        super().__init__(coordinator, "besparelse_procent", "sensor")

    @property
    def native_value(self) -> float | None:
        return self.coordinator.economy.savings_percent

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        eco = self.coordinator.economy
        return {
            "besparelse_ved_billigste_procent": eco.cheapest_savings_percent,
            "billigste_kilde": eco.cheapest_source,
        }


class SavingsPerKwhSensor(BilligsteVarmekildeEntity, SensorEntity):
    """Price difference in kr/kWh (positive means heat pump is cheaper)."""

    _attr_icon = "mdi:cash-multiple"
    _attr_native_unit_of_measurement = "kr/kWh"
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 3

    def __init__(self, coordinator: BilligsteVarmekildeCoordinator) -> None:
        super().__init__(coordinator, "besparelse_kr_kwh", "sensor")

    @property
    def native_value(self) -> float | None:
        return self.coordinator.economy.savings_kr_kwh

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        eco = self.coordinator.economy
        return {
            "varmepumpe_kr_kwh": eco.heat_pump_price,
            "primaer_kr_kwh": eco.primary_price,
        }


class SavingsPerHourSensor(BilligsteVarmekildeEntity, SensorEntity):
    """Estimated hourly savings in kr/h based on house heat loss and heat pump capacity."""

    _attr_icon = "mdi:piggy-bank-outline"
    _attr_native_unit_of_measurement = "kr/h"
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 2

    def __init__(self, coordinator: BilligsteVarmekildeCoordinator) -> None:
        super().__init__(coordinator, "besparelse_pr_time", "sensor")

    @property
    def native_value(self) -> float | None:
        return self.coordinator.economy.savings_per_hour

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        eco = self.coordinator.economy
        return {
            "varmebehov_kw": eco.estimated_heat_demand_kw,
            "ved_at_vaelge": eco.cheapest_source,
        }


class CheapestWindowSensor(BilligsteVarmekildeEntity, SensorEntity):
    """Timestamp for the start of the cheapest contiguous preheat window."""

    _attr_icon = "mdi:clock-star-four-points-outline"
    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(self, coordinator: BilligsteVarmekildeCoordinator) -> None:
        super().__init__(coordinator, "billigste_vindue", "sensor")

    @property
    def native_value(self) -> datetime | None:
        win = self.coordinator.economy.preheat_window
        return win.start if win is not None else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        win = self.coordinator.economy.preheat_window
        if win is None:
            return {"vindue": None}
        return {"vindue": win.as_dict()}


class DistrictHeatingCoolingSensor(BilligsteVarmekildeEntity, SensorEntity):
    """District heating cooling Delta-T = supply - return in Kelvin."""

    _attr_icon = "mdi:thermometer-chevron-down"
    _attr_device_class = TEMP_DELTA_CLASS
    _attr_native_unit_of_measurement = UnitOfTemperature.KELVIN
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 1

    def __init__(self, coordinator: BilligsteVarmekildeCoordinator) -> None:
        super().__init__(coordinator, "fjernvarme_afkoling", "sensor")

    @property
    def available(self) -> bool:
        return self.coordinator.district_heating.configured

    @property
    def native_value(self) -> float | None:
        return self.coordinator.district_heating.cooling_delta_k

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        dh = self.coordinator.district_heating
        return {
            "fremloeb_c": dh.supply_temp,
            "retur_c": dh.return_temp,
            "min_god_afkoeling_k": dh.min_cooling_k,
            "status": dh.cooling_status,
        }


class DistrictHeatingReportSensor(BilligsteVarmekildeEntity, SensorEntity):
    """Periodic district heating status with daily and monthly summaries."""

    _attr_icon = "mdi:file-chart-outline"

    def __init__(self, coordinator: BilligsteVarmekildeCoordinator) -> None:
        super().__init__(coordinator, "fjernvarme_rapport", "sensor")

    @property
    def native_value(self) -> str:
        return self.coordinator.district_heating.report_status

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        dh = self.coordinator.district_heating
        return {
            "konfigureret": dh.configured,
            "afkoeling_nu_k": dh.cooling_delta_k,
            "min_god_afkoeling_k": dh.min_cooling_k,
            "dag": dh.daily.as_dict() if dh.daily else None,
            "maaned": dh.monthly.as_dict() if dh.monthly else None,
            "forrige_maaned": dh.previous_month.as_dict() if dh.previous_month else None,
            "opdateret": dh.updated_at.isoformat() if dh.updated_at else None,
        }
