"""Config flow, options menu and watchdog subentries."""

from __future__ import annotations

from datetime import datetime, timedelta
from types import MappingProxyType
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    ConfigSubentry,
    ConfigSubentryFlow,
    OptionsFlow,
    SubentryFlowResult,
)
from homeassistant.core import callback
from homeassistant.data_entry_flow import section
from homeassistant.helpers import selector

from . import supervisor
from .const import (
    CONF_KEEP_SUMMARY,
    CONF_MOD_REBOOT,
    CONF_MOD_UPDATES,
    CONF_MOD_WATCHDOGS,
    CONF_NOTIFY,
    CONF_RB_DAY,
    CONF_RB_SKIP_DAYS,
    CONF_RB_TIME,
    CONF_RB_TYPE,
    CONF_UPD_ADDONS,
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
    CONF_UPD_WAIT_INPROGRESS,
    DEFAULT_OPTIONS,
    DOMAIN,
    NAME,
    REBOOT_HA,
    REBOOT_HOST,
    SUBENTRY_WATCHDOG,
    WD_ADDON,
    WD_BAD_STATES,
    WD_COOLDOWN,
    WD_DEFAULTS,
    WD_DOWN_FOR,
    WD_ENTITY,
    WD_ESCALATE,
    WD_ESCALATE_HOURS,
    WD_MAX_PER_HOUR,
    WD_NAME,
)
from .updates import parse_time


def _num(lo: int, hi: int, unit: str | None = None) -> selector.NumberSelector:
    cfg = selector.NumberSelectorConfig(min=lo, max=hi, step=1, mode=selector.NumberSelectorMode.BOX)
    if unit:
        cfg["unit_of_measurement"] = unit
    return selector.NumberSelector(cfg)


DAY = _num(1, 28)
TIME = selector.TimeSelector()
BOOL = selector.BooleanSelector()

AUTO_UPDATE_SECTIONS = {
    "schedule": [CONF_UPD_DAY, CONF_UPD_START, CONF_UPD_STOP, CONF_UPD_RETRY_NIGHTS],
    "system": [CONF_UPD_CORE, CONF_UPD_CORE_BACKUP, CONF_UPD_OS, CONF_UPD_AGE_SYSTEM],
    "apps": [
        CONF_UPD_ADDONS,
        CONF_UPD_HACS,
        CONF_UPD_FIRMWARE,
        CONF_UPD_AGE_APPS,
        CONF_UPD_EXCLUDE,
        CONF_UPD_TIMEOUT,
        CONF_UPD_PAUSE,
        CONF_UPD_WAIT_INPROGRESS,
    ],
    "finish": [CONF_UPD_REBOOT, CONF_UPD_MAX_RESUMES],
}

FIELD_SELECTORS: dict[str, Any] = {
    CONF_UPD_DAY: DAY,
    CONF_UPD_START: TIME,
    CONF_UPD_STOP: TIME,
    CONF_UPD_RETRY_NIGHTS: _num(0, 3, "nights"),
    CONF_UPD_CORE: BOOL,
    CONF_UPD_CORE_BACKUP: BOOL,
    CONF_UPD_OS: BOOL,
    CONF_UPD_AGE_SYSTEM: _num(0, 30, "days"),
    CONF_UPD_ADDONS: BOOL,
    CONF_UPD_HACS: BOOL,
    CONF_UPD_FIRMWARE: BOOL,
    CONF_UPD_AGE_APPS: _num(0, 30, "days"),
    CONF_UPD_EXCLUDE: selector.EntitySelector(selector.EntitySelectorConfig(domain="update", multiple=True)),
    CONF_UPD_TIMEOUT: _num(5, 240, "min"),
    CONF_UPD_PAUSE: _num(0, 600, "s"),
    CONF_UPD_WAIT_INPROGRESS: BOOL,
    CONF_UPD_REBOOT: BOOL,
    CONF_UPD_MAX_RESUMES: _num(0, 10),
}


def _time_str(value: Any) -> str:
    t = parse_time(value)
    return t.strftime("%H:%M:%S")


def _clean(data: dict) -> dict:
    """Coerce number selector floats to ints and normalise times."""
    out = {}
    for key, value in data.items():
        if isinstance(value, float) and value.is_integer():
            value = int(value)
        if key in (CONF_UPD_START, CONF_UPD_STOP, CONF_RB_TIME):
            value = _time_str(value)
        out[key] = value
    return out


def reboot_near_updates(options: dict) -> bool:
    """Is the maintenance reboot within 24 h of the update window?"""
    if not (options.get(CONF_MOD_UPDATES) and options.get(CONF_MOD_REBOOT)):
        return False
    base = datetime(2001, 1, 1)
    upd_start = datetime.combine(base.replace(day=options[CONF_UPD_DAY]), parse_time(options[CONF_UPD_START]))
    upd_stop = datetime.combine(base.replace(day=options[CONF_UPD_DAY]), parse_time(options[CONF_UPD_STOP]))
    if upd_stop <= upd_start:
        upd_stop += timedelta(days=1)
    upd_stop += timedelta(days=options.get(CONF_UPD_RETRY_NIGHTS, 0))
    rb = datetime.combine(base.replace(day=options[CONF_RB_DAY]), parse_time(options[CONF_RB_TIME]))
    return upd_start - timedelta(hours=24) <= rb <= upd_stop + timedelta(hours=24)


