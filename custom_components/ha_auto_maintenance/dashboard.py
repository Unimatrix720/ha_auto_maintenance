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
        _issue(hass, "lovelace" in hass.config.components)  # loaded but moved: tell the user
        return
    existing = dashboards.get(URL)
    if existing is not None and not _is_ours(existing):
        _LOGGER.warning("Auto Maintenance dashboard: a dashboard already uses /%s – not added", URL)
        return
    try:
        from homeassistant.components import frontend
        from homeassistant.components.frontend import DATA_PANELS

        sig = _signature(mgr)
        if existing is not None and URL in hass.data.get(DATA_PANELS, {}) and getattr(existing, "sig", None) == sig:
            existing.mgr = mgr
            mgr.dashboard = existing
            _issue(hass, False)
            return  # 0.3.6: nothing in the layout changed – the cards are live already
        if existing is None:
            mgr.dashboard = _dashboard_class()(hass, mgr)
            dashboards[URL] = mgr.dashboard
        else:
            existing.mgr = mgr
            mgr.dashboard = existing
        mgr.dashboard.sig = sig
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
        _issue(hass, False)
    except Exception:  # noqa: BLE001 – never let the dashboard stop the integration
        _LOGGER.exception("Auto Maintenance dashboard: couldn't be added")
        _issue(hass, True)


def _issue(hass, failed: bool) -> None:
    """0.3.6: a Repair when Home Assistant wouldn't take the dashboard."""
    from homeassistant.helpers import issue_registry as ir

    if failed:
        ir.async_create_issue(hass, DOMAIN, "dashboard_failed", is_fixable=False,
                              severity=ir.IssueSeverity.WARNING, translation_key="dashboard_failed")
    else:
        ir.async_delete_issue(hass, DOMAIN, "dashboard_failed")


@callback
def async_remove_dashboard(mgr: Manager) -> None:
    hass = mgr.hass
    dashboards = _lovelace_dashboards(hass)
    if dashboards is not None and _is_ours(dashboards.get(URL)):
        dashboards.pop(URL, None)
        try:
            from homeassistant.components import frontend

            frontend.async_remove_panel(hass, URL, warn_if_unknown=False)
        except Exception:  # noqa: BLE001
            _LOGGER.exception("Auto Maintenance dashboard: couldn't be removed")
    mgr.dashboard = None


_DASH_CLASS = None


def _dashboard_class():
    """Built on first use, so a change to Home Assistant's dashboard internals
    can only cost the dashboard – never the integration (0.3.6)."""
    global _DASH_CLASS  # noqa: PLW0603
    if _DASH_CLASS is not None:
        return _DASH_CLASS
    from homeassistant.components.lovelace.dashboard import LovelaceConfig

    class HamDashboard(LovelaceConfig):
        """A read-only (YAML-mode) dashboard built from the box's entities."""

        def __init__(self, hass, mgr: Manager) -> None:
            super().__init__(hass, URL, {"mode": "yaml", "title": TITLE, "icon": ICON,
                                         "show_in_sidebar": True, "require_admin": True})
            self.mgr = mgr
            self.views = 7

        @property
        def mode(self) -> str:
            return "yaml"

        async def async_get_info(self) -> dict[str, Any]:
            return {"mode": "yaml", "views": self.views}

        def _build(self) -> dict[str, Any]:
            cfg = build(self.mgr)
            self.views = len(cfg["views"])
            return cfg

        async def async_load(self, force: bool) -> dict[str, Any]:
            return self._build()

        async def async_json(self, force: bool):
            from homeassistant.helpers.json import json_bytes, json_fragment

            return json_fragment(json_bytes(self._build()))

        @callback
        def refresh(self) -> None:
            """Tell open browsers to reload the dashboard."""
            self._config_updated()

    _DASH_CLASS = HamDashboard
    return HamDashboard


def _is_ours(obj) -> bool:
    return _DASH_CLASS is not None and isinstance(obj, _DASH_CLASS)


def _signature(mgr: Manager) -> tuple:
    """What the dashboard's layout depends on (values are live in the cards)."""
    return (
        tuple(sorted(mgr.entity_keys.items())),
        tuple(sorted((w.subentry_id, w.name) for w in mgr.watchdogs.values())),
        tuple(sorted(mgr.preferred_ids.items())),
    )


# ---------------------------------------------------------------- build
# Layout: Kaleb's test dashboard (Dec 29): every title is a markdown card
# ("## icon  Title" + a line, help text under it), every action is a tile
# with a confirmation.
_TITLE = '## <ha-icon icon="{icon}"></ha-icon>  {text}\n\n---\n'


