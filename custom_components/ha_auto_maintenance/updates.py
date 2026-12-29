"""Update engine: OS Updates and Other Updates.

Each device has its own schedule and its own run. A run's progress is saved
before anything that can restart Home Assistant, so it continues by itself
after Home Assistant comes back.

OS Updates:     Core (backup first) -> OS, one at a time.
Other Updates:  stages 1, 2, 3… by order number (add-ons, Marketplace and
                each integration have one). Within a stage: add-ons, then
                Marketplace items, one at a time with nothing else running;
                one host reboot after the last stage that has any of them;
                then lanes: one per Zigbee2MQTT bridge / ZHA coordinator /
                Z-Wave JS controller plus one for everything else. Each lane
                installs one item at a time; lanes run in parallel.
"""

from __future__ import annotations

import asyncio
from datetime import date, datetime, time, timedelta
import logging
from typing import TYPE_CHECKING, Any

from homeassistant.components.update import UpdateEntityFeature
from homeassistant.const import STATE_OFF, STATE_ON, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import (
    device_registry as dr,
    entity_registry as er,
    issue_registry as ir,
)
from homeassistant.helpers.event import async_track_time_change
from homeassistant.util import dt as dt_util

from . import supervisor
from .const import (
    CONF_EXCLUDE,
    CONF_HEALTH_CHECK,
    CONF_HEALTH_WAIT,
    CONF_MAX_RESUMES,
    CONF_OS_AGE,
    CONF_OS_CORE,
    CONF_OS_CORE_BACKUP,
    CONF_OS_OS,
    CONF_OTHER_ADDON_AGE,
    CONF_OTHER_ADDON_BACKUP,
    CONF_OTHER_ADDON_ORDER,
    CONF_OTHER_ADDONS,
    CONF_OTHER_ANYTIME_DAYS,
    CONF_OTHER_MARKETPLACE,
    CONF_OTHER_MARKETPLACE_AGE,
    CONF_OTHER_MARKETPLACE_ORDER,
    CONF_OTHER_INT_AGE,
    CONF_OTHER_INT_AGE_DEFAULT,
    CONF_OTHER_INT_MODE,
    CONF_OTHER_INT_ORDER,
    default_int_mode,
    default_int_order,
    CONF_OTHER_PAUSE,
    CONF_OTHER_REBOOT,
    CONF_OTHER_TIMEOUT,
    DOMAIN,
    DONE_RESULTS,
    FAIL_STREAK_LIMIT,
    GROUP_ADDON,
    GROUP_CORE,
    GROUP_INTEGRATION,
    GROUP_MARKETPLACE,
    GROUP_ORDER,
    GROUP_OS,
    HISTORY_LENGTH,
    ISSUE_CORE_FAILED,
    ISSUE_HEALTH_FAILED,
    ISSUE_ITEM_FAILING,
    ITEM_ATTEMPTS,
    K_CATCHUP,
    K_DAY,
    K_RETRY,
    K_START,
    K_STOP,
    MARKETPLACE_PLATFORMS,
    MODE_ANYTIME,
    MODE_NIGHT,
    MODE_OFF,
    NETWORK_PLATFORMS,
    OS_REBOOT_WAIT,
    PHASE1_GROUPS,
    R_EXCLUDED,
    R_FAILED,
    R_INSTALLED,
    R_INSTALLING,
    R_NOT_INSTALLABLE,
    R_TIMED_OUT,
    R_TOO_NEW,
    R_STAGED,
    R_UP_TO_DATE,
    SYSTEM_GROUPS,
    UPD_OS,
    UPD_OTHER,
    WAIT_LOG_AFTER,
)

if TYPE_CHECKING:
    from .manager import Manager

_LOGGER = logging.getLogger(__name__)

# Run states
S_RUNNING = "running"
S_REBOOTING = "rebooting"  # 0.1.x only
RUN_RESET = "reset"  # run kind after Schedule – Reset this month's run
S_DONE = "done"
S_UNFINISHED = "unfinished"
S_STOPPED = "stopped"

GROUP_LABEL = {
    GROUP_CORE: "Core",
    GROUP_OS: "Operating System",
    GROUP_ADDON: "Add-ons",
    GROUP_MARKETPLACE: "Marketplace",
    GROUP_INTEGRATION: "Integrations",
}

LANE_PHASE1 = "phase1"
LANE_SYSTEM = "system"
LANE_OTHER = "other"

# Polling / refresh timing (seconds); patched in tests
POLL = 15
REFRESH_WAIT = 300
REFRESH_POLL = 30

# Marketplace (HACS) update entities: "marketplace", or "hacs" on older installs


# ---------------------------------------------------------------- helpers
def parse_time(value: str | time) -> time:
    """Parse HH:MM[:SS]."""
    if isinstance(value, time):
        return value
    parts = [int(p) for p in str(value).split(":")]
    while len(parts) < 3:
        parts.append(0)
    return time(parts[0], parts[1], parts[2])


def window(day: date, start: str, stop: str) -> tuple[datetime, datetime]:
    """Return (start, stop-by) for a night that starts on `day`."""
    tz = dt_util.get_default_time_zone()
    begin = datetime.combine(day, parse_time(start), tz)
    end = datetime.combine(day, parse_time(stop), tz)
    if end <= begin:
        end += timedelta(days=1)
    return begin, end


def kind_window(options: dict, kind: str, day: date) -> tuple[datetime, datetime]:
    return window(day, options[f"{kind}_{K_START}"], options[f"{kind}_{K_STOP}"])


def reboot_near_updates(options: dict) -> bool:
    """Is the maintenance reboot within 24 h of either update window?"""
    if not options.get("mod_reboot", True):
        return False
    base = date(2001, 1, 1)
    rb = datetime.combine(base.replace(day=int(options["rb_day"])), parse_time(options["rb_time"]))
    for kind in (UPD_OS, UPD_OTHER):
        if not options.get(f"mod_{kind}", True):
            continue
        start = datetime.combine(base.replace(day=int(options[f"{kind}_{K_DAY}"])), parse_time(options[f"{kind}_{K_START}"]))
        stop = datetime.combine(base.replace(day=int(options[f"{kind}_{K_DAY}"])), parse_time(options[f"{kind}_{K_STOP}"]))
        if stop <= start:
            stop += timedelta(days=1)
        stop += timedelta(days=int(options.get(f"{kind}_{K_RETRY}", 0)))
        if kind == UPD_OTHER and options.get(CONF_OTHER_INT_MODE) and MODE_ANYTIME in options[CONF_OTHER_INT_MODE].values():
            stop = max(stop, start + timedelta(days=int(options.get(CONF_OTHER_ANYTIME_DAYS, 7))))
        if start - timedelta(hours=24) <= rb <= stop + timedelta(hours=24):
            return True
    return False


def month_key(when: datetime) -> str:
    """Return YYYY-MM."""
    return f"{when.year:04d}-{when.month:02d}"


def is_truthy_progress(value: Any) -> bool:
    """Return True if an update entity's in_progress attribute means busy."""
    return value not in (None, False, 0)


