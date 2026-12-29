"""Config flow, options menu and watchdog subentries."""

from __future__ import annotations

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
from homeassistant.loader import async_get_integrations
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er, selector

from . import self_update, supervisor
from .const import (
    CONF_INTERNET_ENTITY,
    WD_CONFIG_ENTRY,
    WD_DOWN_ALL,
    WD_DOWN_ANY,
    WD_DOWN_MODE,
    WD_ENTITIES,
    WD_INT_DEFAULTS,
    WD_KIND,
    WD_KIND_INTEGRATION,
    WD_REQUIRED,
    WD_WINDOW_HOURS,
    CONF_EMAIL_FROM,
    CONF_EMAIL_TO,
    CONF_EXCLUDE,
    CONF_HEALTH_ENTITIES,
    CONF_LOCATION_NAME,
    CONF_MOD_OS,
    CONF_MOD_OTHER,
    CONF_MOD_REBOOT,
    CONF_MOD_WATCHDOGS,
    CONF_NOTIFY_SERVICE,
    CONF_RB_TIME,
    CONF_SMTP_HOST,
    CONF_SMTP_PASSWORD,
    CONF_SMTP_PORT,
    CONF_SMTP_SECURITY,
    CONF_SMTP_USER,
    CONF_UPS_ENTITY,
    CONF_UPS_STATES,
    DEFAULT_OPTIONS,
    DOMAIN,
    NAME,
    SMTP_NONE,
    SMTP_SSL,
    SMTP_STARTTLS,
    SUBENTRY_WATCHDOG,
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
from .updates import parse_time


def _num(lo: int, hi: int, unit: str | None = None) -> selector.NumberSelector:
    cfg = selector.NumberSelectorConfig(min=lo, max=hi, step=1, mode=selector.NumberSelectorMode.BOX)
    if unit:
        cfg["unit_of_measurement"] = unit
    return selector.NumberSelector(cfg)


DAY = _num(1, 28)
TIME = selector.TimeSelector()
BOOL = selector.BooleanSelector()

EXCLUDE_SELECTOR = selector.EntitySelector(selector.EntitySelectorConfig(domain="update", multiple=True))


def _time_str(value: Any) -> str:
    t = parse_time(value)
    return t.strftime("%H:%M:%S")


# integration types the watchdog picker hides
HIDDEN_INTEGRATION_TYPES = ("helper", "system", "hardware")



def email_schema(o: dict) -> vol.Schema:
    """The email form (gear → Email, and the Set up email Repair)."""

    def sv(key):
        return {"suggested_value": o.get(key) or None}

    return vol.Schema(
        {
            vol.Optional(CONF_EMAIL_TO, description=sv(CONF_EMAIL_TO)): selector.TextSelector(),
            vol.Optional(CONF_SMTP_HOST, description=sv(CONF_SMTP_HOST)): selector.TextSelector(),
            vol.Optional(CONF_SMTP_PORT, default=o.get(CONF_SMTP_PORT) or 587): _num(1, 65535),
            vol.Optional(CONF_SMTP_SECURITY, default=o.get(CONF_SMTP_SECURITY) or SMTP_STARTTLS): selector.SelectSelector(
                selector.SelectSelectorConfig(options=[SMTP_STARTTLS, SMTP_SSL, SMTP_NONE], translation_key="smtp_security")
            ),
            vol.Optional(CONF_SMTP_USER, description=sv(CONF_SMTP_USER)): selector.TextSelector(),
            vol.Optional(CONF_SMTP_PASSWORD): selector.TextSelector(
                selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)
            ),
            vol.Optional(CONF_EMAIL_FROM, description=sv(CONF_EMAIL_FROM)): selector.TextSelector(),
            vol.Optional(CONF_LOCATION_NAME, description=sv(CONF_LOCATION_NAME)): selector.TextSelector(),
        }
    )