def _title(text: str, icon: str, help_text: str = "", **extra) -> dict:
    content = _TITLE.format(icon=icon, text=text)
    if help_text:
        content += "\n" + help_text.strip() + "\n"
    return {"type": "markdown", "content": content, **extra}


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

    def rows(self, *specs) -> list[dict]:
        """(domain, obj, name) or (domain, obj, name, (domain, obj, state)) –
        the last one shows the row only while that entity has that state."""
        out = []
        for spec in specs:
            domain, obj, name = spec[:3]
            e = self.eid(domain, obj)
            if not e:
                continue
            row = {"entity": e, "name": name}
            if len(spec) > 3 and (cond := self.eid(spec[3][0], spec[3][1])):
                row = {"type": "conditional", "conditions": [{"entity": cond, "state": spec[3][2]}], "row": row}
            out.append(row)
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

    def nav(self, domain: str, obj: str, name: str, icon: str, path: str, columns: int = 6) -> list[dict]:
        e = self.eid(domain, obj)
        if not e:
            return []
        return [{
            "type": "tile", "grid_options": {"columns": columns, "rows": 1}, "entity": e, "name": name,
            "icon": icon, "vertical": False,
            "tap_action": {"action": "navigate", "navigation_path": f"/{self.url}/{path}"},
        }]

    def act(self, obj: str, name: str, icon: str, confirm: str, columns: int = 6) -> list[dict]:
        """An action as a tile: tap (or tap the icon), confirm, press."""
        e = self.eid("button", obj)
        if not e:
            return []

        def action() -> dict:
            return {"action": "perform-action", "perform_action": "button.press", "target": {"entity_id": e},
                    "confirmation": {"text": confirm}}

        return [{
            "type": "tile", "grid_options": {"columns": columns, "rows": 1}, "entity": e, "name": name,
            "icon": icon, "hide_state": True, "vertical": False, "tap_action": action(), "icon_tap_action": action(),
        }]


def _md(content: str, **extra) -> dict:
    return {"type": "markdown", "content": content, **extra}


def _grid(*cards, span: int | None = None) -> dict:
    flat: list[dict] = []
    for c in cards:
        flat += c if isinstance(c, list) else [c]
    g: dict[str, Any] = {"type": "grid", "cards": flat}
    if span:
        g["column_span"] = span
    return g


def _view(title: str, path: str, sections: list[dict], cols: int, **kw) -> dict:
    def useful(sec: dict) -> bool:  # skip sections left with only their title
        cards = sec["cards"]
        return bool(cards) and not (len(cards) == 1 and cards[0].get("content", "").startswith("## ")
                                    and "{%" not in cards[0]["content"])

    v = {"title": title, "path": path, "type": "sections", "max_columns": cols,
         "sections": [s for s in sections if useful(s)]}
    v.update(kw)
    return v


def _js(value) -> str:
    """A Python value as a Jinja literal (JSON is valid Jinja; missing entities
    become "" – JSON null isn't a Jinja word)."""
    def clean(v):
        if v is None:
            return ""
        if isinstance(v, dict):
            return {k: clean(x) for k, x in v.items()}
        if isinstance(v, list):
            return [clean(x) for x in v]
        return v

    return json.dumps(clean(value), ensure_ascii=False)


def build(mgr: Manager, url: str = URL, *, live: bool = True) -> dict[str, Any]:
    """live: the built-in dashboard (adds the one-hour download link)."""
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
    views += [_email_health(b), _system(b, live)]
    return {"title": TITLE, "views": views}


