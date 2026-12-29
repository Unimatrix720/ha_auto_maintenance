"""HA Auto Maintenance: scheduled updates, maintenance reboots and watchdogs."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback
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


# 0.3.6: the health report's settings, unique IDs and device were kept under
# its old short name "ihn" (Integration Health Notifications).
_OLD = "ihn"


async def async_migrate_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """1.1 -> 1.2 (0.3.6): the last clean-up before 0.4.0, which only loads 1.2."""
    if entry.version > 1:
        return False
    if entry.minor_version < 2:
        _to_036(hass, entry)
        hass.config_entries.async_update_entry(entry, minor_version=2)
    return True


def _to_036(hass: HomeAssistant, entry: ConfigEntry) -> None:
    eid = entry.entry_id
    # settings: ihn_* / mod_ihn -> health_* / mod_health
    opts = {}
    for key, value in entry.options.items():
        if key.startswith(f"{_OLD}_"):
            key = "health_" + key[len(_OLD) + 1:]
        elif key == f"mod_{_OLD}":
            key = "mod_health"
        opts.setdefault(key, value)
    hass.config_entries.async_update_entry(entry, options=opts)
    # watchdogs: escalate_hours was replaced by the shared host-reboot limit; required_entity
    # (0.3.3b1) by the global internet check
    for sub in list(entry.subentries.values()):
        data = dict(sub.data)
        required = data.pop("required_entity", None)
        data.pop("escalate_hours", None)
        if required and not entry.options.get("internet_entity"):
            hass.config_entries.async_update_entry(entry, options={**entry.options, "internet_entity": required})
        if data != dict(sub.data):
            hass.config_entries.async_update_subentry(entry, sub, data=data)
    # unique IDs
    reg = er.async_get(hass)
    for ent in er.async_entries_for_config_entry(reg, eid):
        uid = ent.unique_id
        new = uid.replace(f"{eid}_cfg_{_OLD}_", f"{eid}_cfg_health_").replace(
            f"{eid}_cfg_mod_{_OLD}", f"{eid}_cfg_mod_health").replace(
            f"{eid}_{_OLD}_", f"{eid}_health_")
        if new != uid and reg.async_get_entity_id(ent.domain, DOMAIN, new) is None:
            reg.async_update_entity(ent.entity_id, new_unique_id=new)
    # the Email & Health device
    dreg = dr.async_get(hass)
    dev = dreg.async_get_device({(DOMAIN, f"{eid}_{_OLD}")})
    if dev is not None and dreg.async_get_device({(DOMAIN, f"{eid}_health")}) is None:
        dreg.async_update_device(dev.id, new_identifiers={(DOMAIN, f"{eid}_health")})
    # entities deleted by older versions: HA would bring them back under their old IDs
    for key in [k for k, d in reg.deleted_entities.items() if d.platform == DOMAIN]:
        reg.deleted_entities.pop(key, None)
    reg.async_schedule_save()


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
    if version < 7:  # set up before 0.3.5b2: keep release ages 0 and Any time 5 days (new: 1 and 7)
        from .const import CONF_OTHER_ADDON_AGE, CONF_OTHER_ANYTIME_DAYS, CONF_OTHER_INT_AGE_DEFAULT, CONF_OTHER_MARKETPLACE_AGE

        opts.setdefault(CONF_OTHER_ADDON_AGE, 0)
        opts.setdefault(CONF_OTHER_MARKETPLACE_AGE, 0)
        opts.setdefault(CONF_OTHER_ANYTIME_DAYS, 5)
        opts.setdefault(CONF_OTHER_INT_AGE_DEFAULT, 0)
        if version >= 2:  # 0.3.2+ boxes ran OS release age 0 (older ones are pinned to 3 below)
            opts.setdefault(CONF_OS_AGE, 0)
    if version < 6:  # set up before 0.3.5: keep its Alert after (the default was 30 min)
        opts.setdefault("health_after", 30)
    if version < 5:  # set up before 0.3.4b2: keep alerts flowing, keep the health report as it was
        from .notifier import recipients

        opts.setdefault("email_enabled", bool(opts.get("smtp_host") and recipients(opts.get("email_to"))))
        opts.setdefault("app_enabled", bool(opts.get("notify_service")))
        opts.setdefault("mod_health", False)  # it was off unless turned on
        opts.setdefault("health_repairs", bool(opts.get("mod_health")))
    if version < 4:  # set up before 0.3.4: health report as it was, heads-up time as it was
        if opts.get("mod_health"):
            opts.setdefault("health_repairs", True)  # 0.3.3: repairs were reported with the module on
        else:
            opts["health_repairs"] = False  # ... and never with it off
        opts.setdefault("email_heads_up_time", "07:00:00")
    if version < 2:  # set up before 0.3.2
        opts.setdefault(CONF_OTHER_MARKETPLACE_ORDER, 1)
        opts.setdefault(CONF_OS_AGE, 3)
        opts.setdefault("other_start", "02:00:00")
        opts.setdefault("other_stop", "06:00:00")
        opts.setdefault(CONF_OTHER_FOLLOW_OS, False)
        for domain in list(modes) + list(orders):
            modes.setdefault(domain, MODE_NIGHT)
            orders.setdefault(domain, 1)
    elif version < 3:  # set up on 0.3.2: keep its orders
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


def follow_names(hass: HomeAssistant, manager: Manager) -> None:
    """0.3.6: entity IDs follow the device and entity name, e.g.
    number.auto_maintenance_email_health_alert_after. Moves any ID still in
    this integration's own namespace (ha_auto_maintenance_… from older
    versions, or auto_maintenance_… after a watchdog is renamed). IDs you
    changed to something else are left alone."""
    reg = er.async_get(hass)
    for ent in er.async_entries_for_config_entry(reg, manager.entry.entry_id):
        want = manager.preferred_ids.get((ent.domain, ent.unique_id))
        if not want or ent.entity_id == want:
            continue
        obj = ent.entity_id.split(".", 1)[1]
        if not obj.startswith(("ha_auto_maintenance_", "auto_maintenance_")):
            continue  # renamed by the user: leave it
        if reg.async_get(want) is None and hass.states.get(want) is None:
            reg.async_update_entity(ent.entity_id, new_entity_id=want)
