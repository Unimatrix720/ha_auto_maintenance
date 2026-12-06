"""Integration Health Notifications.

Watches the state of every integration entry (config entry) on the box and
emails a report on a schedule (hourly, or daily at a set time) listing:

- New problems: entries that failed to set up / are retrying / hit a
  migration error / failed to unload, for at least *Alert after* minutes
- Still failing: problems already reported (only with *Reminders* on)
- Back to normal: reported-worthy problems that recovered since the last
  report (per integration in Pick list mode)

Reads Home Assistant's own state only; nothing leaves the box except the
email / notify message the user configured.
"""

from __future__ import annotations

from datetime import datetime, timedelta
import logging
from typing import TYPE_CHECKING

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.event import async_track_time_change, async_track_time_interval
from homeassistant.util import dt as dt_util

from .const import (
    CONF_IHN_AFTER,
    CONF_IHN_BACK,
    CONF_IHN_INT_BACK,
    CONF_IHN_INT_WATCH,
    CONF_IHN_REMINDERS,
    CONF_IHN_SCHEDULE,
    CONF_IHN_TIME,
    CONF_IHN_WATCH,
    DOMAIN,
    IHN_HOURLY,
    IHN_PICK,
    IHN_STARTUP_GRACE,
    IHN_WATCH_LABELS,
    VERSION,
)

if TYPE_CHECKING:
    from .manager import Manager

_LOGGER = logging.getLogger(__name__)

TITLE = "Integration Health Notifications"
STORE_KEY = "ihn"
POLL_INTERVAL = timedelta(minutes=1)

PROBLEM_STATES = {
    ConfigEntryState.SETUP_RETRY: "Failed to set up, retrying",
    ConfigEntryState.SETUP_ERROR: "Failed to set up",
    ConfigEntryState.MIGRATION_ERROR: "Migration error",
    ConfigEntryState.FAILED_UNLOAD: "Failed to unload",
}
STATE_LABELS = {s.value: label for s, label in PROBLEM_STATES.items()}


