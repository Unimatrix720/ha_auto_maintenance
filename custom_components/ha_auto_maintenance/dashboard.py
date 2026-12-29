"""Built-in admin-only dashboard (0.3.5b2).

The dashboard is generated each time it's opened, from the entities this box
actually has, so new integrations, watchdogs and renamed entity IDs show up
without regenerating anything. Tables are markdown cards with live templates.
Turned on and off with the Dashboard – Show in sidebar switch.
"""

from __future__ import annotations

import json
import logging
import re
from typing import TYPE_CHECKING, Any

from homeassistant.core import callback
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.util import slugify

from .const import CONF_DASHBOARD, DOMAIN, UPD_OS, UPD_OTHER

if TYPE_CHECKING:
    from .manager import Manager

_LOGGER = logging.getLogger(__name__)

URL = "auto-maintenance"
EXPORT_URL = "auto-maintenance-test"  # default for the YAML export (testing copies)
EXPORT_PATH = f"/api/{DOMAIN}/dashboard_yaml"
EXPORT_TTL = 3600  # seconds a download link works
TITLE = "Auto Maintenance"
ICON = "mdi:wrench-clock"
P = f"{DOMAIN}_"


# ------------------------------------------------------------- register
def _lovelace_dashboards(hass) -> dict | None:
    try:
        from homeassistant.components.lovelace.const import LOVELACE_DATA
    except ImportError:  # pragma: no cover - very old / new HA
        return None
    data = hass.data.get(LOVELACE_DATA)
    return getattr(data, "dashboards", None)


@callback
def async_sync_dashboard(mgr: Manager) -> None:
    """Show or remove the dashboard to match the switch."""
    if mgr.options.get(CONF_DASHBOARD, True):
        _async_add(mgr)
    else:
        async_remove_dashboard(mgr)


@callback
def _async_add(mgr: Manager) -> None:
    hass = mgr.hass
    dashboards = _lovelace_dashboards(hass)
    if dashboards is None:
        _LOGGER.warning("Auto Maintenance dashboard: Home Assistant's dashboards aren't loaded – not added")
        return
    existing = dashboards.get(URL)
    if existing is not None and not isinstance(existing, HamDashboard):
        _LOGGER.warning("Auto Maintenance dashboard: a dashboard already uses /%s – not added", URL)
        return
    try:
        from homeassistant.components import frontend
        from homeassistant.components.frontend import DATA_PANELS

        if existing is None:
            mgr.dashboard = HamDashboard(hass, mgr)
            dashboards[URL] = mgr.dashboard
        else:
            existing.mgr = mgr
            mgr.dashboard = existing
        frontend.async_register_built_in_panel(
            hass,
            "lovelace",
            sidebar_title=TITLE,
            sidebar_icon=ICON,
            frontend_url_path=URL,
            config={"mode": "yaml"},
            require_admin=True,
            update=URL in hass.data.get(DATA_PANELS, {}),
        )
        mgr.dashboard.refresh()
    except Exception:  # noqa: BLE001 – never let the dashboard stop the integration
        _LOGGER.exception("Auto Maintenance dashboard: couldn't be added")


@callback
def async_remove_dashboard(mgr: Manager) -> None:
    hass = mgr.hass
    dashboards = _lovelace_dashboards(hass)
    if dashboards is not None and isinstance(dashboards.get(URL), HamDashboard):
        dashboards.pop(URL, None)
        try:
            from homeassistant.components import frontend

            frontend.async_remove_panel(hass, URL, warn_if_unknown=False)
        except Exception:  # noqa: BLE001
            _LOGGER.exception("Auto Maintenance dashboard: couldn't be removed")
    mgr.dashboard = None


def _base():
    from homeassistant.components.lovelace.dashboard import LovelaceConfig

    return LovelaceConfig


class HamDashboard(_base()):  # type: ignore[misc]
    """A read-only (YAML-mode) dashboard built from the box's entities."""

    def __init__(self, hass, mgr: Manager) -> None:
        super().__init__(hass, URL, {"mode": "yaml", "title": TITLE, "icon": ICON,
                                     "show_in_sidebar": True, "require_admin": True})
        self.mgr = mgr

    @property
    def mode(self) -> str:
        return "yaml"

    async def async_get_info(self) -> dict[str, Any]:
        return {"mode": "yaml", "views": len(build(self.mgr)["views"])}

    async def async_load(self, force: bool) -> dict[str, Any]:
        return build(self.mgr)

    async def async_json(self, force: bool):
        from homeassistant.helpers.json import json_bytes, json_fragment

        return json_fragment(json_bytes(build(self.mgr)))

    @callback
    def refresh(self) -> None:
        """Tell open browsers to reload the dashboard."""
        self._config_updated()