def email_data(user_input: dict, o: dict) -> dict:
    data = {k: user_input.get(k, "") for k in (
        CONF_EMAIL_TO, CONF_SMTP_HOST, CONF_SMTP_USER, CONF_SMTP_PASSWORD, CONF_EMAIL_FROM, CONF_LOCATION_NAME)}
    data[CONF_SMTP_PORT] = int(user_input.get(CONF_SMTP_PORT) or 587)
    data[CONF_SMTP_SECURITY] = user_input.get(CONF_SMTP_SECURITY) or SMTP_STARTTLS
    if not data[CONF_SMTP_PASSWORD]:
        data[CONF_SMTP_PASSWORD] = o.get(CONF_SMTP_PASSWORD, "")  # blank = keep
    return data

def _clean(data: dict) -> dict:
    """Coerce number selector floats to ints and normalise times."""
    out = {}
    for key, value in data.items():
        if isinstance(value, float) and value.is_integer():
            value = int(value)
        if key in ("os_start", "os_stop", "other_start", "other_stop", CONF_RB_TIME):
            value = _time_str(value)
        out[key] = value
    return out


class HamConfigFlow(ConfigFlow, domain=DOMAIN):
    """Initial setup: one click, sensible defaults."""

    VERSION = 1
    MINOR_VERSION = 2  # 0.3.6: 0.4.0 only loads entries that went through 0.3.6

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

    @property
    def _opts(self) -> dict:
        return {**DEFAULT_OPTIONS, **self.config_entry.options}

    def _save(self, new: dict) -> ConfigFlowResult:
        return self.async_create_entry(data={**self._opts, **_clean(new)})

    async def async_step_init(self, user_input: dict | None = None) -> ConfigFlowResult:
        return self.async_show_menu(
            step_id="init",
            # labels built in, so the menu never shows a blank line if the
            # browser still has an older version's text
            menu_options={
                "exclude_list": "Exclude list",
                "health_entities": "Health check entities",
                "ups": "UPS",
                "email": "Email",
                "notify_service": "Notify service",
                "find_watchdogs": "Find watchdogs",
                "internet": "Internet check",
                "self_update": "Self Update automation",
                "dashboard_yaml": "Dashboard YAML",
                "modules": "Modules",
            },
        )

    async def async_step_dashboard_yaml(self, user_input: dict | None = None) -> ConfigFlowResult:
        """A one-hour download link for the dashboard as YAML (for testing copies)."""
        from .dashboard import EXPORT_URL, export_link, valid_url

        errors = {}
        if user_input is not None:
            url = (user_input.get("url") or "").strip().strip("/").lower()
            if valid_url(url) and getattr(self.config_entry, "runtime_data", None) is not None:
                link = export_link(self.config_entry.runtime_data, url)
                return self.async_abort(reason="dashboard_yaml_ready", description_placeholders={"link": link, "url": url})
            errors["url"] = "invalid_url"
        return self.async_show_form(
            step_id="dashboard_yaml",
            errors=errors,
            data_schema=vol.Schema({vol.Required("url", default=EXPORT_URL): str}),
        )

    async def async_step_ups(self, user_input: dict | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self._save(
                {
                    CONF_UPS_ENTITY: user_input.get(CONF_UPS_ENTITY) or "",
                    CONF_UPS_STATES: user_input.get(CONF_UPS_STATES) or [],
                }
            )
        o = self._opts
        fields: dict = {}
        # suggested_value (not default) so the field can be cleared to turn the check off
        fields[vol.Optional(CONF_UPS_ENTITY, description={"suggested_value": o.get(CONF_UPS_ENTITY) or None})] = (
            selector.EntitySelector()
        )
        fields[vol.Optional(CONF_UPS_STATES, description={"suggested_value": o.get(CONF_UPS_STATES) or []})] = selector.SelectSelector(
            selector.SelectSelectorConfig(
                options=["OB", "On Battery", "ONBATT", "on", "off", "discharging"],
                multiple=True,
                custom_value=True,
            )
        )
        return self.async_show_form(step_id="ups", data_schema=vol.Schema(fields))

    async def async_step_internet(self, user_input: dict | None = None) -> ConfigFlowResult:
        """The entity integration watchdogs use as the internet check."""
        if user_input is not None:
            return self._save({CONF_INTERNET_ENTITY: user_input.get(CONF_INTERNET_ENTITY) or ""})
        mgr = self.config_entry.runtime_data
        found = mgr.internet_entity() if not self._opts.get(CONF_INTERNET_ENTITY) else None
        fields = {
            vol.Optional(
                CONF_INTERNET_ENTITY, description={"suggested_value": self._opts.get(CONF_INTERNET_ENTITY) or None}
            ): selector.EntitySelector(selector.EntitySelectorConfig(domain=["binary_sensor", "switch"]))
        }
        return self.async_show_form(
            step_id="internet",
            data_schema=vol.Schema(fields),
            description_placeholders={"found": found or "none – use the Repair to set up Ping"},
        )

    async def async_step_self_update(self, user_input: dict | None = None) -> ConfigFlowResult:
        """Create (or replace with this release's version) the Self Update automation."""
        mgr = self.config_entry.runtime_data
        if user_input is not None:
            try:
                await mgr.async_write_self_update_automation()
            except HomeAssistantError as err:
                return self.async_abort(reason="self_update_failed", description_placeholders={"error": str(err)})
            return self.async_abort(reason="self_update_written")
        status, have, bundled = await self_update.async_status(self.hass)
        text = {
            self_update.ST_MISSING: "Not set up yet.",
            self_update.ST_LEGACY: "The PlotAV Self Update automation is on this box. Creating this one adds a "
                                   "second – delete or turn off the old one afterwards.",
            self_update.ST_OUTDATED: f"Version {self_update.version_text(have)} is set up; this release "
                                     f"carries {self_update.version_text(bundled)}.",
            self_update.ST_CURRENT: f"Version {self_update.version_text(have)} is set up (the latest).",
        }[status]
        return self.async_show_form(
            step_id="self_update", data_schema=vol.Schema({}), description_placeholders={"status": text}
        )

    async def async_step_health_entities(self, user_input: dict | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self._save({CONF_HEALTH_ENTITIES: user_input.get(CONF_HEALTH_ENTITIES, [])})
        return self.async_show_form(
            step_id="health_entities",
            data_schema=vol.Schema(
                {
                    vol.Optional(CONF_HEALTH_ENTITIES, default=self._opts.get(CONF_HEALTH_ENTITIES) or []):
                    selector.EntitySelector(selector.EntitySelectorConfig(multiple=True))
                }
            ),
        )

    async def async_step_exclude_list(self, user_input: dict | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self._save({CONF_EXCLUDE: user_input.get(CONF_EXCLUDE, [])})
        return self.async_show_form(
            step_id="exclude_list",
            data_schema=vol.Schema(
                {
                    vol.Optional(CONF_EXCLUDE, default=self._opts.get(CONF_EXCLUDE) or []):
                    EXCLUDE_SELECTOR
                }
            ),
        )

    async def async_step_email(self, user_input: dict | None = None) -> ConfigFlowResult:
        return await self._email_form(user_input, "email")

    async def _email_form(self, user_input: dict | None, step_id: str) -> ConfigFlowResult:
        if user_input is not None:
            return self._save(email_data(user_input, self._opts))
        return self.async_show_form(step_id=step_id, data_schema=email_schema(self._opts))

    async def async_step_notify_service(self, user_input: dict | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self._save({CONF_NOTIFY_SERVICE: user_input.get(CONF_NOTIFY_SERVICE) or ""})
        mgr = getattr(self.config_entry, "runtime_data", None)
        targets = mgr.notifier.notify_targets() if mgr else []
        current = self._opts.get(CONF_NOTIFY_SERVICE) or None
        return self.async_show_form(
            step_id="notify_service",
            data_schema=vol.Schema(
                {
                    vol.Optional(CONF_NOTIFY_SERVICE, description={"suggested_value": current}): selector.SelectSelector(
                        selector.SelectSelectorConfig(options=targets, custom_value=True, mode=selector.SelectSelectorMode.DROPDOWN)
                    )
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
                    vol.Required(CONF_MOD_OS, default=o[CONF_MOD_OS]): BOOL,
                    vol.Required(CONF_MOD_OTHER, default=o[CONF_MOD_OTHER]): BOOL,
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
        errors: dict[str, str] = {}
        placeholders = {"names": ""}
        if user_input is not None:
            picked = [by_eid[eid] for eid in user_input.get("watchdogs", []) if eid in by_eid]
            no_addon = [s["name"] for s in picked if not s.get("addon")]
            if no_addon:
                # never drop a ticked item silently
                errors["watchdogs"] = "no_addon"
                placeholders["names"] = ", ".join(no_addon)
                picked = []
        if user_input is not None and not errors:
            from homeassistant.util import slugify

            taken = {slugify(sub.data.get(WD_NAME) or sub.title) for sub in self.config_entry.subentries.values()
                     if sub.subentry_type == SUBENTRY_WATCHDOG}
            for sug in picked:
                eid = sug["entity_id"]
                name, n = sug["name"], 2
                while slugify(name) in taken:  # 0.3.6: names are unique
                    name, n = f"{sug['name']} {n}", n + 1
                taken.add(slugify(name))
                sug = {**sug, "name": name}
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
                + (addons.get(s["addon"], s["addon"]) if s.get("addon") else "no add-on found – use Add watchdog")
                + ("" if s.get("sure") or not s.get("addon") else "  ⚠ check the add-on (unsure match)"),
            )
            for s in suggestions
        ]
        return self.async_show_form(
            step_id="find_watchdogs",
            data_schema=vol.Schema(
                {
                    vol.Optional("watchdogs", default=[s["entity_id"] for s in suggestions if s.get("addon") and s.get("sure")]):
                    selector.SelectSelector(
                        selector.SelectSelectorConfig(
                            options=options, multiple=True, mode=selector.SelectSelectorMode.LIST
                        )
                    )
                }
            ),
            errors=errors,
            description_placeholders=placeholders,
        )


class WatchdogSubentryFlow(ConfigSubentryFlow):
    """Add / reconfigure a watchdog."""

    def _schema(self, defaults: dict) -> vol.Schema:
        addons = supervisor.addons(self.hass)
        d = {**WD_DEFAULTS, **defaults}
        current = d.get(WD_ADDON)
        if current and current not in addons:
            addons = {**addons, current: f"{current} (not installed)"}
        addon_options = [
            selector.SelectOptionDict(value=slug, label=name)
            for slug, name in sorted(addons.items(), key=lambda i: i[1].lower())
        ]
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
            # a plain dropdown shows the add-on's name; typing a slug is only
            # offered when the add-on list couldn't be read
            vol.Required(WD_ADDON, default=d.get(WD_ADDON, vol.UNDEFINED)): selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=addon_options,
                    custom_value=not addon_options,
                    mode=selector.SelectSelectorMode.DROPDOWN,
                )
            ),
            vol.Required(WD_DOWN_FOR, default=d[WD_DOWN_FOR]): _num(1, 120, "min"),
            vol.Required(WD_COOLDOWN, default=d[WD_COOLDOWN]): _num(1, 240, "min"),
            vol.Required(WD_MAX_PER_HOUR, default=d[WD_MAX_PER_HOUR]): _num(1, 10),
            vol.Required(WD_ESCALATE, default=d[WD_ESCALATE]): BOOL,
        }
        return vol.Schema(fields)

    async def _integration_options(self) -> list[selector.SelectOptionDict]:
        """Real integrations only – no helpers (groups, templates, …), system or
        hardware entries. Label: Title (Integration name)."""
        entries = [
            e for e in self.hass.config_entries.async_entries()
            if e.domain != DOMAIN and not e.disabled_by
        ]
        found = await async_get_integrations(self.hass, {e.domain for e in entries})
        options = []
        for e in entries:
            integ = found.get(e.domain)
            if isinstance(integ, Exception) or integ is None:
                name = e.domain
            elif integ.integration_type in HIDDEN_INTEGRATION_TYPES:
                continue
            else:
                name = integ.name
            options.append(selector.SelectOptionDict(value=e.entry_id, label=f"{e.title} ({name})"))
        return sorted(options, key=lambda o: o["label"].lower())

    def _int_schema(self, defaults: dict, timings: bool, options: list) -> vol.Schema:
        d = {**WD_DEFAULTS, **WD_INT_DEFAULTS, **defaults}
        fields: dict = {
            vol.Required(WD_NAME, default=d.get(WD_NAME, vol.UNDEFINED)): selector.TextSelector(),
            # custom_value makes it a box you can type in to search
            vol.Required(WD_CONFIG_ENTRY, default=d.get(WD_CONFIG_ENTRY, vol.UNDEFINED)): selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=options, mode=selector.SelectSelectorMode.DROPDOWN, custom_value=True
                )
            ),
            vol.Required(WD_DOWN_MODE, default=d[WD_DOWN_MODE]): selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=[WD_DOWN_ALL, WD_DOWN_ANY], translation_key="wd_down_mode",
                    mode=selector.SelectSelectorMode.DROPDOWN,
                )
            ),
        }
        if timings:
            fields.update({
                vol.Required(WD_DOWN_FOR, default=d[WD_DOWN_FOR]): _num(1, 240, "min"),
                vol.Required(WD_COOLDOWN, default=d[WD_COOLDOWN]): _num(1, 240, "min"),
                vol.Required(WD_MAX_PER_HOUR, default=d[WD_MAX_PER_HOUR]): _num(1, 10),
                vol.Required(WD_WINDOW_HOURS, default=d[WD_WINDOW_HOURS]): _num(1, 48, "h"),
            })
        return vol.Schema(fields)

    def _name_taken(self, name: str, exclude: str | None = None) -> bool:
        """0.3.6: watchdog names are unique (they name the device and entity IDs)."""
        from homeassistant.util import slugify

        want = slugify(name or "")
        return any(
            sub.subentry_type == SUBENTRY_WATCHDOG and sub.subentry_id != exclude
            and slugify(sub.data.get(WD_NAME) or sub.title) == want
            for sub in self._get_entry().subentries.values()
        )

    async def async_step_user(self, user_input: dict | None = None) -> SubentryFlowResult:
        """Pick the kind of watchdog."""
        return self.async_show_menu(step_id="user", menu_options=["addon", "integration"])

    async def async_step_addon(self, user_input: dict | None = None) -> SubentryFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            data = _clean(user_input)
            if self._name_taken(data[WD_NAME]):
                errors[WD_NAME] = "name_taken"
            else:
                return self.async_create_entry(title=data[WD_NAME], data=data)
        return self.async_show_form(
            step_id="addon", data_schema=self.add_suggested_values_to_schema(self._schema({}), user_input or {}),
            errors=errors,
        )

    async def async_step_integration(self, user_input: dict | None = None) -> SubentryFlowResult:
        options = await self._integration_options()
        errors: dict[str, str] = {}
        if user_input is not None:
            if user_input.get(WD_CONFIG_ENTRY) not in {o["value"] for o in options}:
                errors[WD_CONFIG_ENTRY] = "pick_integration"
            elif self._name_taken(user_input.get(WD_NAME)):
                errors[WD_NAME] = "name_taken"
            else:
                self._int_data = {**_clean(user_input), WD_KIND: WD_KIND_INTEGRATION}
                return await self.async_step_integration_entities()
        return self.async_show_form(
            step_id="integration",
            data_schema=self.add_suggested_values_to_schema(self._int_schema({}, True, options), user_input or {}),
            errors=errors,
        )

    def _entities_schema(self, config_entry_id: str, picked: list[str]) -> vol.Schema:
        """Step 2: only the chosen integration's entities to pick from."""
        reg = er.async_get(self.hass)
        ids = sorted(
            e.entity_id for e in er.async_entries_for_config_entry(reg, config_entry_id) if not e.disabled_by
        )
        return vol.Schema({
            vol.Optional(WD_ENTITIES, default=[e for e in picked if e in ids]): selector.EntitySelector(
                selector.EntitySelectorConfig(multiple=True, include_entities=ids)
            ),
        })

    async def async_step_integration_entities(self, user_input: dict | None = None) -> SubentryFlowResult:
        data = self._int_data
        if user_input is not None:
            data = {**data, WD_ENTITIES: list(user_input.get(WD_ENTITIES) or [])}
            return self.async_create_entry(title=data[WD_NAME], data=data)
        return self.async_show_form(
            step_id="integration_entities",
            data_schema=self._entities_schema(data[WD_CONFIG_ENTRY], []),
            description_placeholders={"integration": self._entry_title(data[WD_CONFIG_ENTRY])},
        )

    def _entry_title(self, entry_id: str) -> str:
        entry = self.hass.config_entries.async_get_entry(entry_id)
        return entry.title if entry else entry_id

    async def async_step_reconfigure_integration(self, user_input: dict | None = None) -> SubentryFlowResult:
        return await self.async_step_reconfigure(user_input)

    async def async_step_reconfigure_entities(self, user_input: dict | None = None) -> SubentryFlowResult:
        subentry = self._get_reconfigure_subentry()
        new = self._int_data
        if user_input is not None:
            new = {**new, WD_ENTITIES: list(user_input.get(WD_ENTITIES) or [])}
            return self.async_update_and_abort(self._get_entry(), subentry, title=new[WD_NAME], data=new)
        return self.async_show_form(
            step_id="reconfigure_entities",
            data_schema=self._entities_schema(new[WD_CONFIG_ENTRY], list(new.get(WD_ENTITIES) or [])),
            description_placeholders={"integration": self._entry_title(new[WD_CONFIG_ENTRY])},
        )

    async def async_step_reconfigure(self, user_input: dict | None = None) -> SubentryFlowResult:
        """Change what is watched / restarted. Timings are on the device page."""
        subentry = self._get_reconfigure_subentry()
        if subentry.data.get(WD_KIND) == WD_KIND_INTEGRATION:
            options = await self._integration_options()
            errors: dict[str, str] = {}
            if user_input is not None and user_input.get(WD_CONFIG_ENTRY) not in {o["value"] for o in options}:
                errors[WD_CONFIG_ENTRY] = "pick_integration"
            elif user_input is not None and self._name_taken(user_input.get(WD_NAME), subentry.subentry_id):
                errors[WD_NAME] = "name_taken"
            elif user_input is not None:
                data = _clean(user_input)
                new = {**subentry.data, **data}
                if not data.get(WD_REQUIRED):
                    new.pop(WD_REQUIRED, None)
                self._int_data = new
                return await self.async_step_reconfigure_entities()
            return self.async_show_form(
                step_id="reconfigure_integration",
                data_schema=self._int_schema({**dict(subentry.data), **(user_input or {})}, False, options),
                errors=errors,
            )
        errors = {}
        if user_input is not None:
            data = _clean(user_input)
            if self._name_taken(data[WD_NAME], subentry.subentry_id):
                errors[WD_NAME] = "name_taken"
            else:
                return self.async_update_and_abort(
                    self._get_entry(), subentry, title=data[WD_NAME], data_updates=data
                )
        full = self._schema({**dict(subentry.data), **(user_input or {})}).schema
        keep = {WD_NAME, WD_ENTITY, WD_BAD_STATES, WD_ADDON}
        schema = vol.Schema({k: v for k, v in full.items() if str(k) in keep})
        return self.async_show_form(step_id="reconfigure", data_schema=schema, errors=errors)
