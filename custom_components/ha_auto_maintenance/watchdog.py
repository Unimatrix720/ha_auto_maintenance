"""Watchdogs: restart an add-on when the entity it serves goes down, or reload an
integration whose entities have all gone unavailable while it still looks loaded."""

from __future__ import annotations

from datetime import datetime, timedelta
import logging
from typing import TYPE_CHECKING

from homeassistant.config_entries import ConfigEntryState, ConfigSubentry
from homeassistant.const import STATE_OFF, STATE_UNAVAILABLE, EntityCategory
from homeassistant.helpers import entity_registry as er
from homeassistant.core import Event, EventStateChangedData, HomeAssistant, State, callback
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.event import async_call_later, async_track_state_change_event
from homeassistant.util import dt as dt_util

from homeassistant.components import persistent_notification

from . import supervisor
from .const import (
    CONF_NOTIFY_WATCHDOGS,
    WATCHDOG_NOTICE_CLEAR,
    DOMAIN,
    ISSUE_WATCHDOG_INT_LIMIT,
    ISSUE_WATCHDOG_LIMIT,
    WATCHDOG_STARTUP_GRACE,
    WD_ADDON,
    WD_BAD_STATES,
    WD_CONFIG_ENTRY,
    WD_COOLDOWN,
    WD_DEFAULTS,
    WD_DOWN_ANY,
    WD_DOWN_MODE,
    WD_ENTITIES,
    WD_INT_DEFAULTS,
    WD_INTERNET,
    WD_KIND,
    WD_KIND_INTEGRATION,
    WD_REQUIRED,
    WD_WINDOW_HOURS,
    WD_DOWN_FOR,
    WD_ENTITY,
    WD_ESCALATE,
    WD_MAX_PER_HOUR,
    WD_NAME,
)

if TYPE_CHECKING:
    from .manager import Manager

_LOGGER = logging.getLogger(__name__)

ST_OK = "OK"
ST_DOWN = "Down"
ST_WAITING = "Waiting (updates installing)"
ST_RESTARTING = "Restarting"
ST_COOLDOWN = "Cooling down"
ST_GAVE_UP = "Gave up"
ST_OFF = "Off"
ST_WAIT_NET = "Waiting (internet down)"
ST_WAIT_HA = "Waiting (Home Assistant is retrying it)"
ST_NOT_FOUND = "Integration not found"

BUSY_RECHECK = 60


def make_watchdog(hass: HomeAssistant, manager: Manager, subentry: ConfigSubentry) -> Watchdog:
    if subentry.data.get(WD_KIND) == WD_KIND_INTEGRATION:
        return IntegrationWatchdog(hass, manager, subentry)
    return Watchdog(hass, manager, subentry)


