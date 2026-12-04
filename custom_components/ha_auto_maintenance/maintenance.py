"""Monthly maintenance reboot."""

from __future__ import annotations

from datetime import date, datetime, timedelta
import logging
from typing import TYPE_CHECKING

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.event import async_call_later, async_track_time_change
from homeassistant.util import dt as dt_util

from . import supervisor
from .const import (
    CONF_RB_DAY,
    CONF_RB_SKIP_DAYS,
    CONF_RB_TIME,
    CONF_RB_TYPE,
    DOMAIN,
    ISSUE_NOT_HAOS,
    REBOOT_GIVE_UP_HOUR,
    REBOOT_HA,
    REBOOT_HOST,
    REBOOT_RETRY_MINUTES,
)
from .updates import parse_time

if TYPE_CHECKING:
    from .manager import Manager

_LOGGER = logging.getLogger(__name__)


class MaintenanceReboot:
    """Reboots the host (or restarts HA) once a month."""

    def __init__(self, hass: HomeAssistant, manager: Manager) -> None:
        self.hass = hass
        self.mgr = manager
        self.status = "Idle"
        self._unsubs: list = []
        self._retry_unsub = None
        self._give_up: datetime | None = None

    @property
    def options(self) -> dict:
        return self.mgr.options

    @callback
    def async_start(self) -> None:
        t = parse_time(self.options[CONF_RB_TIME])
        self._unsubs.append(
            async_track_time_change(
                self.hass, self._on_time, hour=t.hour, minute=t.minute, second=t.second
            )
        )

    @callback
    def reschedule(self) -> None:
        """Settings changed: move the daily check."""
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()
        self.async_start()

    async def async_stop(self) -> None:
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()
        if self._retry_unsub:
            self._retry_unsub()
            self._retry_unsub = None

    def next_reboot(self, now: datetime | None = None) -> datetime | None:
        now = dt_util.as_local(now or dt_util.now())
        tz = dt_util.get_default_time_zone()
        t = parse_time(self.options[CONF_RB_TIME])
        for months_ahead in range(0, 3):
            y, m = now.year, now.month + months_ahead
            while m > 12:
                m -= 12
                y += 1
            try:
                when = datetime.combine(date(y, m, self.options[CONF_RB_DAY]), t, tz)
            except ValueError:
                continue
            if when > now:
                return when
        return None

    def last_reboot(self) -> datetime | None:
        """Last host boot, or last reboot this integration did."""
        boot = supervisor.host_boot_time(self.hass)
        stored = self.mgr.store.data.get("last_reboot")
        stored_dt = dt_util.parse_datetime(stored) if stored else None
        if boot and stored_dt:
            return max(boot, stored_dt)
        return boot or stored_dt

    @callback
    def _on_time(self, now: datetime) -> None:
        now = dt_util.as_local(now)
        if now.day != self.options[CONF_RB_DAY] or not self.mgr.reboot_enabled:
            return
        give_up = now.replace(hour=REBOOT_GIVE_UP_HOUR, minute=0, second=0, microsecond=0)
        if give_up <= now:
            give_up = now + timedelta(hours=3)
        self._give_up = give_up
        self.hass.async_create_task(self.async_attempt(scheduled=True))

    async def async_attempt(self, scheduled: bool = False, force: bool = False, kind: str | None = None) -> str:
        """Try to reboot. Returns what happened."""
        self._retry_unsub = None
        kind = kind or self.options[CONF_RB_TYPE]
        if scheduled and not force:
            last = self.last_reboot()
            skip_days = self.options[CONF_RB_SKIP_DAYS]
            if skip_days and last and dt_util.utcnow() - last < timedelta(days=skip_days):
                msg = f"Maintenance reboot skipped: host rebooted {last:%Y-%m-%d %H:%M} (within {skip_days} days)"
                self.mgr.tracker.log(msg)
                self._set_status("Skipped (recent reboot)")
                return "skipped"
        if not force and (self.mgr.busy() or self.mgr.on_battery()):
            why = "running on UPS battery" if self.mgr.on_battery() else "updates are installing"
            if scheduled and self._give_up and dt_util.now() < self._give_up:
                self._set_status(f"Waiting ({why})")
                self.mgr.tracker.log(f"Maintenance reboot waiting: {why}")
                self._retry_unsub = async_call_later(self.hass, REBOOT_RETRY_MINUTES * 60, self._on_retry)
                return "waiting"
            self._set_status(f"Skipped ({why})")
            self.mgr.tracker.log(f"Maintenance reboot skipped: {why}")
            return "busy"

        use_host = kind == REBOOT_HOST and supervisor.is_supervised(self.hass)
        if kind == REBOOT_HOST and not use_host:
            ir.async_create_issue(
                self.hass,
                DOMAIN,
                ISSUE_NOT_HAOS,
                is_fixable=False,
                severity=ir.IssueSeverity.WARNING,
                translation_key=ISSUE_NOT_HAOS,
            )
        self.mgr.store.data["last_reboot"] = dt_util.utcnow().isoformat()
        await self.mgr.store.flush()
        what = "Rebooting host" if use_host else "Restarting Home Assistant"
        self.mgr.tracker.log(f"Maintenance reboot: {what.lower()}")
        self._set_status(what)
        if use_host:
            await supervisor.reboot_host(self.hass)
        else:
            await supervisor.restart_ha(self.hass)
        return "rebooted" if use_host else "restarted"

    @callback
    def _on_retry(self, _now) -> None:
        """Runs on the event loop (a plain lambda would run in a thread)."""
        self.hass.async_create_task(self.async_attempt(scheduled=True))

    def _set_status(self, status: str) -> None:
        self.status = status
        self.mgr.async_notify_entities()


__all__ = ["MaintenanceReboot", "REBOOT_HA"]