# ---------------------------------------------------------------- build
class _B:
    """Card helpers that skip anything this box doesn't have."""

    def __init__(self, mgr: Manager, url: str = URL) -> None:
        self.mgr = mgr
        self.url = url
        self.reg = er.async_get(mgr.hass)

    def eid(self, domain: str, obj: str) -> str | None:
        uid = self.mgr.entity_keys.get((domain, obj))
        if uid is None:
            return None
        entity_id = self.reg.async_get_entity_id(domain, DOMAIN, uid)
        if entity_id is None:
            return None
        ent = self.reg.async_get(entity_id)
        return None if ent is None or ent.disabled else entity_id

    def rows(self, *specs: tuple[str, str, str]) -> list[dict]:
        out = []
        for domain, obj, name in specs:
            if e := self.eid(domain, obj):
                out.append({"entity": e, "name": name})
        return out

    def card(self, *specs, title: str | None = None) -> list[dict]:
        rows = self.rows(*specs)
        if not rows:
            return []
        c: dict[str, Any] = {"type": "entities", "entities": rows}
        if title:
            c["title"] = title
            c["show_header_toggle"] = False  # it would flip every switch in the card
        return [c]

    def stat(self, domain: str, obj: str, name: str) -> list[dict]:
        e = self.eid(domain, obj)
        return [{"type": "tile", "entity": e, "name": name, "grid_options": {"columns": 6}}] if e else []

    def nav(self, domain: str, obj: str, name: str, icon: str, path: str) -> list[dict]:
        e = self.eid(domain, obj)
        card: dict[str, Any] = {
            "type": "tile", "name": name, "icon": icon, "vertical": True,
            "tap_action": {"action": "navigate", "navigation_path": f"/{self.url}/{path}"},
            "grid_options": {"columns": 3, "rows": 2},
        }
        if e:
            card["entity"] = e
            return [card]
        return [{**card, "type": "button", "show_state": False}]

    def btn(self, obj: str, name: str, icon: str) -> list[dict]:
        e = self.eid("button", obj)
        if not e:
            return []
        return [{
            "type": "button", "entity": e, "name": name, "icon": icon, "show_state": False,
            "tap_action": {"action": "perform-action", "perform_action": "button.press",
                           "target": {"entity_id": e}, "confirmation": {"text": f"{name}?"}},
            "grid_options": {"columns": 3, "rows": 2},
        }]


def _head(text: str, icon: str) -> dict:
    return {"type": "heading", "heading": text, "icon": icon}


def _help(text: str) -> dict:
    return {"type": "markdown", "text_only": True, "content": text}


def _md(content: str) -> dict:
    return {"type": "markdown", "content": content}


def _grid(*cards, span: int | None = None) -> dict:
    flat: list[dict] = []
    for c in cards:
        flat += c if isinstance(c, list) else [c]
    g: dict[str, Any] = {"type": "grid", "cards": flat}
    if span:
        g["column_span"] = span
    return g


def _view(title: str, path: str, sections: list[dict], cols: int, **kw) -> dict:
    v = {"title": title, "path": path, "type": "sections", "max_columns": cols,
         "sections": [s for s in sections if s["cards"]]}
    v.update(kw)
    return v


def _js(value) -> str:
    """A Python value as a Jinja literal (JSON is valid Jinja)."""
    return json.dumps(value, ensure_ascii=False)


def build(mgr: Manager, url: str = URL) -> dict[str, Any]:
    b = _B(mgr, url)
    os_on, other_on = mgr.module_on(UPD_OS), mgr.module_on(UPD_OTHER)
    views = [_overview(b, os_on, other_on)]
    if os_on:
        views.append(_os(b))
    if other_on:
        views.append(_other(b))
    if mgr.reboot_module:
        views.append(_reboot(b))
    if mgr.watchdog_module:
        views.append(_watchdogs(b))
    views += [_email_health(b), _system(b)]
    return {"title": TITLE, "views": views}


