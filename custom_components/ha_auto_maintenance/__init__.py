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

PLATFORMS = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.NUMBER,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.SWITCH,
    Platform.TIME,
]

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
    entry.async_on_unload(entry.add_update_listener(_async_entry_updated))
    return True


async def _async_entry_updated(hass: HomeAssistant, entry: HamConfigEntry) -> None:
    """Settings or watchdogs changed.

    Setting changes (from the device pages) apply live, so a running update
    is never interrupted. Only module on/off and added/removed/renamed
    watchdogs need a (debounced) reload.
    """
    if not entry.runtime_data.async_apply_live():
        hass.config_entries.async_schedule_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: HamConfigEntry) -> bool:
    """Unload."""
    ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if ok:
        await entry.runtime_data.async_unload()
    return ok