def duration_text(delta: timedelta) -> str:
    minutes = max(0, int(delta.total_seconds() // 60))
    days, rest = divmod(minutes, 24 * 60)
    hours, mins = divmod(rest, 60)
    if days:
        return f"{days} day{'s' if days != 1 else ''} {hours} h"
    if hours:
        return f"{hours} h {mins} min"
    return f"{mins} min"


class IntegrationHealth:
    """Tracks integration entry problems and sends the scheduled report."""

    def __init__(self, hass: HomeAssistant, mgr: Manager) -> None:
        self.hass = hass
        self.mgr = mgr
        self._unsubs: list = []
        self._schedule_unsub = None

    # ------------------------------------------------------------ state
    @property
    def options(self) -> dict:
        return self.mgr.options

    @property
    def data(self) -> dict:
        data = self.mgr.store.data.setdefault(STORE_KEY, {})
        data.setdefault("problems", {})
        data.setdefault("recovered", [])
        return data

    @property
    def pick_mode(self) -> bool:
        return self.options.get(CONF_IHN_WATCH) == IHN_PICK

    def watched(self, domain: str) -> bool:
        if domain == DOMAIN:
            return False  # if this integration is broken it can't report itself
        if not self.pick_mode:
            return True
        return bool((self.options.get(CONF_IHN_INT_WATCH) or {}).get(domain, True))

    def back_on(self, domain: str) -> bool:
        if not self.pick_mode:
            return bool(self.options.get(CONF_IHN_BACK, True))
        return bool((self.options.get(CONF_IHN_INT_BACK) or {}).get(domain, True))

    @property
    def after(self) -> timedelta:
        return timedelta(minutes=int(self.options.get(CONF_IHN_AFTER) or 0))

    def _since(self, p: dict) -> datetime:
        return dt_util.parse_datetime(p["since"]) or dt_util.utcnow()

    def qualified(self, p: dict, now: datetime) -> bool:
        return now - self._since(p) >= self.after

    def domains(self) -> list[str]:
        """Integrations on this box (one switch pair each in Pick list mode)."""
        found = {e.domain for e in self.hass.config_entries.async_entries() if e.domain != DOMAIN}
        return sorted(found, key=lambda d: self.mgr.integration_name(d).lower())

    def problems(self, now: datetime | None = None, *, qualified: bool = True) -> list[dict]:
        now = now or dt_util.utcnow()
        return [
            {**p, "entry_id": eid}
            for eid, p in self.data["problems"].items()
            if self.qualified(p, now) == qualified
        ]

    # -------------------------------------------------------- lifecycle
    @callback
    def async_start(self) -> None:
        self._unsubs.append(async_track_time_interval(self.hass, self._poll, POLL_INTERVAL))
        self.reschedule()

    @callback
    def reschedule(self) -> None:
        if self._schedule_unsub is not None:
            self._schedule_unsub()
            self._schedule_unsub = None
        if self.options.get(CONF_IHN_SCHEDULE) == IHN_HOURLY:
            self._schedule_unsub = async_track_time_change(self.hass, self._on_schedule, minute=0, second=0)
        else:
            t = dt_util.parse_time(str(self.options.get(CONF_IHN_TIME) or "07:00:00"))
            hour, minute = (t.hour, t.minute) if t else (7, 0)
            self._schedule_unsub = async_track_time_change(
                self.hass, self._on_schedule, hour=hour, minute=minute, second=0
            )

    @callback
    def async_stop(self) -> None:
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()
        if self._schedule_unsub is not None:
            self._schedule_unsub()
            self._schedule_unsub = None

    # ------------------------------------------------------------ check
    def _in_startup_grace(self, now: datetime) -> bool:
        started = self.mgr.started_at
        return started is None or (now - started).total_seconds() < IHN_STARTUP_GRACE

    @callback
    def _poll(self, _now=None) -> None:
        self.poll()

    @callback
    def poll(self, now: datetime | None = None) -> None:
        """Compare the integration entries with what's tracked."""
        now = now or dt_util.utcnow()
        if self._in_startup_grace(now):
            return  # integrations are still starting
        problems = self.data["problems"]
        current = {}
        for entry in self.hass.config_entries.async_entries():
            if entry.disabled_by is not None or not self.watched(entry.domain):
                continue
            if entry.state in PROBLEM_STATES:
                current[entry.entry_id] = entry
        changed = False
        for eid, entry in current.items():
            p = problems.get(eid)
            info = {
                "domain": entry.domain,
                "title": entry.title or entry.domain,
                "state": entry.state.value,
                "reason": entry.reason or "",
            }
            if p is None:
                problems[eid] = {**info, "since": now.isoformat(), "reported": False}
                changed = True
            elif any(p.get(k) != v for k, v in info.items()):
                p.update(info)
                changed = True
        for eid in [e for e in problems if e not in current]:
            p = problems.pop(eid)
            changed = True
            entry = self.hass.config_entries.async_get_entry(eid)
            # removed, disabled or no longer watched: drop it quietly
            if entry is None or entry.disabled_by is not None or not self.watched(entry.domain):
                continue
            if self.qualified(p, now):  # blips shorter than Alert after never show
                self.data["recovered"].append(
                    {"domain": p["domain"], "title": p["title"], "since": p["since"], "until": now.isoformat()}
                )
        if changed:
            self.mgr.store.save()
            self.mgr.async_notify_entities()

    # ----------------------------------------------------------- report
    @callback
    def _on_schedule(self, now: datetime) -> None:
        kind = "Hourly" if self.options.get(CONF_IHN_SCHEDULE) == IHN_HOURLY else "Daily"
        self.hass.async_create_task(self.async_report(kind))

    def _when(self, iso: str, report_time: datetime) -> str:
        t = dt_util.as_local(dt_util.parse_datetime(iso) or report_time)
        if t.date() == dt_util.as_local(report_time).date():
            return f"{t:%H:%M}"
        return f"{t:%a %b %-d, %H:%M}"

    def _entry_count(self, domain: str) -> int:
        return len([e for e in self.hass.config_entries.async_entries(domain) if e.disabled_by is None]) or 1

    def _group(self, items: list[dict]) -> list[tuple[str, list[dict]]]:
        by_domain: dict[str, list[dict]] = {}
        for item in items:
            by_domain.setdefault(item["domain"], []).append(item)
        out = []
        for domain in sorted(by_domain, key=lambda d: self.mgr.integration_name(d).lower()):
            out.append((domain, sorted(by_domain[domain], key=lambda i: str(i.get("title", "")).lower())))
        return out

    def _section(self, heading: str, items: list[dict], line, now: datetime) -> list[str]:
        groups = self._group(items)
        if not groups:
            return []
        lines = [f"{heading} ({len(groups)})", ""]
        for domain, entries in groups:
            total = self._entry_count(domain)
            plural = "entry" if total == 1 else "entries"
            lines.append(f"{self.mgr.integration_name(domain)} – {len(entries)} of {total} {plural}")
            for item in entries:
                lines += line(item, now)
            lines.append("")
        return lines

    def _problem_lines(self, p: dict, now: datetime) -> list[str]:
        label = STATE_LABELS.get(p.get("state"), p.get("state", "Problem"))
        out = [
            f"  - {p['title']}",
            f"    {label} – since {self._when(p['since'], now)} ({duration_text(now - self._since(p))})",
        ]
        if p.get("reason"):
            out.append(f"    Error: {p['reason']}")
        return out

    def _back_lines(self, r: dict, now: datetime) -> list[str]:
        since = dt_util.parse_datetime(r["since"]) or now
        until = dt_util.parse_datetime(r["until"]) or now
        return [
            f"  - {r['title']}",
            f"    Working again at {self._when(r['until'], now)} – was down {duration_text(until - since)} "
            f"({self._when(r['since'], now)}–{self._when(r['until'], now)})",
        ]

    def settings_line(self) -> str:
        o = self.options
        watching = IHN_WATCH_LABELS.get(o.get(CONF_IHN_WATCH), "All integrations").lower()
        if o.get(CONF_IHN_SCHEDULE) != IHN_HOURLY:
            t = dt_util.parse_time(str(o.get(CONF_IHN_TIME) or "07:00:00"))
            schedule = f"Daily at {t:%H:%M}" if t else "Daily"
        else:
            schedule = "Hourly"
        reminders = "Reminders on" if o.get(CONF_IHN_REMINDERS) else "Reminders off"
        return f"Watching: {watching} · Alert after {int(o.get(CONF_IHN_AFTER) or 0)} min · {schedule} · {reminders}"

    def build_report(self, kind: str, now: datetime | None = None, *, manual: bool = False) -> tuple[str, str] | None:
        """Subject and body, or None when there's nothing to say."""
        now = now or dt_util.utcnow()
        current = self.problems(now)
        new = [p for p in current if not p.get("reported")]
        still = [p for p in current if p.get("reported")]
        if not (self.options.get(CONF_IHN_REMINDERS) or manual):
            still = []
        back = [r for r in self.data["recovered"] if self.back_on(r["domain"])]
        if not (new or still or back) and not manual:
            return None

        def count(items: list[dict]) -> int:
            return len({i["domain"] for i in items})

        parts = []
        if new:
            n = count(new)
            parts.append(f"{n} new problem{'s' if n != 1 else ''}")
        if still:
            parts.append(f"{count(still)} still failing")
        if back:
            parts.append(f"{count(back)} back to normal")
        subject = "Integration health: " + (", ".join(parts) if parts else "no problems")

        local = dt_util.as_local(now)
        lines = [
            f"{TITLE} – {self.mgr.notifier.location()}",
            f"{kind} report – {local:%a %b %-d, %Y} at {local:%H:%M}",
            "",
        ]
        lines += self._section("NEW PROBLEMS", new, self._problem_lines, now)
        lines += self._section("STILL FAILING", still, self._problem_lines, now)
        lines += self._section("BACK TO NORMAL", back, self._back_lines, now)
        if not parts:
            lines += ["No integration problems right now.", ""]
        lines += [
            "Where to look: Settings → Devices & services.",
            "",
            "–",
            f"HA Auto Maintenance {VERSION} · {TITLE}",
            self.settings_line(),
            f"Change these on the {TITLE} device.",
        ]
        # reported now: next time they're "still failing"; recoveries are done
        for p in new:
            self.data["problems"][p["entry_id"]]["reported"] = True
        self.data["recovered"] = []
        self.data["last_report"] = now.isoformat()
        self.mgr.store.save()
        return subject, "\n".join(lines).rstrip()

    async def async_report(self, kind: str = "Daily", *, manual: bool = False) -> bool:
        """Check, then send the report (if there's anything to say)."""
        if not self.mgr.notifier.configured:
            self.mgr.tracker.log(f"{TITLE}: no email or notify service set up – report not sent")
            return False
        self.poll()
        report = self.build_report(kind, manual=manual)
        self.mgr.async_notify_entities()
        if report is None:
            return False
        subject, body = report
        self.mgr.tracker.log(f"{TITLE}: sent – {subject.removeprefix('Integration health: ')}")
        return await self.mgr.notifier.async_send(subject, body, footer=False)