# ------------------------------------------------------------- overview
def _overview(b: _B, os_on: bool, other_on: bool) -> dict:
    status = _grid(
        _head("Status", "mdi:list-status"),
        b.stat("sensor", "status", "Status"),
        b.stat("binary_sensor", "updating", "Updating"),
        b.stat("sensor", "os_pending", "OS pending"),
        b.stat("sensor", "other_pending", "Other pending"),
        b.stat("sensor", "health_problems", "Health problems"),
        b.stat("sensor", "watchdogs", "Watchdogs"),
        b.stat("binary_sensor", "on_battery", "On UPS battery"),
        b.stat("sensor", "reboot_next", "Next reboot"),
    )
    areas = [_head("Areas", "mdi:view-grid")]
    if os_on:
        areas += b.nav("sensor", "os_next_run", "OS Updates", "mdi:home-assistant", "os")
    if other_on:
        areas += b.nav("sensor", "other_next_run", "Other Updates", "mdi:package-variant", "other")
    if b.mgr.reboot_module:
        areas += b.nav("sensor", "reboot_next", "Reboot", "mdi:restart", "reboot")
    if b.mgr.watchdog_module:
        areas += b.nav("sensor", "watchdogs", "Watchdogs", "mdi:shield-check", "watchdogs")
    areas += b.nav("sensor", "health_problems", "Email & Health", "mdi:email-fast", "email-health")
    areas += b.nav("sensor", "status", "System", "mdi:cog", "system")
    actions = _grid(
        _head("Actions", "mdi:gesture-tap-button"),
        b.btn("os_run_now", "Run OS Updates now", "mdi:play"),
        b.btn("other_run_now", "Run Other Updates now", "mdi:play-circle"),
        b.btn("os_stop", "Stop OS Updates", "mdi:stop"),
        b.btn("other_stop", "Stop Other Updates", "mdi:stop-circle"),
        b.btn("reboot_now", "Reboot now", "mdi:restart-alert"),
        b.btn("health_send_report_now", "Send report now", "mdi:email-arrow-right"),
        b.btn("email_send_test", "Send test email", "mdi:email-check"),
    )
    return _view(TITLE, "overview", [
        status, _grid(areas), actions,
        _grid(_head("Settings at a glance", "mdi:table-eye"), _md(_glance(b)), span=4),
        _grid(_head("What's next", "mdi:update"), _md(_next(b)), span=4),
    ], 4, icon=ICON)


def _glance(b: _B) -> str:
    e = {k: b.eid(*k.split(".", 1)) for k in (
        "switch.os_auto_update", "number.os_day", "time.os_start", "time.os_stop", "switch.os_core_update",
        "switch.os_core_backup", "switch.os_os_update", "number.os_release_age",
        "switch.other_auto_update", "switch.other_follow_os", "number.other_follow_hours", "number.other_day",
        "time.other_start", "time.other_stop", "switch.other_addons_update", "switch.other_marketplace_update",
        "number.other_addon_age", "number.other_marketplace_age",
        "switch.reboot_monthly", "number.reboot_day", "time.reboot_time", "select.reboot_type",
        "switch.email_enabled", "switch.app_notifications_enabled", "select.health_report_schedule",
        "time.health_report_time", "select.health_reminders", "select.health_reminders_day",
        "switch.health_watch_integrations", "switch.health_watch_repairs",
    )}
    ints = [b.eid("select", f"other_integration_{slugify(d)}_mode") for d in b.mgr.integration_domains()]
    ids = {k.replace(".", "_"): v or "" for k, v in e.items()}
    lines = [
        "{% set e = " + _js(ids) + " %}",
        "{% macro s(k) %}{{ states(e[k]) if e[k] else '' }}{% endmacro %}",
        "{% macro on(k) %}{{ 'On' if is_state(e[k], 'on') else 'Off' }}{% endmacro %}",
        "{% macro t(k) %}{{ (states(e[k]) if e[k] else '')[:5] }}{% endmacro %}",
        "{% macro n(k) %}{{ states(e[k]) | int(0) if e[k] else '' }}{% endmacro %}",
        "| Area | On | When | What | Release age |",
        "|:--|:--|:--|:--|:--|",
    ]
    if e["switch.os_auto_update"]:
        lines.append(
            "| OS Updates | {{ on('switch_os_auto_update') }} | Day {{ n('number_os_day') }}, "
            "{{ t('time_os_start') }}–{{ t('time_os_stop') }} | "
            "{{ ((['Core' ~ (' (backup first)' if is_state(e.switch_os_core_backup, 'on') else '')] "
            "if is_state(e.switch_os_core_update, 'on') else []) + (['OS'] if is_state(e.switch_os_os_update, 'on') else [])) "
            "| join(' + ') or 'Nothing' }} | {{ n('number_os_release_age') }} d |"
        )
    if e["switch.other_auto_update"]:
        lines.append(
            "{% set ints = " + _js([i for i in ints if i]) + " %}"
            "{% set active = ints | reject('is_state', 'Off') | list | count %}"
            "| Other Updates | {{ on('switch_other_auto_update') }} | "
            "{% if is_state(e.switch_other_follow_os, 'on') %}{{ n('number_other_follow_hours') }} h after OS Updates"
            "{% else %}Day {{ n('number_other_day') }}, {{ t('time_other_start') }}–{{ t('time_other_stop') }}{% endif %} | "
            "{{ ((['Add-ons'] if is_state(e.switch_other_addons_update, 'on') else []) "
            "+ (['Marketplace'] if is_state(e.switch_other_marketplace_update, 'on') else []) "
            "+ ([active ~ ' integration' ~ ('s' if active != 1 else '')] if active else [])) | join(', ') or 'Nothing' }} | "
            "Add-ons {{ n('number_other_addon_age') }} d · Marketplace {{ n('number_other_marketplace_age') }} d |"
        )
    if e["switch.reboot_monthly"]:
        lines.append(
            "| Reboot | {{ on('switch_reboot_monthly') }} | Day {{ n('number_reboot_day') }} at {{ t('time_reboot_time') }} "
            "| {{ s('select_reboot_type') }} | – |"
        )
    lines.append(
        "| Email & Health | {{ 'Email' if is_state(e.switch_email_enabled, 'on') else '' }}"
        "{{ ' + ' if is_state(e.switch_email_enabled, 'on') and is_state(e.switch_app_notifications_enabled, 'on') else '' }}"
        "{{ 'App' if is_state(e.switch_app_notifications_enabled, 'on') else '' }}"
        "{{ 'Off' if not is_state(e.switch_email_enabled, 'on') and not is_state(e.switch_app_notifications_enabled, 'on') else '' }} | "
        "Report {{ s('select_health_report_schedule') | lower }} at {{ t('time_health_report_time') }}"
        "{% if is_state(e.select_health_reminders, 'Weekly') %}, reminders {{ s('select_health_reminders_day') }}"
        "{% elif is_state(e.select_health_reminders, 'Every report') %}, reminders every report{% endif %} | "
        "{{ ((['Integrations'] if is_state(e.switch_health_watch_integrations, 'on') else []) "
        "+ (['Repairs'] if is_state(e.switch_health_watch_repairs, 'on') else [])) | join(' + ') or 'Not watching' }} | – |"
    )
    return "\n".join(lines)


