"""HA Auto Maintenance: scheduled updates, maintenance reboots and watchdogs."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import (
    config_validation as cv,
    device_registry as dr,
    entity_registry as er,
    issue_registry as ir,
)
from homeassistant.helpers.typing import ConfigType

from .const import DOMAIN, ISSUE_NEEDS_036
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
    ir.async_delete_issue(hass, DOMAIN, ISSUE_NEEDS_036)
    manager = Manager(hass, entry)
    await manager.async_setup()
    entry.runtime_data = manager
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    _remove_stale(hass, entry, manager)
    follow_names(hass, manager)
    manager.platforms_ready = True
    manager.prune_watchdog_data()
    from homeassistant.helpers.start import async_at_started

    @callback
    def _sweep(_hass) -> None:  # 0.3.6: clear "keeps failing" Repairs the box no longer needs
        for updater in manager.updaters.values():
            updater.sweep_failures()

    entry.async_on_unload(async_at_started(hass, _sweep))
    from .dashboard import async_sync_dashboard

    async_sync_dashboard(manager)
    entry.async_on_unload(entry.add_update_listener(_async_entry_updated))
    return True


async def async_migrate_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """0.4.0 only loads boxes that ran 0.3.6 (config entry 1.2): the upgrade
    code of older versions is gone. An older box gets a Repair that says to
    install 0.3.6 first."""
    if entry.version == 1 and entry.minor_version >= 2:
        return True
    ir.async_create_issue(
        hass, DOMAIN, ISSUE_NEEDS_036, is_fixable=False, severity=ir.IssueSeverity.ERROR,
        translation_key=ISSUE_NEEDS_036,
        learn_more_url="https://github.com/Unimatrix720/ha_auto_maintenance#upgrading-to-040",
    )
    return False


def _remove_stale(hass: HomeAssistant, entry: ConfigEntry, manager: Manager) -> None:
    """Remove entities / devices this version no longer creates (settings
    that moved, the old Updates device, integrations' old entities)."""
    ereg = er.async_get(hass)
    for ent in er.async_entries_for_config_entry(ereg, entry.entry_id):
        # only where that platform set up fine – a platform that hit an error
        # keeps its entities (and any names / IDs you customised)
        # by type too: a setting that changes type keeps its key, so the old entity goes
        if (ent.domain, ent.unique_id) not in manager.created_unique_ids and ent.domain in manager.platforms_ok:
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


def follow_names(hass: HomeAssistant, manager: Manager) -> None:
    """Entity IDs follow the device and entity name, e.g.
    number.auto_maintenance_email_health_alert_after. Moves any ID still in
    this integration's own namespace (auto_maintenance_…, e.g. after a
    watchdog is renamed). IDs you changed to something else are left alone."""
    reg = er.async_get(hass)
    for ent in er.async_entries_for_config_entry(reg, manager.entry.entry_id):
        want = manager.preferred_ids.get((ent.domain, ent.unique_id))
        if not want or ent.entity_id == want:
            continue
        obj = ent.entity_id.split(".", 1)[1]
        if not obj.startswith("auto_maintenance_"):
            continue  # renamed by the user: leave it
        if reg.async_get(want) is None and hass.states.get(want) is None:
            reg.async_update_entity(ent.entity_id, new_entity_id=want)
