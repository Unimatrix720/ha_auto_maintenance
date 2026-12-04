"""HA Auto Maintenance: scheduled updates, maintenance reboots and watchdogs."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType

from .const import DOMAIN
from .manager import Manager
from .services import async_register_services

PLATFORMS = [Platform.BINARY_SENSOR, Platform.BUTTON, Platform.SENSOR, Platform.SWITCH]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

type HamConfigEntry = ConfigEntry[Manager]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register actions once."""
    async_register_services(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: HamConfigEntry) -> bool:
    """Set up from a config entry."""
    manager = Manager(hass, entry)
    await manager.async_setup()
    entry.runtime_data = manager
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_reload))
    return True


async def _async_reload(hass: HomeAssistant, entry: HamConfigEntry) -> None:
    """Options or watchdogs changed (debounced reload)."""
    hass.config_entries.async_schedule_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: HamConfigEntry) -> bool:
    """Unload."""
    ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if ok:
        await entry.runtime_data.async_unload()
    return ok