def lane_of(hass: HomeAssistant, entity_id: str) -> tuple[str, str]:
    """Return (lane key, lane name) for an entity's network.

    Zigbee2MQTT: the bridge device every Z2M device hangs off (all Z2M
    instances share the one MQTT integration). ZHA / Z-Wave JS: the integration
    entry (one per coordinator / controller). Everything else: one shared lane.
    """
    ent = er.async_get(hass).async_get(entity_id)
    if ent is None or ent.platform not in NETWORK_PLATFORMS:
        return LANE_OTHER, "Other devices"
    if ent.platform == "mqtt":
        devreg = dr.async_get(hass)
        dev = devreg.async_get(ent.device_id) if ent.device_id else None
        seen = set()
        while dev and dev.via_device_id and dev.via_device_id not in seen:
            seen.add(dev.id)
            parent = devreg.async_get(dev.via_device_id)
            if parent is None:
                break
            dev = parent
        if dev is None:
            return "mqtt", "MQTT"
        return f"mqtt:{dev.id}", dev.name_by_user or dev.name or "Zigbee2MQTT"
    entry = hass.config_entries.async_get_entry(ent.config_entry_id) if ent.config_entry_id else None
    title = entry.title if entry else ent.platform
    label = {"zha": "ZHA", "zwave_js": "Z-Wave"}.get(ent.platform, ent.platform)
    return f"{ent.platform}:{ent.config_entry_id}", f"{label} {title}".strip()


class _Halt(Exception):
    """Stop all lanes (health failure / stop request / UPS / busy)."""


class _Rebooting(Exception):
    """The host is rebooting mid-run; the run resumes after startup."""


def _halt(run: dict, reason: str, state: str) -> _Halt:
    run["halt"] = reason
    run["halt_state"] = state
    return _Halt()


