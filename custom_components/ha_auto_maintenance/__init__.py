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
    _keep_pre_032_defaults(hass, entry)
    _rename_entity_ids(hass, entry)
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


# 0.3.1: names start with their topic so they group on the device page; the
# entity IDs follow. (domain, old object id) -> new object id, after the
# "ha_auto_maintenance_" prefix. Only IDs still on the old default move.
ENTITY_ID_RENAMES = {
    ("select", "email_summary"): "email_run_summary",
    ("button", "send_test_email"): "email_send_test",
    ("switch", "email_ups"): "email_ups_on_battery",
    ("switch", "email_wd_reboot"): "email_watchdog_host_reboot",
    ("switch", "keep_summary"): "notifications_keep_summary",
    ("switch", "notify_progress"): "notifications_progress",
    ("switch", "notify_watchdogs"): "notifications_watchdogs",
    ("switch", "health_check"): "runs_health_check",
    ("number", "health_wait"): "runs_health_wait",
    ("number", "max_resumes"): "runs_max_resumes",
    ("switch", "os_core"): "os_core_update",
    ("switch", "os_os"): "os_os_update",
    ("number", "os_age"): "os_release_age",
    ("number", "os_catchup"): "os_release_age_catchup",
    ("switch", "other_addons"): "other_addons_update",
    ("switch", "other_marketplace"): "other_marketplace_update",
    ("number", "other_catchup"): "other_release_age_catchup",
    ("number", "other_timeout"): "other_run_timeout",
    ("number", "other_pause"): "other_run_pause",
    ("number", "other_anytime_days"): "other_run_anytime_days",
    ("switch", "other_reboot"): "other_run_reboot",
    ("switch", "maintenance_reboot"): "reboot_monthly",
    ("sensor", "next_reboot"): "reboot_next",
    ("sensor", "last_reboot"): "reboot_last",
    ("select", "ihn_watch"): "ihn_watch_mode",
    ("number", "ihn_alert_after"): "ihn_watch_alert_after",
    ("time", "ihn_daily_time"): "ihn_email_time",
    ("switch", "ihn_back_to_normal"): "ihn_email_back_to_normal",
}
# per-integration / per-watchdog: (domain, unique-id piece, old ending, new ending)
ENTITY_ID_PATTERNS = (
    ("select", "_int_mode_", "", "_mode"),
    ("number", "_down_for", "_down_for", "_restart_down_for"),
    ("number", "_cooldown", "_cooldown", "_restart_cooldown"),
    ("number", "_max_per_hour", "_max_per_hour", "_restart_max_per_hour"),
    ("switch", "_escalate", "_escalate", "_restart_reboot_host"),
)


def _rename_entity_ids(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """0.3.1: move entity IDs that are still on the old default."""
    reg = er.async_get(hass)
    prefix = f"{DOMAIN}_"
    for ent in er.async_entries_for_config_entry(reg, entry.entry_id):
        domain, obj = ent.entity_id.split(".", 1)
        if not obj.startswith(prefix):
            continue  # renamed by the user: leave it
        obj = obj[len(prefix):]
        new = ENTITY_ID_RENAMES.get((domain, obj))
        if new is None:
            for p_domain, piece, old_end, new_end in ENTITY_ID_PATTERNS:
                if domain != p_domain or piece not in ent.unique_id:
                    continue
                if piece == "_int_mode_":
                    # other_integration_<x> -> other_integration_<x>_mode
                    if obj.startswith("other_integration_") and not obj.endswith("_mode"):
                        new = obj + new_end
                elif ent.unique_id.startswith(f"{entry.entry_id}_watchdog_") and obj.endswith(old_end) \
                        and not obj.endswith(new_end):
                    new = obj[: -len(old_end)] + new_end
                break
        if not new:
            continue
        new_id = f"{domain}.{prefix}{new}"
        if reg.async_get(new_id) is None:
            reg.async_update_entity(ent.entity_id, new_entity_id=new_id)


def _keep_pre_032_defaults(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Defaults changed in 0.3.2 (Marketplace order 2, Zigbee / Z-Wave /
    Matter any time + order 3, OS release age 0, Other Updates 03:00–07:00
    following OS Updates) and 0.3.3 (ESPHome order 2, Marketplace 3, Zigbee /
    Z-Wave / Matter 4). A box set up before keeps what it was running:
    anything it hadn't saved is saved with the default it was using."""
    from .const import (
        CONF_DEFAULTS_VERSION,
        CONF_OS_AGE,
        CONF_OTHER_FOLLOW_OS,
        CONF_OTHER_INT_MODE,
        CONF_OTHER_INT_ORDER,
        CONF_OTHER_MARKETPLACE_ORDER,
        DEFAULTS_VERSION,
        MODE_NIGHT,
        SLOW_NETWORK_DOMAINS,
        default_int_mode,
    )

    opts = dict(entry.options)
    version = opts.get(CONF_DEFAULTS_VERSION, 1)
    if version >= DEFAULTS_VERSION:
        return
    modes = dict(opts.get(CONF_OTHER_INT_MODE) or {})
    orders = dict(opts.get(CONF_OTHER_INT_ORDER) or {})
    if version < 2:  # set up before 0.3.2
        opts.setdefault(CONF_OTHER_MARKETPLACE_ORDER, 1)
        opts.setdefault(CONF_OS_AGE, 3)
        opts.setdefault("other_start", "02:00:00")
        opts.setdefault("other_stop", "06:00:00")
        opts.setdefault(CONF_OTHER_FOLLOW_OS, False)
        for domain in list(modes) + list(orders):
            modes.setdefault(domain, MODE_NIGHT)
            orders.setdefault(domain, 1)
    else:  # set up on 0.3.2: keep its orders
        opts.setdefault(CONF_OTHER_MARKETPLACE_ORDER, 2)
        for domain in list(modes) + list(orders):
            modes.setdefault(domain, default_int_mode(domain))
            orders.setdefault(domain, 3 if domain in SLOW_NETWORK_DOMAINS else 1)
    opts[CONF_OTHER_INT_MODE] = modes
    opts[CONF_OTHER_INT_ORDER] = orders
    opts[CONF_DEFAULTS_VERSION] = DEFAULTS_VERSION
    hass.config_entries.async_update_entry(entry, options=opts)


def _remove_stale(hass: HomeAssistant, entry: ConfigEntry, manager: Manager) -> None:
    """Remove entities / devices this version no longer creates (settings
    that moved, the old Updates device, integrations' old entities)."""
    ereg = er.async_get(hass)
    for ent in er.async_entries_for_config_entry(ereg, entry.entry_id):
        # only where that platform set up fine – a platform that hit an error
        # keeps its entities (and any names / IDs you customised)
        # by type too: a setting that changed type (0.3.1 Reminders switch ->
        # dropdown) keeps its key, so the old entity goes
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
