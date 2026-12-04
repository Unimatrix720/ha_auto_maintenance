"""Watchdogs: restart an add-on when the entity it serves goes down."""

from __future__ import annotations

from datetime import datetime, timedelta
import logging
from typing import TYPE_CHECKING

from homeassistant.config_entries import ConfigSubentry
from homeassistant.core import Event, EventStateChangedData, HomeAssistant, State, callback
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.event import async_call_later, async_track_state_change_event
from homeassistant.util import dt as dt_util

from . import supervisor
from .const import (
    DOMAIN,
    ISSUE_WATCHDOG_LIMIT,
    WATCHDOG_STARTUP_GRACE,
    WD_ADDON,
    WD_BAD_STATES,
    WD_COOLDOWN,
    WD_DEFAULTS,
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

BUSY_RECHECK = 60


class Watchdog:
    """One watchdog (config subentry)."""

    def __init__(self, hass: HomeAssistant, manager: Manager, subentry: ConfigSubentry) -> None:
        self.hass = hass
        self.mgr = manager
        self.subentry_id = subentry.subentry_id
        self.cfg = {**WD_DEFAULTS, **dict(subentry.data)}
        self.name: str = self.cfg.get(WD_NAME) or subentry.title
        self.status = ST_OK
        self._timer = None
        self._unsub = None
        self._gave_up_notified = False

    @callback
    def update_config(self, subentry: ConfigSubentry) -> None:
        """Settings changed on the device page: apply live."""
        self.cfg = {**WD_DEFAULTS, **dict(subentry.data)}
        if self.status == ST_GAVE_UP:
            self.clear_issue()
            self._gave_up_notified = False
            self.status = ST_DOWN
        self._cancel_timer()
        if self.status in (ST_DOWN, ST_WAITING, ST_COOLDOWN):
            self.status = ST_OK  # re-evaluate from scratch
        self.evaluate()

    # --------------------------------------------------------------- data
    @property
    def entity_id(self) -> str:
        return self.cfg[WD_ENTITY]

    @property
    def addon(self) -> str:
        return self.cfg[WD_ADDON]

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
            self.hass, [self.entity_id], self._on_change
        )
        self.evaluate()

    @callback
    def async_stop(self) -> None:
        if self._unsub:
            self._unsub()
            self._unsub = None
        self._cancel_timer()

    def _cancel_timer(self) -> None:
        if self._timer:
            self._timer()
            self._timer = None

    def _schedule(self, seconds: float) -> None:
        self._cancel_timer()
        self._timer = async_call_later(self.hass, max(seconds, 1), self._on_timer)

    def _set(self, status: str) -> None:
        if status != self.status:
            self.status = status
            self.mgr.async_notify_entities()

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
        state = self.hass.states.get(self.entity_id)
        if not self.is_bad(state):
            self._cancel_timer()
            if self.status not in (ST_OK, ST_OFF):
                self.mgr.tracker.log(f"Watchdog {self.name}: {self.entity_id} is back", self.entity_id)
            if self._gave_up_notified or self.status == ST_GAVE_UP:
                self.clear_issue()
            self._gave_up_notified = False
            self._set(ST_OK)
            return
        if self._timer is None and self.status in (ST_OK, ST_OFF):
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
        if not self.is_bad(self.hass.states.get(self.entity_id)):
            self.evaluate()
            return
        now = dt_util.utcnow()
        grace_left = self.mgr.seconds_since_start_needed(WATCHDOG_STARTUP_GRACE)
        if grace_left > 0:
            self._set(ST_DOWN)
            self._schedule(grace_left)
            return
        if self.mgr.busy():
            self._set(ST_WAITING)
            self._schedule(BUSY_RECHECK)
            return
        last = self.last_restart
        cooldown = timedelta(minutes=self.cfg[WD_COOLDOWN])
        if last and now - last < cooldown:
            self._set(ST_COOLDOWN)
            self._schedule((last + cooldown - now).total_seconds())
            return
        if len(self.restarts_since(now - timedelta(hours=1))) >= self.cfg[WD_MAX_PER_HOUR]:
            await self._give_up()
            return
        await self._restart()

    async def _restart(self) -> None:
        self._set(ST_RESTARTING)
        self.mgr.tracker.log(
            f"Watchdog {self.name}: {self.entity_id} down – restarting add-on {self.addon}",
            self.entity_id,
        )
        rec = self._rec
        rec.setdefault("restarts", []).append(dt_util.utcnow().isoformat())
        rec["restarts"] = rec["restarts"][-50:]
        self.mgr.store.save()
        try:
            await supervisor.restart_addon(self.hass, self.addon)
        except Exception as err:  # noqa: BLE001
            self.mgr.tracker.log(f"Watchdog {self.name}: restart failed – {err}", self.entity_id)
        self._set(ST_COOLDOWN)
        self._schedule(self.cfg[WD_COOLDOWN] * 60)

    async def _give_up(self) -> None:
        self._set(ST_GAVE_UP)
        if not self._gave_up_notified:
            self._gave_up_notified = True
            self.mgr.tracker.log(
                f"Watchdog {self.name}: hit {self.cfg[WD_MAX_PER_HOUR]} restarts in an hour – giving up",
                self.entity_id,
            )
            ir.async_create_issue(
                self.hass,
                DOMAIN,
                f"{ISSUE_WATCHDOG_LIMIT}_{self.subentry_id}",
                is_fixable=False,
                severity=ir.IssueSeverity.ERROR,
                translation_key=ISSUE_WATCHDOG_LIMIT,
                translation_placeholders={"name": self.name, "addon": self.addon},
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
                if supervisor.is_supervised(self.hass):
                    await supervisor.reboot_host(self.hass)
                else:
                    await supervisor.restart_ha(self.hass)
                return
        # check again later in case it recovers or the hour window clears
        self._schedule(15 * 60)

    @callback
    def clear_issue(self) -> None:
        ir.async_delete_issue(self.hass, DOMAIN, f"{ISSUE_WATCHDOG_LIMIT}_{self.subentry_id}")
