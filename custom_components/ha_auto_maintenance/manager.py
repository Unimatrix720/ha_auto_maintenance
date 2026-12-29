"""Ties the modules together; stored as entry.runtime_data."""

from __future__ import annotations

from datetime import datetime, timedelta
import logging
import re

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    EVENT_HOMEASSISTANT_STARTED,
    EVENT_STATE_CHANGED,
    STATE_ON,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
)
from homeassistant.core import CoreState, Event, HomeAssistant, callback
from homeassistant.helpers import entity_registry as er, issue_registry as ir
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import async_call_later, async_track_time_change, async_track_time_interval
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from . import self_update, supervisor
from .const import (
    CONF_INTERNET_ENTITY,
    ISSUE_HEALTH_EMAIL,
    ISSUE_APP_MISSING,
    CONF_EMAIL_ENABLED,
    CONF_APP_ENABLED,
    ISSUE_INTERNET_MISSING,
    ISSUE_SELF_UPDATE_MISSING,
    ISSUE_SELF_UPDATE_LEGACY,
    ISSUE_SELF_UPDATE_OUTDATED,
    WD_INTERNET,
    WD_REQUIRED,
    CONF_HEALTH_ENTITIES,
    CONF_EMAIL_PROBLEMS,
    CONF_EMAIL_SUMMARY,
    CONF_EMAIL_UPS,
    CONF_EMAIL_HEADSUP,
    CONF_EMAIL_HEADSUP_TIME,
    CONF_EMAIL_WD_REBOOT,
    CONF_MOD_OS,
    CONF_MOD_OTHER,
    CONF_MOD_REBOOT,
    CONF_HEALTH_WATCH,
    CONF_MOD_HEALTH,
    CONF_MOD_WATCHDOGS,
    CONF_OTHER_INT_AGE,
    COORDINATOR_PLATFORMS,
    CONF_OTHER_INT_MODE,
    CONF_OTHER_TIMEOUT,
    MARKETPLACE_PLATFORMS,
    CONF_OTHER_FOLLOW_HOURS,
    CONF_OTHER_FOLLOW_OS,
    CONF_OTHER_INT_ORDER,
    default_int_mode,
    default_int_order,
    PHASE1_GROUPS,
    SUMMARY_EVERY,
    SUMMARY_OFF,
    UPD_OS,
    UPD_OTHER,
    CONF_UPS_ENTITY,
    CONF_UPS_STATES,
    CONF_WD_HOST_REBOOT_HOURS,
    DEFAULT_OPTIONS,
    DOMAIN,
    ISSUE_BACKUPS_NOT_SET_UP,
    ISSUE_OLD_YAML,
    ISSUE_REBOOT_NEAR_UPDATES,
    ISSUE_SELF_UPDATE,
    NAME,
    OLD_YAML_KEEP,
    OLD_YAML_PREFIXES,
    SELF_UPDATE_WAIT_DAYS,
    SIGNAL_UPDATE,
    STARTUP_DELAY,
    STORAGE_VERSION,
    SUBENTRY_WATCHDOG,
)
from .health import IntegrationHealth
from .maintenance import MaintenanceReboot
from .tracker import Tracker
from .notifier import Notifier
from .updates import (
    R_FAILED,
    R_TIMED_OUT,
    R_TOO_NEW,
    S_DONE,
    Updater,
    is_truthy_progress,
    lane_of,
    reboot_near_updates,
)
from .watchdog import Watchdog, make_watchdog

_LOGGER = logging.getLogger(__name__)


class HamStore:
    """Persistent state (.storage/ha_auto_maintenance)."""

    def __init__(self, hass: HomeAssistant) -> None:
        self._store: Store = Store(hass, STORAGE_VERSION, DOMAIN)
        self.data: dict = {}

    async def async_load(self) -> None:
        self.data = await self._store.async_load() or {}
        for key, default in (("seen_v", {}), ("waiting_since", {}), ("switches", {}), ("watchdogs", {}), ("fail_streak", {})):
            self.data.setdefault(key, default)

    @callback
    def save(self) -> None:
        self._store.async_delay_save(lambda: self.data, 1)

    async def flush(self) -> None:
        await self._store.async_save(self.data)


