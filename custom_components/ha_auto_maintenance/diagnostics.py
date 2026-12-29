"""Diagnostics: one-click download of run state, settings and history."""

from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir

from . import HamConfigEntry
from .const import (
    CONF_EMAIL_FROM,
    CONF_EMAIL_TO,
    CONF_LOCATION_NAME,
    CONF_SMTP_HOST,
    CONF_SMTP_PASSWORD,
    CONF_SMTP_USER,
    DOMAIN,
    VERSION,
)

TO_REDACT = {
    CONF_SMTP_PASSWORD, CONF_SMTP_USER, CONF_EMAIL_TO, CONF_EMAIL_FROM, CONF_SMTP_HOST, CONF_LOCATION_NAME,
}


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: HamConfigEntry) -> dict[str, Any]:
    mgr = entry.runtime_data
    data = mgr.store.data
    # 0.3.6 rename check: entities whose ID isn't the one a fresh install gives (renamed by
    # you, or something to look at before 0.4.0)
    from homeassistant.helpers import entity_registry as er

    reg = er.async_get(hass)
    not_default = {
        ent.entity_id: mgr.preferred_ids[(ent.domain, ent.unique_id)]
        for ent in er.async_entries_for_config_entry(reg, entry.entry_id)
        if (ent.domain, ent.unique_id) in mgr.preferred_ids
        and ent.entity_id != mgr.preferred_ids[(ent.domain, ent.unique_id)]
    }
    unknown = [ent.entity_id for ent in er.async_entries_for_config_entry(reg, entry.entry_id)
               if (ent.domain, ent.unique_id) not in mgr.preferred_ids]
    updaters: dict[str, Any] = {}
    for kind, upd in mgr.updaters.items():
        updaters[kind] = {
            "module_on": mgr.module_on(kind),
            "auto_update_switch": mgr.switch_on(f"auto_{kind}"),
            "status": upd.status,
            "now": dict(upd.lanes),
            "active": upd.active,
            "next_run": upd.next_run().isoformat() if upd.next_run() else None,
            "run": data.get(f"run_{kind}"),
            "history": data.get(f"history_{kind}", []),
            "preview": upd.preview(),
        }
    integrations = {}
    other = mgr.updaters["other"]
    for domain in mgr.integration_domains():
        integrations[domain] = {
            "name": mgr.integration_name(domain),
            "mode": other.int_mode(domain),
            "age_days": other.min_age("integration", domain),
            "order": other.int_order(domain),
        }
    lanes: dict[str, list[str]] = {}
    for kind, upd in mgr.updaters.items():
        for it in upd._items():
            lanes.setdefault(f"{kind}: {it['lane_name']} (order {it['order']})", []).append(it["entity_id"])
    watchdogs = {
        wd.name: {
            "kind": wd.kind,
            "entity_id": wd.entity_id,
            "addon": wd.addon,
            "target": wd.target,
            "watched_count": len(wd.watched),
            "status": wd.status,
            "settings": wd.cfg,
            "restarts_today": wd.restarts_today,
            "last_restart": wd.last_restart.isoformat() if wd.last_restart else None,
        }
        for wd in mgr.watchdogs.values()
    }
    issues = [issue_id for (domain, issue_id) in ir.async_get(hass).issues if domain == DOMAIN]
    return {
        "rename_check": {"entry_version": f"{entry.version}.{entry.minor_version}",
                         "ids_not_on_default": not_default, "entities_not_made_by_this_version": unknown},
        "version": VERSION,
        "options": async_redact_data(dict(entry.options), TO_REDACT),
        "updaters": updaters,
        "integrations": integrations,
        "lanes_now": lanes,
        "release_age": {"seen_versions": data.get("seen_v", {}), "waiting_since": data.get("waiting_since", {})},
        "watchdogs": watchdogs,
        "watchdog_store": data.get("watchdogs", {}),
        "ups": {"entity": mgr.options.get("ups_entity"), "on_battery": mgr.on_battery()},
        "email": {"configured": mgr.notifier.configured, "last_error": mgr.notifier.last_error, "sent": mgr.notifier.sent},
        "own_update_entity": mgr.own_update_entity,
        "old_yaml_automations_on": mgr.old_yaml,
        "fail_streaks": data.get("fail_streak", {}),
        "repairs": issues,
        "switches": data.get("switches", {}),
        "integration_health": {
            "module_on": mgr.health_module,
            "problems": data.get("health", {}).get("problems", {}),
            "recovered_pending": data.get("health", {}).get("recovered", []),
            "last_report": data.get("health", {}).get("last_report"),
        },
    }
