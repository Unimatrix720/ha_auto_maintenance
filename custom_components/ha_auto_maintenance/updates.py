"""Auto Update engine.

One run per month. Progress is saved to storage before every step that can
restart Home Assistant (Core / OS installs, the final reboot), so the run
continues by itself after Home Assistant comes back.
"""

from __future__ import annotations

import asyncio
from datetime import date, datetime, time, timedelta
import logging
from typing import TYPE_CHECKING, Any

from homeassistant.components.update import UpdateEntityFeature
from homeassistant.const import STATE_OFF, STATE_ON, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er, issue_registry as ir
from homeassistant.helpers.event import async_track_time_change
from homeassistant.util import dt as dt_util

from . import supervisor
from .const import (
    APP_GROUPS,
    CONF_HEALTH_CHECK,
    CONF_HEALTH_WAIT,
    CONF_UPD_ADDON_BACKUP,
    CONF_UPD_ADDONS,
    CONF_UPD_AGE_FIRMWARE,
    CONF_UPD_AGE_APPS,
    CONF_UPD_AGE_SYSTEM,
    CONF_UPD_CORE,
    CONF_UPD_CORE_BACKUP,
    CONF_UPD_DAY,
    CONF_UPD_EXCLUDE,
    CONF_UPD_FIRMWARE,
    CONF_UPD_HACS,
    CONF_UPD_MAX_RESUMES,
    CONF_UPD_OS,
    CONF_UPD_PAUSE,
    CONF_UPD_REBOOT,
    CONF_UPD_RETRY_NIGHTS,
    CONF_UPD_START,
    CONF_UPD_STOP,
    CONF_UPD_TIMEOUT,
    DOMAIN,
    DONE_RESULTS,
    FAIL_STREAK_LIMIT,
    HISTORY_LENGTH,
    ISSUE_HEALTH_FAILED,
    GROUP_ADDON,
    GROUP_CORE,
    GROUP_FIRMWARE,
    GROUP_HACS,
    GROUP_ORDER,
    GROUP_OS,
    ISSUE_CORE_FAILED,
    ISSUE_ITEM_FAILING,
    ITEM_ATTEMPTS,
    R_EXCLUDED,
    R_FAILED,
    R_INSTALLED,
    R_INSTALLING,
    R_NOT_INSTALLABLE,
    R_TIMED_OUT,
    R_TOO_NEW,
    R_UP_TO_DATE,
    SYSTEM_GROUPS,
)

if TYPE_CHECKING:
    from .manager import Manager

_LOGGER = logging.getLogger(__name__)

PROGRESS_KEY = "updates"
TITLE = "HA Auto Maintenance – Updates"

# Run states
S_RUNNING = "running"
S_REBOOTING = "rebooting"
S_DONE = "done"
S_UNFINISHED = "unfinished"
S_STOPPED = "stopped"

GROUP_LABEL = {
    GROUP_CORE: "Core",
    GROUP_OS: "Operating System",
    GROUP_ADDON: "Add-ons",
    GROUP_HACS: "HACS",
    GROUP_FIRMWARE: "Firmware & other",
}

# Polling interval while waiting on installs (seconds); patched in tests
POLL = 15

# HACS update entities come from "hacs" or, on newer installs, "marketplace"
HACS_PLATFORMS = ("hacs", "marketplace")


def parse_time(value: str | time) -> time:
    """Parse HH:MM[:SS]."""
    if isinstance(value, time):
        return value
    parts = [int(p) for p in str(value).split(":")]
    while len(parts) < 3:
        parts.append(0)
    return time(parts[0], parts[1], parts[2])


def window(day: date, options: dict) -> tuple[datetime, datetime]:
    """Return (start, stop-by) for a run that starts on `day`."""
    tz = dt_util.get_default_time_zone()
    start = datetime.combine(day, parse_time(options[CONF_UPD_START]), tz)
    stop = datetime.combine(day, parse_time(options[CONF_UPD_STOP]), tz)
    if stop <= start:
        stop += timedelta(days=1)
    return start, stop