# =================================================================== updater
class Updater:
    """One update device's run."""

    def __init__(self, hass: HomeAssistant, manager: Manager, kind: str) -> None:
        self.hass = hass
        self.mgr = manager
        self.kind = kind
        self.title = f"HA Auto Maintenance – {'OS Updates' if kind == UPD_OS else 'Other Updates'}"
        self.status = "Idle"
        self.lanes: dict[str, str] = {}  # lane name -> what it's doing
        # entity_id -> (group, domain) for every install running now; the
        # group / domain sets are worked out from it, so two lanes of the same
        # integration (two Z2M bridges) can't clear each other
        self._installing: dict[str, tuple[str, str]] = {}
        self._rebooting = False
        self._task: asyncio.Task | None = None
        self._stop_requested = False
        self._unsubs: list = []
        self._exclusive = asyncio.Event()  # set = lanes may start items
        self._exclusive.set()
        self._busy_lanes: set[str] = set()
        self._lane_names: dict[str, str] = {}  # lane key -> lane name
        self._health_lock = asyncio.Lock()
        self._waiting_for_partner = False

    # ---------------------------------------------------------- basics
    @property
    def options(self) -> dict:
        return self.mgr.options

    def opt(self, key: str):
        return self.options[f"{self.kind}_{key}"]

    @property
    def run(self) -> dict | None:
        return self.mgr.store.data.get(f"run_{self.kind}")

    @run.setter
    def run(self, value: dict) -> None:
        self.mgr.store.data[f"run_{self.kind}"] = value

    @property
    def history(self) -> list:
        return self.mgr.store.data.setdefault(f"history_{self.kind}", [])

    @property
    def active(self) -> bool:
        return self._task is not None and not self._task.done()

    @property
    def awaiting_resume(self) -> bool:
        """A run is in progress but waiting for Home Assistant / the host to
        come back (restart, reboot) before it carries on."""
        run = self.run
        return bool(run and run.get("state") in (S_RUNNING, S_REBOOTING) and not self.active)

    @property
    def busy_for_partner(self) -> bool:
        """Should the other update device wait for this one?"""
        if not self.mgr.module_on(self.kind):
            return False
        return self.awaiting_resume or (self.active and not self._waiting_for_partner)

    @callback
    def set_resuming(self, when: datetime) -> None:
        """Status while a run waits to carry on after a restart."""
        text = f"Resuming at {dt_util.as_local(when):%H:%M} (after restart)"
        self._set_status(text)
        self.mgr.tracker.progress(self.kind, self.title, f"Home Assistant restarted – carrying on at {dt_util.as_local(when):%H:%M}…")

    @property
    def enabled(self) -> bool:
        return self.mgr.module_on(self.kind) and self.mgr.switch_on(f"auto_{self.kind}")

    @property
    def timeout_min(self) -> int:
        return int(self.options[CONF_OTHER_TIMEOUT])

    @property
    def current(self) -> str | None:
        return "; ".join(f"{k}: {v}" for k, v in self.lanes.items()) or None

    @callback
    def async_start(self) -> None:
        t = parse_time(self.opt(K_START))
        self._unsubs.append(
            async_track_time_change(self.hass, self._on_time, hour=t.hour, minute=t.minute, second=t.second)
        )

    @callback
    def reschedule(self) -> None:
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()
        self.async_start()

    async def async_stop(self) -> None:
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()
        if self.active:
            self._task.cancel()

    def _set_status(self, status: str) -> None:
        self.status = status
        self.mgr.async_notify_entities()

    # -------------------------------------------------- classification
    def classify(self, entity_id: str) -> tuple[str, str] | None:
        """Return (group, integration domain) for an update entity of this
        device, or None if this device doesn't handle it."""
        reg = er.async_get(self.hass).async_get(entity_id)
        platform = reg.platform if reg else None
        uid = (reg.unique_id if reg else "") or ""
        if self.mgr.is_own_update_entity(entity_id) or platform == DOMAIN:
            return None
        group: str | None
        if platform == "hassio":
            if uid == "home_assistant_core_version_latest":
                group = GROUP_CORE
            elif uid == "home_assistant_os_version_latest":
                group = GROUP_OS
            elif uid.startswith(("home_assistant_supervisor", "home_assistant_host")):
                return None
            else:
                group = GROUP_ADDON
        elif platform is None and entity_id == "update.home_assistant_core_update":
            group = GROUP_CORE
        elif platform is None and entity_id == "update.home_assistant_operating_system_update":
            group = GROUP_OS
        elif platform is None and entity_id == "update.home_assistant_supervisor_update":
            return None
        elif platform in MARKETPLACE_PLATFORMS:
            group = GROUP_MARKETPLACE
        else:
            group = GROUP_INTEGRATION
        if (group in SYSTEM_GROUPS) != (self.kind == UPD_OS):
            return None
        return group, (platform or "unknown")

    def group_enabled(self, group: str, domain: str) -> bool:
        o = self.options
        if group == GROUP_CORE:
            return bool(o[CONF_OS_CORE])
        if group == GROUP_OS:
            return bool(o[CONF_OS_OS])
        if group == GROUP_ADDON:
            return bool(o[CONF_OTHER_ADDONS])
        if group == GROUP_MARKETPLACE:
            return bool(o[CONF_OTHER_MARKETPLACE])
        return self.int_mode(domain) != MODE_OFF

    def int_mode(self, domain: str) -> str:
        return (self.options.get(CONF_OTHER_INT_MODE) or {}).get(domain, default_int_mode(domain))

    def item_mode(self, group: str, domain: str) -> str:
        """Night window or any time (system / phase 1 are always night)."""
        if group == GROUP_INTEGRATION:
            return self.int_mode(domain)
        return MODE_NIGHT

    def min_age(self, group: str, domain: str) -> int:
        o = self.options
        if group in SYSTEM_GROUPS:
            return int(o[CONF_OS_AGE])
        if group == GROUP_ADDON:
            return int(o[CONF_OTHER_ADDON_AGE])
        if group == GROUP_MARKETPLACE:
            return int(o[CONF_OTHER_MARKETPLACE_AGE])
        return int((o.get(CONF_OTHER_INT_AGE) or {}).get(domain, o.get(CONF_OTHER_INT_AGE_DEFAULT, 0)))

    @property
    def installing_groups(self) -> set[str]:
        return {g for g, _ in self._installing.values()}

    @property
    def installing_domains(self) -> set[str]:
        return {d for _, d in self._installing.values()}

    def int_order(self, domain: str) -> int:
        return int((self.options.get(CONF_OTHER_INT_ORDER) or {}).get(domain, default_int_order(domain)))

    def item_order(self, group: str, domain: str) -> int:
        """Stage 1–10 (OS Updates: always 0)."""
        if group == GROUP_INTEGRATION:
            return self.int_order(domain)
        if group == GROUP_ADDON:
            return int(self.options.get(CONF_OTHER_ADDON_ORDER) or 1)
        if group == GROUP_MARKETPLACE:
            return int(self.options.get(CONF_OTHER_MARKETPLACE_ORDER) or 1)
        return 0

    def lane_for(self, eid: str, group: str) -> tuple[str, str]:
        if self.kind == UPD_OS:
            return LANE_SYSTEM, "System"
        if group in PHASE1_GROUPS:
            return LANE_PHASE1, "Add-ons and Marketplace"
        return lane_of(self.hass, eid)

    # ------------------------------------------------- age and catch-up
    @staticmethod
    def _age_key(eid: str, group: str, domain: str, version: str) -> str:
        if group == GROUP_INTEGRATION:
            return f"i:{domain}:{version}"
        return f"e:{eid}:{version}"

    def record_seen(self) -> None:
        """Remember when each version was first seen, and since when each
        item has had any update waiting (catch-up)."""
        data = self.mgr.store.data
        seen = data.setdefault("seen_v", {})
        waiting = data.setdefault("waiting_since", {})
        now = dt_util.utcnow().isoformat()
        changed = False
        pending_now = set()
        live_keys = set()
        for state in self.hass.states.async_all("update"):
            cls = self.classify(state.entity_id)
            if cls is None:
                continue
            if state.state == STATE_ON and state.attributes.get("latest_version"):
                live_keys.add(self._age_key(state.entity_id, cls[0], cls[1], str(state.attributes["latest_version"])))
            if state.state != STATE_ON:
                if state.state == STATE_OFF and waiting.pop(state.entity_id, None):
                    changed = True
                continue
            pending_now.add(state.entity_id)
            latest = state.attributes.get("latest_version")
            if latest:
                key = self._age_key(state.entity_id, cls[0], cls[1], str(latest))
                if key not in seen:
                    seen[key] = now
                    changed = True
            if state.entity_id not in waiting:
                waiting[state.entity_id] = now
                changed = True
        # 0.3.6: forget versions that stopped waiting long ago (kept 60 days for the catch-up maths)
        cutoff = (dt_util.utcnow() - timedelta(days=60)).isoformat()
        for key in [k for k, t in seen.items() if k not in live_keys and str(t) < cutoff]:
            seen.pop(key)
            changed = True
        if changed:
            self.mgr.store.save()

    def _days_since(self, iso: str | None) -> float:
        when = dt_util.parse_datetime(iso) if iso else None
        if when is None:
            return 0.0
        return (dt_util.utcnow() - when).total_seconds() / 86400

    def age_days(self, eid: str, group: str, domain: str, version: str) -> float:
        return self._days_since(self.mgr.store.data.get("seen_v", {}).get(self._age_key(eid, group, domain, str(version))))

    def waiting_days(self, eid: str) -> float:
        return self._days_since(self.mgr.store.data.get("waiting_since", {}).get(eid))

    def age_check(self, eid: str, group: str, domain: str, version: str | None) -> tuple[bool, bool, float]:
        """Return (ok, by_catchup, days_left)."""
        min_age = self.min_age(group, domain)
        if not min_age or not version:
            return True, False, 0
        age = self.age_days(eid, group, domain, version)
        if age >= min_age:
            return True, False, 0
        mult = int(self.opt(K_CATCHUP) or 0)
        if mult and self.waiting_days(eid) >= mult * min_age:
            return True, True, 0
        left = min_age - age
        if mult:
            left = min(left, mult * min_age - self.waiting_days(eid))
        return False, False, max(left, 0)

    # --------------------------------------------------------- listing
    def _items(self) -> list[dict]:
        """All pending update entities this device handles."""
        out = []
        for state in self.hass.states.async_all("update"):
            if state.state != STATE_ON:
                continue
            cls = self.classify(state.entity_id)
            if cls is None:
                continue
            group, domain = cls
            name = str(state.attributes.get("friendly_name") or state.entity_id)
            lane, lane_name = self.lane_for(state.entity_id, group)
            out.append(
                {
                    "entity_id": state.entity_id,
                    "name": name,
                    "group": group,
                    "domain": domain,
                    "lane": lane,
                    "lane_name": lane_name,
                    "order": self.item_order(group, domain),
                    "from": state.attributes.get("installed_version"),
                    "to": state.attributes.get("latest_version"),
                    "features": int(state.attributes.get("supported_features", 0)),
                }
            )
        out.sort(key=lambda i: (GROUP_ORDER.index(i["group"]), i["name"].lower()))
        return out

    def integration_domains(self) -> set[str]:
        """Integrations with update entities handled by Other Updates."""
        out = set()
        if self.kind != UPD_OTHER:
            return out
        for state in self.hass.states.async_all("update"):
            cls = self.classify(state.entity_id)
            if cls and cls[0] == GROUP_INTEGRATION:
                out.add(cls[1])
        return out

    def preview(self) -> list[dict]:
        """What the next run would do with each pending update."""
        exclude = set(self.options.get(CONF_EXCLUDE) or [])
        out = []
        for it in self._items():
            entry = {
                "name": it["name"],
                "type": self.mgr.integration_name(it["domain"]) if it["group"] == GROUP_INTEGRATION else GROUP_LABEL[it["group"]],
                "version": f"{it['from']} → {it['to']}",
            }
            if self.kind == UPD_OTHER and it["group"] == GROUP_INTEGRATION:
                entry["lane"] = it["lane_name"]
                entry["order"] = it["order"]
            elif self.kind == UPD_OTHER and it["group"] == GROUP_ADDON:  # 0.3.5b4
                entry["order"] = int(self.options.get(CONF_OTHER_ADDON_ORDER) or 1)
            elif self.kind == UPD_OTHER and it["group"] == GROUP_MARKETPLACE:
                entry["order"] = int(self.options.get(CONF_OTHER_MARKETPLACE_ORDER) or 1)
            ok, catchup, left = self.age_check(it["entity_id"], it["group"], it["domain"], it["to"])
            if it["entity_id"] in exclude:
                entry["plan"] = "excluded"
            elif not self.group_enabled(it["group"], it["domain"]):
                entry["plan"] = f"skipped ({entry['type']} updates are off)"
            elif not it["features"] & UpdateEntityFeature.INSTALL:
                entry["plan"] = "can't be installed automatically"
            elif not ok:
                when = dt_util.as_local(dt_util.utcnow() + timedelta(days=left))
                entry["plan"] = f"waiting – too new (installs from {when:%b %-d})"
            elif catchup:
                entry["plan"] = "will install (catch-up)"
            else:
                mode = self.item_mode(it["group"], it["domain"])
                entry["plan"] = "will install" + (" (any time)" if mode == MODE_ANYTIME else "")
            out.append(entry)
        # run order: Core / OS (no order) first, then by order, then by name
        out.sort(key=lambda e: (e.get("order", 0), e["name"].lower()))
        return out

    def in_progress(self, lane: str | None = None) -> list[str]:
        """Update entities installing right now (optionally one lane)."""
        out = []
        for s in self.hass.states.async_all("update"):
            if not is_truthy_progress(s.attributes.get("in_progress")):
                continue
            if lane is not None:
                cls = self.classify(s.entity_id)
                if cls is None or self.lane_for(s.entity_id, cls[0])[0] != lane:
                    continue
            out.append(s.entity_id)
        return out

    # --------------------------------------------------------- schedule
    def _nights(self, first_day: date) -> list[tuple[datetime, datetime]]:
        out = []
        for n in range(0, int(self.opt(K_RETRY)) + 1):
            out.append(kind_window(self.options, self.kind, first_day + timedelta(days=n)))
        return out

    def next_run(self, now: datetime | None = None) -> datetime | None:
        now = dt_util.as_local(now or dt_util.now())
        day = int(self.opt(K_DAY))
        run = self.run
        for months_ahead in range(0, 3):
            y, m = now.year, now.month + months_ahead
            while m > 12:
                m -= 12
                y += 1
            try:
                first = date(y, m, day)
            except ValueError:
                continue
            this_month = run and run.get("kind") == "scheduled" and run.get("month") == f"{y:04d}-{m:02d}"
            if this_month and (run.get("state") != S_UNFINISHED or self.active):
                continue  # this month's run is done / running
            nights = [kind_window(self.options, self.kind, first)]
            if this_month:  # unfinished: retry nights still count
                nights = self._nights(first)[1:]
            for start, _ in nights:
                if start > now:
                    return start
        return None

    def should_start(self, now: datetime) -> bool:
        if not self.enabled or self.active:
            return False
        day = int(self.opt(K_DAY))
        run = self.run
        this_month = run and run.get("kind") == "scheduled" and run.get("month") == month_key(now)
        if now.day == day:
            return not (this_month and run.get("state") != S_UNFINISHED)
        if day < now.day <= day + int(self.opt(K_RETRY)):
            return bool(this_month and run.get("state") == S_UNFINISHED)
        return False

    @callback
    def _on_time(self, now: datetime) -> None:
        if self.should_start(dt_util.as_local(now)):
            self.start(kind="scheduled")

    @callback
    def reset_month(self) -> bool:
        """Schedule – Reset this month's run: the schedule fires again at the
        set day and start time. A start time already passed isn't caught up."""
        if self.active or self.awaiting_resume:
            self.mgr.tracker.log(f"{self.title}: Reset this month's run pressed, but a run is going – press Stop first")
            return False
        run = self.run
        if run:
            if run.get("kind") != RUN_RESET:
                run["reset_from"] = run.get("kind")
            run["kind"] = RUN_RESET
        else:
            run = {"kind": RUN_RESET, "month": month_key(dt_util.now()), "state": RUN_RESET}
        run["reset_at"] = dt_util.utcnow().isoformat()
        self.run = run
        self.mgr.store.save()
        nxt = self.next_run()
        when = f"{dt_util.as_local(nxt):%b %-d at %H:%M}" if nxt else "not scheduled"
        self.mgr.tracker.log(f"{self.title}: this month's run was reset – next run {when}")
        self.mgr.async_notify_entities()
        return True

    @callback
    def catch_up_missed(self, now: datetime | None = None) -> bool:
        """Start a scheduled run whose start time was missed (Home Assistant
        wasn't running then) while its window is still open."""
        if not self.enabled or self.active or self.awaiting_resume:
            return False
        now = dt_util.as_local(now or dt_util.now())
        reset_at = dt_util.parse_datetime((self.run or {}).get("reset_at") or "")
        for day in (now.date(), now.date() - timedelta(days=1)):
            begin, end = kind_window(self.options, self.kind, day)
            if reset_at and begin <= reset_at:
                continue  # passed before Reset was pressed: waits for the next start
            if begin <= now < end and self.should_start(begin):
                self.mgr.tracker.log(
                    f"{self.title}: the {dt_util.as_local(begin):%H:%M} start was missed "
                    "(Home Assistant wasn't running) – starting now"
                )
                return self.start(kind="scheduled", first_day=day)
        return False

    # ------------------------------------------------------------ start
    def start(self, kind: str = "manual", first_day: date | None = None, ignore_age: bool = False) -> bool:
        """Start a run. Returns False if one is already running."""
        if self.active:
            return False
        now = dt_util.now()
        run = self.run
        reuse = (
            kind == "scheduled"
            and run
            and run.get("kind") == "scheduled"
            and run.get("month") == month_key(now)
            and run.get("state") == S_UNFINISHED
        )
        if reuse:
            run["state"] = S_RUNNING
            for res in run["results"].values():
                if res.get("result") in (R_FAILED, R_TIMED_OUT):
                    res["attempts"] = 0
        else:
            nights = []
            anytime_until = None
            if kind == "scheduled":
                first = first_day or now.date()
                nights = [(a.isoformat(), b.isoformat()) for a, b in self._nights(first)]
                anytime_until = (
                    kind_window(self.options, self.kind, first)[0]
                    + timedelta(days=int(self.options[CONF_OTHER_ANYTIME_DAYS]))
                ).isoformat()
            run = {
                "kind": kind,
                "month": month_key(now),
                "started": dt_util.utcnow().isoformat(),
                "nights": nights,
                "anytime_until": anytime_until,
                "state": S_RUNNING,
                "results": {},
                "current": {},
                "resumes": 0,
                "installed_since_restart": False,
                **({"ignore_age": True} if ignore_age else {}),
            }
        self.run = run
        self.mgr.store.save()
        self._stop_requested = False
        self.mgr.tracker.log(f"{self.title}: run started" + (" (retry night)" if reuse else f" ({kind})")
                             + (" – ignoring release ages" if run.get("ignore_age") else ""))
        self._task = self.hass.async_create_background_task(self._run(), f"{DOMAIN}_{self.kind}_run")
        return True

    def request_stop(self) -> None:
        if self.active:
            self._stop_requested = True
            self._set_status("Stopping after the current item(s)")

    # ----------------------------------------------------------- resume
    async def async_on_started(self) -> None:
        """Called a while after Home Assistant has started."""
        run = self.run
        if not run or run.get("state") not in (S_RUNNING, S_REBOOTING) or self.active:
            return
        self._check_interrupted(run)
        if run.pop("planned_restart", False) or run.get("state") == S_REBOOTING:
            run["state"] = S_RUNNING
        else:
            run["resumes"] = run.get("resumes", 0) + 1
        run["installed_since_restart"] = False
        if run["resumes"] > int(self.options[CONF_MAX_RESUMES]):
            await self._end(run, S_STOPPED, "Stopped: too many interruptions")
            return
        if self._all_windows_over(run):
            await self._end(run, S_UNFINISHED, "Window passed during a restart")
            return
        self.mgr.store.save()
        self.mgr.tracker.log(f"{self.title}: run resumed after restart")
        self._stop_requested = False
        self._task = self.hass.async_create_background_task(self._run(resumed=True), f"{DOMAIN}_{self.kind}_run")

    def _check_interrupted(self, run: dict) -> None:
        """Work out what happened to items that were installing."""
        current = run.get("current") or {}
        if isinstance(current, str):  # 0.1.x
            current = {"x": current}
        run["current"] = {}
        switch = run.pop("os_switch", None) or {}
        for eid in current.values():
            res = run["results"].get(eid, {})
            if switch.get("entity_id") == eid:
                running = supervisor.os_version(self.hass)
                if running == switch.get("to") or (running is None and self._is_done(eid, res.get("to"))):
                    res["result"] = R_INSTALLED
                    res.pop("error", None)
                    self.mgr.tracker.log(f"Installed {res.get('name', eid)} {res.get('from')} → {res.get('to')}", eid)
                else:
                    # the new version didn't start (HAOS fell back): don't
                    # reboot into it again this month
                    res["result"] = R_FAILED
                    res["attempts"] = ITEM_ATTEMPTS
                    res["error"] = f"Still running {running} after the reboot – {switch.get('to')} didn't start"
                    self.mgr.tracker.log(f"{res.get('name', eid)}: {res['error']}", eid)
                run["results"][eid] = res
                continue
            if self._is_done(eid, res.get("to")):
                res["result"] = R_INSTALLED
                self.mgr.tracker.log(f"Installed {res.get('name', eid)} {res.get('from')} → {res.get('to')}", eid)
            elif res.get("attempts", 0) >= ITEM_ATTEMPTS:
                res["result"] = R_FAILED
                res["error"] = "Interrupted by a restart and still not installed"
            else:
                res["result"] = "interrupted"
            run["results"][eid] = res

    # ---------------------------------------------------------- windows
    def _night_ok(self, run: dict, now: datetime) -> bool:
        nights = run.get("nights") or []
        if not nights:
            return True  # manual run: no window
        return any(dt_util.parse_datetime(a) <= now < dt_util.parse_datetime(b) for a, b in nights)

    def _next_night(self, run: dict, now: datetime) -> datetime | None:
        starts = [dt_util.parse_datetime(a) for a, _ in run.get("nights") or []]
        future = [s for s in starts if s and s > now]
        return min(future) if future else None

    def _anytime_ok(self, run: dict, now: datetime) -> bool:
        until = run.get("anytime_until")
        return not until or now < dt_util.parse_datetime(until)

    def _eligible_now(self, run: dict, mode: str, now: datetime) -> bool:
        if mode == MODE_ANYTIME:
            return self._anytime_ok(run, now) or self._night_ok(run, now)
        return self._night_ok(run, now)

    def _all_windows_over(self, run: dict) -> bool:
        if not run.get("nights"):
            return False
        now = dt_util.utcnow()
        if self._night_ok(run, now) or self._next_night(run, now):
            return False
        has_anytime = any(m == MODE_ANYTIME for m in (self.options.get(CONF_OTHER_INT_MODE) or {}).values())
        return not (self.kind == UPD_OTHER and has_anytime and self._anytime_ok(run, now))

    # -------------------------------------------------------------- run
    async def _run(self, resumed: bool = False) -> None:
        run = self.run
        try:
            # never at the same time as the other update device
            await self._wait_for_partner(run)
            if self.mgr.on_battery():
                self.mgr.alert_ups(self.title)
                await self._end(run, S_UNFINISHED, "Postponed: running on UPS battery")
                return
            if resumed:
                if not await self._health_gate(run, "after the restart"):
                    raise _Halt
            elif not await self._health_gate(
                run, "before starting", fail_state=S_UNFINISHED,
                fail_reason="Postponed: health check failed before starting",
            ):
                raise _Halt
            self.record_seen()
            if self.kind == UPD_OS:
                await self._lane(run, LANE_SYSTEM, exclusive=True)
            else:
                await self._run_other(run)
            await self._finish(run)
        except _Rebooting:
            pass  # state stays "running"; resumes after startup
        except _Halt:
            if run.get("state") == S_RUNNING:
                await self._finish(run)
        except asyncio.CancelledError:
            raise
        except Exception as err:  # noqa: BLE001
            _LOGGER.exception("Update run failed")
            await self._end(run, S_UNFINISHED, f"Stopped by an error: {err}")
        finally:
            self._installing.clear()
            self._rebooting = False
            self.lanes.clear()
            self._exclusive.set()
            self._busy_lanes.clear()

    async def _wait_for_partner(self, run: dict) -> None:
        """Never at the same time as the other update device – including while
        its run waits to carry on after a restart / reboot."""
        partner = self.mgr.updaters.get(UPD_OTHER if self.kind == UPD_OS else UPD_OS)
        self._waiting_for_partner = True
        try:
            while partner and partner.busy_for_partner:
                if self._all_windows_over(run):
                    break
                self._set_status(f"Waiting for {partner.title.split('– ')[-1]} to finish")
                await asyncio.sleep(POLL)
        finally:
            self._waiting_for_partner = False

    async def _run_other(self, run: dict) -> None:
        """Strict stages by order number (1, 2, 3…). Each stage is finished
        (installed, failed, timed out, too new, excluded or off) before the
        next starts – across nights if need be. Within a stage: add-ons, then
        Marketplace items (one at a time, nothing else running); the host
        reboot after the last stage that has add-ons / Marketplace items;
        then the network lanes, in parallel."""
        orders = sorted({it["order"] for it in self._items()})
        for order in orders:
            run["stage"] = order
            if any(it["lane"] == LANE_PHASE1 and it["order"] == order for it in self._items()):
                await self._lane(run, LANE_PHASE1, exclusive=True, order=order)
            later = [it for it in self._todo(run, LANE_PHASE1) if it["order"] > order]
            if not later and await self._maybe_reboot(run):
                raise _Rebooting
            lanes = sorted({it["lane"] for it in self._items() if it["order"] == order and it["lane"] != LANE_PHASE1})
            tasks = [asyncio.create_task(self._lane(run, lane, order=order)) for lane in lanes]
            try:
                results = await asyncio.gather(*tasks, return_exceptions=True)
            except asyncio.CancelledError:
                for t in tasks:
                    t.cancel()
                raise
            # every lane finished its current item before stopping
            for exc in results:
                if isinstance(exc, _Rebooting):
                    raise exc
            for exc in results:
                if isinstance(exc, BaseException):
                    raise exc
        run.pop("stage", None)
        # nothing left in any stage, but something still needs the reboot
        if await self._maybe_reboot(run):
            raise _Rebooting

    def _todo(self, run: dict, lane: str, order: int | None = None) -> list[dict]:
        """Items of a lane (and stage) still to do this run (any window)."""
        out = []
        exclude = set(self.options.get(CONF_EXCLUDE) or [])
        for it in self._items():
            if it["lane"] != lane:
                continue
            if order is not None and it["order"] != order:
                continue
            eid = it["entity_id"]
            res = run["results"].get(eid)
            if res and res.get("result") in DONE_RESULTS:
                continue
            if res and res.get("result") in (R_FAILED, R_TIMED_OUT) and res.get("attempts", 0) >= ITEM_ATTEMPTS:
                continue
            base = {"name": it["name"], "group": it["group"], "domain": it["domain"], "from": it["from"], "to": it["to"]}
            if eid in exclude:
                run["results"][eid] = {**base, "result": R_EXCLUDED}
                continue
            if not self.group_enabled(it["group"], it["domain"]):
                continue
            if not it["features"] & UpdateEntityFeature.INSTALL:
                run["results"][eid] = {**base, "result": R_NOT_INSTALLABLE}
                continue
            ok, catchup, _ = self.age_check(eid, it["group"], it["domain"], it["to"])
            if run.get("ignore_age"):  # 0.3.6b2: Run all – ignore release ages
                ok, catchup = True, False
            if not ok:
                if not res or res.get("result") != R_TOO_NEW:
                    self.mgr.tracker.log(f"Skipped {it['name']} {it['to']}: too new", eid)
                run["results"][eid] = {**base, "result": R_TOO_NEW}
                continue
            it["catchup"] = catchup
            it["mode"] = self.item_mode(it["group"], it["domain"])
            out.append(it)
        return out

    async def _lane(self, run: dict, lane: str, exclusive: bool = False, order: int | None = None) -> None:
        """Install a lane's items one at a time."""
        while True:
            if self._rebooting:
                raise _Rebooting
            if self._stop_requested:
                raise _halt(run, "Stopped by request", S_STOPPED)
            if run.get("halt"):
                raise _Halt
            todo = self._todo(run, lane, order)
            now = dt_util.utcnow()
            ready = [it for it in todo if self._eligible_now(run, it["mode"], now)]
            if not ready:
                if not todo:
                    self._lane_done(run, lane)
                    return
                # add-ons / Marketplace done for tonight: reboot before waiting
                if exclusive and await self._maybe_reboot(run):
                    raise _Rebooting
                nxt = self._next_night(run, now)
                if nxt is None:
                    return  # nothing left in any window
                self.lanes.pop(todo[0]["lane_name"], None)
                self._set_status(f"Waiting for the next night ({dt_util.as_local(nxt):%b %-d %H:%M})")
                await self._sleep_until(run, nxt)
                continue
            it = ready[0]
            if self.mgr.on_battery():
                self.mgr.alert_ups(self.title)
                raise _halt(run, "Postponed: running on UPS battery", S_UNFINISHED)
            await self._install_item(run, it, exclusive, ready, todo)

    def _lane_done(self, run: dict, lane: str) -> None:
        """Show a finished lane as done in the progress notification."""
        name = self._lane_names.get(lane)
        if not name or name not in self.lanes:
            return
        counts: dict[str, int] = {}
        for res in run.get("results", {}).values():
            if res.get("lane") == name:
                counts[res.get("result")] = counts.get(res.get("result"), 0) + 1
        parts = [f"{counts[r]} {r}" for r in (R_INSTALLED, R_FAILED, R_TIMED_OUT) if counts.get(r)]
        self.lanes[name] = "✓ done" + (f" – {', '.join(parts)}" if parts else "")
        self._progress()

    async def _sleep_until(self, run: dict, when: datetime) -> None:
        """Sleep in short steps so a stop or halt is noticed."""
        while dt_util.utcnow() < when:
            if self._stop_requested or run.get("halt"):
                return
            await asyncio.sleep(min(max((when - dt_util.utcnow()).total_seconds(), 0.01), 60))

    async def _install_item(self, run: dict, it: dict, exclusive: bool, ready: list, todo: list) -> None:
        eid, lane, name = it["entity_id"], it["lane"], it["name"]
        # exclusivity: phase 1 / system items run with nothing else going
        if exclusive:
            self._exclusive.clear()
            ok = await self._wait_idle(run, None, name, exclude_lane=lane)
        else:
            await self._exclusive.wait()
            if self._rebooting:
                raise _Rebooting
            if run.get("halt") or self._stop_requested:
                return  # another lane stopped the run while we waited
            ok = await self._wait_idle(run, lane, name)
        if not ok:
            self._exclusive.set()
            raise _halt(run, "Another install was still running – continuing on the retry night", S_UNFINISHED)
        # the wait can take up to the item timeout: check everything again
        try:
            go = self._pre_install_gate(run, it)
        except BaseException:
            if exclusive:
                self._exclusive.set()
            raise
        if not go:
            if exclusive:
                self._exclusive.set()
            return  # the lane loop picks the next item (or waits / stops)
        self._busy_lanes.add(lane)
        attempts = run["results"].get(eid, {}).get("attempts", 0) + 1
        run["results"][eid] = {
            "name": name, "group": it["group"], "domain": it["domain"],
            "from": it["from"], "to": it["to"], "result": R_INSTALLING, "attempts": attempts,
            "lane": it["lane_name"], **({"catchup": True} if it.get("catchup") else {}),
        }
        run["current"][lane] = eid
        self._lane_names[lane] = it["lane_name"]
        done_count = len([r for r in run["results"].values() if r.get("lane") == it["lane_name"] and r.get("result") == R_INSTALLED])
        self.lanes[it["lane_name"]] = f"{name} ({done_count + 1}/{done_count + len(todo)})"
        self._set_status("Installing")
        self._progress()
        if it["group"] in SYSTEM_GROUPS:
            # Core restarts HA, OS may reboot the host: a planned restart,
            # not an interruption (doesn't count toward Maximum resume attempts)
            run["planned_restart"] = True
            await self.mgr.store.flush()
        else:
            self.mgr.store.save()
        self._installing[eid] = (it["group"], it["domain"])
        try:
            result, error = await self._install(eid, it["group"], it["to"])
        finally:
            self._installing.pop(eid, None)
            self._busy_lanes.discard(lane)
            if exclusive:
                self._exclusive.set()
        if it["group"] in SYSTEM_GROUPS:
            run.pop("planned_restart", None)  # still here: nothing restarted
        if result == R_INSTALLED and it["group"] == GROUP_OS and supervisor.is_haos(self.hass):
            # the Supervisor may only stage the new OS: make sure the box
            # boots into it (raises _Rebooting when it reboots)
            result, error = await self._os_switch_over(run, it, lane)
        res = run["results"][eid]
        res["result"] = result
        if error:
            res["error"] = error
        run["current"].pop(lane, None)
        if result == R_INSTALLED:
            if it["group"] in PHASE1_GROUPS:
                run["installed_since_restart"] = True
            self.mgr.tracker.log(
                f"Installed {name} {it['from']} → {it['to']}" + (" (catch-up)" if it.get("catchup") else ""), eid
            )
        else:
            self.mgr.tracker.log(f"{name}: {result}{f' – {error}' if error else ''}", eid)
        self.mgr.store.save()
        self._progress()
        # also after a failed / timed-out item: a coordinator that failed to
        # flash may have left its network down – don't carry on into it
        if result in (R_INSTALLED, R_FAILED, R_TIMED_OUT) and it["group"] not in SYSTEM_GROUPS:
            if not await self._health_gate(run, f"after {name}"):
                raise _Halt
        await asyncio.sleep(int(self.options[CONF_OTHER_PAUSE]))

    async def _os_switch_over(self, run: dict, it: dict, lane: str) -> tuple[str, str | None]:
        """After an OS install: the new version only runs after a reboot.

        Wait a little for the Supervisor to reboot by itself; if it doesn't,
        reboot the host (never on UPS battery). After the reboot the running
        version is checked before the OS counts as installed.
        """
        eid, target = it["entity_id"], str(it["to"])
        if supervisor.os_version(self.hass) == target:
            return R_INSTALLED, None
        res = run["results"][eid]
        res["result"] = R_INSTALLING
        run["current"][lane] = eid
        run["os_switch"] = {"entity_id": eid, "to": target}
        run["planned_restart"] = True
        await self.mgr.store.flush()
        self._set_status(f"Operating System {target} staged – waiting for the reboot")
        self.mgr.tracker.progress(self.kind, self.title, f"Operating System {target} staged – waiting for the reboot…")
        waited = 0
        while waited < OS_REBOOT_WAIT:
            if self._stop_requested:
                self._os_left_staged(run, eid, lane, target, "Stopped before the reboot")
                raise _halt(run, "Stopped by request", S_STOPPED)
            await asyncio.sleep(POLL)
            waited += POLL
        # never reboot on top of another install (e.g. firmware started by hand)
        if not await self._wait_idle(run, None, f"the reboot into Operating System {target}", exclude_lane=lane):
            self._os_left_staged(run, eid, lane, target, "Another install was still running")
            raise _halt(run, "Reboot postponed: an install was still running", S_UNFINISHED)
        if self._stop_requested:
            self._os_left_staged(run, eid, lane, target, "Stopped before the reboot")
            raise _halt(run, "Stopped by request", S_STOPPED)
        # scheduled: wait until stop-by; Run now (no window): up to the item timeout
        give_up = None if run.get("nights") else dt_util.utcnow() + timedelta(minutes=self.timeout_min)
        while self.mgr.on_battery():
            now = dt_util.utcnow()
            if not self._night_ok(run, now) or (give_up and now > give_up):
                run.pop("os_switch", None)
                run.pop("planned_restart", None)
                return R_FAILED, f"{target} staged but not started – the box was on UPS battery (it starts at the next reboot)"
            self._set_status("Reboot postponed: running on UPS battery")
            if self._stop_requested:
                self._os_left_staged(run, eid, lane, target, "Stopped before the reboot")
                raise _halt(run, "Stopped by request", S_STOPPED)
            await asyncio.sleep(POLL)
        self._rebooting = True
        await self.mgr.store.flush()
        self._set_status("Rebooting")
        self.mgr.tracker.progress(self.kind, self.title, f"Operating System {target} staged – rebooting to start it…")
        self.mgr.tracker.log(f"Operating System {target} staged – rebooting to switch over", eid)
        await supervisor.reboot_host(self.hass)
        raise _Rebooting

    def _os_left_staged(self, run: dict, eid: str, lane: str, target: str, why: str) -> None:
        """No reboot: the new OS stays staged and starts at the next reboot.
        The next run (retry night / next month) checks it again."""
        run.pop("os_switch", None)
        run.pop("planned_restart", None)
        run["current"].pop(lane, None)
        res = run["results"].get(eid, {})
        res["result"] = R_STAGED
        res["error"] = f"{why} – {target} starts at the next reboot"
        run["results"][eid] = res
        self.mgr.tracker.log(f"{res.get('name', eid)}: {res['error']}", eid)
        self.mgr.store.save()

    def _pre_install_gate(self, run: dict, it: dict) -> bool:
        """Last check right before the install call. Raises to stop the run;
        False = skip this item for now (the lane loop decides what's next)."""
        if self._rebooting:
            raise _Rebooting
        if self._stop_requested:
            raise _halt(run, "Stopped by request", S_STOPPED)
        if run.get("halt"):
            raise _Halt
        if self.mgr.on_battery():
            self.mgr.alert_ups(self.title)
            raise _halt(run, "Postponed: running on UPS battery", S_UNFINISHED)
        eid = it["entity_id"]
        fresh = next((t for t in self._todo(run, it["lane"]) if t["entity_id"] == eid), None)
        if fresh is None:
            return False  # excluded, turned off, installed meanwhile or too new now
        # a newer version or a changed setting during the wait: use what's true now
        for key in ("from", "to", "mode", "order"):
            if key in fresh:
                it[key] = fresh[key]
        if fresh.get("catchup"):
            it["catchup"] = True
        else:
            it.pop("catchup", None)
        return self._eligible_now(run, it["mode"], dt_util.utcnow())

    async def _wait_idle(self, run: dict, lane: str | None, name: str, exclude_lane: str | None = None) -> bool:
        """Wait until nothing (or nothing in `lane`) is installing.

        Includes the item's own entity: an install that timed out may still
        be running on the device and must never be started again on top of
        itself. False if still busy when the item timeout runs out.
        """
        started = dt_util.utcnow()
        limit = started + timedelta(minutes=self.timeout_min)
        logged = False
        while True:
            if lane is None:
                busy = self.in_progress() + [
                    f"lane {self._lane_names.get(b, b)}" for b in self._busy_lanes if b != exclude_lane
                ]
                busy += self.mgr.partner_busy(self.kind)
            else:
                busy = self.in_progress(lane)
            if not busy:
                if logged:
                    self._set_status("Installing")
                return True
            names = ", ".join(self._friendly(b) for b in busy)
            if dt_util.utcnow() > limit:
                self.mgr.tracker.log(f"Still installing: {names} – not starting {name}")
                return False
            if not logged and (dt_util.utcnow() - started).total_seconds() >= WAIT_LOG_AFTER:
                logged = True
                self.mgr.tracker.log(f"{self.title}: waiting for {names} to finish before starting {name}")
                self._set_status(f"Waiting for {self._friendly(busy[0])} to finish")
            await asyncio.sleep(POLL)

    def _friendly(self, eid: str) -> str:
        st = self.hass.states.get(eid) if "." in eid and " " not in eid else None
        return str(st.attributes.get("friendly_name") or eid) if st else eid

    async def _maybe_reboot(self, run: dict) -> bool:
        """Reboot the host once add-ons / Marketplace items are done (if
        anything was installed since the last restart). Returns True if the
        host is rebooting."""
        if self.kind != UPD_OTHER or not run.get("installed_since_restart") or not self.options[CONF_OTHER_REBOOT]:
            return False
        self._exclusive.clear()
        try:
            if not await self._wait_idle(run, None, "the reboot", exclude_lane=LANE_PHASE1):
                raise _halt(run, "Reboot postponed: an install was still running", S_UNFINISHED)
            if self._stop_requested:
                raise _halt(run, "Stopped by request", S_STOPPED)
            if run.get("halt"):
                raise _Halt
            if self.mgr.on_battery():
                raise _halt(run, "Reboot postponed: running on UPS battery", S_UNFINISHED)
            run["planned_restart"] = True
            run["installed_since_restart"] = False
            self._rebooting = True
            await self.mgr.store.flush()
            self._set_status("Rebooting")
            self.mgr.tracker.progress(self.kind, self.title, "Add-ons / Marketplace done – rebooting…")
            self.mgr.tracker.log(f"{self.title}: rebooting after add-ons / Marketplace")
            if supervisor.is_supervised(self.hass):
                await supervisor.reboot_host(self.hass)
            else:
                await supervisor.restart_ha(self.hass)
            return True
        finally:
            self._exclusive.set()

    async def _finish(self, run: dict) -> None:
        if run.get("halt"):
            state = run.pop("halt_state", S_STOPPED)
            await self._end(run, state, run.pop("halt"))
            return
        left = []
        lanes = {it["lane"] for it in self._items()}
        for lane in lanes:
            left += self._todo(run, lane)
        if left:
            await self._end(run, S_UNFINISHED, f"Window ended – {len(left)} update(s) left for next time")
        else:
            await self._end(run, S_DONE, "Finished")

    # --------------------------------------------------------- health
    async def _health_gate(
        self, run: dict, when: str, *, end: bool = True, fail_state: str = S_STOPPED, fail_reason: str | None = None,
    ) -> bool:
        if not self.options[CONF_HEALTH_CHECK]:
            return True
        async with self._health_lock:
            limit = dt_util.utcnow() + timedelta(minutes=int(self.options[CONF_HEALTH_WAIT]))
            while True:
                bad = self.mgr.unhealthy_entities()
                if not bad:
                    ir.async_delete_issue(self.hass, DOMAIN, ISSUE_HEALTH_FAILED)
                    return True
                if dt_util.utcnow() > limit:
                    break
                self._set_status(f"Health check {when}: waiting for {bad[0]}")
                await asyncio.sleep(POLL)
        ir.async_create_issue(
            self.hass, DOMAIN, ISSUE_HEALTH_FAILED, is_fixable=False, severity=ir.IssueSeverity.ERROR,
            translation_key=ISSUE_HEALTH_FAILED,
            translation_placeholders={"when": when, "entities": ", ".join(bad)},
        )
        reason = f"{fail_reason or f'Stopped: health check failed {when}'} ({', '.join(bad)})"
        if end:
            # inside lanes: halt them all; _finish ends the run
            run["halt"] = reason
            run["halt_state"] = fail_state
        return False

    # -------------------------------------------------------- install
    async def _install(self, eid: str, group: str, target: str | None) -> tuple[str, str | None]:
        """Install one update. Returns (result, error)."""
        data: dict[str, Any] = {"entity_id": eid}
        state = self.hass.states.get(eid)
        features = int(state.attributes.get("supported_features", 0)) if state else 0
        if features & UpdateEntityFeature.BACKUP and (
            (group == GROUP_CORE and self.options[CONF_OS_CORE_BACKUP])
            or (group == GROUP_ADDON and self.options[CONF_OTHER_ADDON_BACKUP])
        ):
            data["backup"] = True
        timeout = self.timeout_min * 60
        try:
            await asyncio.wait_for(self.hass.services.async_call("update", "install", data, blocking=True), timeout)
        except TimeoutError:
            return R_TIMED_OUT, f"No result after {self.timeout_min} min"
        except asyncio.CancelledError:
            raise
        except Exception as err:  # noqa: BLE001
            if await self._confirm_done(eid, target):
                return R_INSTALLED, None
            return R_FAILED, str(err) or type(err).__name__

        # Firmware keeps going after the service returns, and a Zigbee /
        # Z-Wave OTA only reports "installing" a little later. Failed only
        # when it's neither installing nor done for REFRESH_WAIT in a row
        # (refreshing the entity meanwhile); once it's installing, wait for it.
        limit = dt_util.utcnow() + timedelta(seconds=timeout)
        idle_since: datetime | None = None
        last_refresh: datetime | None = None
        while dt_util.utcnow() < limit:
            if self._is_done(eid, target):
                return R_INSTALLED, None
            st = self.hass.states.get(eid)
            now = dt_util.utcnow()
            if st is not None and is_truthy_progress(st.attributes.get("in_progress")):
                idle_since = None
            else:
                if idle_since is None:
                    idle_since = now
                elif (now - idle_since).total_seconds() >= REFRESH_WAIT:
                    return R_FAILED, "Install finished but the update is still pending"
                if last_refresh is None or (now - last_refresh).total_seconds() >= REFRESH_POLL:
                    last_refresh = now
                    try:
                        await self.hass.services.async_call(
                            "homeassistant", "update_entity", {"entity_id": eid}, blocking=True
                        )
                    except Exception:  # noqa: BLE001
                        pass
                    if self._is_done(eid, target):
                        return R_INSTALLED, None
            await asyncio.sleep(POLL)
        return R_TIMED_OUT, f"Still installing after {self.timeout_min} min"

    async def _confirm_done(self, eid: str, target: str | None) -> bool:
        """Refresh before calling it failed: ask the entity to re-read its
        version and re-check for a few minutes (slow integrations)."""
        limit = dt_util.utcnow() + timedelta(seconds=REFRESH_WAIT)
        while True:
            if self._is_done(eid, target):
                return True
            try:
                await self.hass.services.async_call(
                    "homeassistant", "update_entity", {"entity_id": eid}, blocking=True
                )
            except Exception:  # noqa: BLE001
                pass
            await asyncio.sleep(1)
            if self._is_done(eid, target):
                return True
            if dt_util.utcnow() >= limit:
                return False
            await asyncio.sleep(REFRESH_POLL)

    def _is_done(self, eid: str, target: str | None) -> bool:
        st = self.hass.states.get(eid)
        if st is None or st.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
            return False
        if st.state == STATE_OFF:
            return True
        return bool(target) and st.attributes.get("installed_version") == target

    def settle_timed_out(self, run: dict) -> None:
        """An item that timed out but finished later counts as installed."""
        for eid, res in run.get("results", {}).items():
            if res.get("result") == R_TIMED_OUT and self._is_done(eid, res.get("to")):
                res["result"] = R_INSTALLED
                res.pop("error", None)
                self.mgr.tracker.log(f"Installed {res.get('name', eid)} (finished after the timeout)", eid)

    # --------------------------------------------------------- ending
    async def _end(self, run: dict, state: str, reason: str) -> None:
        run["state"] = state
        run["current"] = {}
        run["finished"] = dt_util.utcnow().isoformat()
        run["reason"] = reason
        run.pop("halt", None)
        self.settle_timed_out(run)
        self._track_failures(run)
        self.sweep_failures()
        self._add_history(run, reason)
        await self.mgr.store.flush()
        self._finish_summary(run, reason)
        self.mgr.alert_run_end(self, run)

    def _add_history(self, run: dict, reason: str) -> None:
        results = run.get("results", {}).values()
        entry = {
            "started": run.get("started"),
            "finished": run.get("finished") or dt_util.utcnow().isoformat(),
            "kind": run.get("kind"),
            "result": run.get("state"),
            "reason": reason,
            "installed": [
                f"{r.get('name')} {r.get('from')} → {r.get('to')}" + (" (catch-up)" if r.get("catchup") else "")
                for r in results if r.get("result") == R_INSTALLED
            ],
            "failed": [f"{r.get('name')}: {r.get('error') or r.get('result')}" for r in results if r.get("result") in (R_FAILED, R_TIMED_OUT)],
            "waiting": [r.get("name") for r in results if r.get("result") == R_TOO_NEW],
        }
        history = self.history
        if history and history[-1].get("started") == entry["started"]:
            history[-1] = entry
        else:
            history.append(entry)
        del history[:-HISTORY_LENGTH]

    def summary_text(self, run: dict, reason: str) -> str:
        lines = [f"**{reason}**"]
        by_result: dict[str, list[str]] = {}
        for res in run.get("results", {}).values():
            label = res.get("name", "?")
            if res.get("result") == R_INSTALLED:
                label += f" {res.get('from')} → {res.get('to')}" + (" (catch-up)" if res.get("catchup") else "")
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
            lines.append("Anything left will be tried again on the next run.")
        return "\n\n".join(lines)

    def _finish_summary(self, run: dict, reason: str) -> None:
        self.mgr.tracker.progress(self.kind, self.title, self.summary_text(run, reason), done=True)
        self.mgr.tracker.log(f"{self.title}: run {run.get('state')} – {reason}")
        self.lanes.clear()
        self._set_status({S_DONE: "Finished", S_STOPPED: "Stopped", S_UNFINISHED: "Unfinished"}.get(run.get("state"), "Idle"))

    def _progress(self) -> None:
        if not self.lanes:
            return
        lines = [f"**{lane}**: {what}" for lane, what in sorted(self.lanes.items())]
        self.mgr.tracker.progress(self.kind, self.title, "\n".join(lines))

    def sweep_failures(self) -> None:
        """0.3.6: a "keeps failing" Repair also clears when the item no longer
        needs it – updated by hand, removed, excluded or set to Off – not only
        when a later run installs it."""
        streaks = self.mgr.store.data.setdefault("fail_streak", {})
        try:
            plans = {p["name"]: p.get("plan", "") for p in self.preview()}
        except Exception:  # noqa: BLE001 – never block startup on this
            plans = {}
        changed = False
        for eid in list(streaks):
            st = self.hass.states.get(eid)
            if st is None or st.state != "on" or str(plans.get(eid, "")).startswith("skipped"):
                streaks.pop(eid, None)
                ir.async_delete_issue(self.hass, DOMAIN, f"{ISSUE_ITEM_FAILING}_{eid.replace('.', '_')}")
                changed = True
        core = self.hass.states.get("update.home_assistant_core_update")
        if self.kind == UPD_OS and (core is None or core.state != "on"):
            ir.async_delete_issue(self.hass, DOMAIN, ISSUE_CORE_FAILED)
        if changed:
            self.mgr.store.save()

    def _track_failures(self, run: dict) -> None:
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
                    self.hass, DOMAIN, ISSUE_CORE_FAILED, is_fixable=False, is_persistent=True,
                    severity=ir.IssueSeverity.WARNING, translation_key=ISSUE_CORE_FAILED,
                    translation_placeholders={"error": res.get("error") or result},
                )
            rec = streaks.get(eid, {"count": 0, "month": None})
            if rec.get("month") != month:
                rec = {"count": rec.get("count", 0) + 1, "month": month}
            streaks[eid] = rec
            if rec["count"] >= FAIL_STREAK_LIMIT:
                ir.async_create_issue(
                    self.hass, DOMAIN, f"{ISSUE_ITEM_FAILING}_{slug}", is_fixable=False, is_persistent=True,
                    severity=ir.IssueSeverity.WARNING, translation_key=ISSUE_ITEM_FAILING,
                    translation_placeholders={"name": res.get("name", eid), "count": str(rec["count"])},
                )


__all__ = ["Updater", "lane_of", "parse_time", "reboot_near_updates", "is_truthy_progress", "MODE_ANYTIME", "R_UP_TO_DATE"]