def _next(b: _B) -> str:
    sensors = [x for x in (b.eid("sensor", "os_pending"), b.eid("sensor", "other_pending")) if x]
    return "\n".join([
        "{% set ns = namespace(items=[]) %}",
        "{% for s in " + _js(sensors) + " %}{% set ns.items = ns.items + (state_attr(s, 'preview') or []) %}{% endfor %}",
        "{% if ns.items %}",
        "| Update | Type | Version | Order | Plan |",
        "|:--|:--|:--|:--|:--|",
        "{% for i in ns.items %}| {{ i.name }} | {{ i.type }} | {{ i.version }} | {{ i.order if i.order is defined else '–' }}"
        " | {{ i.plan }} |",
        "{% endfor %}",
        "{% else %}Nothing pending – everything is up to date.{% endif %}",
    ])


# ------------------------------------------------------------------- OS
def _os(b: _B) -> dict:
    return _view("OS Updates", "os", [
        _grid(
            _head("Schedule", "mdi:calendar-clock"),
            _help("Runs once a month on **Day of month**, between **Start time** and **Stop-by time**. "
                  "Anything not done by Stop-by carries on the next night, for up to **Retry nights**."),
            b.card(("switch", "os_auto_update", "Auto update"), ("number", "os_day", "Day of month"),
                   ("time", "os_start", "Start time"), ("time", "os_stop", "Stop-by time"),
                   ("number", "os_retry_nights", "Retry nights"), ("sensor", "os_next_run", "Next run"),
                   ("button", "os_reset_run", "Reset this month's run")),
        ),
        _grid(
            _head("What to update", "mdi:home-assistant"),
            _help("**Release age** waits until a release is that many days old, so the heads-up email the day "
                  "before matches what installs. **Catch-up** lets a release in early if the box has fallen "
                  "that many times the age behind."),
            b.card(("switch", "os_core_update", "Core – Update"), ("switch", "os_core_backup", "Core – Back up first"),
                   ("switch", "os_os_update", "OS – Update"), ("number", "os_release_age", "Release age – Minimum"),
                   ("number", "os_release_age_catchup", "Release age – Catch-up (× age)")),
        ),
        _grid(
            _head("Now", "mdi:play"),
            b.stat("sensor", "os_status", "Status"), b.stat("sensor", "os_pending", "Pending"),
            b.btn("os_run_now", "Run now", "mdi:play"), b.btn("os_stop", "Stop", "mdi:stop"),
        ),
    ], 3, subview=True)