# ------------------------------------------------------------- overview
def _overview(b: _B, os_on: bool, other_on: bool) -> dict:
    status = _grid(
        _title("Status", "mdi:list-status"),
        b.stat("sensor", "status", "Status"),
        b.stat("binary_sensor", "updating", "Updating"),
        b.stat("sensor", "os_pending", "OS pending"),
        b.stat("sensor", "other_pending", "Other pending"),
        b.stat("sensor", "health_problems", "Health problems"),
        b.stat("sensor", "watchdogs", "Watchdogs"),
        b.stat("binary_sensor", "on_battery", "On UPS battery"),
        b.stat("sensor", "reboot_next", "Next reboot"),
    )
    areas: list[dict] = [_title("Areas", "mdi:view-grid")]
    if os_on:
        areas += b.nav("sensor", "os_next_run", "OS Updates", "mdi:home-assistant", "os", 6)
    if other_on:
        areas += b.nav("sensor", "other_next_run", "Other Updates", "mdi:package-variant", "other", 3)
    if b.mgr.reboot_module:
        areas += b.nav("sensor", "reboot_next", "Reboot", "mdi:restart", "reboot", 3)
    if b.mgr.watchdog_module:
        areas += b.nav("sensor", "watchdogs", "Watchdogs", "mdi:shield-check", "watchdogs", 3)
    areas += b.nav("sensor", "health_problems", "Email & Health", "mdi:email-fast", "email-health", 6)
    areas += b.nav("sensor", "status", "System", "mdi:cog", "system", 6)
    actions = _grid(
        _title("Actions", "mdi:gesture-tap-button"),
        b.act("run_all_now", "Run all", "mdi:play-box-multiple",
              "Run OS Updates now, then Other Updates? Releases younger than their release age are skipped."),
        b.act("run_all_now_ignore_age", "Run all – ignore ages", "mdi:fast-forward",
              "Run OS Updates now, then Other Updates, installing everything waiting – even releases younger than "
              "their release age? (Off and excluded items are still left alone.)"),
        b.act("os_run_now", "Run OS Updates", "mdi:play", "Run OS Updates now?"),
        b.act("other_run_now", "Run Other Updates", "mdi:play-circle", "Run Other Updates now?"),
        b.act("os_stop", "Stop OS Updates", "mdi:stop", "Stop OS Updates?"),
        b.act("other_stop", "Stop Other Updates", "mdi:stop-circle", "Stop Other Updates?"),
        b.act("reboot_now", "Reboot", "mdi:restart-alert", "Reboot now?"),
        b.act("health_send_report_now", "Send report", "mdi:email-arrow-right", "Send report now?"),
    )
    tables = _grid(_md(_glance(b), grid_options={"columns": 24}),
                   _md(_coming(b), grid_options={"columns": 24}),
                   _md(_problems(b), grid_options={"columns": 24}), span=4)
    # 0.3.6b2: what's happening right now, as tall as the Status / Actions columns (title + 4 tile rows)
    running = _grid(_title("Running Now", "mdi:progress-wrench"),
                    _md(_running(b), grid_options={"columns": 12, "rows": 4}))
    return _view(TITLE, "overview", [status, _grid(areas), actions, running, tables], 4, icon=ICON)


def _running(b: _B) -> str:
    """Runs in progress (status, lanes, done / to go), a reboot under way and
    watchdogs that are acting. Kept short so it fits its fixed height."""
    ups = [(name, b.eid("sensor", f"{k}_status"), b.eid("sensor", f"{k}_pending"))
           for name, k in (("OS Updates", "os"), ("Other Updates", "other"))
           if b.eid("sensor", f"{k}_status")]
    wds = [{"n": wd.name, "s": b.eid("sensor", f"watchdog_{slugify(wd.name)}_status")}
           for wd in b.mgr.watchdogs.values()] if b.mgr.watchdog_module else []
    reboot = b.eid("sensor", "reboot_next") or ""
    return "\n".join([
        "{% set ups = " + _js([[n, s, p or ""] for n, s, p in ups]) + " %}",
        "{% set wds = " + _js([w for w in wds if w["s"]]) + " %}",
        "{% set ns = namespace(any=false) %}",
        "{% for u in ups %}{% set s = u[1] %}{% set now = state_attr(s, 'now') or {} %}"
        "{% set st = state_attr(s, 'last_run_state') %}",
        "{% if now or st in ['running', 'rebooting', 'waiting'] %}{% set ns.any = true %}",
        "{% set items = state_attr(s, 'last_run_items') or {} %}{% set left = states(u[2]) | int(0) if u[2] else 0 %}",
        "{% set bad = items.values() | select('in', ['failed', 'timed out']) | list | count %}",
        "**{{ u[0] }}** – {{ states(s) }}  ",
        "Started {{ as_timestamp(state_attr(s, 'last_run_started'), 0) | timestamp_custom('%a %H:%M', true, '–') }}"
        " · {{ items | count }} done{{ ' (' ~ bad ~ ' failed)' if bad else '' }}{{ ' · ' ~ left ~ ' to go' if left else '' }}",
        "{% for lane, what in now.items() %}",
        "- {{ lane }}: {{ what }}{% endfor %}",
        "",
        "{% endif %}{% endfor %}",
        "{% set rb = state_attr('" + reboot + "', 'status') if '" + reboot + "' else none %}",
        "{% if rb and rb not in ['Idle', 'Scheduled'] %}{% set ns.any = true %}**Reboot** – {{ rb }}",
        "",
        "{% endif %}",
        "{% set acting = wds | selectattr('s') | list %}",
        "{% for w in acting if states(w.s) not in ['OK', 'Off', 'unknown', 'unavailable'] %}"
        "{% if loop.first %}{% set ns.any = true %}**Watchdogs**{% endif %}",
        "- {{ w.n }}: {{ states(w.s) }}{% endfor %}",
        "{% if not ns.any %}Nothing running right now.",
        "{% for u in ups %}{% set f = state_attr(u[1], 'last_run_finished') %}",
        "- {{ u[0] }}: {{ states(u[1]) }}{{ ' · last run ' ~ (as_timestamp(f, 0) | timestamp_custom('%b %-d %H:%M', true))"
        " if f else '' }}{% endfor %}",
        "{% endif %}",
    ])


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
        _TITLE.format(icon="mdi:table-eye", text="Settings at a glance"),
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


