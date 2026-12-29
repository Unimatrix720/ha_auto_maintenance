"""Email & Health: the health report (integrations that failed to set up, and Repairs).

Watches the state of every integration entry (config entry) on the box and
emails a report on a schedule (hourly, daily or weekly at a set time) listing:

- New problems: entries that failed to set up / are retrying / hit a
  migration error / failed to unload, for at least *Alert after* minutes
- Still failing: problems already reported (Reminders: every report, or
  weekly on a set day – then a reminder-only email if that isn't a report day)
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
from homeassistant.helpers import issue_registry as ir, translation
from homeassistant.helpers.event import async_track_time_change
from homeassistant.util import dt as dt_util

from .const import (
    CONF_HEALTH_REPAIRS,
    CONF_HEALTH_AFTER,
    CONF_HEALTH_BACK,
    CONF_HEALTH_INT_BACK,
    CONF_HEALTH_INT_WATCH,
    CONF_HEALTH_REMINDER_DAY,
    CONF_HEALTH_REMINDERS,
    CONF_HEALTH_SCHEDULE,
    CONF_HEALTH_TIME,
    CONF_HEALTH_WATCH,
    CONF_HEALTH_WEEKLY_DAY,
    DOMAIN,
    HEALTH_HOURLY,
    HEALTH_PICK,
    HEALTH_WEEKLY,
    HEALTH_STARTUP_GRACE,
    HEALTH_WATCH_LABELS,
    REMIND_EVERY,
    REMIND_OFF,
    REMIND_WEEKLY,
    VERSION,
    WEEKDAY_LABELS,
    WEEKDAYS,
    HEALTH_SCHEDULE_LABELS,
)

if TYPE_CHECKING:
    from .manager import Manager

_LOGGER = logging.getLogger(__name__)

TITLE = "Email & Health"
STORE_KEY = "health"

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
        self.last_short = ""

    # ------------------------------------------------------------ state
    @property
    def options(self) -> dict:
        return self.mgr.options

    @property
    def data(self) -> dict:
        data = self.mgr.store.data.setdefault(STORE_KEY, {})
        data.setdefault("problems", {})
        data.setdefault("recovered", [])
        data.setdefault("repairs", {})
        data.setdefault("repairs_resolved", [])
        return data

    @property
    def repairs_on(self) -> bool:
        return bool(self.options.get(CONF_HEALTH_REPAIRS, True))

    def repairs(self, now: datetime | None = None, *, qualified: bool = True) -> list[dict]:
        now = now or dt_util.utcnow()
        return [
            {**r, "key": key} for key, r in self.data["repairs"].items()
            if "ok_since" not in r and self.qualified(r, now) == qualified
        ]

    def _repair_title(self, domain: str, issue: ir.IssueEntry) -> str:
        """The Repair's title as Settings → Repairs shows it (cached
        translations; the report loads them first)."""
        key = issue.translation_key or issue.issue_id
        strings = translation.async_get_cached_translations(
            self.hass, self.hass.config.language, "issues", domain
        )
        source = getattr(issue, "translation_domain", None) or domain
        title = strings.get(f"component.{source}.issues.{key}.title")
        if title:
            try:
                return title.format(**(issue.translation_placeholders or {}))
            except (KeyError, IndexError, ValueError):
                return title
        return key.replace("_", " ").capitalize()

    @property
    def pick_mode(self) -> bool:
        return self.options.get(CONF_HEALTH_WATCH) == HEALTH_PICK

    def watched(self, domain: str) -> bool:
        if domain == DOMAIN:
            return False  # if this integration is broken it can't report itself
        if not self.pick_mode:
            return True
        return bool((self.options.get(CONF_HEALTH_INT_WATCH) or {}).get(domain, True))

    def back_on(self, domain: str) -> bool:
        if not self.pick_mode:
            return bool(self.options.get(CONF_HEALTH_BACK, True))
        return bool((self.options.get(CONF_HEALTH_INT_BACK) or {}).get(domain, True))

    @property
    def reminders(self) -> str:
        value = self.options.get(CONF_HEALTH_REMINDERS, REMIND_EVERY)
        if isinstance(value, bool):  # 0.3.0 switch
            return REMIND_EVERY if value else REMIND_OFF
        return value if value in (REMIND_OFF, REMIND_EVERY, REMIND_WEEKLY) else REMIND_EVERY

    @property
    def schedule(self) -> str:
        return self.options.get(CONF_HEALTH_SCHEDULE) or "daily"

    def _email_time(self):
        t = dt_util.parse_time(str(self.options.get(CONF_HEALTH_TIME) or "07:00:00"))
        return (t.hour, t.minute) if t else (7, 0)

    def slots(self, now: datetime) -> tuple[bool, bool]:
        """(report slot, weekly reminder slot) for this minute."""
        local = dt_util.as_local(now)
        hh, mm = self._email_time()
        at_time = (local.hour, local.minute) == (hh, mm)
        if not at_time and local.minute == mm and local.hour == hh + 1:
            # 0.3.6: the report time didn't exist today (clocks went forward) – send an hour later
            missed = local.replace(hour=hh, minute=mm, fold=0)
            at_time = dt_util.as_local(dt_util.as_utc(missed)).hour != hh
        day = WEEKDAYS[local.weekday()]
        if self.schedule == HEALTH_HOURLY:
            report = local.minute == 0
        elif self.schedule == HEALTH_WEEKLY:
            report = at_time and day == (self.options.get(CONF_HEALTH_WEEKLY_DAY) or "mon")
        else:
            report = at_time
        reminder = (
            self.reminders == REMIND_WEEKLY and at_time and day == (self.options.get(CONF_HEALTH_REMINDER_DAY) or "mon")
        )
        return report, reminder

    @property
    def after(self) -> timedelta:
        return timedelta(minutes=int(self.options.get(CONF_HEALTH_AFTER) or 0))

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
            if "ok_since" not in p and self.qualified(p, now) == qualified
        ]

    # -------------------------------------------------------- lifecycle
    @callback
    def async_start(self) -> None:
        # every minute: check the entries, then send if this minute is a slot
        self._unsubs.append(async_track_time_change(self.hass, self._tick, second=0))

    @callback
    def reschedule(self) -> None:
        """Settings are read every minute – nothing to move."""

    @callback
    def async_stop(self) -> None:
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()

    # ------------------------------------------------------------ check
    def _in_startup_grace(self, now: datetime) -> bool:
        started = self.mgr.started_at
        return started is None or (now - started).total_seconds() < HEALTH_STARTUP_GRACE

    @callback
    def _tick(self, now: datetime) -> None:
        self.poll(now)
        if not (self.mgr.health_module or self.repairs_on):
            return  # both Health watch switches off: no scheduled report
        report, reminder = self.slots(now)
        if report or reminder:
            slot = f"{dt_util.as_local(now):%Y-%m-%d %H:%M}"
            if self.data.get("last_slot") == slot:
                return  # 0.3.6: the same local minute twice (clocks went back)
            self.data["last_slot"] = slot
            kind = {HEALTH_HOURLY: "Hourly", HEALTH_WEEKLY: "Weekly"}.get(self.schedule, "Daily")
            if not report:
                kind = "Weekly reminder"
            self.hass.async_create_task(self.async_report(kind, report_slot=report, reminder_slot=reminder))

    @callback
    def poll(self, now: datetime | None = None) -> None:
        """Compare the integration entries with what's tracked."""
        now = now or dt_util.utcnow()
        if self._in_startup_grace(now):
            return  # integrations are still starting
        problems = self.data["problems"]
        current = {}
        for entry in self.hass.config_entries.async_entries():
            if not self.mgr.health_module:  # Health – Watch integrations off: track nothing
                break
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
            else:
                if "ok_since" in p:  # failed again before the recovery stuck: same problem
                    p.pop("ok_since")
                    p["times"] = int(p.get("times", 1)) + 1
                    changed = True
                if any(p.get(k) != v for k, v in info.items()):
                    p.update(info)
                    changed = True
        for eid in [e for e in problems if e not in current]:
            p = problems[eid]
            entry = self.hass.config_entries.async_get_entry(eid)
            # removed, disabled, no longer watched or watching off: drop it quietly
            if entry is None or entry.disabled_by is not None or not self.watched(entry.domain) \
                    or not self.mgr.health_module:
                problems.pop(eid)
                changed = True
                continue
            # working again: only back to normal once it has stayed working for
            # Alert after – an entry that keeps retrying and failing is one problem
            if "ok_since" not in p:
                p["ok_since"] = now.isoformat()
                changed = True
                continue
            ok_since = dt_util.parse_datetime(p["ok_since"]) or now
            if now - ok_since < self.after:
                continue
            problems.pop(eid)
            changed = True
            if p.get("reported") or ok_since - self._since(p) >= self.after:  # blips never show
                self.data["recovered"].append({
                    "entry_id": eid, "domain": p["domain"], "title": p["title"], "since": p["since"],
                    "until": p["ok_since"], "times": int(p.get("times", 1)),
                })
        changed |= self._poll_repairs(now)
        if changed:
            self.mgr.store.save()
            self.mgr.async_notify_entities()

    def _poll_repairs(self, now: datetime) -> bool:
        """Every open Repair (any integration; ignored ones skipped)."""
        tracked = self.data["repairs"]
        if not self.repairs_on:
            had = bool(tracked or self.data["repairs_resolved"])
            tracked.clear()
            self.data["repairs_resolved"] = []
            return had
        current: dict[str, tuple[str, ir.IssueEntry]] = {}
        for (domain, issue_id), issue in ir.async_get(self.hass).issues.items():
            if issue.active and issue.dismissed_version is None:
                current[f"{domain}|{issue_id}"] = (domain, issue)
        changed = False
        for key, (domain, issue) in current.items():
            info = {
                "domain": domain,
                "issue_id": issue.issue_id,
                "title": self._repair_title(domain, issue),
                "severity": str(issue.severity.value if issue.severity else "warning"),
            }
            r = tracked.get(key)
            if r is None:
                tracked[key] = {**info, "since": now.isoformat(), "reported": False}
                changed = True
            else:
                if "ok_since" in r:  # raised again before the fix stuck: same repair
                    r.pop("ok_since")
                    r["times"] = int(r.get("times", 1)) + 1
                    changed = True
                if any(r.get(k) != v for k, v in info.items()):
                    r.update(info)
                    changed = True
        reg = ir.async_get(self.hass)
        for key in [k for k in tracked if k not in current]:
            r = tracked[key]
            issue = reg.async_get_issue(r["domain"], r["issue_id"])
            if issue is not None:  # ignored (or inactive): drop it quietly
                tracked.pop(key)
                changed = True
                continue
            if "ok_since" not in r:  # gone: resolved once it stays gone for Alert after
                r["ok_since"] = now.isoformat()
                changed = True
                continue
            ok_since = dt_util.parse_datetime(r["ok_since"]) or now
            if now - ok_since < self.after:
                continue
            tracked.pop(key)
            changed = True
            if r.get("reported") or ok_since - self._since(r) >= self.after:
                self.data["repairs_resolved"].append({
                    "key": key, "domain": r["domain"], "title": r["title"], "since": r["since"],
                    "until": r["ok_since"], "times": int(r.get("times", 1)),
                })
        return changed

    async def async_load_repair_titles(self) -> None:
        domains = {d for (d, _i) in ir.async_get(self.hass).issues}
        if domains:
            try:
                await translation.async_get_translations(self.hass, self.hass.config.language, "issues", domains)
            except Exception:  # noqa: BLE001
                pass

    # ----------------------------------------------------------- report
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

    @staticmethod
    def _merge(items: list[dict], key: str) -> list[dict]:
        """One record per entry / repair: earliest start, latest end, times added up."""
        out: dict = {}
        for item in items:
            k = item.get(key) or (item["domain"], item.get("title"))
            m = out.get(k)
            if m is None:
                out[k] = {**item, "times": int(item.get("times", 1))}
            else:
                m["since"] = min(m["since"], item["since"])
                m["until"] = max(m["until"], item["until"])
                m["times"] = int(m["times"]) + int(item.get("times", 1))
        return list(out.values())

    def _section(self, heading: str, items: list[dict], line, now: datetime) -> list[str]:
        groups = self._group(items)
        if not groups:
            return []
        lines = [f"{heading} ({len(groups)})", ""]
        for domain, entries in groups:
            total = max(self._entry_count(domain), len(entries))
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
            f"    {label} – since {self._when(p['since'], now)} ({duration_text(now - self._since(p))})"
            + (self._fresh_note() if p.get("fresh") else ""),
        ]
        if p.get("reason"):
            out.append(f"    Error: {p['reason']}")
        return out

    def _back_lines(self, r: dict, now: datetime) -> list[str]:
        since = dt_util.parse_datetime(r["since"]) or now
        until = dt_util.parse_datetime(r["until"]) or now
        if int(r.get("times", 1)) > 1:
            return [
                f"  - {r['title']}",
                f"    Working again since {self._when(r['until'], now)} – kept failing: down "
                f"{int(r['times'])} times since {self._when(r['since'], now)}",
            ]
        return [
            f"  - {r['title']}",
            f"    Working again at {self._when(r['until'], now)} – was down {duration_text(until - since)} "
            f"({self._when(r['since'], now)}–{self._when(r['until'], now)})",
        ]

    def _repair_section(self, heading: str, items: list[dict], now: datetime, resolved: bool = False) -> list[str]:
        if not items:
            return []
        lines = [f"{heading} ({len(items)})", ""]
        by_domain: dict[str, list[dict]] = {}
        for item in items:
            by_domain.setdefault(item["domain"], []).append(item)
        for domain in sorted(by_domain, key=lambda d: self.mgr.integration_name(d).lower()):
            lines.append(self.mgr.integration_name(domain))
            for r in sorted(by_domain[domain], key=lambda i: str(i.get("title", "")).lower()):
                lines.append(f"  - {r['title']}")
                if resolved:
                    since = dt_util.parse_datetime(r["since"]) or now
                    until = dt_util.parse_datetime(r["until"]) or now
                    if int(r.get("times", 1)) > 1:
                        lines.append(
                            f"    Resolved since {self._when(r['until'], now)} – raised "
                            f"{int(r['times'])} times since {self._when(r['since'], now)}"
                        )
                    else:
                        lines.append(
                            f"    Resolved at {self._when(r['until'], now)} – open {duration_text(until - since)}"
                        )
                else:
                    lines.append(
                        f"    {str(r.get('severity', 'warning')).capitalize()} – since "
                        f"{self._when(r['since'], now)} ({duration_text(now - self._since(r))})"
                        + (self._fresh_note() if r.get("fresh") else "")
                    )
            lines.append("")
        return lines

    def _fresh_note(self) -> str:
        return f" – new, not in scheduled emails until {int(self.after.total_seconds() // 60)} min"

    def settings_line(self) -> str:
        o = self.options
        watching = HEALTH_WATCH_LABELS.get(o.get(CONF_HEALTH_WATCH), "All integrations").lower()
        if not self.mgr.health_module:
            watching = "no integrations"
        hh, mm = self._email_time()
        if self.schedule == HEALTH_HOURLY:
            schedule = "Hourly"
        elif self.schedule == HEALTH_WEEKLY:
            schedule = f"Weekly on {WEEKDAY_LABELS.get(o.get(CONF_HEALTH_WEEKLY_DAY) or 'mon')} at {hh:02d}:{mm:02d}"
        else:
            schedule = f"Daily at {hh:02d}:{mm:02d}"
        if self.reminders == REMIND_WEEKLY:
            day = WEEKDAY_LABELS.get(o.get(CONF_HEALTH_REMINDER_DAY) or "mon")
            reminders = f"Reminders weekly on {day} at {hh:02d}:{mm:02d}"
        elif self.reminders == REMIND_EVERY:
            reminders = "Reminders every report"
        else:
            reminders = "Reminders off"
        if self.repairs_on:
            watching += " + Repairs"
        return f"Watching: {watching} · Alert after {int(o.get(CONF_HEALTH_AFTER) or 0)} min · {schedule} · {reminders}"

    def contents(self, now: datetime, *, manual: bool = False, report_slot: bool = True,
                 reminder_slot: bool = False) -> dict[str, list[dict]]:
        """What an email at this slot would carry (the email and the dashboard's
        Next Emails both use this)."""
        current = self.problems(now)
        if manual:  # Send report now: everything open right now
            current += [{**p, "fresh": True} for p in self.problems(now, qualified=False)]
        include_main = manual or report_slot
        repeat = manual or reminder_slot or (report_slot and self.reminders == REMIND_EVERY)
        new = [p for p in current if not p.get("reported")] if include_main else []
        still = [p for p in current if p.get("reported")] if repeat else []
        back = self._merge(
            [r for r in self.data["recovered"] if self.back_on(r["domain"])], "entry_id"
        ) if include_main else []
        # Repairs (all integrations, separate from the pick list)
        open_repairs = self.repairs(now) if self.repairs_on else []
        if manual and self.repairs_on:
            open_repairs += [{**r, "fresh": True} for r in self.repairs(now, qualified=False)]
        new_rep = [r for r in open_repairs if not r.get("reported")] if include_main else []
        still_rep = [r for r in open_repairs if r.get("reported")] if repeat else []
        back_on = bool(self.options.get(CONF_HEALTH_BACK, True))
        resolved = self._merge(list(self.data["repairs_resolved"]), "key") \
            if include_main and back_on and self.repairs_on else []
        return {"new": new, "still": still, "back": back, "new_repairs": new_rep,
                "still_repairs": still_rep, "resolved": resolved}

    def table(self, now: datetime | None = None) -> list[dict]:
        """Every tracked problem and repair for the dashboard's Problems &
        Repairs table – including ones still under Alert after (Waiting)
        and ones working again but not for long enough yet (Recovering)."""
        now = now or dt_util.utcnow()

        def status(item: dict) -> str:
            if "ok_since" in item:
                return "Recovering"
            if not self.qualified(item, now):
                return "Waiting"
            return "Emailed" if item.get("reported") else "New"

        rows = []
        if self.mgr.health_module:
            for eid, p in self.data["problems"].items():
                rows.append({
                    "item": p["title"], "integration": self.mgr.integration_name(p["domain"]), "domain": p["domain"],
                    "entry_id": eid, "kind": "Problem", "state": STATE_LABELS.get(p["state"], p["state"]),
                    "since": p["since"], "times": int(p.get("times", 1)), "emailed": p.get("emailed"),
                    "status": status(p),
                })
        if self.repairs_on:
            for r in self.data["repairs"].values():
                rows.append({
                    "item": r["title"], "integration": self.mgr.integration_name(r["domain"]), "domain": r["domain"],
                    "entry_id": None, "kind": "Repair", "state": r.get("severity") or "",
                    "since": r["since"], "times": int(r.get("times", 1)), "emailed": r.get("emailed"),
                    "status": status(r),
                })
        rows.sort(key=lambda r: r["since"])
        return rows

    def _next_at(self, now: datetime, day: str | None) -> datetime:
        """Next report time (local), on a weekday when day is given."""
        local = dt_util.as_local(now)
        hh, mm = self._email_time()
        at = local.replace(hour=hh, minute=mm, second=0, microsecond=0)
        if day is not None:
            at += timedelta(days=(WEEKDAYS.index(day) - local.weekday()) % 7)
            return at if at > local else at + timedelta(days=7)
        return at if at > local else at + timedelta(days=1)

    def next_emails(self, now: datetime | None = None) -> dict:
        """The next scheduled report and the next weekly reminder: when, and
        what each would carry if it went out with things as they are now."""
        now = now or dt_util.utcnow()
        o = self.options
        if self.schedule == HEALTH_HOURLY:
            local = dt_util.as_local(now)
            report_at = local.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
        elif self.schedule == HEALTH_WEEKLY:
            report_at = self._next_at(now, o.get(CONF_HEALTH_WEEKLY_DAY) or "mon")
        else:
            report_at = self._next_at(now, None)
        reminder_at = self._next_at(now, o.get(CONF_HEALTH_REMINDER_DAY) or "mon") \
            if self.reminders == REMIND_WEEKLY else None
        on = (self.mgr.health_module or self.repairs_on) and self.mgr.notifier.configured

        def rows(c: dict) -> dict:
            prob = lambda p: {"name": p["title"], "integration": self.mgr.integration_name(p["domain"]),  # noqa: E731
                              "state": STATE_LABELS.get(p["state"], p["state"]), "since": p["since"]}
            rep = lambda r: {"title": r["title"], "integration": self.mgr.integration_name(r["domain"]),  # noqa: E731
                             "severity": r.get("severity") or "warning", "since": r["since"]}
            out = {
                "new": [prob(p) for p in c["new"]], "still": [prob(p) for p in c["still"]],
                "back": [{"name": r["title"], "integration": self.mgr.integration_name(r["domain"]),
                          "until": r["until"], "times": r.get("times", 1)} for r in c["back"]],
                "new_repairs": [rep(r) for r in c["new_repairs"]], "still_repairs": [rep(r) for r in c["still_repairs"]],
                "resolved_repairs": [{"title": r["title"], "integration": self.mgr.integration_name(r["domain"]),
                                      "until": r["until"]} for r in c["resolved"]],
            }
            out["sends"] = on and any(out.values())
            return out

        report = rows(self.contents(now, report_slot=True,
                                    reminder_slot=bool(reminder_at and reminder_at == report_at)))
        report["at"] = report_at.isoformat()
        report["schedule"] = HEALTH_SCHEDULE_LABELS.get(self.schedule, "Daily")
        reminder = None
        if reminder_at is not None:
            # by then everything open has been reported: the reminder repeats it all
            reminder = rows(self.contents(now, report_slot=False, reminder_slot=True))
            if report_at <= reminder_at:  # the report goes first: its new items are "still failing" by then
                reminder["still"] = report["new"] + reminder["still"]
                reminder["still_repairs"] = report["new_repairs"] + reminder["still_repairs"]
            reminder["sends"] = on and bool(reminder["still"] or reminder["still_repairs"])
            reminder["at"] = reminder_at.isoformat()
            reminder["with_report"] = self.slots(reminder_at)[0]  # same minute as a report: one email
        return {"report": report, "reminder": reminder}

    def build_report(
        self, kind: str, now: datetime | None = None, *, manual: bool = False,
        report_slot: bool = True, reminder_slot: bool = False, commit: bool = True,
    ) -> tuple[str, str] | None:
        """Subject and body, or None when there's nothing to say.

        A report slot carries new problems and back to normal (and the
        still-failing list with Reminders = Every report). A weekly reminder
        slot adds the still-failing list; on its own it carries only that,
        so a weekly schedule never sends new problems early."""
        now = now or dt_util.utcnow()
        c = self.contents(now, manual=manual, report_slot=report_slot, reminder_slot=reminder_slot)
        new, still, back = c["new"], c["still"], c["back"]
        new_rep, still_rep, resolved = c["new_repairs"], c["still_repairs"], c["resolved"]
        include_main = manual or report_slot
        if not (new or still or back or new_rep or still_rep or resolved) and not manual:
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
        if new_rep:
            parts.append(f"{len(new_rep)} new repair{'s' if len(new_rep) != 1 else ''}")
        if still_rep:
            parts.append(f"{len(still_rep)} repair{'s' if len(still_rep) != 1 else ''} still open")
        if resolved:
            parts.append(f"{len(resolved)} repair{'s' if len(resolved) != 1 else ''} resolved")
        subject = "Health report: " + (", ".join(parts) if parts else "no problems")

        local = dt_util.as_local(now)
        lines = [
            f"Health report – {self.mgr.notifier.location()}",
            f"{kind} report – {local:%a %b %-d, %Y} at {local:%H:%M}",
            "",
        ]
        lines += self._section("NEW PROBLEMS", new, self._problem_lines, now)
        lines += self._section("STILL FAILING", still, self._problem_lines, now)
        lines += self._section("BACK TO NORMAL", back, self._back_lines, now)
        lines += self._repair_section("NEW REPAIRS", new_rep, now)
        lines += self._repair_section("REPAIRS STILL OPEN", still_rep, now)
        lines += self._repair_section("REPAIRS RESOLVED", resolved, now, resolved=True)
        if not parts:
            lines += ["No integration problems or repairs right now." if self.repairs_on
                      else "No integration problems right now.", ""]
        lines += [
            "Where to look: Settings → Devices & services" + (", and Settings → Repairs." if self.repairs_on else "."),
            "",
            "–",
            f"HA Auto Maintenance {VERSION} · Health report",
            self.settings_line(),
            f"Change these on the {TITLE} device.",
        ]
        # reported once it's sent (0.3.6: not before – a failed send keeps everything for next time)
        self._sent = (now, new, new_rep, still, still_rep, include_main)
        if commit:
            self.mark_sent()
        self.last_short = self._short(new, still, back, new_rep, still_rep, resolved, parts)
        return subject, "\n".join(lines).rstrip()

    def mark_sent(self) -> None:
        """The last built report went out: next time its problems are "still
        failing", its recoveries are done, and each item records when."""
        if not getattr(self, "_sent", None):
            return
        now, new, new_rep, still, still_rep, include_main = self._sent
        self._sent = None
        stamp = now.isoformat()
        for p in new:
            if not p.get("fresh") and p["entry_id"] in self.data["problems"]:  # fresh: not past Alert after yet
                self.data["problems"][p["entry_id"]].update(reported=True, emailed=stamp)
        for r in new_rep:
            if not r.get("fresh") and r["key"] in self.data["repairs"]:
                self.data["repairs"][r["key"]].update(reported=True, emailed=stamp)
        for p in still:
            if p["entry_id"] in self.data["problems"]:
                self.data["problems"][p["entry_id"]]["emailed"] = stamp
        for r in still_rep:
            if r["key"] in self.data["repairs"]:
                self.data["repairs"][r["key"]]["emailed"] = stamp
        if include_main:
            self.data["recovered"] = []
            self.data["repairs_resolved"] = []
        self.data["last_report"] = stamp
        self.mgr.store.save()

    def _short(self, new, still, back, new_rep, still_rep, resolved, parts) -> str:
        """App version: what, and where (integration names)."""
        def names(items):
            by: dict[str, int] = {}
            for i in items:
                n = self.mgr.integration_name(i["domain"])
                by[n] = by.get(n, 0) + 1
            return ", ".join(f"{n} ({c})" if c > 1 else n for n, c in sorted(by.items()))

        out = []
        for label, items in (("New", new), ("Still failing", still), ("Back", back), ("New repairs", new_rep),
                             ("Repairs open", still_rep), ("Resolved", resolved)):
            if items:
                out.append(f"{label}: {names(items)}")
        return ". ".join(out) or "No problems right now."

    async def async_report(
        self, kind: str = "Daily", *, manual: bool = False, report_slot: bool = True, reminder_slot: bool = False
    ) -> bool:
        """Check, then send the report (if there's anything to say)."""
        if not self.mgr.notifier.configured:
            self.mgr.tracker.log("Health report: no email or notify service set up – not sent")
            return False
        await self.async_load_repair_titles()
        self.poll()
        report = self.build_report(kind, manual=manual, report_slot=report_slot, reminder_slot=reminder_slot,
                                   commit=False)
        if report is None:
            self.mgr.async_notify_entities()
            return False
        subject, body = report
        sent = await self.mgr.notifier.async_send(
            subject, body, footer=False, short=self.last_short, kind="health_report", url="/config/repairs"
        )
        if sent:
            self.mark_sent()
            self.mgr.tracker.log(f"Health report sent – {subject.removeprefix('Health report: ')}")
        else:
            self.mgr.tracker.log("Health report couldn't be sent – everything in it stays for the next one")
        self.mgr.async_notify_entities()
        return sent
