"""Binary sensor entities for Billigste Varmekilde."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .coordinator import BilligsteVarmekildeCoordinator
from .entity import BilligsteVarmekildeEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Billigste Varmekilde binary sensors."""
    coordinator: BilligsteVarmekildeCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        [
            HeatPumpPreferredBinarySensor(coordinator),
            PreheatActiveBinarySensor(coordinator),
            GoodCoolingBinarySensor(coordinator),
        ]
    )


class HeatPumpPreferredBinarySensor(BilligsteVarmekildeEntity, BinarySensorEntity):
    """True when the heat pump is preferred over the primary heat source (with hysteresis)."""

    _attr_icon = "mdi:heat-pump"

    def __init__(self, coordinator: BilligsteVarmekildeCoordinator) -> None:
        super().__init__(coordinator, "varmepumpe_billigst", "binary_sensor")

    @property
    def is_on(self) -> bool:
        return self.coordinator.economy.heat_pump_preferred

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        eco = self.coordinator.economy
        return {
            "varmepumpe_kr_kwh": eco.heat_pump_price,
            "primaer_kr_kwh": eco.primary_price,
            "pris_margin_procent": self.coordinator.price_margin,
        }


class PreheatActiveBinarySensor(BilligsteVarmekildeEntity, BinarySensorEntity):
    """True when currently inside a profitable preheat window."""

    _attr_icon = "mdi:thermometer-plus"

    def __init__(self, coordinator: BilligsteVarmekildeCoordinator) -> None:
        super().__init__(coordinator, "forvarm_nu", "binary_sensor")

    @property
    def is_on(self) -> bool:
        return self.coordinator.economy.preheat_active

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        win = self.coordinator.economy.preheat_window
        return {"vindue": win.as_dict() if win is not None else None}


class GoodCoolingBinarySensor(BilligsteVarmekildeEntity, BinarySensorEntity):
    """True when district heating cooling Delta-T meets the configured minimum."""

    _attr_icon = "mdi:check-decagram-outline"

    def __init__(self, coordinator: BilligsteVarmekildeCoordinator) -> None:
        super().__init__(coordinator, "god_afkoling", "binary_sensor")

    @property
    def available(self) -> bool:
        return self.coordinator.district_heating.configured

    @property
    def is_on(self) -> bool | None:
        return self.coordinator.district_heating.good_cooling

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        dh = self.coordinator.district_heating
        return {
            "afkoeling_k": dh.cooling_delta_k,
            "min_god_afkoeling_k": dh.min_cooling_k,
            "status": dh.cooling_status,
        }