def _coming(b: _B) -> str:
    """Updates Coming: every pending update, in run order (the sensors sort it)."""
    sensors = [x for x in (b.eid("sensor", "os_pending"), b.eid("sensor", "other_pending")) if x]
    return "\n".join([
        _TITLE.format(icon="mdi:update", text="Updates Coming"),
        "{% set ns = namespace(items=[]) %}",
        "{% for s in " + _js(sensors) + " %}{% set ns.items = ns.items + (state_attr(s, 'preview') or []) %}{% endfor %}",
        "{% if ns.items %}",
        "| Update | Type | Version | Order | Plan |",
        "|:--|:--|:--|:-:|:--|",
        "{% for i in ns.items %}| {{ i.name | replace('|', '\\\\|') }} | {{ i.type }} | {{ i.version }} | {{ i.order if i.order is defined else '–' }}"
        " | {{ i.plan }} |",
        "{% endfor %}",
        "{% else %}Nothing pending – everything is up to date.{% endif %}",
    ])


def _watchdog_map(b: _B) -> dict[str, dict]:
    """Which watchdog looks after an integration: by config entry (integration
    watchdogs) and by integration domain (both kinds)."""
    out: dict[str, dict] = {}
    if not b.mgr.watchdog_module:
        return out
    for wd in b.mgr.watchdogs.values():
        slug = slugify(wd.name)
        noun = "reload" if wd.kind != "addon" else "restart"
        info = {"name": wd.name, "noun": noun, "last": b.eid("sensor", f"watchdog_{slug}_last_{noun}")}
        domain = None
        if wd.kind != "addon":
            entry = b.mgr.hass.config_entries.async_get_entry(getattr(wd, "config_entry_id", ""))
            if entry is not None:
                out[f"entry:{entry.entry_id}"] = info
                domain = entry.domain
        else:
            ent = b.reg.async_get(getattr(wd, "entity_id", "") or "")
            domain = ent.platform if ent else None
        if domain:
            out.setdefault(f"domain:{domain}", info)
    return out


def _problems(b: _B) -> str:
    """Problems & Repairs: everything the health report is tracking."""
    problems = b.eid("sensor", "health_problems")
    if not problems:
        return _TITLE.format(icon="mdi:alert-octagon-outline", text="Problems & Repairs") + \
            "\nTurn on Email & Health → Watch integrations or Watch repairs to track them here."
    return "\n".join([
        _TITLE.format(icon="mdi:alert-octagon-outline", text="Problems & Repairs"),
        f"{{% set rows = state_attr('{problems}', 'table') or [] %}}",
        "{% set wd = " + _js(_watchdog_map(b)) + " %}",
        "{% macro when(x) %}{% set t = as_timestamp(x, none) if x else none %}{{ t | timestamp_custom('%b %-d %H:%M', true, '–') if t else '–' }}{% endmacro %}",
        "{% if rows %}",
        "| Item | Integration | Kind | State | Since | Down | Emailed | Status | Watchdog |",
        "|:--|:--|:--|:--|:--|:-:|:--|:--|:--|",
        "{% for x in rows %}{% set w = wd.get('entry:' ~ x.entry_id) or wd.get('domain:' ~ x.domain) %}"
        "| {{ x.item | replace('|', '\\\\|') }} | {{ x.integration | replace('|', '\\\\|') }} | {{ x.kind }} | {{ x.state }} | {{ when(x.since) }} | {{ x.times }}× | "
        "{{ when(x.emailed) }} | {{ x.status }} | "
        "{% if w %}{% set l = states(w.last) if w.last else 'unknown' %}{{ w.name }} – last {{ w.noun }} "
        "{{ as_timestamp(l, none) | timestamp_custom('%b %-d %H:%M', true, l) if l not in ['unknown', 'unavailable'] else 'never' }}"
        "{% else %}–{% endif %} |",
        "{% endfor %}",
        "{% else %}No problems or repairs right now.{% endif %}",
    ])