# ---------------------------------------------------------------- Other
def _other(b: _B) -> dict:
    from .select import other_items

    pick = b.eid("select", "other_dashboard_edit")
    edit: list[dict] = [_head("Order & settings", "mdi:order-numeric-ascending")]
    table_rows = []
    for label, domain in other_items(b.mgr):
        if domain is None:
            key = "addon" if label == "Add-ons" else "marketplace"
            upd = "other_addons_update" if key == "addon" else "other_marketplace_update"
            specs = [("switch", upd, "Update")]
            if key == "addon":
                specs.append(("switch", "other_addon_backup", "Back up first"))
            specs += [("number", f"other_{key}_order", "Order"), ("number", f"other_{key}_age", "Minimum release age")]
            table_rows.append({"n": label, "m": b.eid("switch", upd), "o": b.eid("number", f"other_{key}_order"),
                               "a": b.eid("number", f"other_{key}_age")})
        else:
            s = f"other_integration_{slugify(domain)}"
            specs = [("select", f"{s}_mode", "Mode"), ("number", f"{s}_order", "Order"),
                     ("number", f"{s}_age", "Minimum release age")]
            table_rows.append({"n": label, "m": b.eid("select", f"{s}_mode"), "o": b.eid("number", f"{s}_order"),
                               "a": b.eid("number", f"{s}_age")})
        card = b.card(*specs, title=label)
        if pick and card:
            edit.append({"type": "conditional", "conditions": [{"condition": "state", "entity": pick, "state": label}],
                         "card": card[0]})
    if pick:
        edit.insert(1, {"type": "entities", "entities": [{"entity": pick, "name": "Edit"}]})
    edit.append(_help("**Order:** everything in order 1 finishes before order 2 starts, and so on. "
                      "**Mode:** *Night window* installs between Start and Stop-by; *Any time* starts with the run "
                      "and keeps going for **Any time keeps going for** days. Pick an item above to change it."))
    table = "\n".join([
        "{% set rows = " + _js([r for r in table_rows if r["o"]]) + " %}",
        "{% set ns = namespace(r=[]) %}",
        "{% for x in rows %}{% set m = states(x.m) if x.m else '–' %}"
        "{% set ns.r = ns.r + [{'n': x.n, 'o': states(x.o) | int(0), "
        "'m': {'on': 'On', 'off': 'Off'}.get(m, m), 'a': states(x.a) | int(0) if x.a else 0}] %}{% endfor %}",
        "| Integration | Order | Mode | Release age |",
        "|:--|:-:|:--|:-:|",
        "{% for x in ns.r | sort(attribute='n') | sort(attribute='o') %}"
        "| {{ x.n }} | {{ x.o }} | {{ x.m }} | {{ x.a }} d |\n{% endfor %}",
    ])
    return _view("Other Updates", "other", [
        _grid(
            _head("Schedule", "mdi:calendar-clock"),
            _help("With **Follow OS Updates** on, it starts that many hours after OS Updates finish; "
                  "otherwise it runs on its own **Day of month** and window."),
            b.card(("switch", "other_auto_update", "Auto update"), ("switch", "other_follow_os", "Follow OS Updates"),
                   ("number", "other_follow_hours", "Hours after OS Updates"), ("number", "other_day", "Day of month"),
                   ("time", "other_start", "Start time"), ("time", "other_stop", "Stop-by time"),
                   ("number", "other_retry_nights", "Retry nights"), ("sensor", "other_next_run", "Next run"),
                   ("button", "other_reset_run", "Reset this month's run")),
            _head("Now", "mdi:play"),
            b.stat("sensor", "other_status", "Status"), b.stat("sensor", "other_pending", "Pending"),
            b.btn("other_run_now", "Run now", "mdi:play"), b.btn("other_stop", "Stop", "mdi:stop"),
            _head("Run", "mdi:play-speed"),
            b.card(("number", "other_run_timeout", "Timeout per item"), ("number", "other_run_pause", "Pause between items"),
                   ("number", "other_run_anytime_days", "Any time keeps going for"),
                   ("switch", "other_run_reboot", "Reboot after add-ons / Marketplace"),
                   ("number", "other_release_age_catchup", "Release age – Catch-up (× age)")),
        ),
        _grid(*edit, _md(table), span=2),
    ], 3, subview=True)


