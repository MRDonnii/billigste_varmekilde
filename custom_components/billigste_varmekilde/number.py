"""Number entities for runtime tuning of price margin and fallback primary heat price."""

from __future__ import annotations

import contextlib

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import PERCENTAGE
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from .const import DOMAIN
from .coordinator import BilligsteVarmekildeCoordinator
from .entity import BilligsteVarmekildeEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Billigste Varmekilde number entities."""
    coordinator: BilligsteVarmekildeCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        [
            PriceMarginNumber(coordinator),
            PrimaryHeatPriceNumber(coordinator),
        ]
    )


class PriceMarginNumber(BilligsteVarmekildeEntity, NumberEntity, RestoreEntity):
    """Adjustable price margin (%) required before switching to heat pump."""

    _attr_icon = "mdi:scale-balance"
    _attr_native_min_value = 0.0
    _attr_native_max_value = 30.0
    _attr_native_step = 1.0
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_mode = NumberMode.SLIDER

    def __init__(self, coordinator: BilligsteVarmekildeCoordinator) -> None:
        super().__init__(coordinator, "pris_margin", "number")

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        last = await self.async_get_last_state()
        if last is not None:
            with contextlib.suppress(TypeError, ValueError):
                await self.coordinator.async_set_price_margin(float(last.state))

    @property
    def native_value(self) -> float:
        return self.coordinator.price_margin

    async def async_set_native_value(self, value: float) -> None:
        await self.coordinator.async_set_price_margin(value)


class PrimaryHeatPriceNumber(BilligsteVarmekildeEntity, NumberEntity, RestoreEntity):
    """Adjustable fixed/fallback price (kr/kWh) for the primary heat source."""

    _attr_icon = "mdi:currency-usd"
    _attr_native_min_value = 0.0
    _attr_native_max_value = 5.0
    _attr_native_step = 0.01
    _attr_native_unit_of_measurement = "kr/kWh"
    _attr_mode = NumberMode.BOX

    def __init__(self, coordinator: BilligsteVarmekildeCoordinator) -> None:
        super().__init__(coordinator, "fjernvarme_pris", "number")

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        last = await self.async_get_last_state()
        if last is not None:
            with contextlib.suppress(TypeError, ValueError):
                await self.coordinator.async_set_fixed_primary_price(float(last.state))

    @property
    def native_value(self) -> float:
        return self.coordinator.fixed_primary_price

    async def async_set_native_value(self, value: float) -> None:
        await self.coordinator.async_set_fixed_primary_price(value)