# ------------------------------------------------------------------- OS
def _os(b: _B) -> dict:
    return _view("OS Updates", "os", [
        _grid(
            _title("Schedule", "mdi:calendar-clock",
                   "Runs once a month on **Day of month**, between **Start time** and **Stop-by time**. Anything not "
                   "done by Stop-by carries on the next night, for up to **Retry nights**."),
            b.card(("switch", "os_auto_update", "Auto update"), ("number", "os_day", "Day of month"),
                   ("time", "os_start", "Start time"), ("time", "os_stop", "Stop-by time"),
                   ("number", "os_retry_nights", "Retry nights"), ("sensor", "os_next_run", "Next run"),
                   ("button", "os_reset_run", "Reset this month's run")),
        ),
        _grid(
            _title("What to update", "mdi:home-assistant",
                   "**Release age** waits until a release is that many days old, so the heads-up email the day "
                   "before matches what installs. **Catch-up** lets a release in early if the box has fallen that "
                   "many times the age behind."),
            b.card(("switch", "os_core_update", "Core – Update"), ("switch", "os_core_backup", "Core – Back up first"),
                   ("switch", "os_os_update", "OS – Update"), ("number", "os_release_age", "Release age – Minimum"),
                   ("number", "os_release_age_catchup", "Release age – Catch-up (× age)")),
        ),
        _grid(
            _title("Now", "mdi:play"),
            b.stat("sensor", "os_status", "Status"), b.stat("sensor", "os_pending", "Pending"),
            b.act("os_run_now", "Run now", "mdi:play", "Run OS Updates now?"),
            b.act("os_stop", "Stop", "mdi:stop", "Stop OS Updates?"),
        ),
    ], 3, subview=True)


# ---------------------------------------------------------------- Other
def _other(b: _B) -> dict:
    from .select import other_items

    pick = b.eid("select", "other_dashboard_edit")
    edit: list[dict] = [_title("Order & settings", "mdi:order-numeric-ascending")]
    if pick:
        edit.append({"type": "entities", "entities": [{"entity": pick, "name": "Edit"}]})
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
    table = "\n".join([
        "{% set rows = " + _js([r for r in table_rows if r["o"]]) + " %}",
        "{% set ns = namespace(r=[]) %}",
        "{% for x in rows %}{% set m = states(x.m) if x.m else '–' %}"
        "{% set ns.r = ns.r + [{'n': x.n, 'o': states(x.o) | int(0), "
        "'m': {'on': 'On', 'off': 'Off'}.get(m, m), 'a': states(x.a) | int(0) if x.a else 0}] %}{% endfor %}",
        "| Integration | Order | Mode | Release age |",
        "|:--|:-:|:--|:-:|",
        "{% for x in ns.r | sort(attribute='n') | sort(attribute='o') %}"
        "| {{ x.n | replace('|', '\\\\|') }} | {{ x.o }} | {{ x.m }} | {{ x.a }} d |\n{% endfor %}",
    ])
    return _view("Other Updates", "other", [
        _grid(
            _title("Schedule", "mdi:calendar-clock",
                   "With **Follow OS Updates** on, it starts that many hours after OS Updates finish; otherwise it "
                   "runs on its own **Day of month** and window."),
            b.card(("switch", "other_auto_update", "Auto update"), ("switch", "other_follow_os", "Follow OS Updates"),
                   ("number", "other_follow_hours", "Hours after OS Updates"), ("number", "other_day", "Day of month"),
                   ("time", "other_start", "Start time"), ("time", "other_stop", "Stop-by time"),
                   ("number", "other_retry_nights", "Retry nights"), ("sensor", "other_next_run", "Next run"),
                   ("button", "other_reset_run", "Reset this month's run")),
            _title("Now", "mdi:play"),
            b.stat("sensor", "other_status", "Status"), b.stat("sensor", "other_pending", "Pending"),
            b.act("other_run_now", "Run now", "mdi:play", "Run Other Updates now?"),
            b.act("other_stop", "Stop", "mdi:stop", "Stop Other Updates?"),
            _title("Run", "mdi:play-speed"),
            b.card(("number", "other_run_timeout", "Timeout per item"), ("number", "other_run_pause", "Pause between items"),
                   ("number", "other_run_anytime_days", "Any time keeps going for"),
                   ("switch", "other_run_reboot", "Reboot after add-ons / Marketplace"),
                   ("number", "other_release_age_catchup", "Release age – Catch-up (× age)")),
        ),
        _grid(*edit),
        _grid(
            _title("All Integrations", "mdi:puzzle",
                   "**Order:** everything in order 1 finishes before order 2 starts, and so on. **Mode:** *Night "
                   "window* installs between Start and Stop-by; *Any time* starts with the run and keeps going for "
                   "**Any time keeps going for** days. Pick an item in **Order & settings** to change it."),
            _md(table),
        ),
    ], 3, subview=True)