class Watchdog:
    """One watchdog (config subentry) – restarts an add-on."""

    kind = "addon"
    VERB = "Restarting"
    NOUN = "restart"
    DEFAULTS = WD_DEFAULTS

    def __init__(self, hass: HomeAssistant, manager: Manager, subentry: ConfigSubentry) -> None:
        self.hass = hass
        self.mgr = manager
        self.subentry_id = subentry.subentry_id
        self.cfg = {**self.DEFAULTS, **dict(subentry.data)}
        self.name: str = self.cfg.get(WD_NAME) or subentry.title
        self.status = ST_OK
        self._timer = None
        self._unsub = None
        self._gave_up_notified = False
        self.down_since = None
        self._clear_unsub = None

    @callback
    def update_config(self, subentry: ConfigSubentry) -> None:
        """Settings changed on the device page: apply live."""
        self.cfg = {**self.DEFAULTS, **dict(subentry.data)}
        if self.status == ST_GAVE_UP:
            self.clear_issue()
            self._gave_up_notified = False
            self.status = ST_DOWN
        self._cancel_timer()
        if self.status in (ST_DOWN, ST_WAITING, ST_WAIT_NET, ST_WAIT_HA, ST_COOLDOWN):
            self.status = ST_OK  # re-evaluate from scratch
        self.evaluate()

    # --------------------------------------------------------------- data
    @property
    def entity_id(self) -> str:
        return self.cfg[WD_ENTITY]

    @property
    def addon(self) -> str:
        return self.cfg.get(WD_ADDON, "")

    @property
    def target(self) -> str:
        """What gets restarted / reloaded (slug or config entry id)."""
        return self.addon

    @property
    def watched(self) -> list[str]:
        return [self.entity_id]

    @property
    def window(self) -> timedelta:
        return timedelta(hours=int(self.cfg.get(WD_WINDOW_HOURS) or 1))

    @property
    def window_txt(self) -> str:
        hours = int(self.cfg.get(WD_WINDOW_HOURS) or 1)
        return "an hour" if hours == 1 else f"{hours} hours"

    def is_down(self) -> bool:
        return self.is_bad(self.hass.states.get(self.entity_id))

    def hold_reason(self) -> str | None:
        """A status to wait in instead of acting (None = go ahead)."""
        return None

    def busy(self) -> bool:
        return self.mgr.busy_for_watchdog(self.entity_id)

    def what(self) -> str:
        return f"**{self._addon_name()}**"

    def down_detail(self) -> str:
        return f" (`{self.entity_id}`)"

    async def _do(self) -> None:
        await supervisor.restart_addon(self.hass, self.addon)

    @property
    def _rec(self) -> dict:
        return self.mgr.store.data.setdefault("watchdogs", {}).setdefault(
            self.subentry_id, {"restarts": [], "last_escalation": None}
        )

    def restarts_since(self, since: datetime) -> list[datetime]:
        out = []
        for stamp in self._rec.get("restarts", []):
            when = dt_util.parse_datetime(stamp)
            if when and when >= since:
                out.append(when)
        return out

    @property
    def last_restart(self) -> datetime | None:
        stamps = self._rec.get("restarts", [])
        return dt_util.parse_datetime(stamps[-1]) if stamps else None

    @property
    def restarts_today(self) -> int:
        start = dt_util.start_of_local_day()
        return len(self.restarts_since(start))

    @property
    def enabled(self) -> bool:
        return self.mgr.watchdogs_enabled and self.mgr.switch_on(f"watchdog_{self.subentry_id}")

    def is_bad(self, state: State | None) -> bool:
        bad = {str(s).strip().lower() for s in self.cfg.get(WD_BAD_STATES) or []}
        if state is None:
            return "unavailable" in bad
        return state.state.lower() in bad

    # ----------------------------------------------------------- lifecycle
    @callback
    def async_start(self) -> None:
        self._unsub = async_track_state_change_event(
            self.hass, self.watched, self._on_change
        )
        self.evaluate()

    @callback
    def async_stop(self) -> None:
        if self._unsub:
            self._unsub()
            self._unsub = None
        self._cancel_timer()
        if self._clear_unsub:
            self._clear_unsub()
            self._clear_unsub = None

    def _cancel_timer(self) -> None:
        if self._timer:
            self._timer()
            self._timer = None

    def _schedule(self, seconds: float) -> None:
        self._cancel_timer()
        self._timer = async_call_later(self.hass, max(seconds, 1), self._on_timer)

    def _set(self, status: str) -> None:
        if status != self.status:
            previous = self.status
            if status == ST_DOWN and previous in (ST_OK, ST_OFF):
                self.down_since = dt_util.utcnow()
            self.status = status
            self._notice(previous)
            self.mgr.async_notify_entities()

    # ------------------------------------------------------ notification
    @property
    def _nid(self) -> str:
        return f"{DOMAIN}_watchdog_{self.subentry_id}"

    def _addon_name(self) -> str:
        return supervisor.addons(self.hass).get(self.addon, self.addon)

    @callback
    def refresh_notice(self) -> None:
        """Notification setting changed."""
        if not self.mgr.options.get(CONF_NOTIFY_WATCHDOGS, True):
            persistent_notification.async_dismiss(self.hass, self._nid)

    @callback
    def _clear_notice(self, _now) -> None:
        self._clear_unsub = None
        if self.status == ST_OK:
            persistent_notification.async_dismiss(self.hass, self._nid)

    @callback
    def _notice(self, previous: str) -> None:
        """Keep one in-place notification per watchdog while it is working."""
        if self._clear_unsub:
            self._clear_unsub()
            self._clear_unsub = None
        if not self.mgr.options.get(CONF_NOTIFY_WATCHDOGS, True) or self.status == ST_OFF:
            persistent_notification.async_dismiss(self.hass, self._nid)
            return
        since = dt_util.as_local(self.down_since) if self.down_since else None
        since_txt = f" since {since:%-I:%M %p}" if since else ""
        addon = self.what()
        restarts = len(self.restarts_since(dt_util.utcnow() - self.window))
        limit = self.cfg[WD_MAX_PER_HOUR]
        per = "this hour" if self.window_txt == "an hour" else f"in {self.window_txt}"
        if self.status == ST_OK:
            if previous in (ST_OK, ST_OFF):
                return
            took = ""
            if self.down_since:
                minutes = max(1, round((dt_util.utcnow() - self.down_since).total_seconds() / 60))
                took = f" (down {minutes} min)"
            msg = f"✅ **{self.name}** is back online{took}."
            self.down_since = None
            self._clear_unsub = async_call_later(self.hass, WATCHDOG_NOTICE_CLEAR, self._clear_notice)
        elif self.status == ST_DOWN:
            msg = (
                f"⚠️ **{self.name}** is down{since_txt}{self.down_detail()}.\n\n"
                f"{self.VERB} {addon} if it isn't back within {self.cfg[WD_DOWN_FOR]} min."
            )
        elif self.status == ST_WAITING:
            msg = f"⚠️ **{self.name}** is down{since_txt}. Holding off while updates are installing."
        elif self.status == ST_WAIT_NET:
            msg = f"⚠️ **{self.name}** is down{since_txt}. Holding off – the internet check is off."
        elif self.status == ST_WAIT_HA:
            msg = f"⚠️ **{self.name}** is down{since_txt}. Home Assistant is already retrying the integration."
        elif self.status == ST_RESTARTING:
            msg = f"🔄 **{self.name}** is down{since_txt}. {self.VERB} {addon} ({self.NOUN} {restarts} of {limit} {per})."
        elif self.status == ST_COOLDOWN:
            msg = (
                f"🔄 **{self.name}** is down{since_txt}. {self.NOUN.capitalize()}ed {addon} – "
                f"giving it {self.cfg[WD_COOLDOWN]} min to come back ({self.NOUN} {restarts} of {limit} {per})."
            )
        elif self.status == ST_GAVE_UP:
            msg = (
                f"❌ **{self.name}** is still down{since_txt} after {restarts} {self.NOUN}s of {addon} {per}. "
                "The watchdog has stopped trying – see Settings → System → Repairs."
            )
        else:
            return
        persistent_notification.async_create(
            self.hass, msg, title=f"Watchdog: {self.name}", notification_id=self._nid
        )

    # ------------------------------------------------------------- events
    @callback
    def _on_change(self, event: Event[EventStateChangedData]) -> None:
        self.evaluate()

    @callback
    def evaluate(self) -> None:
        """Look at the watched entity and act."""
        if not self.enabled:
            self._cancel_timer()
            self._set(ST_OFF)
            return
        if not self.is_down():
            self._cancel_timer()
            if self.status not in (ST_OK, ST_OFF):
                self.mgr.tracker.log(f"Watchdog {self.name}: back", self.entity_id)
            if self._gave_up_notified or self.status == ST_GAVE_UP:
                self.clear_issue()
            self._gave_up_notified = False
            self._set(ST_OK)
            return
        if self._timer is None and self.status in (ST_OK, ST_OFF, ST_NOT_FOUND):
            self._set(ST_DOWN)
            self._schedule(self.cfg[WD_DOWN_FOR] * 60)

    @callback
    def _on_timer(self, _now: datetime) -> None:
        self._timer = None
        self.hass.async_create_task(self.async_check())

    async def async_check(self) -> None:
        """Down long enough: decide whether to restart."""
        if not self.enabled:
            self._set(ST_OFF)
            return
        if not self.is_down():
            self.evaluate()
            return
        hold = self.hold_reason()
        if hold:
            self._set(hold)
            self._schedule(BUSY_RECHECK)
            return
        now = dt_util.utcnow()
        grace_left = self.mgr.seconds_since_start_needed(WATCHDOG_STARTUP_GRACE)
        if grace_left > 0:
            self._set(ST_DOWN)
            self._schedule(grace_left)
            return
        if self.busy():
            self._set(ST_WAITING)
            self._schedule(BUSY_RECHECK)
            return
        last = self.last_restart
        cooldown = timedelta(minutes=self.cfg[WD_COOLDOWN])
        if last and now - last < cooldown:
            self._set(ST_COOLDOWN)
            self._schedule((last + cooldown - now).total_seconds())
            return
        if len(self.restarts_since(now - self.window)) >= self.cfg[WD_MAX_PER_HOUR]:
            await self._give_up()
            return
        await self._restart()

    async def _restart(self) -> None:
        rec = self._rec
        rec.setdefault("restarts", []).append(dt_util.utcnow().isoformat())
        rec["restarts"] = rec["restarts"][-50:]
        self.mgr.store.save()
        self._set(ST_RESTARTING)
        self.mgr.tracker.log(
            f"Watchdog {self.name}: down – {self.VERB.lower()} {self.what().strip('*')}",
            self.entity_id,
        )
        try:
            await self._do()
        except Exception as err:  # noqa: BLE001
            self.mgr.tracker.log(f"Watchdog {self.name}: {self.NOUN} failed – {err}", self.entity_id)
        self._set(ST_COOLDOWN)
        self._schedule(self.cfg[WD_COOLDOWN] * 60)

    async def _give_up(self) -> None:
        self._set(ST_GAVE_UP)
        if not self._gave_up_notified:
            self._gave_up_notified = True
            self.mgr.tracker.log(
                f"Watchdog {self.name}: hit {self.cfg[WD_MAX_PER_HOUR]} {self.NOUN}s in {self.window_txt} – giving up",
                self.entity_id,
            )
            self._raise_issue()
            self.mgr.alert_problem(
                f"Watchdog {self.name} gave up",
                f"{self.name} is still down after {self.cfg[WD_MAX_PER_HOUR]} {self.NOUN}s of "
                f"{self.what().strip('*')} in {self.window_txt}. The watchdog has stopped trying.",
            )
        if self.cfg.get(WD_ESCALATE):
            rec = self._rec
            if (
                self.mgr.watchdog_reboot_allowed()
                and not self.mgr.busy()
                and not self.mgr.on_battery()
            ):
                now = dt_util.utcnow().isoformat()
                rec["last_escalation"] = now
                self.mgr.store.data["last_watchdog_reboot"] = now
                self.mgr.store.data["last_reboot"] = now
                await self.mgr.store.flush()
                self.mgr.tracker.log(f"Watchdog {self.name}: rebooting the host", self.entity_id)
                await self.mgr.async_alert_watchdog_reboot(self.name)
                if supervisor.is_supervised(self.hass):
                    await supervisor.reboot_host(self.hass)
                else:
                    await supervisor.restart_ha(self.hass)
                return
        # check again later in case it recovers or the hour window clears
        self._schedule(15 * 60)

    def _raise_issue(self) -> None:
        ir.async_create_issue(
            self.hass,
            DOMAIN,
            f"{ISSUE_WATCHDOG_LIMIT}_{self.subentry_id}",
            is_fixable=False,
            severity=ir.IssueSeverity.ERROR,
            translation_key=ISSUE_WATCHDOG_LIMIT,
            translation_placeholders={"name": self.name, "addon": self.addon},
        )

    @callback
    def clear_issue(self) -> None:
        ir.async_delete_issue(self.hass, DOMAIN, f"{ISSUE_WATCHDOG_LIMIT}_{self.subentry_id}")


