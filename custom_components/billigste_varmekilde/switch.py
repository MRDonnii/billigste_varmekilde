"""Switch entity for Billigste Varmekilde automatic heat source switching."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import STATE_ON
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
    """Set up Billigste Varmekilde switch entities."""
    coordinator: BilligsteVarmekildeCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([AutoSwitchEntity(coordinator)])


class AutoSwitchEntity(BilligsteVarmekildeEntity, SwitchEntity, RestoreEntity):
    """Switch to enable/disable automatic heat pump control."""

    _attr_icon = "mdi:auto-mode"

    def __init__(self, coordinator: BilligsteVarmekildeCoordinator) -> None:
        super().__init__(coordinator, "auto_skift", "switch")

    async def async_added_to_hass(self) -> None:
        """Restore previous switch state across restarts."""
        await super().async_added_to_hass()
        last = await self.async_get_last_state()
        if last is not None and last.state in (STATE_ON, "off"):
            await self.coordinator.async_set_auto_enabled(last.state == STATE_ON)

    @property
    def is_on(self) -> bool:
        return self.coordinator.auto_enabled

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.coordinator.async_set_auto_enabled(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.coordinator.async_set_auto_enabled(False)
