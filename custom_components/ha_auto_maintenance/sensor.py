"""Sensors."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util, slugify

from . import HamConfigEntry
from .const import DOMAIN, VERSION
from .const import UPD_OS
from .entity import DEV_CORE, DEV_HEALTH, DEV_OS, DEV_OTHER, DEV_UTILITIES, HamEntity, watchdog_device_name
from .manager import Manager
from .updates import Updater
from .watchdog import Watchdog


async def async_setup_entry(
    hass: HomeAssistant, entry: HamConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    mgr = entry.runtime_data
    entities: list[SensorEntity] = [StatusSensor(mgr)]
    if mgr.watchdog_module:
        entities.append(WatchdogsSummarySensor(mgr))
    for upd in mgr.active_updaters:
        entities += [UpdateStatusSensor(mgr, upd), NextUpdateSensor(mgr, upd), PendingSensor(mgr, upd)]
    if mgr.reboot_module:
        entities += [NextRebootSensor(mgr), LastRebootSensor(mgr)]
    entities.append(HealthProblemsSensor(mgr))
    async_add_entities(entities)
    for sub_id, wd in mgr.watchdogs.items():
        async_add_entities(
            [WatchdogStatusSensor(mgr, wd), WatchdogLastRestartSensor(mgr, wd), WatchdogCountSensor(mgr, wd)],
            config_subentry_id=sub_id,
        )
    mgr_ = entry.runtime_data
    mgr_.platforms_ok.add("sensor")

class _Sensor(HamEntity, SensorEntity):
    _domain = "sensor"


class StatusSensor(_Sensor):
    _attr_icon = "mdi:home-heart"

    def __init__(self, mgr: Manager) -> None:
        super().__init__(mgr, DEV_CORE, "status", "Status", "status")

    def _issues(self) -> list[str]:
        reg = ir.async_get(self.hass)
        # the Self Update suggestion is listed, but doesn't make the box need attention
        return [issue_id for (domain, issue_id) in reg.issues if domain == DOMAIN]

    def _attention(self) -> list[str]:
        return [i for i in self._issues() if i != "self_update_missing"]

    @property
    def native_value(self) -> str:
        down = self.mgr.watchdogs_not_ok()
        if len(down) == 1:
            return f"Watchdog: {down[0].name} {down[0].status.lower()}"[:255]
        if down:
            return f"Watchdogs: {len(down)} down"
        if self.mgr.busy() or self.mgr.any_run_active:
            return "Updating"
        if self._attention():
            return "Attention needed"
        if self.mgr.own_update_available:
            return "Integration update available"
        return "OK"

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        o = self.mgr.options
        return {
            "version": VERSION,
            "integration_update_entity": self.mgr.own_update_entity,
            "integration_update_available": self.mgr.own_update_available,
            "old_yaml_automations_on": self.mgr.old_yaml,
            "repairs": self._issues(),
            "email_configured": self.mgr.notifier.configured,
            "last_email_error": self.mgr.notifier.last_error,
            "modules": {
                "os_updates": self.mgr.module_on("os"),
                "other_updates": self.mgr.module_on("other"),
                "maintenance_reboot": self.mgr.reboot_module,
                "watchdogs": self.mgr.watchdog_module,
            },
            "watchdogs": len(self.mgr.watchdogs),
            "on_ups_battery": self.mgr.on_battery(),
            "health_entities": self.mgr.health_entities(),
            "progress_notifications": o.get("notify_progress"),
        }


class _UpdSensor(_Sensor):
    """Sensor belonging to one update device (OS / Other)."""

    def __init__(self, mgr: Manager, upd: Updater, key: str, name: str) -> None:
        dev = DEV_OS if upd.kind == UPD_OS else DEV_OTHER
        super().__init__(mgr, dev, f"{upd.kind}_{key}", name, f"{upd.kind}_{key}")
        self.upd = upd


class UpdateStatusSensor(_UpdSensor):
    _attr_icon = "mdi:update"

    def __init__(self, mgr: Manager, upd: Updater) -> None:
        super().__init__(mgr, upd, "status", "Status")

    @property
    def native_value(self) -> str:
        return self.upd.status

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        run = self.upd.run or {}
        counts: dict[str, int] = {}
        for res in (run.get("results") or {}).values():
            counts[res.get("result", "?")] = counts.get(res.get("result", "?"), 0) + 1
        return {
            "now": dict(self.upd.lanes),
            "last_run_state": run.get("state"),
            "last_run_kind": run.get("kind"),
            "last_run_started": run.get("started"),
            "last_run_finished": run.get("finished"),
            "last_run_reason": run.get("reason"),
            "last_run_resumes": run.get("resumes"),
            "last_run_results": counts,
            "last_run_items": {
                res.get("name", eid): res.get("result") for eid, res in (run.get("results") or {}).items()
            },
            "history": list(reversed(self.upd.history)),
        }


class NextUpdateSensor(_UpdSensor):
    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_icon = "mdi:calendar-clock"

    def __init__(self, mgr: Manager, upd: Updater) -> None:
        super().__init__(mgr, upd, "next_run", "Next run")

    @property
    def native_value(self) -> datetime | None:
        if not self.upd.enabled:
            return None
        return self.upd.next_run()

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {"note": self._note()}

    def _note(self) -> str:
        """Why the next run is when it is."""
        upd = self.upd
        if not upd.enabled:
            return "Auto update is off – no scheduled runs. Run now still works."
        if upd.active:
            return "A run is going now."
        if upd.awaiting_resume:
            return "A run is waiting to carry on after a restart."
        nxt = upd.next_run()
        when = f"{dt_util.as_local(nxt):%b %-d at %H:%M}" if nxt else "not scheduled"
        run = upd.run or {}
        if run.get("kind") == "reset":
            return f"This month's run was reset – next run {when}."
        this_month = run.get("kind") == "scheduled" and run.get("month") == f"{dt_util.now():%Y-%m}"
        if this_month and run.get("state") == "unfinished" and nxt:
            return f"This month's run is unfinished – it carries on {when} (retry night)."
        if this_month:
            done = dt_util.parse_datetime(run.get("finished") or "") if run.get("finished") else None
            done_txt = f" ({dt_util.as_local(done):%b %-d, %H:%M})" if done else ""
            return (f"This month's run is done{done_txt} – the schedule runs once a month. "
                    f"Next run {when}. Press Run now to install sooner.")
        return f"Next run {when}."


class PendingSensor(_UpdSensor):
    # 0.3.6: the dashboard reads these live; kept out of history (size)
    _unrecorded_attributes = frozenset({"preview"})

    _attr_icon = "mdi:package-up"
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = "updates"

    def __init__(self, mgr: Manager, upd: Updater) -> None:
        super().__init__(mgr, upd, "pending", "Pending updates")

    @property
    def native_value(self) -> int:
        """Updates the next run will install."""
        return len([i for i in self.upd.preview() if i["plan"].startswith("will install")])

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        preview = self.upd.preview()
        return {
            "preview": preview,
            "waiting_or_skipped": len([i for i in preview if not i["plan"].startswith("will install")]),
        }


class NextRebootSensor(_Sensor):
    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_icon = "mdi:restart"

    def __init__(self, mgr: Manager) -> None:
        super().__init__(mgr, DEV_UTILITIES, "next_reboot", "Reboot – Next", "reboot_next")

    @property
    def native_value(self) -> datetime | None:
        if not self.mgr.reboot_enabled:
            return None
        return self.mgr.reboot.next_reboot()

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {"status": self.mgr.reboot.status, "type": self.mgr.options.get("rb_type")}


class LastRebootSensor(_Sensor):
    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_icon = "mdi:history"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, mgr: Manager) -> None:
        super().__init__(mgr, DEV_UTILITIES, "last_reboot", "Reboot – Last", "reboot_last")

    @property
    def native_value(self) -> datetime | None:
        return self.mgr.reboot.last_reboot()


class WatchdogsSummarySensor(_Sensor):
    """Every watchdog's status in one place (main device)."""

    _attr_icon = "mdi:dog-service"

    def __init__(self, mgr: Manager) -> None:
        super().__init__(mgr, DEV_CORE, "watchdogs", "Watchdogs", "watchdogs")

    @property
    def native_value(self) -> str:
        if not self.mgr.watchdogs:
            return "No watchdogs"
        down = self.mgr.watchdogs_not_ok()
        if not down:
            return "All OK"
        if len(down) == 1:
            return f"{down[0].name}: {down[0].status}"[:255]
        return f"{len(down)} down"

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {wd.name: wd.status for wd in sorted(self.mgr.watchdogs.values(), key=lambda w: w.name.lower())}


