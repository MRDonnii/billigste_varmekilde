"""The Billigste Varmekilde integration."""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse
from homeassistant.helpers import config_validation as cv

from .const import (
    DOMAIN,
    PLATFORMS,
    SERVICE_CLEAR_PAUSE,
    SERVICE_EVALUATE_NOW,
    SERVICE_GENERATE_REPORT,
)
from .coordinator import BilligsteVarmekildeCoordinator

SERVICE_CLEAR_PAUSE_SCHEMA = vol.Schema(
    {
        vol.Optional("entity_id"): cv.entity_id,
    }
)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Billigste Varmekilde from a config entry."""
    coordinator = BilligsteVarmekildeCoordinator(hass, entry)
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator

    await coordinator.async_start()
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    _register_services(hass)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a Billigste Varmekilde config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    coordinator: BilligsteVarmekildeCoordinator | None = hass.data.get(DOMAIN, {}).pop(entry.entry_id, None)
    if coordinator is not None:
        await coordinator.async_stop()

    if not hass.data.get(DOMAIN):
        for service in (SERVICE_GENERATE_REPORT, SERVICE_CLEAR_PAUSE, SERVICE_EVALUATE_NOW):
            if hass.services.has_service(DOMAIN, service):
                hass.services.async_remove(DOMAIN, service)

    return unload_ok


async def _async_update_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload integration when options are updated."""
    await hass.config_entries.async_reload(entry.entry_id)


def _get_coordinators(hass: HomeAssistant) -> list[BilligsteVarmekildeCoordinator]:
    return list(hass.data.get(DOMAIN, {}).values())


def _register_services(hass: HomeAssistant) -> None:
    """Register domain services once."""
    if not hass.services.has_service(DOMAIN, SERVICE_GENERATE_REPORT):

        async def _handle_generate_report(_call: ServiceCall) -> dict[str, Any]:
            coordinators = _get_coordinators(hass)
            if not coordinators:
                return {"konfigureret": False}
            return await coordinators[0].async_refresh_district_heating_report(force=True)

        hass.services.async_register(
            DOMAIN,
            SERVICE_GENERATE_REPORT,
            _handle_generate_report,
            supports_response=SupportsResponse.OPTIONAL,
        )

    if not hass.services.has_service(DOMAIN, SERVICE_CLEAR_PAUSE):

        async def _handle_clear_pause(call: ServiceCall) -> dict[str, Any]:
            entity_id = call.data.get("entity_id")
            cleared: list[str] = []
            for coord in _get_coordinators(hass):
                cleared.extend(coord.controller.clear_pause(entity_id))
                await coord.async_evaluate(allow_control=True)
            return {"ryddede_pauser": cleared}

        hass.services.async_register(
            DOMAIN,
            SERVICE_CLEAR_PAUSE,
            _handle_clear_pause,
            schema=SERVICE_CLEAR_PAUSE_SCHEMA,
            supports_response=SupportsResponse.OPTIONAL,
        )

    if not hass.services.has_service(DOMAIN, SERVICE_EVALUATE_NOW):

        async def _handle_evaluate_now(_call: ServiceCall) -> None:
            for coord in _get_coordinators(hass):
                await coord.async_evaluate(allow_control=True)

        hass.services.async_register(
            DOMAIN,
            SERVICE_EVALUATE_NOW,
            _handle_evaluate_now,
        )