# --------------------------------------------------------------- Reboot
def _reboot(b: _B) -> dict:
    return _view("Reboot", "reboot", [_grid(
        _head("Monthly reboot", "mdi:restart"),
        _help("Reboots once a month on **Day of month** at **Time**. It's skipped if the box already "
              "rebooted within **Skip if rebooted within** days (an OS update counts)."),
        b.card(("switch", "reboot_monthly", "Monthly reboot"), ("number", "reboot_day", "Day of month"),
               ("time", "reboot_time", "Time"), ("select", "reboot_type", "Type"),
               ("number", "reboot_skip_days", "Skip if rebooted within"), ("sensor", "reboot_next", "Next"),
               ("sensor", "reboot_last", "Last")),
        b.btn("reboot_now", "Reboot now", "mdi:restart-alert"),
    )], 2, subview=True)


# ------------------------------------------------------------ Watchdogs
def _wd_sort(ent) -> tuple:
    """Watchdog switch, Status, last / today, then the settings by name."""
    name = (ent.name or ent.original_name or "").lower()
    if ent.domain == "switch" and not name.startswith(("reload", "restart")):
        rank = 0
    elif ent.domain == "sensor":
        rank = 1 if name == "status" else 2
    else:
        rank = 3
    return (rank, name)


def _watchdogs(b: _B) -> dict:
    mgr = b.mgr
    pick = b.eid("select", "watchdog_dashboard_edit")
    dreg = dr.async_get(mgr.hass)
    edit: list[dict] = [_head("Watchdog settings", "mdi:dog-service")]
    if pick:
        edit.append({"type": "entities", "entities": [{"entity": pick, "name": "Edit"}]})
    rows = []
    for wd in sorted(mgr.watchdogs.values(), key=lambda w: w.name.lower()):
        dev = dreg.async_get_device({(DOMAIN, f"{mgr.entry.entry_id}_watchdog_{wd.subentry_id}")})
        ents = [] if dev is None else [
            e for e in er.async_entries_for_device(b.reg, dev.id) if not e.disabled
        ]
        ents.sort(key=_wd_sort)
        card = {"type": "entities", "title": wd.name, "show_header_toggle": False,
                "entities": [{"entity": e.entity_id, "name": e.name or e.original_name or "Watchdog"} for e in ents]}
        if pick and ents:
            edit.append({"type": "conditional",
                         "conditions": [{"condition": "state", "entity": pick, "state": wd.name}], "card": card})
        slug = slugify(wd.name)
        noun = "reload" if wd.kind != "addon" else "restart"
        rows.append({
            "n": wd.name, "t": "Integration" if wd.kind != "addon" else "Add-on",
            "s": b.eid("sensor", f"watchdog_{slug}_status"), "on": b.eid("switch", f"watchdog_{slug}"),
            "l": b.eid("sensor", f"watchdog_{slug}_last_{noun}"), "d": b.eid("sensor", f"watchdog_{slug}_{noun}s_today"),
        })
    table = "\n".join([
        "{% set rows = " + _js(rows) + " %}",
        "| Watchdog | Type | Watching | Status | Last | Today |",
        "|:--|:--|:--|:--|:--|:-:|",
        "{% for x in rows %}| {{ x.n }} | {{ x.t }} | {{ 'On' if is_state(x.on, 'on') else 'Off' }} | "
        "{{ states(x.s) if x.s else '–' }} | "
        "{% set l = states(x.l) if x.l else 'unknown' %}"
        "{{ as_timestamp(l, none) | timestamp_custom('%b %-d %H:%M', true, l) if l not in ['unknown', 'unavailable'] else '–' }} | "
        "{{ states(x.d) if x.d else '–' }} |\n{% endfor %}",
    ]) if rows else "No watchdogs yet – add one in the gear (Configure)."
    edit.append(_help("**Down for:** how long it must be down before acting. **Maximum / within:** stop trying "
                      "after that many in that time and raise a repair. Pick a watchdog above to change it."))
    return _view("Watchdogs", "watchdogs", [
        _grid(
            _head("All watchdogs", "mdi:shield-check"),
            b.stat("sensor", "watchdogs", "Watchdogs"),
            b.card(("number", "watchdog_host_reboot_hours", "Host reboot at most every"),
                   ("switch", "notifications_watchdogs", "Notifications")),
            _help("New watchdogs are added in the gear: Settings → Devices & services → HA Auto Maintenance → "
                  "Configure, or **Add watchdog** on the integration page."),
        ),
        _grid(*edit, _md(table), span=2),
    ], 3, subview=True)