# ---------------------------------------------------------------- watchdogs
class _WdSensor(_Sensor):
    def __init__(self, mgr: Manager, wd: Watchdog, key: str, name: str) -> None:
        slug = slugify(wd.name)
        super().__init__(
            mgr,
            f"watchdog_{wd.subentry_id}",
            f"watchdog_{wd.subentry_id}_{key}",
            name,
            f"watchdog_{slug}_{key}",
            device_name=watchdog_device_name(wd.name),
        )
        self.wd = wd


class WatchdogStatusSensor(_WdSensor):
    _attr_icon = "mdi:dog-service"

    def __init__(self, mgr: Manager, wd: Watchdog) -> None:
        super().__init__(mgr, wd, "status", "Status")

    @property
    def native_value(self) -> str:
        return self.wd.status

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        if self.wd.kind == "integration":
            return {
                "reloads_integration": self.wd.integration_title(),
                "config_entry_id": self.wd.config_entry_id,
                "watching": self.wd.watched,
                "down_when": f"{self.wd.cfg.get('down_mode')} unavailable",
                "required_entity": self.wd.cfg.get("required_entity"),
                "down_for_minutes": self.wd.cfg.get("down_for"),
                "wait_after_reload_minutes": self.wd.cfg.get("cooldown"),
                "max_reloads": self.wd.cfg.get("max_per_hour"),
                "max_within_hours": self.wd.cfg.get("window_hours"),
            }
        return {
            "watching": self.wd.entity_id,
            "restarts_addon": self.wd.addon,
            "down_for_minutes": self.wd.cfg.get("down_for"),
            "cooldown_minutes": self.wd.cfg.get("cooldown"),
            "max_restarts_per_hour": self.wd.cfg.get("max_per_hour"),
            "reboot_host_if_failing": self.wd.cfg.get("escalate"),
        }