class IntegrationWatchdog(Watchdog):
    """Reloads an integration whose entities have gone unavailable while the
    integration itself still shows as loaded (e.g. a cloud integration that
    lost its connection and never noticed)."""

    kind = WD_KIND_INTEGRATION
    VERB = "Reloading"
    NOUN = "reload"
    DEFAULTS = {**WD_DEFAULTS, **WD_INT_DEFAULTS}

    @property
    def config_entry_id(self) -> str:
        return self.cfg.get(WD_CONFIG_ENTRY, "")

    @property
    def target(self) -> str:
        return self.config_entry_id

    @property
    def config_entry(self):
        return self.hass.config_entries.async_get_entry(self.config_entry_id)

    @property
    def entity_id(self) -> str:
        """For logbook entries: the first watched entity."""
        w = self.watched
        return w[0] if w else ""

    @property
    def watched(self) -> list[str]:
        picked = [e for e in self.cfg.get(WD_ENTITIES) or [] if e]
        if picked:
            return picked
        reg = er.async_get(self.hass)
        # configuration entities (e.g. a scan-interval setting) hold a value on
        # the box whether or not the integration is connected – not a signal
        return [
            e.entity_id
            for e in er.async_entries_for_config_entry(reg, self.config_entry_id)
            if not e.disabled_by and e.entity_category is not EntityCategory.CONFIG
        ]

    def integration_title(self) -> str:
        entry = self.config_entry
        return entry.title if entry else self.config_entry_id

    def what(self) -> str:
        return f"the **{self.integration_title()}** integration"

    def down_detail(self) -> str:
        n = len(self.watched)
        if self.cfg.get(WD_DOWN_MODE) == WD_DOWN_ANY:
            return f" (an entity of {n} unavailable)"
        return f" (all {n} entities unavailable)"

    def is_down(self) -> bool:
        entry = self.config_entry
        if entry is None or entry.disabled_by:
            return False
        ids = self.watched
        if not ids:
            return False
        down = [
            (st := self.hass.states.get(e)) is None or st.state == STATE_UNAVAILABLE
            for e in ids
        ]
        return any(down) if self.cfg.get(WD_DOWN_MODE) == WD_DOWN_ANY else all(down)

    def hold_reason(self) -> str | None:
        entry = self.config_entry
        if entry is not None and entry.state is not ConfigEntryState.LOADED:
            return ST_WAIT_HA  # HA is already retrying / it failed – HEALTH reports that
        # internet check: the entity picked on this watchdog (0.3.3b1), else the
        # box's internet check (gear, or the first Ping sensor) – if it's on
        req = self.cfg.get(WD_REQUIRED) or (self.mgr.internet_entity() if self.cfg.get(WD_INTERNET) else None)
        if req:
            st = self.hass.states.get(req)
            if st is not None and st.state == STATE_OFF:  # unavailable check = go ahead
                return ST_WAIT_NET
        return None

    def busy(self) -> bool:
        return self.mgr.busy()

    @callback
    def evaluate(self) -> None:
        if self.enabled and self.config_entry is None:
            self._cancel_timer()
            self._set(ST_NOT_FOUND)
            return
        super().evaluate()

    async def _do(self) -> None:
        await self.hass.config_entries.async_reload(self.config_entry_id)

    def _raise_issue(self) -> None:
        ir.async_create_issue(
            self.hass,
            DOMAIN,
            f"{ISSUE_WATCHDOG_INT_LIMIT}_{self.subentry_id}",
            is_fixable=False,
            severity=ir.IssueSeverity.ERROR,
            translation_key=ISSUE_WATCHDOG_INT_LIMIT,
            translation_placeholders={
                "name": self.name,
                "integration": self.integration_title(),
                "count": str(self.cfg[WD_MAX_PER_HOUR]),
                "window": self.window_txt,
            },
        )

    @callback
    def clear_issue(self) -> None:
        ir.async_delete_issue(self.hass, DOMAIN, f"{ISSUE_WATCHDOG_INT_LIMIT}_{self.subentry_id}")
