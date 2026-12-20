"""Diagnostics support for Billigste Varmekilde."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .coordinator import BilligsteVarmekildeCoordinator


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ConfigEntry
) -> dict[str, Any]:
    """Return diagnostics for a config entry."""
    coordinator: BilligsteVarmekildeCoordinator = hass.data[DOMAIN][entry.entry_id]
    now = dt_util.now()
    return {
        "config": {
            "primary_source_type": coordinator.primary_source_type,
            "control_mode": coordinator.control_mode,
            "auto_enabled": coordinator.auto_enabled,
            "price_margin": coordinator.price_margin,
            "fixed_primary_price": coordinator.fixed_primary_price,
            "cop_curve": asdict(coordinator.cop_curve),
            "dh_configured": coordinator.dh_configured,
            "dh_min_cooling_k": coordinator.dh_min_cooling_k,
        },
        "economy": {
            "outdoor_temp": coordinator.economy.outdoor_temp,
            "cop": coordinator.economy.cop,
            "electricity_price": coordinator.economy.electricity_price,
            "heat_pump_price": coordinator.economy.heat_pump_price,
            "primary_price": coordinator.economy.primary_price,
            "cheapest_source": coordinator.economy.cheapest_source,
            "heat_pump_preferred": coordinator.economy.heat_pump_preferred,
            "savings_kr_kwh": coordinator.economy.savings_kr_kwh,
            "savings_percent": coordinator.economy.savings_percent,
            "preheat_active": coordinator.economy.preheat_active,
        },
        "controller": {
            "managed_units": sorted(coordinator.controller.managed_units),
            "active_pauses": coordinator.controller.active_pauses(now),
        },
        "district_heating": {
            "configured": coordinator.district_heating.configured,
            "cooling_delta_k": coordinator.district_heating.cooling_delta_k,
            "cooling_status": coordinator.district_heating.cooling_status,
            "report_status": coordinator.district_heating.report_status,
        },
    }