class HamConfigFlow(ConfigFlow, domain=DOMAIN):
    """Initial setup: one click, sensible defaults."""

    VERSION = 1

    async def async_step_user(self, user_input: dict | None = None) -> ConfigFlowResult:
        if self._async_current_entries():
            return self.async_abort(reason="single_instance_allowed")
        if user_input is not None:
            return self.async_create_entry(title=NAME, data={}, options=dict(DEFAULT_OPTIONS))
        return self.async_show_form(step_id="user")

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return HamOptionsFlow()

    @classmethod
    @callback
    def async_get_supported_subentry_types(cls, config_entry: ConfigEntry) -> dict[str, type[ConfigSubentryFlow]]:
        return {SUBENTRY_WATCHDOG: WatchdogSubentryFlow}


class HamOptionsFlow(OptionsFlow):
    """Options menu."""

    def __init__(self) -> None:
        self._pending: dict | None = None

    @property
    def _opts(self) -> dict:
        return {**DEFAULT_OPTIONS, **self.config_entry.options}

    def _save(self, new: dict) -> ConfigFlowResult:
        return self.async_create_entry(data={**self._opts, **_clean(new)})

    async def async_step_init(self, user_input: dict | None = None) -> ConfigFlowResult:
        return self.async_show_menu(
            step_id="init",
            menu_options=["auto_update", "maintenance_reboot", "find_watchdogs", "notifications", "modules"],
        )

    # ---------------------------------------------------------- updates
    async def async_step_auto_update(self, user_input: dict | None = None) -> ConfigFlowResult:
        if user_input is not None:
            flat: dict = {}
            for value in user_input.values():
                if isinstance(value, dict):
                    flat.update(value)
            flat.setdefault(CONF_UPD_EXCLUDE, [])
            return await self._maybe_confirm({**self._opts, **_clean(flat)})
        opts = self._opts
        schema = {}
        for sec, keys in AUTO_UPDATE_SECTIONS.items():
            fields = {}
            for key in keys:
                default = opts.get(key)
                if key == CONF_UPD_EXCLUDE:
                    fields[vol.Optional(key, default=default or [])] = FIELD_SELECTORS[key]
                else:
                    fields[vol.Required(key, default=default)] = FIELD_SELECTORS[key]
            schema[vol.Required(sec)] = section(vol.Schema(fields), {"collapsed": sec != "schedule"})
        return self.async_show_form(step_id="auto_update", data_schema=vol.Schema(schema))

    # ----------------------------------------------------------- reboot
    async def async_step_maintenance_reboot(self, user_input: dict | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return await self._maybe_confirm({**self._opts, **_clean(user_input)})
        o = self._opts
        schema = vol.Schema(
            {
                vol.Required(CONF_RB_DAY, default=o[CONF_RB_DAY]): DAY,
                vol.Required(CONF_RB_TIME, default=o[CONF_RB_TIME]): TIME,
                vol.Required(CONF_RB_TYPE, default=o[CONF_RB_TYPE]): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=[REBOOT_HOST, REBOOT_HA], translation_key="reboot_type"
                    )
                ),
                vol.Required(CONF_RB_SKIP_DAYS, default=o[CONF_RB_SKIP_DAYS]): _num(0, 27, "days"),
            }
        )
        return self.async_show_form(step_id="maintenance_reboot", data_schema=schema)

    async def _maybe_confirm(self, merged: dict) -> ConfigFlowResult:
        if reboot_near_updates(merged):
            self._pending = merged
            return await self.async_step_confirm_conflict()
        return self.async_create_entry(data=merged)

    async def async_step_confirm_conflict(self, user_input: dict | None = None) -> ConfigFlowResult:
        if user_input is not None and self._pending is not None:
            return self.async_create_entry(data=self._pending)
        p = self._pending or self._opts
        return self.async_show_form(
            step_id="confirm_conflict",
            description_placeholders={
                "upd_day": str(p[CONF_UPD_DAY]),
                "upd_start": p[CONF_UPD_START][:5],
                "rb_day": str(p[CONF_RB_DAY]),
                "rb_time": p[CONF_RB_TIME][:5],
            },
        )

    # ------------------------------------------------------------ other
    async def async_step_notifications(self, user_input: dict | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self._save(user_input)
        o = self._opts
        return self.async_show_form(
            step_id="notifications",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_NOTIFY, default=o[CONF_NOTIFY]): BOOL,
                    vol.Required(CONF_KEEP_SUMMARY, default=o[CONF_KEEP_SUMMARY]): BOOL,
                }
            ),
        )

    async def async_step_modules(self, user_input: dict | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self._save(user_input)
        o = self._opts
        return self.async_show_form(
            step_id="modules",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_MOD_UPDATES, default=o[CONF_MOD_UPDATES]): BOOL,
                    vol.Required(CONF_MOD_REBOOT, default=o[CONF_MOD_REBOOT]): BOOL,
                    vol.Required(CONF_MOD_WATCHDOGS, default=o[CONF_MOD_WATCHDOGS]): BOOL,
                }
            ),
        )

    async def async_step_find_watchdogs(self, user_input: dict | None = None) -> ConfigFlowResult:
        mgr = getattr(self.config_entry, "runtime_data", None)
        suggestions = mgr.detect_watchdogs() if mgr else []
        if not suggestions:
            return self.async_abort(reason="no_watchdogs_found")
        by_eid = {s["entity_id"]: s for s in suggestions}
        if user_input is not None:
            for eid in user_input.get("watchdogs", []):
                sug = by_eid.get(eid)
                if not sug or not sug.get("addon"):
                    continue
                data = {**WD_DEFAULTS, WD_NAME: sug["name"], WD_ENTITY: eid,
                        WD_ADDON: sug["addon"], WD_BAD_STATES: sug["bad_states"]}
                self.hass.config_entries.async_add_subentry(
                    self.config_entry,
                    ConfigSubentry(
                        data=MappingProxyType(data),
                        subentry_type=SUBENTRY_WATCHDOG,
                        title=sug["name"],
                        unique_id=None,
                    ),
                )
            return self.async_create_entry(data=self._opts)
        addons = supervisor.addons(self.hass)
        options = [
            selector.SelectOptionDict(
                value=s["entity_id"],
                label=f"{s['name']} ({s['entity_id']}) → "
                + (addons.get(s["addon"], s["addon"]) if s.get("addon") else "no add-on found – add manually"),
            )
            for s in suggestions
        ]
        return self.async_show_form(
            step_id="find_watchdogs",
            data_schema=vol.Schema(
                {
                    vol.Optional("watchdogs", default=[s["entity_id"] for s in suggestions if s.get("addon")]):
                    selector.SelectSelector(
                        selector.SelectSelectorConfig(
                            options=options, multiple=True, mode=selector.SelectSelectorMode.LIST
                        )
                    )
                }
            ),
        )