def reboot_near_updates(options: dict) -> bool:
    """Is the maintenance reboot within 24 h of the update window?"""
    if not (options.get("mod_updates", True) and options.get("mod_reboot", True)):
        return False
    base = date(2001, 1, 1)
    upd_start = datetime.combine(base.replace(day=int(options[CONF_UPD_DAY])), parse_time(options[CONF_UPD_START]))
    upd_stop = datetime.combine(base.replace(day=int(options[CONF_UPD_DAY])), parse_time(options[CONF_UPD_STOP]))
    if upd_stop <= upd_start:
        upd_stop += timedelta(days=1)
    upd_stop += timedelta(days=int(options.get(CONF_UPD_RETRY_NIGHTS, 0)))
    rb = datetime.combine(base.replace(day=int(options["rb_day"])), parse_time(options["rb_time"]))
    return upd_start - timedelta(hours=24) <= rb <= upd_stop + timedelta(hours=24)


def month_key(when: datetime) -> str:
    """Return YYYY-MM."""
    return f"{when.year:04d}-{when.month:02d}"


def is_truthy_progress(value: Any) -> bool:
    """Return True if an update entity's in_progress attribute means busy."""
    return value not in (None, False, 0)


class Updater:
    """Runs the monthly update."""

    def __init__(self, hass: HomeAssistant, manager: Manager) -> None:
        self.hass = hass
        self.mgr = manager
        self.status = "Idle"
        self.current: str | None = None
        self.installing = False
        self._task: asyncio.Task | None = None
        self._stop_requested = False
        self._unsubs: list = []
        self._last_unhealthy: list[str] = []

    # ------------------------------------------------------------ helpers
    @property
    def options(self) -> dict:
        return self.mgr.options

    @property
    def run(self) -> dict | None:
        return self.mgr.store.data.get("run")

    @property
    def active(self) -> bool:
        return self._task is not None and not self._task.done()

    @callback
    def async_start(self) -> None:
        """Start the daily schedule check."""
        t = parse_time(self.options[CONF_UPD_START])
        self._unsubs.append(
            async_track_time_change(
                self.hass, self._on_time, hour=t.hour, minute=t.minute, second=t.second
            )
        )

    @callback
    def reschedule(self) -> None:
        """Settings changed: move the daily check (a running run continues)."""
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()
        self.async_start()

    async def async_stop(self) -> None:
        """Stop listeners and any run (state is kept for resume)."""
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()
        if self.active:
            self._task.cancel()

    def _set_status(self, status: str, current: str | None = None) -> None:
        self.status = status
        self.current = current
        self.mgr.async_notify_entities()

    # --------------------------------------------------- classification
    def classify(self, entity_id: str) -> str | None:
        """Return the update group for an update entity, None to ignore."""
        reg = er.async_get(self.hass).async_get(entity_id)
        platform = reg.platform if reg else None
        uid = (reg.unique_id if reg else "") or ""
        if self.mgr.is_own_update_entity(entity_id):
            return None  # updated by the self-update automation
        if platform == "hassio":
            if uid == "home_assistant_core_version_latest":
                return GROUP_CORE
            if uid == "home_assistant_os_version_latest":
                return GROUP_OS
            if uid.startswith(("home_assistant_supervisor", "home_assistant_host")):
                return None
            return GROUP_ADDON
        if platform is None:
            if entity_id == "update.home_assistant_core_update":
                return GROUP_CORE
            if entity_id == "update.home_assistant_operating_system_update":
                return GROUP_OS
            if entity_id == "update.home_assistant_supervisor_update":
                return None
        if platform in HACS_PLATFORMS:
            return GROUP_HACS
        if platform == DOMAIN:
            return None
        return GROUP_FIRMWARE

    def enabled_groups(self, include: str = "all") -> set[str]:
        """Groups turned on in options, filtered by include."""
        o = self.options
        groups = set()
        if o[CONF_UPD_CORE]:
            groups.add(GROUP_CORE)
        if o[CONF_UPD_OS]:
            groups.add(GROUP_OS)
        if o[CONF_UPD_ADDONS]:
            groups.add(GROUP_ADDON)
        if o[CONF_UPD_HACS]:
            groups.add(GROUP_HACS)
        if o[CONF_UPD_FIRMWARE]:
            groups.add(GROUP_FIRMWARE)
        if include == "system":
            groups &= SYSTEM_GROUPS
        elif include == "apps":
            groups &= APP_GROUPS
        return groups

    def pending(self, include: str = "all") -> list[tuple[str, str]]:
        """Pending updates as [(entity_id, group)] in run order."""
        groups = self.enabled_groups(include)
        items: list[tuple[str, str, str]] = []
        for state in self.hass.states.async_all("update"):
            if state.state != STATE_ON:
                continue
            group = self.classify(state.entity_id)
            if group is None or group not in groups:
                continue
            name = str(state.attributes.get("friendly_name") or state.entity_id)
            items.append((state.entity_id, group, name.lower()))
        items.sort(key=lambda i: (GROUP_ORDER.index(i[1]), i[2]))
        return [(eid, group) for eid, group, _ in items]

    def preview(self) -> list[dict]:
        """What the next run would do with each pending update."""
        exclude = set(self.options.get(CONF_UPD_EXCLUDE) or [])
        groups = self.enabled_groups()
        out = []
        for state in self.hass.states.async_all("update"):
            if state.state != STATE_ON:
                continue
            group = self.classify(state.entity_id)
            if group is None:
                continue
            latest = state.attributes.get("latest_version")
            item = {
                "entity_id": state.entity_id,
                "name": str(state.attributes.get("friendly_name") or state.entity_id),
                "group": GROUP_LABEL[group],
                "version": f"{state.attributes.get('installed_version')} → {latest}",
            }
            features = int(state.attributes.get("supported_features", 0))
            age = self.min_age(group)
            if state.entity_id in exclude:
                item["plan"] = "excluded"
            elif group not in groups:
                item["plan"] = f"skipped ({GROUP_LABEL[group]} updates are off)"
            elif not features & UpdateEntityFeature.INSTALL:
                item["plan"] = "can't be installed automatically"
            elif age and latest and self.age_days(state.entity_id, latest) < age:
                left = age - self.age_days(state.entity_id, latest)
                item["plan"] = f"waiting – too new ({max(1, round(left))} more day(s))"
            else:
                item["plan"] = "will install"
            item["_order"] = (GROUP_ORDER.index(group), item["name"].lower())
            out.append(item)
        out.sort(key=lambda i: i.pop("_order"))
        return out

    def others_in_progress(self) -> list[str]:
        """Update entities reporting an install in progress."""
        return [
            s.entity_id
            for s in self.hass.states.async_all("update")
            if is_truthy_progress(s.attributes.get("in_progress"))
        ]

    def record_seen(self) -> None:
        """Remember when each new version was first seen (release age)."""
        seen = self.mgr.store.data.setdefault("seen", {})
        now = dt_util.utcnow().isoformat()
        changed = False
        for state in self.hass.states.async_all("update"):
            latest = state.attributes.get("latest_version")
            if state.state != STATE_ON or not latest:
                continue
            rec = seen.get(state.entity_id)
            if not rec or rec.get("version") != latest:
                seen[state.entity_id] = {"version": latest, "first": now}
                changed = True
        if changed:
            self.mgr.store.save()

    def age_days(self, entity_id: str, version: str) -> float:
        rec = self.mgr.store.data.get("seen", {}).get(entity_id)
        if not rec or rec.get("version") != version:
            return 0.0
        first = dt_util.parse_datetime(rec["first"])
        if first is None:
            return 0.0
        return (dt_util.utcnow() - first).total_seconds() / 86400

    # ---------------------------------------------------------- schedule
    def next_run(self, now: datetime | None = None) -> datetime | None:
        """Next scheduled start."""
        now = dt_util.as_local(now or dt_util.now())
        day = self.options[CONF_UPD_DAY]
        run = self.run
        candidates = []
        for months_ahead in range(0, 3):
            y, m = now.year, now.month + months_ahead
            while m > 12:
                m -= 12
                y += 1
            days = [day]
            if (
                months_ahead == 0
                and run
                and run.get("kind") == "scheduled"
                and run.get("month") == f"{y:04d}-{m:02d}"
                and run.get("state") == S_UNFINISHED
            ):
                days += [day + n for n in range(1, self.options[CONF_UPD_RETRY_NIGHTS] + 1)]
            for d in days:
                try:
                    start, _ = window(date(y, m, d), self.options)
                except ValueError:
                    continue
                if start > now and not self._already_done(start):
                    candidates.append(start)
            if candidates:
                return min(candidates)
        return None

    def _already_done(self, start: datetime) -> bool:
        run = self.run
        return bool(
            run
            and run.get("kind") == "scheduled"
            and run.get("month") == month_key(start)
            and run.get("state") in (S_DONE, S_STOPPED, S_RUNNING, S_REBOOTING)
        )

    def should_start(self, now: datetime) -> bool:
        """Is `now` a scheduled start?"""
        if not self.mgr.updates_enabled:
            return False
        day = self.options[CONF_UPD_DAY]
        run = self.run
        this_month = (
            run
            and run.get("kind") == "scheduled"
            and run.get("month") == month_key(now)
        )
        if now.day == day:
            return not (this_month and run.get("state") != S_UNFINISHED)
        retry = self.options[CONF_UPD_RETRY_NIGHTS]
        if day < now.day <= day + retry:
            return bool(this_month and run.get("state") == S_UNFINISHED)
        return False

    @callback
    def _on_time(self, now: datetime) -> None:
        now = dt_util.as_local(now)
        if self.active or not self.should_start(now):
            return
        self.start(kind="scheduled")

    # ------------------------------------------------------------- start
    def start(self, kind: str = "manual", include: str = "all") -> bool:
        """Start a run. Returns False if one is already running."""
        if self.active:
            return False
        now = dt_util.now()
        run = self.run
        reuse = (
            run
            and run.get("kind") == kind == "scheduled"
            and run.get("month") == month_key(now)
            and run.get("state") == S_UNFINISHED
        )
        if not reuse:
            deadline = None
            if kind == "scheduled":
                _, stop = window(now.date(), self.options)
                deadline = stop.isoformat()
            run = {
                "kind": kind,
                "include": include,
                "month": month_key(now),
                "started": dt_util.utcnow().isoformat(),
                "deadline": deadline,
                "state": S_RUNNING,
                "results": {},
                "current": None,
                "resumes": 0,
                "installed_any": False,
                "installed_since_restart": False,
            }
        else:
            _, stop = window(now.date(), self.options)
            run["deadline"] = stop.isoformat()
            run["state"] = S_RUNNING
            run["retry_night"] = True
            for res in run["results"].values():
                if res.get("result") in (R_FAILED, R_TIMED_OUT):
                    res["attempts"] = 0
        self.mgr.store.data["run"] = run
        self.mgr.store.save()
        self._stop_requested = False
        self.mgr.tracker.log(
            "Update run started" + (" (retry night)" if reuse else f" ({kind})")
        )
        self._task = self.hass.async_create_background_task(
            self._run(), f"{DOMAIN}_update_run"
        )
        return True

    def request_stop(self) -> None:
        """Finish the current item, then stop."""
        if self.active:
            self._stop_requested = True
            self._set_status("Stopping after current item", self.current)

    # ----------------------------------------------------------- resume
    async def async_on_started(self) -> None:
        """Called a while after Home Assistant has started."""
        run = self.run
        if not run:
            return
        if run.get("state") == S_REBOOTING:
            healthy = await self._health_gate(run, "after the final reboot", end=False)
            reason = (
                "Finished (after the final reboot)"
                if healthy
                else f"Finished – needs attention: {', '.join(self._last_unhealthy)} down after the final reboot"
            )
            run["state"] = S_DONE
            run["finished"] = dt_util.utcnow().isoformat()
            run["reason"] = reason
            self._add_history(run, reason)
            await self.mgr.store.flush()
            self._finish_summary(run, reason)
            return
        if run.get("state") != S_RUNNING:
            return
        self._check_interrupted(run)
        run["resumes"] = run.get("resumes", 0) + 1
        run["installed_since_restart"] = False
        if run["resumes"] > self.options[CONF_UPD_MAX_RESUMES]:
            await self._end(run, S_STOPPED, "Stopped: too many interruptions")
            return
        deadline = dt_util.parse_datetime(run["deadline"]) if run.get("deadline") else None
        if deadline and dt_util.utcnow() > deadline:
            await self._end(run, S_UNFINISHED, "Stop-by time passed during a restart")
            return
        self.mgr.store.save()
        self.mgr.tracker.log(f"Update run resumed after restart ({run['resumes']})")
        self._stop_requested = False
        self._task = self.hass.async_create_background_task(
            self._run(resumed=True), f"{DOMAIN}_update_run"
        )

    def _check_interrupted(self, run: dict) -> None:
        """Work out what happened to the item that was installing."""
        eid = run.get("current")
        run["current"] = None
        if not eid:
            return
        res = run["results"].get(eid, {})
        state = self.hass.states.get(eid)
        target = res.get("to")
        installed = state is not None and (
            state.state == STATE_OFF
            or (target and state.attributes.get("installed_version") == target)
        )
        if installed:
            res["result"] = R_INSTALLED
            run["installed_any"] = True
            self.mgr.tracker.log(
                f"Installed {res.get('name', eid)} {res.get('from')} → {target}", eid
            )
        elif res.get("attempts", 0) >= ITEM_ATTEMPTS:
            res["result"] = R_FAILED
            res["error"] = "Interrupted by a restart and still not installed"
        else:
            res["result"] = "interrupted"
        run["results"][eid] = res

    # --------------------------------------------------------------- run
    async def _run(self, resumed: bool = False) -> None:
        run = self.run
        try:
            if resumed:
                if not await self._health_gate(run, "after the restart"):
                    return
            elif not await self._health_gate(
                run,
                "before starting",
                fail_state=S_UNFINISHED,
                fail_reason="Postponed: health check failed before starting",
            ):
                return
            await self._run_inner(run)
        except asyncio.CancelledError:
            # Home Assistant is stopping (e.g. Core update) - state is saved
            raise
        except Exception as err:  # noqa: BLE001
            _LOGGER.exception("Update run failed")
            await self._end(run, S_UNFINISHED, f"Stopped by an error: {err}")
        finally:
            self.installing = False

    def _past_deadline(self, run: dict) -> bool:
        if not run.get("deadline"):
            return False
        deadline = dt_util.parse_datetime(run["deadline"])
        return deadline is not None and dt_util.utcnow() > deadline

    async def _run_inner(self, run: dict) -> None:
        o = self.options
        include = run.get("include", "all")
        self.record_seen()

        while True:
            self._settle_timed_out(run)
            plan = self.pending(include)
            # items already handled this run are skipped
            todo = []
            for eid, group in plan:
                res = run["results"].get(eid)
                if res and res.get("result") in DONE_RESULTS | {R_TOO_NEW}:
                    continue
                if res and res.get("result") in (R_FAILED, R_TIMED_OUT) and res.get(
                    "attempts", 0
                ) >= ITEM_ATTEMPTS:
                    continue
                todo.append((eid, group))
            if not todo:
                break
            eid, group = todo[0]
            total = len([r for r in run["results"].values() if r.get("result") != R_EXCLUDED]) + len(todo)
            step = total - len(todo) + 1

            if self._stop_requested:
                await self._end(run, S_STOPPED, "Stopped by request")
                return
            if self._past_deadline(run):
                await self._end(run, S_UNFINISHED, "Stop-by time reached")
                return
            if self.mgr.on_battery():
                await self._end(run, S_UNFINISHED, "Postponed: running on UPS battery")
                return

            state = self.hass.states.get(eid)
            name = str(state.attributes.get("friendly_name") or eid) if state else eid
            latest = state.attributes.get("latest_version") if state else None
            installed_ver = state.attributes.get("installed_version") if state else None
            base = {"name": name, "group": group, "from": installed_ver, "to": latest}

            # read every item so a change during the run applies straight away
            if eid in set(o.get(CONF_UPD_EXCLUDE) or []):
                run["results"][eid] = {**base, "result": R_EXCLUDED}
                continue
            features = int(state.attributes.get("supported_features", 0)) if state else 0
            if not features & UpdateEntityFeature.INSTALL:
                run["results"][eid] = {**base, "result": R_NOT_INSTALLABLE}
                continue
            min_age = self.min_age(group)
            if min_age and latest and self.age_days(eid, latest) < min_age:
                run["results"][eid] = {**base, "result": R_TOO_NEW}
                self.mgr.tracker.log(
                    f"Skipped {name} {latest}: released less than {min_age} day(s) ago", eid
                )
                continue

            # never start while another install is running
            if not await self._wait_for_others(run, eid, name):
                if self._past_deadline(run):
                    await self._end(run, S_UNFINISHED, "Stop-by time reached")
                else:
                    await self._end(
                        run, S_UNFINISHED, "Another install was still running – continuing on the retry night"
                    )
                return

            attempts = run["results"].get(eid, {}).get("attempts", 0) + 1
            run["results"][eid] = {**base, "result": R_INSTALLING, "attempts": attempts}
            run["current"] = eid
            self._set_status(f"Installing {name}", eid)
            self.mgr.tracker.progress(
                PROGRESS_KEY,
                TITLE,
                f"Installing **{name}** ({GROUP_LABEL[group]}) {installed_ver} → {latest}",
                step,
                total,
            )
            if group in SYSTEM_GROUPS:
                # Core restarts HA, OS reboots the host: save first
                await self.mgr.store.flush()
            else:
                self.mgr.store.save()

            result, error = await self._install(eid, group, latest)
            res = run["results"][eid]
            res["result"] = result
            if error:
                res["error"] = error
            run["current"] = None
            if result == R_INSTALLED:
                run["installed_any"] = True
                if group not in SYSTEM_GROUPS:
                    run["installed_since_restart"] = True
                self.mgr.tracker.log(f"Installed {name} {installed_ver} → {latest}", eid)
            else:
                self.mgr.tracker.log(f"{name}: {result}{f' – {error}' if error else ''}", eid)
            self.mgr.store.save()
            self._set_status("Running")
            if result == R_INSTALLED and group not in SYSTEM_GROUPS:
                if not await self._health_gate(run, f"after {name}"):
                    return
            await asyncio.sleep(o[CONF_UPD_PAUSE])

        # ---- finish
        if run.get("installed_since_restart") and o[CONF_UPD_REBOOT]:
            # last check: nothing installing, not on battery
            if not await self._wait_for_others(run, None, "the final reboot"):
                await self._end(run, S_UNFINISHED, "Reboot postponed: an install was still running")
                return
            if self.mgr.on_battery():
                await self._end(run, S_UNFINISHED, "Reboot postponed: running on UPS battery")
                return
            run["state"] = S_REBOOTING
            self._add_history(run, "Rebooting to finish")
            await self.mgr.store.flush()
            self._set_status("Rebooting")
            self.mgr.tracker.progress(
                PROGRESS_KEY, TITLE, "All items handled – rebooting to finish…"
            )
            self.mgr.tracker.log("Rebooting to finish the update run")
            if supervisor.is_supervised(self.hass):
                await supervisor.reboot_host(self.hass)
            else:
                await supervisor.restart_ha(self.hass)
            return
        await self._end(run, S_DONE, "Finished")

    async def _wait_for_others(self, run: dict, eid: str | None, name: str) -> bool:
        """Wait (up to the item timeout) for any install to finish.

        Includes the item itself: an install that timed out on our side may
        still be running on the device (e.g. a Zigbee OTA) and must never be
        started again on top of itself. Returns False if something is still
        installing when the wait ends.
        """
        limit = dt_util.utcnow() + timedelta(minutes=self.options[CONF_UPD_TIMEOUT])
        while True:
            busy = self.others_in_progress()
            if not busy:
                return True
            if dt_util.utcnow() > limit or self._past_deadline(run):
                self.mgr.tracker.log(f"Still installing: {', '.join(busy)} – not starting {name}")
                return False
            self._set_status(f"Waiting for {busy[0]} before {name}", eid)
            await asyncio.sleep(POLL)

    def _settle_timed_out(self, run: dict) -> None:
        """An item that timed out but finished later counts as installed."""
        for eid, res in run.get("results", {}).items():
            if res.get("result") == R_TIMED_OUT and self._is_done(eid, res.get("to")):
                res["result"] = R_INSTALLED
                res.pop("error", None)
                run["installed_any"] = True
                if res.get("group") not in SYSTEM_GROUPS:
                    run["installed_since_restart"] = True
                self.mgr.tracker.log(f"Installed {res.get('name', eid)} (finished after the timeout)", eid)

    def min_age(self, group: str) -> int:
        """Minimum release age (days) for a group."""
        o = self.options
        if group in SYSTEM_GROUPS:
            return int(o[CONF_UPD_AGE_SYSTEM])
        if group == GROUP_FIRMWARE:
            return int(o[CONF_UPD_AGE_FIRMWARE])
        return int(o[CONF_UPD_AGE_APPS])

    async def _health_gate(
        self,
        run: dict,
        when: str,
        *,
        end: bool = True,
        fail_state: str = S_STOPPED,
        fail_reason: str | None = None,
    ) -> bool:
        """Check the health entities (waiting up to Health – Wait time).

        On failure raises the Repair and, if `end`, ends the run with
        `fail_state` (stopped by default; unfinished = retry night).
        """
        self._last_unhealthy: list[str] = []
        if not self.options[CONF_HEALTH_CHECK]:
            return True
        limit = dt_util.utcnow() + timedelta(minutes=self.options[CONF_HEALTH_WAIT])
        while True:
            bad = self.mgr.unhealthy_entities()
            self._last_unhealthy = bad
            if not bad:
                ir.async_delete_issue(self.hass, DOMAIN, ISSUE_HEALTH_FAILED)
                return True
            if dt_util.utcnow() > limit:
                break
            self._set_status(f"Health check {when}: waiting for {bad[0]}")
            await asyncio.sleep(POLL)
        ir.async_create_issue(
            self.hass,
            DOMAIN,
            ISSUE_HEALTH_FAILED,
            is_fixable=False,
            severity=ir.IssueSeverity.ERROR,
            translation_key=ISSUE_HEALTH_FAILED,
            translation_placeholders={"when": when, "entities": ", ".join(bad)},
        )
        if end:
            reason = fail_reason or f"Stopped: health check failed {when}"
            await self._end(run, fail_state, f"{reason} ({', '.join(bad)})")
        return False

    async def _install(self, eid: str, group: str, target: str | None) -> tuple[str, str | None]:
        """Install one update. Returns (result, error)."""
        data: dict[str, Any] = {"entity_id": eid}
        state = self.hass.states.get(eid)
        features = int(state.attributes.get("supported_features", 0)) if state else 0
        if group == GROUP_CORE and self.options[CONF_UPD_CORE_BACKUP]:
            if features & UpdateEntityFeature.BACKUP:
                data["backup"] = True
        if group == GROUP_ADDON and self.options[CONF_UPD_ADDON_BACKUP]:
            if features & UpdateEntityFeature.BACKUP:
                data["backup"] = True
        timeout = self.options[CONF_UPD_TIMEOUT] * 60
        self.installing = True
        try:
            await asyncio.wait_for(
                self.hass.services.async_call("update", "install", data, blocking=True),
                timeout,
            )
        except TimeoutError:
            return R_TIMED_OUT, f"No result after {self.options[CONF_UPD_TIMEOUT]} min"
        except asyncio.CancelledError:
            raise
        except Exception as err:  # noqa: BLE001
            if self._is_done(eid, target):
                return R_INSTALLED, None
            return R_FAILED, str(err) or type(err).__name__
        finally:
            self.installing = False

        # Some installs (firmware) keep going after the service returns
        limit = dt_util.utcnow() + timedelta(seconds=timeout)
        while dt_util.utcnow() < limit:
            if self._is_done(eid, target):
                return R_INSTALLED, None
            st = self.hass.states.get(eid)
            if st is None or not is_truthy_progress(st.attributes.get("in_progress")):
                await asyncio.sleep(1)
                return (R_INSTALLED, None) if self._is_done(eid, target) else (
                    R_FAILED,
                    "Install finished but the update is still pending",
                )
            await asyncio.sleep(POLL)
        return R_TIMED_OUT, f"Still installing after {self.options[CONF_UPD_TIMEOUT]} min"

    def _is_done(self, eid: str, target: str | None) -> bool:
        st = self.hass.states.get(eid)
        if st is None or st.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
            return False
        if st.state == STATE_OFF:
            return True
        return bool(target) and st.attributes.get("installed_version") == target

    # ------------------------------------------------------------ ending
    async def _end(self, run: dict, state: str, reason: str) -> None:
        run["state"] = state
        run["current"] = None
        run["finished"] = dt_util.utcnow().isoformat()
        run["reason"] = reason
        self._settle_timed_out(run)
        self._track_failures(run)
        self._add_history(run, reason)
        await self.mgr.store.flush()
        self._finish_summary(run, reason)

    def _add_history(self, run: dict, reason: str) -> None:
        """Keep the last 12 runs (one entry per run, updated as it ends)."""
        history: list = self.mgr.store.data.setdefault("history", [])
        results = run.get("results", {}).values()
        entry = {
            "started": run.get("started"),
            "finished": run.get("finished") or dt_util.utcnow().isoformat(),
            "kind": run.get("kind"),
            "result": run.get("state"),
            "reason": reason,
            "installed": [f"{r.get('name')} {r.get('from')} → {r.get('to')}" for r in results if r.get("result") == R_INSTALLED],
            "failed": [f"{r.get('name')}: {r.get('error') or r.get('result')}" for r in results if r.get("result") in (R_FAILED, R_TIMED_OUT)],
            "waiting": [r.get("name") for r in results if r.get("result") == R_TOO_NEW],
        }
        if history and history[-1].get("started") == entry["started"]:
            history[-1] = entry
        else:
            history.append(entry)
        del history[:-HISTORY_LENGTH]

    def _finish_summary(self, run: dict, reason: str) -> None:
        results = run.get("results", {})
        lines = [f"**{reason}**"]
        by_result: dict[str, list[str]] = {}
        for res in results.values():
            label = res.get("name", "?")
            if res.get("result") == R_INSTALLED:
                label += f" {res.get('from')} → {res.get('to')}"
            elif res.get("error"):
                label += f" ({res['error']})"
            by_result.setdefault(res.get("result", "?"), []).append(label)
        order = [R_INSTALLED, R_FAILED, R_TIMED_OUT, R_TOO_NEW, R_EXCLUDED, R_NOT_INSTALLABLE, R_UP_TO_DATE]
        for key in order + [k for k in by_result if k not in order]:
            if key in by_result:
                lines.append(f"**{key.capitalize()}** ({len(by_result[key])})\n- " + "\n- ".join(by_result[key]))
        if len(lines) == 1:
            lines.append("Nothing needed updating.")
        if run.get("state") == S_UNFINISHED:
            lines.append("Anything left will be tried again on the next retry night.")
        self.mgr.tracker.progress(PROGRESS_KEY, TITLE, "\n\n".join(lines), done=True)
        self.mgr.tracker.log(f"Update run {run.get('state')}: {reason}")
        self._set_status(
            {S_DONE: "Finished", S_STOPPED: "Stopped", S_UNFINISHED: "Unfinished"}.get(
                run.get("state"), "Idle"
            )
        )

    def _track_failures(self, run: dict) -> None:
        """Count months in a row an item failed; raise Repairs."""
        streaks = self.mgr.store.data.setdefault("fail_streak", {})
        month = run.get("month")
        for eid, res in run.get("results", {}).items():
            result = res.get("result")
            slug = eid.replace(".", "_")
            if result == R_INSTALLED:
                streaks.pop(eid, None)
                ir.async_delete_issue(self.hass, DOMAIN, f"{ISSUE_ITEM_FAILING}_{slug}")
                if res.get("group") == GROUP_CORE:
                    ir.async_delete_issue(self.hass, DOMAIN, ISSUE_CORE_FAILED)
                continue
            if result not in (R_FAILED, R_TIMED_OUT):
                continue
            if res.get("group") == GROUP_CORE:
                ir.async_create_issue(
                    self.hass,
                    DOMAIN,
                    ISSUE_CORE_FAILED,
                    is_fixable=False,
                    is_persistent=True,
                    severity=ir.IssueSeverity.WARNING,
                    translation_key=ISSUE_CORE_FAILED,
                    translation_placeholders={"error": res.get("error") or result},
                )
            rec = streaks.get(eid, {"count": 0, "month": None})
            if rec.get("month") != month:
                rec = {"count": rec.get("count", 0) + 1, "month": month}
            streaks[eid] = rec
            if rec["count"] >= FAIL_STREAK_LIMIT:
                ir.async_create_issue(
                    self.hass,
                    DOMAIN,
                    f"{ISSUE_ITEM_FAILING}_{slug}",
                    is_fixable=False,
                    is_persistent=True,
                    severity=ir.IssueSeverity.WARNING,
                    translation_key=ISSUE_ITEM_FAILING,
                    translation_placeholders={
                        "name": res.get("name", eid),
                        "count": str(rec["count"]),
                    },
                )