class Manager:
    """Runtime object for the config entry."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self.options: dict = {**DEFAULT_OPTIONS, **entry.options}
        self.store = HamStore(hass)
        self.tracker = Tracker(hass, self.options)
        self.updaters: dict[str, Updater] = {
            UPD_OS: Updater(hass, self, UPD_OS),
            UPD_OTHER: Updater(hass, self, UPD_OTHER),
        }
        self.reboot = MaintenanceReboot(hass, self)
        self.notifier = Notifier(hass, self)
        self.health = IntegrationHealth(hass, self)
        self.health_pick_domains: set[str] = set()  # domains with Pick list switches
        self.integration_names: dict[str, str] = {}
        self.integration_entities: set[str] = set()  # domains with settings entities
        self._network_busy_since: dict[str, object] = {}
        self.platforms_ready = False
        self.created_unique_ids: set[tuple[str, str]] = set()  # (domain, unique id)
        self.entity_keys: dict[tuple[str, str], str] = {}  # (domain, internal key) -> unique id
        self.preferred_ids: dict[tuple[str, str], str] = {}  # (domain, unique id) -> entity ID it should have
        self.dashboard = None  # dashboard.HamDashboard while it's in the sidebar
        self.platforms_ok: set[str] = set()
        self.self_update_status: str | None = None
        self.watchdogs: dict[str, Watchdog] = {}
        self.started_at = None
        self.old_yaml: list[str] = []
        self.own_update_entity: str | None = None
        self.own_update_available = False
        self._unsubs: list = []
        self._started_unsub = None
        self._refresh_unsub = None
        self._snapshot = self._structure()

    # ------------------------------------------------------- live changes
    def _structure(self) -> tuple:
        """What can only change with a reload: modules and the watchdog list."""
        opts = {**DEFAULT_OPTIONS, **self.entry.options}
        dogs = tuple(
            sorted(
                (
                    sub.subentry_id,
                    sub.title,
                    sub.data.get("name"),
                    sub.data.get("entity_id"),
                )
                for sub in self.entry.subentries.values()
                if sub.subentry_type == SUBENTRY_WATCHDOG
            )
        )
        return (
            opts[CONF_MOD_OS], opts[CONF_MOD_OTHER], opts[CONF_MOD_REBOOT], opts[CONF_MOD_WATCHDOGS], dogs,
            opts[CONF_MOD_HEALTH], opts[CONF_HEALTH_WATCH],  # Pick list adds / removes switches
        )

    @callback
    def async_apply_live(self) -> bool:
        """Apply changed settings without a reload. False = reload needed."""
        if self._structure() != self._snapshot:
            return False
        self.options.clear()
        self.options.update({**DEFAULT_OPTIONS, **self.entry.options})
        for kind, upd in self.updaters.items():
            if self.module_on(kind):
                upd.reschedule()
        if self.reboot_module:
            self.reboot.reschedule()
        self.health.reschedule()
        self._check_health_email()
        for sub_id, wd in self.watchdogs.items():
            sub = self.entry.subentries.get(sub_id)
            if sub:
                wd.update_config(sub)
            wd.refresh_notice()
        self._check_schedule_clash()
        self.async_notify_entities()
        from .dashboard import async_sync_dashboard

        async_sync_dashboard(self)
        return True

    @callback
    def _check_schedule_clash(self) -> None:
        if reboot_near_updates(self.options):
            ir.async_create_issue(
                self.hass,
                DOMAIN,
                ISSUE_REBOOT_NEAR_UPDATES,
                is_fixable=False,
                severity=ir.IssueSeverity.WARNING,
                translation_key=ISSUE_REBOOT_NEAR_UPDATES,
                translation_placeholders={
                    "rb_day": str(self.options["rb_day"]),
                    "upd_day": f"{self.options['os_day']} / {self.options['other_day']}",
                },
            )
        else:
            ir.async_delete_issue(self.hass, DOMAIN, ISSUE_REBOOT_NEAR_UPDATES)

    @callback
    def async_set_option(self, key: str, value) -> None:
        """Save one setting (from a device-page entity)."""
        new = {**DEFAULT_OPTIONS, **self.entry.options, key: value}
        new = self._follow_os(new, key)
        self.hass.config_entries.async_update_entry(self.entry, options=new)

    def _follow_os(self, opts: dict, key: str) -> dict:
        """Other Updates follows OS Updates: start = OS start + hours (same
        day, or the next day past midnight); stop-by keeps the window length.
        Changing Other's own day / start by hand turns following off."""
        if not opts.get(CONF_OTHER_FOLLOW_OS):
            return opts
        if key in ("other_day", "other_start"):
            self.tracker.log("Other Updates: schedule changed by hand – no longer follows OS Updates")
            return {**opts, CONF_OTHER_FOLLOW_OS: False}
        if key not in ("os_day", "os_start", CONF_OTHER_FOLLOW_OS, CONF_OTHER_FOLLOW_HOURS):
            return opts

        def minutes(value: str) -> int:
            h, m, *_ = (int(p) for p in str(value).split(":") + ["0"])
            return h * 60 + m

        os_start = minutes(opts["os_start"])
        length = (minutes(opts["other_stop"]) - minutes(opts["other_start"])) % (24 * 60) or 24 * 60
        start = os_start + int(opts.get(CONF_OTHER_FOLLOW_HOURS) or 0) * 60
        day = int(opts["os_day"])
        if start >= 24 * 60:
            start -= 24 * 60
            if day < 28:
                day += 1
            else:
                self.tracker.log(
                    "Other Updates: OS Updates + hours passes midnight on the 28th – the day can't move "
                    "to the 29th, so Other Updates keeps the 28th (it starts before OS Updates that day)"
                )
        stop = (start + length) % (24 * 60)
        hhmm = lambda m: f"{m // 60:02d}:{m % 60:02d}:00"  # noqa: E731
        new = {**opts, "other_day": day, "other_start": hhmm(start), "other_stop": hhmm(stop)}
        if (new["other_day"], new["other_start"], new["other_stop"]) != (
            opts["other_day"], opts["other_start"], opts["other_stop"]
        ):
            self.tracker.log(
                f"Other Updates now starts {hhmm(start)[:5]} on the {day}{_suffix(day)} "
                f"(follows OS Updates + {int(opts.get(CONF_OTHER_FOLLOW_HOURS) or 0)} h), stop-by {hhmm(stop)[:5]}"
            )
        return new

    @callback
    def async_set_integration_option(self, key: str, domain: str, value) -> None:
        """Save one per-integration setting (mode / age dicts)."""
        current = dict(self.options.get(key) or {})
        current[domain] = value
        self.async_set_option(key, current)

    @callback
    def async_set_watchdog_option(self, subentry_id: str, key: str, value) -> None:
        """Save one watchdog setting (from its device page)."""
        sub = self.entry.subentries[subentry_id]
        self.hass.config_entries.async_update_subentry(
            self.entry, sub, data={**sub.data, key: value}
        )

    # ----------------------------------------------------------- modules
    def module_on(self, kind: str) -> bool:
        return bool(self.options[CONF_MOD_OS if kind == UPD_OS else CONF_MOD_OTHER])

    @property
    def updates_module(self) -> bool:
        return self.module_on(UPD_OS) or self.module_on(UPD_OTHER)

    @property
    def active_updaters(self) -> list[Updater]:
        return [u for k, u in self.updaters.items() if self.module_on(k)]

    @property
    def reboot_module(self) -> bool:
        return bool(self.options[CONF_MOD_REBOOT])

    @property
    def watchdog_module(self) -> bool:
        return bool(self.options[CONF_MOD_WATCHDOGS])

    @property
    def health_module(self) -> bool:
        return bool(self.options.get(CONF_MOD_HEALTH))

    def switch_on(self, key: str) -> bool:
        return bool(self.store.data["switches"].get(key, True))

    @callback
    def set_switch(self, key: str, value: bool) -> None:
        self.store.data["switches"][key] = value
        self.store.save()
        if key.startswith("watchdog_"):
            wd = self.watchdogs.get(key.removeprefix("watchdog_"))
            if wd:
                wd.evaluate()
        self.async_notify_entities()

    @property
    def reboot_enabled(self) -> bool:
        return self.reboot_module and self.switch_on("maintenance_reboot")

    @property
    def watchdogs_enabled(self) -> bool:
        return self.watchdog_module

    # -------------------------------------------------------------- setup
    @callback
    def run_all(self, ignore_age: bool = False) -> bool:
        """OS Updates now; Other Updates starts with it and waits until OS
        Updates (and any reboot it needs) is done, then runs."""
        os_upd, other = self.updaters.get(UPD_OS), self.updaters.get(UPD_OTHER)
        if (os_upd and os_upd.active) or (other and other.active):
            self.tracker.log("Run all now pressed, but updates are already running")
            return False
        self.tracker.log("Run all now: OS Updates, then Other Updates"
                         + (" – ignoring release ages" if ignore_age else ""))
        started = False
        for upd in (os_upd, other):  # OS first, so Other sees it busy and waits for it
            if upd is not None and self.module_on(upd.kind):
                started = upd.start(kind="manual", ignore_age=ignore_age) or started
        return started

    def prune_watchdog_data(self) -> None:
        """0.3.6: remembered state and Repairs of watchdogs that were deleted."""
        from homeassistant.helpers import issue_registry as ir

        valid = {sub.subentry_id for sub in self.entry.subentries.values() if sub.subentry_type == SUBENTRY_WATCHDOG}
        data = self.store.data
        changed = False
        for key in [k for k in data.get("watchdogs", {}) if k not in valid]:
            data["watchdogs"].pop(key)
            changed = True
        for key in [k for k in data.get("switches", {}) if k.startswith("watchdog_") and k[9:] not in valid]:
            data["switches"].pop(key)
            changed = True
        for dom, issue_id in list(ir.async_get(self.hass).issues):
            if dom == DOMAIN and issue_id.startswith(("watchdog_limit_", "watchdog_integration_limit_")) \
                    and issue_id.rsplit("_", 1)[-1] not in valid:
                ir.async_delete_issue(self.hass, DOMAIN, issue_id)
        if changed:
            self.store.save()

    async def async_setup(self) -> None:
        await self.store.async_load()
        from .migrate import migrate_store

        if migrate_store(self.store.data):
            await self.store.flush()
        for upd in self.active_updaters:
            upd.async_start()
        await self._async_load_integration_names()
        if self.module_on(UPD_OTHER):
            self.integration_entities = set(self.integration_domains())
        if self.reboot_module:
            self.reboot.async_start()
        if self.health_module and self.health.pick_mode:
            self.health_pick_domains = set(self.health.domains())
        self.health.async_start()  # always: each watch switch is checked every minute
        if self.watchdog_module:
            for sub in self.entry.subentries.values():
                if sub.subentry_type == SUBENTRY_WATCHDOG:
                    self.watchdogs[sub.subentry_id] = make_watchdog(self.hass, self, sub)
        self._unsubs.append(
            async_track_time_interval(self.hass, self._hourly, timedelta(hours=1))
        )
        if self.active_updaters:
            self._unsubs.append(async_track_time_change(self.hass, self._heads_up_tick, second=0))
        # pending counts / previews follow every update entity live
        self._unsubs.append(
            self.hass.bus.async_listen(
                EVENT_STATE_CHANGED, self._on_update_entity_changed, event_filter=_is_update_entity
            )
        )
        self._check_schedule_clash()

        if self.hass.state is CoreState.running:
            # Reload / install while running: no startup grace or resume
            self.started_at = dt_util.utcnow() - timedelta(days=1)
            self._start_running(resume=False)
        else:
            # kept apart from _unsubs: once it has fired it removes itself,
            # and removing it again on unload would log an error
            self._started_unsub = self.hass.bus.async_listen_once(
                EVENT_HOMEASSISTANT_STARTED, self._on_ha_started
            )

    @callback
    def _on_ha_started(self, _event) -> None:
        self._started_unsub = None
        self.started_at = dt_util.utcnow()
        self._start_running(resume=True)

    @callback
    def _on_update_entity_changed(self, _event: Event) -> None:
        """Debounced: refresh pending counts / previews / next run."""
        if self._refresh_unsub is None:
            self._refresh_unsub = async_call_later(self.hass, 2, self._refresh_entities)

    @callback
    def _refresh_entities(self, _now) -> None:
        self._refresh_unsub = None
        self.async_notify_entities()

    @callback
    def _start_running(self, resume: bool) -> None:
        for wd in self.watchdogs.values():
            wd.async_start()
        self._hourly(None)
        if resume and self.updates_module:
            self._unsubs.append(
                async_call_later(self.hass, STARTUP_DELAY, self._on_startup_delay)
            )
            when = dt_util.utcnow() + timedelta(seconds=STARTUP_DELAY)
            for upd in self.active_updaters:
                if upd.awaiting_resume:
                    upd.set_resuming(when)
        elif self.updates_module:
            # e.g. a reload while a run was waiting to resume
            self.hass.async_create_task(self._resume_and_catch_up())

    @callback
    def _on_startup_delay(self, _now) -> None:
        """Runs on the event loop (a plain lambda would run in a thread)."""
        self.hass.async_create_task(self._delayed_start())

    async def _delayed_start(self) -> None:
        self._hourly(None)
        await self._resume_and_catch_up()

    async def _resume_and_catch_up(self) -> None:
        """Carry on interrupted runs (OS Updates first), then start any
        scheduled run whose start time was missed while HA was down."""
        for upd in sorted(self.active_updaters, key=lambda u: u.kind != UPD_OS):
            if upd.awaiting_resume:
                await upd.async_on_started()
        self._catch_up_missed()

    @callback
    def _catch_up_missed(self) -> None:
        for upd in sorted(self.active_updaters, key=lambda u: u.kind != UPD_OS):
            upd.catch_up_missed()

    async def async_unload(self) -> None:
        from .dashboard import async_remove_dashboard

        async_remove_dashboard(self)
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()
        if self._started_unsub is not None:
            self._started_unsub()
            self._started_unsub = None
        if self._refresh_unsub is not None:
            self._refresh_unsub()
            self._refresh_unsub = None
        for upd in self.updaters.values():
            await upd.async_stop()
        await self.reboot.async_stop()
        self.health.async_stop()
        for wd in self.watchdogs.values():
            wd.async_stop()
        await self.store.flush()

    # ------------------------------------------------------------ helpers
    @callback
    def async_notify_entities(self) -> None:
        async_dispatcher_send(self.hass, SIGNAL_UPDATE)

    def seconds_since_start_needed(self, grace: int) -> float:
        """Seconds left of a grace period after HA started (0 if over)."""
        if self.started_at is None:
            return grace
        left = grace - (dt_util.utcnow() - self.started_at).total_seconds()
        return max(left, 0)

    def busy(self) -> bool:
        """Is anything actually installing right now? (always live)"""
        if any(u.installing_groups for u in self.updaters.values()):
            return True
        return any(
            is_truthy_progress(s.attributes.get("in_progress"))
            for s in self.hass.states.async_all("update")
        )

    @property
    def any_run_active(self) -> bool:
        return any(u.active for u in self.updaters.values())

    def partner_busy(self, kind: str) -> list[str]:
        partner = self.updaters[UPD_OTHER if kind == UPD_OS else UPD_OS]
        return ["the other update device"] if partner.installing_groups else []

    def busy_for_watchdog(self, entity_id: str) -> bool:
        """Should a watchdog for `entity_id` hold off right now?

        Yes while Core / OS / an add-on / Marketplace item is installing (they restart
        what is being watched), or while an OTA is running on the watchdog's
        own Zigbee / Z-Wave network – but only up to the item timeout, so a
        stuck "in progress" flag can't switch a watchdog off for days.
        """
        for upd in self.updaters.values():
            if upd.installing_groups & ({"core", "os"} | PHASE1_GROUPS):
                return True
            # coordinator firmware takes its bridge offline, and HA can't tell
            # which bridge a coordinator serves: every watchdog holds off
            if upd.installing_domains & set(COORDINATOR_PLATFORMS):
                return True
        reg = er.async_get(self.hass)
        for s in self.hass.states.async_all("update"):
            if is_truthy_progress(s.attributes.get("in_progress")):
                ent = reg.async_get(s.entity_id)
                if ent and ent.platform in COORDINATOR_PLATFORMS:
                    return True
        lane, _ = lane_of(self.hass, entity_id)
        if lane == "other":
            return False
        busy = [
            s.entity_id for s in self.hass.states.async_all("update")
            if is_truthy_progress(s.attributes.get("in_progress")) and lane_of(self.hass, s.entity_id)[0] == lane
        ]
        now = dt_util.utcnow()
        if not busy:
            self._network_busy_since.pop(lane, None)
            return False
        since = self._network_busy_since.setdefault(lane, now)
        return (now - since) < timedelta(minutes=int(self.options[CONF_OTHER_TIMEOUT]))

    # ------------------------------------------------------- integrations
    async def _async_load_integration_names(self) -> None:
        from homeassistant.loader import async_get_integration

        domains = self.updaters[UPD_OTHER].integration_domains() | set((self.options.get(CONF_OTHER_INT_MODE) or {}).keys())
        domains |= {e.domain for e in self.hass.config_entries.async_entries()}  # health report names
        for domain in domains:
            if domain in self.integration_names:
                continue
            try:
                self.integration_names[domain] = (await async_get_integration(self.hass, domain)).name
            except Exception:  # noqa: BLE001
                self.integration_names[domain] = domain

    def integration_name(self, domain: str) -> str:
        return self.integration_names.get(domain) or domain.replace("_", " ").title()

    def integration_domains(self) -> list[str]:
        """Integrations that get a dropdown + age on Other Updates."""
        found = set(self.updaters[UPD_OTHER].integration_domains())
        found |= set((self.options.get(CONF_OTHER_INT_MODE) or {}).keys())
        return sorted(found, key=lambda d: self.integration_name(d).lower())

    @callback
    def _check_new_health_integrations(self) -> None:
        """Pick list: a new integration gets its two switches (on) after
        one reload."""
        if not (self.health_module and self.health.pick_mode and self.platforms_ready):
            return
        new = set(self.health.domains()) - self.health_pick_domains
        if not new:
            return
        self.tracker.log(f"Health – Watch integrations: new integration(s) {', '.join(sorted(new))} – watched")
        self.health_pick_domains |= new
        self.hass.config_entries.async_schedule_reload(self.entry.entry_id)

    @callback
    def _check_new_integrations(self) -> None:
        """A new integration with update entities appeared: save its
        defaults and reload once so its dropdown + age are created."""
        if not self.module_on(UPD_OTHER) or not self.platforms_ready:
            return
        new = self.updaters[UPD_OTHER].integration_domains() - self.integration_entities
        if not new:
            return
        modes = dict(self.options.get(CONF_OTHER_INT_MODE) or {})
        ages = dict(self.options.get(CONF_OTHER_INT_AGE) or {})
        orders = dict(self.options.get(CONF_OTHER_INT_ORDER) or {})
        for d in new:
            modes.setdefault(d, default_int_mode(d))  # Zigbee / Z-Wave / Matter: any time
            ages.setdefault(d, 0)
            orders.setdefault(d, default_int_order(d))  # ... and order 3
        self.tracker.log(f"New integration(s) with updates: {', '.join(sorted(new))}")
        self.hass.config_entries.async_update_entry(
            self.entry,
            options={**self.entry.options, CONF_OTHER_INT_MODE: modes, CONF_OTHER_INT_AGE: ages,
                     CONF_OTHER_INT_ORDER: orders},
        )
        self.integration_entities |= new  # avoid repeating before the reload
        self.hass.config_entries.async_schedule_reload(self.entry.entry_id)

    # ------------------------------------------------------------- alerts
    def alert_ups(self, title: str) -> None:
        if self.options.get(CONF_EMAIL_UPS):
            self.notifier.send(f"{title} postponed – on UPS battery",
                               "The house was running on UPS battery when updates were due, so they were postponed.",
                               kind="ups", url=URL_INTEGRATION)

    def alert_problem(self, subject: str, body: str) -> None:
        if self.options.get(CONF_EMAIL_PROBLEMS):
            self.notifier.send(subject, body, kind="problem", url=URL_REPAIRS)

    async def async_alert_watchdog_reboot(self, name: str) -> None:
        """Sent (awaited) before the reboot so it gets out first."""
        if self.options.get(CONF_EMAIL_WD_REBOOT) and self.notifier.configured:
            await self.notifier.async_send(
                f"Watchdog {name} rebooted the host",
                f"Watchdog {name} hit its restart limit and rebooted the host.",
                kind="watchdog_reboot", url=URL_REPAIRS,
            )

    def alert_run_end(self, upd: Updater, run: dict) -> None:
        """One email at the end of a run, per the summary / problems settings."""
        results = run.get("results", {}).values()
        failed = [r for r in results if r.get("result") in (R_FAILED, R_TIMED_OUT)]
        waiting = [r for r in results if r.get("result") == R_TOO_NEW]
        reason = str(run.get("reason") or "")
        if reason.startswith(("Postponed: running on UPS", "Reboot postponed: running on UPS")):
            return  # covered by "Email – UPS on battery during a run"
        # a run only ends "unfinished" after its last night (lanes wait for
        # the next night inside the run), so this is a real "left over"
        problem = run.get("state") != S_DONE or bool(failed)
        mode = self.options.get(CONF_EMAIL_SUMMARY, SUMMARY_OFF)
        send = (problem and (self.options.get(CONF_EMAIL_PROBLEMS) or mode != SUMMARY_OFF)) or (
            mode == SUMMARY_EVERY
        ) or (mode != SUMMARY_OFF and bool(waiting) and any(r.get("catchup") for r in results))
        if not send:
            return
        device = upd.title.split("– ")[-1]
        subject = f"{device}: {run.get('reason')}"
        body = upd.summary_text(run, run.get("reason", "")).replace("**", "")
        self.notifier.send(subject, body, short=_run_short(run), kind=f"run_{upd.kind}", url=URL_INTEGRATION)

    def watchdogs_not_ok(self) -> list:
        """Watchdogs that are switched on and not OK."""
        return [
            wd for wd in sorted(self.watchdogs.values(), key=lambda w: w.name.lower())
            if wd.status not in ("OK", "Off")
        ]

    # ---------------------------------------------------------------- UPS
    def ups_candidates(self) -> dict[str, str]:
        """UPS entities found on this box: {entity_id: friendly name}.

        Found by the integration they come from (NUT, APC UPS Daemon), not by
        name, so a UPS device called anything ("Server-Equipment") shows up.
        """
        reg = er.async_get(self.hass)
        out: dict[str, str] = {}
        for entry in reg.entities.values():
            if entry.disabled_by or entry.platform == DOMAIN:
                continue
            uid = entry.unique_id or ""
            label = None
            if entry.platform == "nut" and entry.domain == "sensor":
                if uid.endswith("_ups.status"):
                    label = "status codes"
                elif uid.endswith("_ups.status.display"):
                    label = "status"
            elif entry.platform == "apcupsd" and entry.domain == "sensor" and uid.endswith("_status"):
                label = "status"
            if label:
                state = self.hass.states.get(entry.entity_id)
                name = str(state.attributes.get("friendly_name")) if state else (entry.name or entry.original_name or entry.entity_id)
                out[entry.entity_id] = name
        # binary sensors that say mains / UPS power (not this integration's own)
        for state in self.hass.states.async_all("binary_sensor"):
            eid = state.entity_id
            if eid in out or eid.startswith(f"binary_sensor.{DOMAIN}_"):
                continue
            ent = reg.async_get(eid)
            if ent and ent.platform == DOMAIN:
                continue
            name = str(state.attributes.get("friendly_name") or eid)
            low = f"{eid} {name}".lower()
            if state.attributes.get("device_class") in ("power", "plug") and (
                "ups" in low.replace("_", " ").split() or "mains power" in low or "utility power" in low
            ):
                out[eid] = name
        configured = self.options.get(CONF_UPS_ENTITY)
        if configured and configured not in out:
            st = self.hass.states.get(configured)
            out[configured] = str(st.attributes.get("friendly_name") or configured) if st else configured
        return dict(sorted(out.items(), key=lambda i: i[1].lower()))

    def on_battery(self) -> bool:
        """Is the house running on UPS battery right now?"""
        eid = self.options.get(CONF_UPS_ENTITY)
        if not eid:
            return False
        state = self.hass.states.get(eid)
        if state is None or state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
            return False
        value = state.state.strip().lower()
        custom = [str(v).strip().lower() for v in self.options.get(CONF_UPS_STATES) or [] if str(v).strip()]
        if custom:
            # "Counts as on battery when the state is" (gear) overrides the built-in rules
            return value in custom
        if state.domain == "binary_sensor":
            name = f"{eid} {state.attributes.get('friendly_name', '')}".lower()
            if state.attributes.get("device_class") in ("power", "plug") and "battery" not in name:
                return value == "off"  # mains power lost
            return value == "on"  # "on battery" sensors
        tokens = value.replace(",", " ").split()
        return (
            "ob" in tokens  # NUT: OB, OB DISCHRG, OB LB
            or "onbatt" in value  # apcupsd
            or "on battery" in value
            or "on_battery" in value
        )

    # ------------------------------------------------------------- health
    def health_entities(self) -> list[str]:
        """Watchdog entities + extra entities picked under the gear."""
        # add-on watchdogs only: an integration watchdog's (often cloud) entities
        # shouldn't stop an update run
        ents = [wd.entity_id for wd in self.watchdogs.values() if wd.kind == "addon"]
        for eid in self.options.get(CONF_HEALTH_ENTITIES) or []:
            if eid not in ents:
                ents.append(eid)
        return ents

    def unhealthy_entities(self) -> list[str]:
        """Health entities that are down right now."""
        bad = []
        by_entity = {wd.entity_id: wd for wd in self.watchdogs.values() if wd.kind == "addon"}
        for eid in self.health_entities():
            state = self.hass.states.get(eid)
            wd = by_entity.get(eid)
            if wd is not None:
                if wd.is_bad(state):
                    bad.append(eid)
            elif state is None or state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
                bad.append(eid)
        return bad

    # ------------------------------------------- shared host reboot (watchdogs)
    def watchdog_reboot_allowed(self) -> bool:
        """One host reboot per cooldown across all watchdogs."""
        last = self.store.data.get("last_watchdog_reboot")
        when = dt_util.parse_datetime(last) if last else None
        hours = self.options.get(CONF_WD_HOST_REBOOT_HOURS, 12)
        return not when or dt_util.utcnow() - when > timedelta(hours=hours)

    def is_own_update_entity(self, entity_id: str) -> bool:
        """Is this the HACS update entity for this integration?"""
        if entity_id == self.own_update_entity:
            return True
        if DOMAIN in entity_id:
            return True
        state = self.hass.states.get(entity_id)
        name = str(state.attributes.get("friendly_name", "")) if state else ""
        return NAME.lower() in name.lower()

    # ------------------------------------------------------------- hourly
    @callback
    def _heads_up_tick(self, now: datetime) -> None:
        """Email – Heads-up day before: at the heads-up time, the day before a
        scheduled run, email what it would install (one email for both)."""
        if not self.options.get(CONF_EMAIL_HEADSUP) or not self.notifier.configured:
            return
        now = dt_util.as_local(now)
        h, m, *_ = (int(p) for p in str(self.options.get(CONF_EMAIL_HEADSUP_TIME) or "07:00").split(":"))
        if (now.hour, now.minute) != (h, m):
            return
        tomorrow = now.date() + timedelta(days=1)
        sent = self.store.data.setdefault("heads_up_sent", None)
        if sent == tomorrow.isoformat():
            return
        runs = []
        for upd in self.active_updaters:
            if not upd.enabled:
                continue
            nxt = upd.next_run(now)
            if nxt is not None and dt_util.as_local(nxt).date() == tomorrow:
                runs.append((upd, dt_util.as_local(nxt), upd.preview()))
        if not runs:
            return
        self.store.data["heads_up_sent"] = tomorrow.isoformat()
        self.store.save()
        count = sum(1 for _, _, items in runs for i in items if i["plan"].startswith("will install"))
        if not count:
            self.tracker.log(f"Heads-up: nothing to install tomorrow ({tomorrow:%b %-d}) – no email sent")
            return
        body = heads_up_body(tomorrow, runs)
        short = "; ".join(
            f"{upd.title.split('– ')[-1]} {start:%H:%M}: "
            + ", ".join(i["name"] for i in items if i["plan"].startswith("will install"))
            for upd, start, items in runs
            if any(i["plan"].startswith("will install") for i in items)
        )
        self.notifier.send(f"Updates tomorrow – {count} to install", body, short=short, kind="heads_up",
                           url=URL_INTEGRATION)
        self.tracker.log(f"Heads-up email sent: {count} update(s) to install tomorrow ({tomorrow:%b %-d})")

    @callback
    def _hourly(self, _now) -> None:
        for upd in self.active_updaters:
            upd.record_seen()
        self._check_new_integrations()
        self._check_new_health_integrations()
        self._check_old_yaml()
        self._check_self_update()
        self._check_backups()
        self._check_internet()
        self._check_health_email()
        self.hass.async_create_task(self.async_check_self_update_automation())
        if _now is not None and self.started_at is not None and self.seconds_since_start_needed(STARTUP_DELAY) <= 0:
            self._catch_up_missed()
        self.async_notify_entities()

    # ------------------------------------------------------------- internet check
    def internet_entity(self) -> str | None:
        """The box's internet check: the gear pick, else the first Ping (ICMP)
        binary sensor."""
        picked = self.options.get(CONF_INTERNET_ENTITY)
        if picked:
            return picked
        reg = er.async_get(self.hass)
        for ent in reg.entities.values():
            if ent.platform == "ping" and ent.domain == "binary_sensor" and not ent.disabled_by:
                return ent.entity_id
        return None

    @callback
    def _check_health_email(self) -> None:
        """Repairs while a main switch is on with nothing set up to send with:
        Send emails -> the email form, Send app notifications -> pick a notify
        service."""
        for issue_id, wanted, ready in (
            (ISSUE_HEALTH_EMAIL, self.options.get(CONF_EMAIL_ENABLED), self.notifier.email_configured),
            (ISSUE_APP_MISSING, self.options.get(CONF_APP_ENABLED), self.notifier.notify_configured),
        ):
            if wanted and not ready:
                ir.async_create_issue(
                    self.hass, DOMAIN, issue_id, is_fixable=True,
                    severity=ir.IssueSeverity.WARNING, translation_key=issue_id,
                )
            else:
                ir.async_delete_issue(self.hass, DOMAIN, issue_id)

    @callback
    def _check_internet(self) -> None:
        """Repair while an integration watchdog wants the internet check but
        there's nothing to check with (Fix sets up Ping)."""
        need = sorted(
            wd.name
            for wd in self.watchdogs.values()
            if wd.kind == "integration" and wd.cfg.get(WD_INTERNET) and not wd.cfg.get(WD_REQUIRED)
        )
        if need and self.internet_entity() is None:
            ir.async_create_issue(
                self.hass,
                DOMAIN,
                ISSUE_INTERNET_MISSING,
                is_fixable=True,
                severity=ir.IssueSeverity.WARNING,
                translation_key=ISSUE_INTERNET_MISSING,
                translation_placeholders={"names": ", ".join(need)},
            )
        else:
            ir.async_delete_issue(self.hass, DOMAIN, ISSUE_INTERNET_MISSING)

    # ------------------------------------------------------------- self-update automation
    async def async_check_self_update_automation(self) -> None:
        """Repair when the Self Update automation is missing or older than the
        one this release carries (Fix creates / replaces it)."""
        try:
            status, have, bundled = await self_update.async_status(self.hass)
        except Exception as err:  # noqa: BLE001
            _LOGGER.debug("Couldn't read automations.yaml: %s", err)
            return
        self.self_update_status = status
        # boxes that created it before 0.3.3b3: add the label once (never again
        # if it's removed later)
        if status in (self_update.ST_CURRENT, self_update.ST_OUTDATED):
            self._tidy_self_update_automation(force=False)
        if status == self_update.ST_MISSING:
            ir.async_create_issue(
                self.hass, DOMAIN, ISSUE_SELF_UPDATE_MISSING, is_fixable=True,
                severity=ir.IssueSeverity.WARNING, translation_key=ISSUE_SELF_UPDATE_MISSING,
            )
        else:
            ir.async_delete_issue(self.hass, DOMAIN, ISSUE_SELF_UPDATE_MISSING)
        if status == self_update.ST_OUTDATED and have < (1, 1):
            # 1.1 uses the 0.3.6 entity IDs – the old one would think the integration failed to load
            try:
                await self_update.async_create_or_update(self.hass)
                self.tracker.log("Self Update automation updated to the new entity IDs")
                status, have, bundled = await self_update.async_status(self.hass)
            except Exception as err:  # noqa: BLE001
                _LOGGER.warning("Couldn't update the Self Update automation: %s", err)
        if status == self_update.ST_LEGACY:
            ir.async_create_issue(
                self.hass, DOMAIN, ISSUE_SELF_UPDATE_LEGACY, is_fixable=True,
                severity=ir.IssueSeverity.WARNING, translation_key=ISSUE_SELF_UPDATE_LEGACY,
            )
        else:
            ir.async_delete_issue(self.hass, DOMAIN, ISSUE_SELF_UPDATE_LEGACY)
        if status == self_update.ST_OUTDATED:
            ir.async_create_issue(
                self.hass, DOMAIN, ISSUE_SELF_UPDATE_OUTDATED, is_fixable=True,
                severity=ir.IssueSeverity.WARNING, translation_key=ISSUE_SELF_UPDATE_OUTDATED,
                translation_placeholders={
                    "have": self_update.version_text(have), "new": self_update.version_text(bundled),
                },
            )
        else:
            ir.async_delete_issue(self.hass, DOMAIN, ISSUE_SELF_UPDATE_OUTDATED)

    @callback
    def _tidy_self_update_automation(self, force: bool) -> None:
        """Maintenance label + Maintenance category: on every write, and once
        for an automation made by an earlier version (never again after that,
        so removing either sticks)."""
        changed = False
        for key, apply in (
            ("self_update_labelled", self_update.async_add_label),
            ("self_update_categorised", self_update.async_set_category),
        ):
            if (force or not self.store.data.get(key)) and apply(self.hass):
                self.store.data[key] = True
                changed = True
        if changed:
            self.store.save()

    async def async_write_self_update_automation(self) -> None:
        await self_update.async_create_or_update(self.hass)
        await self_update.async_turn_off_legacy(self.hass)
        self._tidy_self_update_automation(force=True)
        self.tracker.log("Self Update automation created / updated in Settings → Automations")
        await self.async_check_self_update_automation()

    @callback
    def _check_backups(self) -> None:
        """Repair while Home Assistant's automatic backups aren't set up.
        Only reads the backup settings; never changes them."""
        try:
            from homeassistant.components.backup import async_get_manager
            from homeassistant.components.backup.config import ScheduleRecurrence

            data = async_get_manager(self.hass).config.data
            set_up = data.schedule.recurrence != ScheduleRecurrence.NEVER and bool(data.create_backup.agent_ids)
        except Exception as err:  # noqa: BLE001
            _LOGGER.debug("Backup settings not readable: %s", err)
            return  # backup integration not loaded / changed: no opinion
        if set_up:
            ir.async_delete_issue(self.hass, DOMAIN, ISSUE_BACKUPS_NOT_SET_UP)
        else:
            ir.async_create_issue(
                self.hass,
                DOMAIN,
                ISSUE_BACKUPS_NOT_SET_UP,
                is_fixable=False,
                severity=ir.IssueSeverity.WARNING,
                translation_key=ISSUE_BACKUPS_NOT_SET_UP,
            )

    @callback
    def _check_old_yaml(self) -> None:
        active = sorted(
            s.entity_id
            for s in self.hass.states.async_all("automation")
            if s.entity_id.startswith(OLD_YAML_PREFIXES)
            and s.entity_id not in OLD_YAML_KEEP
            and s.state == STATE_ON
        )
        self.old_yaml = active
        if active:
            ir.async_create_issue(
                self.hass,
                DOMAIN,
                ISSUE_OLD_YAML,
                is_fixable=False,
                severity=ir.IssueSeverity.WARNING,
                translation_key=ISSUE_OLD_YAML,
                translation_placeholders={"automations": ", ".join(active)},
            )
        else:
            ir.async_delete_issue(self.hass, DOMAIN, ISSUE_OLD_YAML)

    @callback
    def _check_self_update(self) -> None:
        reg = er.async_get(self.hass)
        found = None
        for entry in reg.entities.values():
            if entry.domain != "update" or entry.platform not in MARKETPLACE_PLATFORMS:
                continue
            name = (entry.original_name or entry.name or "").lower()
            if DOMAIN in entry.entity_id or NAME.lower() in name:
                found = entry.entity_id
                break
        self.own_update_entity = found
        state = self.hass.states.get(found) if found else None
        self.own_update_available = bool(state and state.state == STATE_ON)
        if self.own_update_available:
            latest = state.attributes.get("latest_version") or ""
            seen = self.store.data.setdefault("self_seen", {})
            if latest not in seen:
                seen.clear()
                seen[latest] = dt_util.utcnow().isoformat()
                self.store.save()
            first = dt_util.parse_datetime(seen[latest])
            if first and dt_util.utcnow() - first >= timedelta(days=SELF_UPDATE_WAIT_DAYS):
                ir.async_create_issue(
                    self.hass,
                    DOMAIN,
                    ISSUE_SELF_UPDATE,
                    is_fixable=False,
                    severity=ir.IssueSeverity.WARNING,
                    translation_key=ISSUE_SELF_UPDATE,
                    translation_placeholders={"version": latest},
                )
                return
        ir.async_delete_issue(self.hass, DOMAIN, ISSUE_SELF_UPDATE)

    # --------------------------------------------------- watchdog detection
    def detect_watchdogs(self) -> list[dict]:
        """Suggest watchdogs for Z2M bridges and running-state sensors."""
        addons = supervisor.addons(self.hass)
        used = {
            sub.data.get("entity_id")
            for sub in self.entry.subentries.values()
            if sub.subentry_type == SUBENTRY_WATCHDOG
        }
        reg = er.async_get(self.hass)
        suggestions: list[dict] = []

        z2m_addons = {s: n for s, n in addons.items() if "zigbee2mqtt" in s.lower() or "zigbee2mqtt" in n.lower()}
        for state in self.hass.states.async_all("binary_sensor"):
            eid = state.entity_id
            if eid in used:
                continue
            if "connection_state" in eid and ("bridge" in eid or "zigbee2mqtt" in eid):
                name = str(state.attributes.get("friendly_name") or eid)
                addon, sure = _best_match(name + " " + eid, z2m_addons)
                suggestions.append(
                    {
                        "entity_id": eid,
                        "addon": addon,
                        "sure": sure,
                        "name": name.replace(" Connection state", "").replace(" connection state", ""),
                        "bad_states": ["off", "unavailable"],
                    }
                )
                continue
            entry = reg.async_get(eid)
            if entry and entry.platform == "hassio" and (entry.unique_id or "").endswith("_state"):
                slug = entry.unique_id.removesuffix("_state")
                if slug in addons and any(k in slug for k in ("mosquitto", "zwave", "zigbee", "matter")):
                    suggestions.append(
                        {
                            "entity_id": eid,
                            "addon": slug,
                            "name": addons[slug],
                            "sure": True,
                            "bad_states": ["off"],
                        }
                    )
        return suggestions