class WatchdogLastRestartSensor(_WdSensor):
    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_icon = "mdi:restart-alert"

    def __init__(self, mgr: Manager, wd: Watchdog) -> None:
        super().__init__(*((mgr, wd, "last_reload", "Last reload") if wd.kind == "integration"
                           else (mgr, wd, "last_restart", "Last restart")))

    @property
    def native_value(self) -> datetime | None:
        return self.wd.last_restart


class WatchdogCountSensor(_WdSensor):
    _attr_icon = "mdi:counter"
    _attr_native_unit_of_measurement = "restarts"

    def __init__(self, mgr: Manager, wd: Watchdog) -> None:
        super().__init__(*((mgr, wd, "reloads_today", "Reloads today") if wd.kind == "integration"
                           else (mgr, wd, "restarts_today", "Restarts today")))
        # 0.3.5b3: integration watchdogs count reloads, not restarts
        self._attr_native_unit_of_measurement = "reloads" if wd.kind == "integration" else "restarts"

    @property
    def native_value(self) -> int:
        return self.wd.restarts_today


class HealthProblemsSensor(_Sensor):
    # 0.3.6: big lists for the dashboard – kept out of history (HA drops anything over 16 KB)
    _unrecorded_attributes = frozenset({"problems", "repairs", "waiting", "back_to_normal_next_report", "table",
                                        "next_report", "next_reminder"})

    """Integration problems: entries failing for at least Alert after."""

    _attr_icon = "mdi:alert-circle-outline"
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = "entries"

    def __init__(self, mgr: Manager) -> None:
        super().__init__(mgr, DEV_HEALTH, "health_problems", "Health – Problems", "health_problems")

    @staticmethod
    def _row(mgr: Manager, p: dict) -> dict:
        from .health import STATE_LABELS

        return {
            "integration": mgr.integration_name(p["domain"]),
            "name": p["title"],
            "state": STATE_LABELS.get(p["state"], p["state"]),
            "since": p["since"],
            "error": p.get("reason") or None,
            "reported": bool(p.get("reported")),
        }

    @property
    def native_value(self) -> int:
        return len(self.mgr.health.problems())

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        health = self.mgr.health
        return {
            "problems": [self._row(self.mgr, p) for p in health.problems()],
            "repairs_count": len(health.repairs()),
            "repairs": [
                {"integration": self.mgr.integration_name(r["domain"]), "title": r["title"],
                 "severity": r.get("severity"), "since": r["since"], "reported": bool(r.get("reported"))}
                for r in health.repairs()
            ],
            "waiting": [self._row(self.mgr, p) for p in health.problems(qualified=False)],
            "back_to_normal_next_report": [
                {"integration": self.mgr.integration_name(r["domain"]), "name": r["title"], "until": r["until"]}
                for r in health.data["recovered"]
            ],
            "last_report": health.data.get("last_report"),
            # 0.3.5b4: what the next report / weekly reminder would carry right now
            **{f"next_{k}": v for k, v in health.next_emails().items()},
            "table": health.table(),  # 0.3.5b5: dashboard Problems & Repairs
        }