# --------------------------------------------------------------- Reboot
def _reboot(b: _B) -> dict:
    return _view("Reboot", "reboot", [_grid(
        _title("Monthly reboot", "mdi:restart",
               "Reboots once a month on **Day of month** at **Time**. It's skipped if the box already rebooted "
               "within **Skip if rebooted within** days (an OS update counts)."),
        b.card(("switch", "reboot_monthly", "Monthly reboot"), ("number", "reboot_day", "Day of month"),
               ("time", "reboot_time", "Time"), ("select", "reboot_type", "Type"),
               ("number", "reboot_skip_days", "Skip if rebooted within"), ("sensor", "reboot_next", "Next"),
               ("sensor", "reboot_last", "Last")),
        b.act("reboot_now", "Reboot now", "mdi:restart-alert", "Reboot now?", 12),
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
    edit: list[dict] = [_title("Watchdog settings", "mdi:dog-service",
                               "**Down for:** how long it must be down before acting. **Maximum / within:** stop "
                               "trying after that many in that time and raise a repair. Pick a watchdog below to "
                               "change it.")]
    if pick:
        edit.append({"type": "entities", "entities": [{"entity": pick, "name": "Edit"}]})
    rows = []
    for wd in sorted(mgr.watchdogs.values(), key=lambda w: w.name.lower()):
        dev = dreg.async_get_device({(DOMAIN, f"{mgr.entry.entry_id}_watchdog_{wd.subentry_id}")})
        ents = [] if dev is None else [e for e in er.async_entries_for_device(b.reg, dev.id) if not e.disabled]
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
        "{% for x in rows %}| {{ x.n | replace('|', '\\\\|') }} | {{ x.t }} | {{ 'On' if is_state(x.on, 'on') else 'Off' }} | "
        "{{ states(x.s) if x.s else '–' }} | "
        "{% set l = states(x.l) if x.l else 'unknown' %}"
        "{{ as_timestamp(l, none) | timestamp_custom('%b %-d %H:%M', true, l) if l not in ['unknown', 'unavailable'] else '–' }} | "
        "{{ states(x.d) if x.d else '–' }} |\n{% endfor %}",
    ]) if rows else "No watchdogs yet – add one in the gear (Configure)."
    all_wd = [_title("All watchdogs", "mdi:shield-check",
                     "New watchdogs are added in the gear: Settings → Devices & services → HA Auto Maintenance → "
                     "Configure, or **Add watchdog** on the integration page.", grid_options={"rows": 3})]
    if e := b.eid("sensor", "watchdogs"):
        all_wd.append({"type": "tile", "grid_options": {"columns": 12, "rows": 1}, "entity": e, "name": "Watchdogs",
                       "vertical": False})
    if e := b.eid("number", "watchdog_host_reboot_hours"):
        all_wd.append({"type": "tile", "entity": e, "name": "Host reboot at most every", "hide_state": True,
                       "vertical": False, "features": [{"type": "numeric-input", "style": "buttons"}],
                       "features_position": "inline"})
    if e := b.eid("switch", "notifications_watchdogs"):
        all_wd.append({"type": "tile", "grid_options": {"columns": 6}, "entity": e, "name": "Notifications",
                       "hide_state": True, "vertical": False, "features": [{"type": "toggle"}],
                       "features_position": "inline"})
    all_wd.append(_md(table, grid_options={"columns": 24}))
    return _view("Watchdogs", "watchdogs", [_grid(*all_wd, span=2), _grid(*edit)], 3, subview=True)


# -------------------------------------------------------- Email & Health
def _next_emails(problems: str, reminders: str | None) -> str:
    """Next Emails: worked out by the integration (sensor attributes
    next_report / next_reminder) with the code that sends them."""
    rem_state = f"states('{reminders}')" if reminders else "'Off'"
    return "\n".join([
        _TITLE.format(icon="mdi:calendar-blank-multiple", text="Next Emails"),
        f"{{% set s = '{problems}' %}}",
        "{% set r = state_attr(s, 'next_report') or {} %}{% set w = state_attr(s, 'next_reminder') %}",
        "{% set wait = state_attr(s, 'waiting') or [] %}",
        "{% macro when(x) %}{% set t = as_timestamp(x, none) if x else none %}{{ t | timestamp_custom('%b %-d %H:%M', true, '–') if t else '–' }}{% endmacro %}",
        "{% macro at(x) %}{{ as_timestamp(x, 0) | timestamp_custom('%a %b %-d at %H:%M', true, '?') }}{% endmacro %}",
        "{% macro prob(x) %}- **{{ x.name }}** ({{ x.integration }}) – {{ x.state }} since {{ when(x.since) }}{% endmacro %}",
        "{% macro rep(x) %}- 🛠 **{{ x.title }}** ({{ x.integration }}) – since {{ when(x.since) }}{% endmacro %}",
        "{% macro list(title, items, kind) %}{% if items %}",
        "**{{ title }} ({{ items | count }})**",
        "{% for x in items %}{% if kind == 'p' %}{{ prob(x) }}{% elif kind == 'r' %}{{ rep(x) }}"
        "{% elif kind == 'b' %}- **{{ x.name }}** ({{ x.integration }}) – working since {{ when(x.until) }}"
        "{% else %}- 🛠 **{{ x.title }}** ({{ x.integration }}) – resolved {{ when(x.until) }}{% endif %}",
        "{% endfor %}",
        "{% endif %}{% endmacro %}",
        "## <ha-icon icon=\"mdi:email-fast-outline\"></ha-icon> Next {{ (r.schedule or 'Daily') | lower }} report",
        "",
        "**{{ at(r.at) }}**{{ '' if r.sends else ' – nothing new, no email' }}",
        "",
        "{{ list('New problems', r.new, 'p') }}",
        "{{ list('Back to normal', r.back, 'b') }}",
        "{{ list('Still failing', r.still, 'p') }}",
        "{{ list('New repairs', r.new_repairs, 'r') }}",
        "{{ list('Repairs still open', r.still_repairs, 'r') }}",
        "{{ list('Repairs resolved', r.resolved_repairs, 'x') }}",
        "{% if wait %}",
        "**Waiting ({{ wait | count }})** – not down for Alert after yet; in this email if still down by then",
        "{% for x in wait %}{{ prob(x) }}",
        "{% endfor %}{% endif %}",
        "",
        "---",
        "",
        "## <ha-icon icon=\"mdi:email-sync-outline\"></ha-icon> Next weekly reminder",
        "",
        "{% if w %}**{{ at(w.at) }}**{{ \" – sent with that day's report\" if w.with_report else '' }}"
        "{{ '' if w.sends else ' – nothing failing, no reminder' }}",
        "",
        "{{ list('Still failing', w.still, 'p') }}",
        "{{ list('Repairs still open', w.still_repairs, 'r') }}",
        "{% else %}Off – Reminders is set to *{{ " + rem_state + " }}*. Set **Reminders** to *Weekly* and pick "
        "**Reminders day** to get one.{% endif %}",
    ])


def _email_health(b: _B) -> dict:
    picks = sorted(
        (e for e in er.async_entries_for_config_entry(b.reg, b.mgr.entry.entry_id)
         if e.domain == "switch" and e.unique_id.startswith(f"{b.mgr.entry.entry_id}_health_watch_") and not e.disabled),
        key=lambda e: (e.name or e.original_name or "").lower(),
    )
    problems = b.eid("sensor", "health_problems") or f"sensor.{P}health_problems"
    right_now = "\n".join([
        _TITLE.format(icon="mdi:alert-circle-outline", text="Right Now"),
        f"{{% set s = '{problems}' %}}",
        "{% set p = state_attr(s, 'problems') or [] %}{% set r = state_attr(s, 'repairs') or [] %}",
        "{% if not p and not r %}No problems or repairs right now.{% endif %}",
        "{% for x in p %}",
        "- **{{ x.name }}** ({{ x.integration }}) – {{ x.state }}{% endfor %}",
        "{% for x in r %}",
        "- 🛠 **{{ x.title }}** ({{ x.integration }}) – {{ x.severity or 'warning' }}{% endfor %}",
    ])
    weekly = ("select", "health_report_schedule", "Weekly")
    rem_weekly = ("select", "health_reminders", "Weekly")
    sections = [
        _grid(
            _title("Sending", "mdi:send",
                   "The two main switches. Off stops everything going out that way – the settings below are kept."),
            b.card(("switch", "email_enabled", "Send emails"),
                   ("switch", "app_notifications_enabled", "Send app notifications")),
            b.act("email_send_test", "Send test email", "mdi:email-check", "Send test email?"),
            b.act("health_send_report_now", "Send report now", "mdi:email-arrow-right", "Send report now?"),
            _title("Email", "mdi:email",
                   "**Heads-up** goes the day before a scheduled run with what will install. **Run summary**: after "
                   "each run, or only when something went wrong."),
            b.card(("switch", "email_heads_up", "Heads-up day before"), ("time", "email_heads_up_time", "Heads-up time"),
                   ("switch", "email_problems", "Problems"), ("select", "email_run_summary", "Run summary"),
                   ("switch", "email_ups_on_battery", "UPS on battery during a run"),
                   ("switch", "email_watchdog_host_reboot", "Watchdog host reboot")),
        ),
        _grid(
            _title("Health Report", "mdi:heart-pulse",
                   "A problem only counts once it has lasted **Alert after** minutes, so flapping devices don't spam "
                   "you.\n\n**Report schedule** sends *new* problems (and what's back to normal) at **Report time** – "
                   "hourly, daily or on the weekly day. Nothing new = no email.\n\n**Reminders** repeat what's *still* "
                   "broken: *Every report*, *Weekly* on **Reminders day** (at Report time), or *Off*.\n\n**New "
                   "problems once, then weekly:** Report schedule *Daily*, Reminders *Weekly*, pick the day."),
            b.card(("switch", "health_watch_integrations", "Watch integrations"),
                   ("switch", "health_watch_repairs", "Watch repairs"), ("select", "health_watch_mode", "Watch mode"),
                   ("number", "health_alert_after", "Alert after"),
                   ("select", "health_report_schedule", "Report schedule"),
                   ("time", "health_report_time", "Report time"),
                   ("select", "health_report_weekly_day", "Report weekly day", weekly),
                   ("switch", "health_back_to_normal", "Back to normal"), ("select", "health_reminders", "Reminders"),
                   ("select", "health_reminders_day", "Reminders day", rem_weekly)),
        ),
        _grid(_md(right_now), _md(_next_emails(problems, b.eid("select", "health_reminders")))),
    ]
    if picks:
        sections.append(_grid(
            _title("Pick list", "mdi:format-list-checks",
                   "Only the integrations switched on here are watched (Watch mode *Pick list*)."),
            {"type": "entities", "entities": [
                {"entity": e.entity_id, "name": (e.name or e.original_name or "").removeprefix("Health – ")}
                for e in picks]},
        ))
    return _view("Email & Health", "email-health", sections, 3, subview=True)


# --------------------------------------------------------------- System
def _system(b: _B, live: bool) -> dict:
    dash: list[dict] = [
        _title("Dashboard", "mdi:wrench-clock", "Admins only. Turning this off removes the dashboard from the sidebar."),
        b.card(("switch", "dashboard", "Show in sidebar")),
    ]
    if live:  # a fresh one-hour link each time the page is opened
        link = export_link(b.mgr, EXPORT_URL)
        dash.append(_md(
            f'<a href="{link}" target="_blank" download="{EXPORT_URL}.yaml">'
            '<ha-icon icon="mdi:file-download-outline"></ha-icon> Download this dashboard as YAML</a>\n\n'
            f"A copy for a test dashboard with the URL *{EXPORT_URL}* (other URLs: gear → Configure → Dashboard "
            "YAML). The link works for an hour; if it opens as text, right-click it → **Save link as**."
        ))
    return _view("System", "system", [
        _grid(
            _title("Runs", "mdi:play-speed",
                   "After each update it waits **Health wait time** and checks nothing broke before going on. A run "
                   "interrupted by a restart picks up again, up to **Maximum resume attempts**."),
            b.card(("switch", "runs_health_check", "Health check after each update"),
                   ("number", "runs_health_wait", "Health wait time"),
                   ("number", "runs_max_resumes", "Maximum resume attempts"),
                   ("binary_sensor", "on_battery", "On UPS battery")),
            _title("Notifications on this box", "mdi:bell"),
            b.card(("switch", "notifications_progress", "Progress"),
                   ("switch", "notifications_keep_summary", "Keep summary"),
                   ("switch", "notifications_watchdogs", "Watchdogs")),
        ),
        _grid(
            *dash,
            _title("Settings only in the gear", "mdi:cog",
                   "Email server and login, notify service, exclude list, health-check entities, UPS, internet check, "
                   "modules and adding watchdogs: Settings → Devices & services → HA Auto Maintenance → Configure."),
            {"type": "button", "name": "Open HA Auto Maintenance", "icon": "mdi:open-in-app",
             "tap_action": {"action": "navigate",
                            "navigation_path": "/config/integrations/integration/ha_auto_maintenance"}},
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
    body = yaml.dump(build(mgr, url, live=False), Dumper=_Dumper, sort_keys=False, allow_unicode=True, width=1000)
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
    for tok, (u, exp) in links.items():  # 0.3.6: reuse a link with most of its hour left
        if u == url and exp - now > EXPORT_TTL - 300:
            return f"{EXPORT_PATH}?token={tok}"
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