def _tokens(text: str) -> set[str]:
    return {t for t in re.split(r"[^a-z0-9]+", text.lower()) if t and t not in {"zigbee2mqtt", "bridge", "connection", "state", "binary", "sensor"}}


def _best_match(text: str, addons: dict[str, str]) -> tuple[str | None, bool]:
    """Pick the add-on whose slug/name shares the most words with text.

    Returns (slug, sure). Only one candidate is always sure; with several,
    it is sure only when one add-on clearly matches better than the rest.
    """
    if not addons:
        return None, False
    if len(addons) == 1:
        return next(iter(addons)), True
    words = _tokens(text)
    scores = sorted(
        ((len(words & _tokens(slug + " " + name)), slug) for slug, name in addons.items()),
        key=lambda i: (-i[0], i[1]),
    )
    best_score, best = scores[0]
    sure = best_score > 0 and best_score > scores[1][0]
    if best_score == 0:
        # no words in common: the main instance is usually the one whose
        # name has no extra words (e.g. "Zigbee2MQTT")
        plain = [slug for _, slug in scores if not _tokens(addons[slug]) - {"zigbee2mqtt"}]
        if not words and len(plain) == 1:
            return plain[0], True
    return best, sure


@callback
def _is_update_entity(event_data) -> bool:
    return str(event_data.get("entity_id", "")).startswith("update.")