# -------------------------------------------------------- Email & Health
def _email_health(b: _B) -> dict:
    picks = sorted(
        (e for e in er.async_entries_for_config_entry(b.reg, b.mgr.entry.entry_id)
         if e.domain == "switch" and e.unique_id.startswith(f"{b.mgr.entry.entry_id}_ihn_watch_") and not e.disabled),
        key=lambda e: (e.name or e.original_name or "").lower(),
    )
    problems = b.eid("sensor", "health_problems") or f"sensor.{P}health_problems"
    right_now = "\n".join([
        f"{{% set s = '{problems}' %}}",
        "{% set p = state_attr(s, 'problems') or [] %}{% set r = state_attr(s, 'repairs') or [] %}",
        "{% if not p and not r %}No problems or repairs right now.{% endif %}",
        "{% for x in p %}",
        "- **{{ x.name }}** ({{ x.integration }}) – {{ x.state }}{% endfor %}",
        "{% for x in r %}",
        "- 🛠 **{{ x.title }}** ({{ x.integration }}) – {{ x.severity }}{% endfor %}",
    ])
    sections = [
        _grid(
            _head("Sending", "mdi:send"),
            _help("The two main switches. Off stops everything going out that way – the settings below are kept."),
            b.card(("switch", "email_enabled", "Send emails"),
                   ("switch", "app_notifications_enabled", "Send app notifications")),
            b.btn("email_send_test", "Send test email", "mdi:email-check"),
            b.btn("health_send_report_now", "Send report now", "mdi:email-arrow-right"),
            _head("Email", "mdi:email"),
            _help("**Heads-up** goes the day before a scheduled run with what will install. "
                  "**Run summary**: after each run, or only when something went wrong."),
            b.card(("switch", "email_heads_up", "Heads-up day before"), ("time", "email_heads_up_time", "Heads-up time"),
                   ("switch", "email_problems", "Problems"), ("select", "email_run_summary", "Run summary"),
                   ("switch", "email_ups_on_battery", "UPS on battery during a run"),
                   ("switch", "email_watchdog_host_reboot", "Watchdog host reboot")),
        ),
        _grid(
            _head("Health report", "mdi:heart-pulse"),
            _help("A problem only counts once it has lasted **Alert after** minutes, so flapping devices don't "
                  "spam you.\n\n**Report schedule** sends *new* problems (and what's back to normal) at "
                  "**Report time** – hourly, daily or on the weekly day. Nothing new = no email.\n\n"
                  "**Reminders** repeat what's *still* broken: *Every report*, *Weekly* on **Reminders day** "
                  "(at Report time), or *Off*.\n\n"
                  "**New problems once, then weekly:** Report schedule *Daily*, Reminders *Weekly*, pick the day."),
            b.card(("switch", "health_watch_integrations", "Watch integrations"),
                   ("switch", "health_watch_repairs", "Watch repairs"), ("select", "health_watch_mode", "Watch mode"),
                   ("number", "health_alert_after", "Alert after"),
                   ("select", "health_report_schedule", "Report schedule"),
                   ("time", "health_report_time", "Report time"),
                   ("select", "health_report_weekly_day", "Report weekly day"),
                   ("switch", "health_back_to_normal", "Back to normal"), ("select", "health_reminders", "Reminders"),
                   ("select", "health_reminders_day", "Reminders day")),
        ),
        _grid(_head("Right now", "mdi:alert-circle-outline"), _md(right_now)),
    ]
    if picks:
        sections.append(_grid(
            _head("Pick list", "mdi:format-list-checks"),
            _help("Only the integrations switched on here are watched (Watch mode *Pick list*)."),
            {"type": "entities", "entities": [
                {"entity": e.entity_id, "name": (e.name or e.original_name or "").removeprefix("Health – ")}
                for e in picks]},
        ))
    return _view("Email & Health", "email-health", sections, 3, subview=True)