class WatchdogSubentryFlow(ConfigSubentryFlow):
    """Add / reconfigure a watchdog."""

    def _schema(self, defaults: dict) -> vol.Schema:
        addons = supervisor.addons(self.hass)
        addon_options = [
            selector.SelectOptionDict(value=slug, label=f"{name} ({slug})")
            for slug, name in sorted(addons.items(), key=lambda i: i[1].lower())
        ]
        d = {**WD_DEFAULTS, **defaults}
        fields: dict = {
            vol.Required(WD_NAME, default=d.get(WD_NAME, vol.UNDEFINED)): selector.TextSelector(),
            vol.Required(WD_ENTITY, default=d.get(WD_ENTITY, vol.UNDEFINED)): selector.EntitySelector(
                selector.EntitySelectorConfig(domain=["binary_sensor", "sensor", "switch"])
            ),
            vol.Required(WD_BAD_STATES, default=d[WD_BAD_STATES]): selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=["off", "on", "unavailable", "unknown", "offline", "disconnected", "false"],
                    multiple=True,
                    custom_value=True,
                )
            ),
            vol.Required(WD_ADDON, default=d.get(WD_ADDON, vol.UNDEFINED)): selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=addon_options, custom_value=True, mode=selector.SelectSelectorMode.DROPDOWN
                )
            ),
            vol.Required(WD_DOWN_FOR, default=d[WD_DOWN_FOR]): _num(1, 120, "min"),
            vol.Required(WD_COOLDOWN, default=d[WD_COOLDOWN]): _num(1, 240, "min"),
            vol.Required(WD_MAX_PER_HOUR, default=d[WD_MAX_PER_HOUR]): _num(1, 10),
            vol.Required(WD_ESCALATE, default=d[WD_ESCALATE]): BOOL,
            vol.Required(WD_ESCALATE_HOURS, default=d[WD_ESCALATE_HOURS]): _num(1, 168, "h"),
        }
        return vol.Schema(fields)

    async def async_step_user(self, user_input: dict | None = None) -> SubentryFlowResult:
        if user_input is not None:
            data = _clean(user_input)
            return self.async_create_entry(title=data[WD_NAME], data=data)
        return self.async_show_form(step_id="user", data_schema=self._schema({}))

    async def async_step_reconfigure(self, user_input: dict | None = None) -> SubentryFlowResult:
        subentry = self._get_reconfigure_subentry()
        if user_input is not None:
            data = _clean(user_input)
            return self.async_update_and_abort(
                self._get_entry(), subentry, title=data[WD_NAME], data=data
            )
        return self.async_show_form(
            step_id="reconfigure", data_schema=self._schema(dict(subentry.data))
        )
