"""HA Auto Maintenance: scheduled updates, maintenance reboots and watchdogs."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import (
    config_validation as cv,
    device_registry as dr,
    entity_registry as er,
)
from homeassistant.helpers.typing import ConfigType

from .const import DOMAIN
from .manager import Manager
from .migrate import migrate_options, needs_migration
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
    _migrate_options(hass, entry)
    manager = Manager(hass, entry)
    await manager.async_setup()
    entry.runtime_data = manager
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    _remove_stale(hass, entry, manager)
    manager.platforms_ready = True
    entry.async_on_unload(entry.add_update_listener(_async_entry_updated))
    return True


def _migrate_options(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """0.1.x -> 0.2: move settings to the OS / Other Updates keys."""
    if not needs_migration(entry.options):
        return
    reg = er.async_get(hass)
    domains = sorted(
        {
            e.platform
            for e in reg.entities.values()
            if e.domain == "update"
            and e.platform not in ("hassio", "hacs", "marketplace", DOMAIN)
        }
    )
    hass.config_entries.async_update_entry(entry, options=migrate_options(dict(entry.options), domains))


def _remove_stale(hass: HomeAssistant, entry: ConfigEntry, manager: Manager) -> None:
    """Remove entities / devices this version no longer creates (settings
    that moved, the old Updates device, integrations' old entities)."""
    ereg = er.async_get(hass)
    for ent in er.async_entries_for_config_entry(ereg, entry.entry_id):
        # only where that platform set up fine – a platform that hit an error
        # keeps its entities (and any names / IDs you customised)
        if ent.unique_id not in manager.created_unique_ids and ent.domain in manager.platforms_ok:
            ereg.async_remove(ent.entity_id)
    dreg = dr.async_get(hass)
    for dev in dr.async_entries_for_config_entry(dreg, entry.entry_id):
        if not er.async_entries_for_device(ereg, dev.id, include_disabled_entities=True):
            dreg.async_update_device(dev.id, remove_config_entry_id=entry.entry_id)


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
