"""Ties the modules together; stored as entry.runtime_data."""

from __future__ import annotations

from datetime import timedelta
import logging
import re

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    EVENT_HOMEASSISTANT_STARTED,
    STATE_ON,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
)
from homeassistant.core import CoreState, HomeAssistant, callback
from homeassistant.helpers import entity_registry as er, issue_registry as ir
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import async_call_later, async_track_time_interval
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from . import supervisor
from .const import (
    CONF_HEALTH_ENTITIES,
    CONF_MOD_REBOOT,
    CONF_MOD_UPDATES,
    CONF_MOD_WATCHDOGS,
    CONF_UPS_ENTITY,
    CONF_UPS_STATES,
    CONF_WD_HOST_REBOOT_HOURS,
    DEFAULT_OPTIONS,
    DOMAIN,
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
from .maintenance import MaintenanceReboot
from .tracker import Tracker
from .updates import Updater, is_truthy_progress, reboot_near_updates
from .watchdog import Watchdog

_LOGGER = logging.getLogger(__name__)


class HamStore:
    """Persistent state (.storage/ha_auto_maintenance)."""

    def __init__(self, hass: HomeAssistant) -> None:
        self._store: Store = Store(hass, STORAGE_VERSION, DOMAIN)
        self.data: dict = {}

    async def async_load(self) -> None:
        self.data = await self._store.async_load() or {}
        for key, default in (("seen", {}), ("switches", {}), ("watchdogs", {}), ("fail_streak", {})):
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
        self.updater = Updater(hass, self)
        self.reboot = MaintenanceReboot(hass, self)
        self.watchdogs: dict[str, Watchdog] = {}
        self.started_at = None
        self.old_yaml: list[str] = []
        self.own_update_entity: str | None = None
        self.own_update_available = False
        self._unsubs: list = []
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
        return (opts[CONF_MOD_UPDATES], opts[CONF_MOD_REBOOT], opts[CONF_MOD_WATCHDOGS], dogs)

    @callback
    def async_apply_live(self) -> bool:
        """Apply changed settings without a reload. False = reload needed."""
        if self._structure() != self._snapshot:
            return False
        self.options.clear()
        self.options.update({**DEFAULT_OPTIONS, **self.entry.options})
        if self.updates_module:
            self.updater.reschedule()
        if self.reboot_module:
            self.reboot.reschedule()
        for sub_id, wd in self.watchdogs.items():
            sub = self.entry.subentries.get(sub_id)
            if sub:
                wd.update_config(sub)
            wd.refresh_notice()
        self._check_schedule_clash()
        self.async_notify_entities()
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
                    "upd_day": str(self.options["upd_day"]),
                },
            )
        else:
            ir.async_delete_issue(self.hass, DOMAIN, ISSUE_REBOOT_NEAR_UPDATES)

    @callback
    def async_set_option(self, key: str, value) -> None:
        """Save one setting (from a device-page entity)."""
        self.hass.config_entries.async_update_entry(
            self.entry, options={**DEFAULT_OPTIONS, **self.entry.options, key: value}
        )

    @callback
    def async_set_watchdog_option(self, subentry_id: str, key: str, value) -> None:
        """Save one watchdog setting (from its device page)."""
        sub = self.entry.subentries[subentry_id]
        self.hass.config_entries.async_update_subentry(
            self.entry, sub, data={**sub.data, key: value}
        )

    # ----------------------------------------------------------- modules
    @property
    def updates_module(self) -> bool:
        return bool(self.options[CONF_MOD_UPDATES])

    @property
    def reboot_module(self) -> bool:
        return bool(self.options[CONF_MOD_REBOOT])

    @property
    def watchdog_module(self) -> bool:
        return bool(self.options[CONF_MOD_WATCHDOGS])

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
    def updates_enabled(self) -> bool:
        return self.updates_module and self.switch_on("auto_update")

    @property
    def reboot_enabled(self) -> bool:
        return self.reboot_module and self.switch_on("maintenance_reboot")

    @property
    def watchdogs_enabled(self) -> bool:
        return self.watchdog_module

    # -------------------------------------------------------------- setup
    async def async_setup(self) -> None:
        await self.store.async_load()
        if self.updates_module:
            self.updater.async_start()
        if self.reboot_module:
            self.reboot.async_start()
        if self.watchdog_module:
            for sub in self.entry.subentries.values():
                if sub.subentry_type == SUBENTRY_WATCHDOG:
                    self.watchdogs[sub.subentry_id] = Watchdog(self.hass, self, sub)
        self._unsubs.append(
            async_track_time_interval(self.hass, self._hourly, timedelta(hours=1))
        )
        self._check_schedule_clash()

        if self.hass.state is CoreState.running:
            # Reload / install while running: no startup grace or resume
            self.started_at = dt_util.utcnow() - timedelta(days=1)
            self._start_running(resume=False)
        else:
            self._unsubs.append(
                self.hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STARTED, self._on_ha_started)
            )

    @callback
    def _on_ha_started(self, _event) -> None:
        self.started_at = dt_util.utcnow()
        self._start_running(resume=True)

    @callback
    def _start_running(self, resume: bool) -> None:
        for wd in self.watchdogs.values():
            wd.async_start()
        self._hourly(None)
        if resume and self.updates_module:
            self._unsubs.append(
                async_call_later(
                    self.hass,
                    STARTUP_DELAY,
                    lambda _: self.hass.async_create_task(self._delayed_start()),
                )
            )
        elif self.updates_module:
            # e.g. a reload while a run was waiting to resume
            run = self.store.data.get("run")
            if run and run.get("state") in ("running", "rebooting") and not self.updater.active:
                self.hass.async_create_task(self.updater.async_on_started())

    async def _delayed_start(self) -> None:
        self._hourly(None)
        await self.updater.async_on_started()

    async def async_unload(self) -> None:
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()
        await self.updater.async_stop()
        await self.reboot.async_stop()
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
        if self.updater.installing:
            return True
        return any(
            is_truthy_progress(s.attributes.get("in_progress"))
            for s in self.hass.states.async_all("update")
        )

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
        ents = [wd.entity_id for wd in self.watchdogs.values()]
        for eid in self.options.get(CONF_HEALTH_ENTITIES) or []:
            if eid not in ents:
                ents.append(eid)
        return ents

    def unhealthy_entities(self) -> list[str]:
        """Health entities that are down right now."""
        bad = []
        by_entity = {wd.entity_id: wd for wd in self.watchdogs.values()}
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
    def _hourly(self, _now) -> None:
        self.updater.record_seen()
        self._check_old_yaml()
        self._check_self_update()
        self.async_notify_entities()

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
            if entry.domain != "update" or entry.platform not in ("hacs", "marketplace"):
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
            if self.updater.age_days(found, latest) >= SELF_UPDATE_WAIT_DAYS:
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