def _suffix(day: int) -> str:
    if 10 <= day % 100 <= 20:
        return "th"
    return {1: "st", 2: "nd", 3: "rd"}.get(day % 10, "th")


def heads_up_body(day, runs) -> str:
    """The heads-up email: per updater, items grouped by what's planned."""
    lines = [
        f"Scheduled updates for {day:%A, %b %-d}. This is what would install if they ran now – "
        "new releases, release age and devices coming or going can still change it.",
    ]
    for upd, start, items in runs:
        lines += ["", f"{upd.title.split('– ')[-1]} – starts {start:%H:%M}"]
        groups: dict[str, list[str]] = {}
        for i in items:
            plan = i["plan"]
            extra = ""
            if plan.startswith("waiting – too new"):
                extra = plan[plan.find("(") :] if "(" in plan else ""
                plan = "Waiting – too new"
            else:
                plan = plan[:1].upper() + plan[1:]
            groups.setdefault(plan, []).append(f"  - {i['name']} ({i['type']}): {i['version']} {extra}".rstrip())
        if not groups:
            lines.append("  Nothing pending.")
        for plan in sorted(groups, key=lambda p: (not p.startswith("Will install"), p)):
            lines.append(f" {plan}:")
            lines += groups[plan]
    return "\n".join(lines)


URL_REPAIRS = "/config/repairs"
URL_INTEGRATION = "/config/integrations/integration/ha_auto_maintenance"


def _run_short(run: dict) -> str:
    """App version of a run summary: the reason and the counts."""
    counts: dict[str, int] = {}
    for r in (run.get("results") or {}).values():
        counts[r.get("result", "?")] = counts.get(r.get("result", "?"), 0) + 1
    words = {"installed": "installed", "failed": "failed", "timed_out": "timed out", "too_new": "too new"}
    parts = [f"{counts[k]} {w}" for k, w in words.items() if counts.get(k)]
    return f"{run.get('reason', '')}" + (f" – {', '.join(parts)}" if parts else "")