# --------------------------------------------------------------- System
def _system(b: _B) -> dict:
    return _view("System", "system", [
        _grid(
            _head("Runs", "mdi:play-speed"),
            _help("After each update it waits **Health wait time** and checks nothing broke before going on. "
                  "A run interrupted by a restart picks up again, up to **Maximum resume attempts**."),
            b.card(("switch", "runs_health_check", "Health check after each update"),
                   ("number", "runs_health_wait", "Health wait time"),
                   ("number", "runs_max_resumes", "Maximum resume attempts"),
                   ("binary_sensor", "on_battery", "On UPS battery")),
            _head("Notifications on this box", "mdi:bell"),
            b.card(("switch", "notifications_progress", "Progress"),
                   ("switch", "notifications_keep_summary", "Keep summary"),
                   ("switch", "notifications_watchdogs", "Watchdogs")),
        ),
        _grid(
            _head("Dashboard", "mdi:wrench-clock"),
            _help("Admins only. Turning this off removes the dashboard from the sidebar."),
            b.card(("switch", "dashboard", "Show in sidebar")),
            b.btn("dashboard_get_yaml", "Get dashboard YAML", "mdi:file-download-outline"),
            _help("**Get dashboard YAML** puts a download link (one hour) in your notifications – a copy of this "
                  "dashboard for a test dashboard with the URL *auto-maintenance-test*."),
            _head("Settings only in the gear", "mdi:cog"),
            _help("Email server and login, notify service, exclude list, health-check entities, UPS, internet check, "
                  "modules and adding watchdogs: Settings → Devices & services → HA Auto Maintenance → Configure."),
            {"type": "button", "name": "Open HA Auto Maintenance", "icon": "mdi:open-in-app",
             "tap_action": {"action": "navigate", "navigation_path": "/config/integrations/integration/ha_auto_maintenance"}},
        ),
    ], 2, subview=True)


# --------------------------------------------------------------- export
def valid_url(url: str) -> bool:
    """Dashboard URLs: lowercase letters, digits and hyphens, with a hyphen."""
    return bool(re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)+", url or ""))


def to_yaml(mgr: Manager, url: str = EXPORT_URL) -> str:
    """The dashboard for a Raw configuration editor, links pointing at /url/."""
    import yaml

    from .const import VERSION

    class _Dumper(yaml.SafeDumper):
        pass

    def _str(dumper, value: str):
        return dumper.represent_scalar("tag:yaml.org,2002:str", value, style="|" if "\n" in value else None)

    _Dumper.add_representer(str, _str)
    body = yaml.dump(build(mgr, url), Dumper=_Dumper, sort_keys=False, allow_unicode=True, width=1000)
    head = (
        f"# Auto Maintenance dashboard – exported from HA Auto Maintenance {VERSION}\n"
        f"# For this box only (its own entity IDs). Paste into the Raw configuration editor of the\n"
        f"# dashboard with the URL {url}. Export again after adding watchdogs or integrations.\n"
    )
    return head + body


@callback
def export_link(mgr: Manager, url: str = EXPORT_URL) -> str:
    """A download link for the YAML, good for one hour."""
    import secrets
    import time

    _register_view(mgr.hass)
    now = time.monotonic()
    links = mgr.hass.data.setdefault(f"{DOMAIN}_yaml_links", {})
    for tok in [t for t, (_u, exp) in links.items() if exp < now]:
        links.pop(tok)
    token = secrets.token_urlsafe(16)
    links[token] = (url, now + EXPORT_TTL)
    return f"{EXPORT_PATH}?token={token}"


def _register_view(hass) -> None:
    if hass.data.get(f"{DOMAIN}_yaml_view"):
        return
    hass.http.register_view(DashboardYamlView())
    hass.data[f"{DOMAIN}_yaml_view"] = True


try:
    from homeassistant.components.http import HomeAssistantView
except ImportError:  # pragma: no cover
    HomeAssistantView = object  # type: ignore[assignment,misc]


class DashboardYamlView(HomeAssistantView):
    """GET /api/ha_auto_maintenance/dashboard_yaml?token=… – the file. The
    token (from the gear or the Get YAML button, admins only) is the key."""

    url = EXPORT_PATH
    name = f"api:{DOMAIN}:dashboard_yaml"
    requires_auth = False

    async def get(self, request):
        import time

        from aiohttp import web

        hass = request.app["hass"]
        links = hass.data.get(f"{DOMAIN}_yaml_links", {})
        found = links.get(request.query.get("token", ""))
        if not found or found[1] < time.monotonic():
            return web.Response(status=404, text="This link has expired – make a new one.")
        entries = hass.config_entries.async_entries(DOMAIN)
        mgr = getattr(entries[0], "runtime_data", None) if entries else None
        if mgr is None:
            return web.Response(status=503, text="HA Auto Maintenance isn't running.")
        return web.Response(
            text=to_yaml(mgr, found[0]),
            content_type="text/yaml",
            headers={"Content-Disposition": f'attachment; filename="{found[0]}.yaml"', "Cache-Control": "no-store"},
        )
