"""0.3.5b2: built-in dashboard, pickers, new-install defaults, 0.1.x entity IDs."""
import re

from homeassistant.components.frontend import DATA_PANELS
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.template import Template
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.ha_auto_maintenance.const import DEFAULT_OPTIONS, DOMAIN
from custom_components.ha_auto_maintenance.dashboard import URL, build
from tests.conftest import _add_device_update, _opts, _setup, _wd_sub
from tests.test_033 import _int_sub

EMAIL = {"smtp_host": "smtp.example.com", "email_to": "a@example.com", "mod_health": True}


async def _lovelace(hass):
    assert await async_setup_component(hass, "lovelace", {})


def _cards(node):
    if isinstance(node, dict):
        if "type" in node:
            yield node
        for v in node.values():
            yield from _cards(v)
    elif isinstance(node, list):
        for v in node:
            yield from _cards(v)


async def _box(hass):
    """Box with two integrations, one add-on and one integration watchdog."""
    await _lovelace(hass)
    hass.states.async_set("binary_sensor.z2m_bridge", "on")
    await _add_device_update(hass, "update.bee_1", "fakebee", "bee1", device_ident="bee1")
    await _add_device_update(hass, "update.plug_1", "fakeplug", "plug1", device_ident="plug1")
    lg = MockConfigEntry(domain="fakecloud", title="LG")
    lg.add_to_hass(hass)
    wd_int = _int_sub(lg)
    return await _setup(hass, _opts(**EMAIL, health_watch="pick"), subentries=[_wd_sub(), wd_int])


async def test_dashboard_in_sidebar_admin_only(hass: HomeAssistant) -> None:
    await _box(hass)
    panel = hass.data[DATA_PANELS][URL]
    assert panel.require_admin and panel.sidebar_icon == "mdi:wrench-clock"
    assert panel.sidebar_title == "Auto Maintenance"


async def test_dashboard_every_entity_exists_and_tables_render(hass: HomeAssistant) -> None:
    entry = await _box(hass)
    cfg = build(entry.runtime_data)
    paths = [v["path"] for v in cfg["views"]]
    assert paths == ["overview", "os", "other", "reboot", "watchdogs", "email-health", "system"]
    text = str(cfg)
    ids = set(re.findall(r"[a-z_]+\.auto_maintenance_[a-z0-9_]+", text))
    assert ids and not [i for i in ids if hass.states.get(i) is None]
    for card in _cards(cfg):
        if card.get("type") == "markdown" and "{" in card["content"]:
            out = Template(card["content"], hass).async_render(parse_result=False)
            assert "Error" not in out
    other = next(v for v in cfg["views"] if v["path"] == "other")
    table = Template(other["sections"][2]["cards"][-1]["content"], hass).async_render(parse_result=False)
    lines = [ln for ln in table.splitlines() if ln.startswith("| ") and "Integration" not in ln]
    assert [ln.split("|")[1].strip() for ln in lines][0] == "Add-ons"  # order 1 first
    assert any("Fakebee" in ln or "fakebee" in ln.lower() for ln in lines)
    glance = Template(cfg["views"][0]["sections"][3]["cards"][0]["content"], hass).async_render(parse_result=False)
    assert "| OS Updates | On | Day 26, 01:00–03:00 | Core (backup first) + OS | 0 d |" in glance


async def test_picker_drives_conditional_cards(hass: HomeAssistant) -> None:
    entry = await _box(hass)
    pick = "select.auto_maintenance_other_updates_dashboard_edit"
    opts = hass.states.get(pick).attributes["options"]
    assert opts[0] == "Add-ons" and "Marketplace" in opts and len(opts) == 4
    await hass.services.async_call("select", "select_option", {"entity_id": pick, "option": "Marketplace"}, blocking=True)
    assert hass.states.get(pick).state == "Marketplace"
    other = next(v for v in build(entry.runtime_data)["views"] if v["path"] == "other")
    conds = [c for c in other["sections"][1]["cards"] if c["type"] == "conditional"]
    assert {c["conditions"][0]["state"] for c in conds} == set(opts)
    wd_pick = hass.states.get("select.auto_maintenance_utilities_watchdogs_dashboard_edit")
    assert wd_pick.attributes["options"] == ["LG", "Shop"]
    wd_view = next(v for v in build(entry.runtime_data)["views"] if v["path"] == "watchdogs")
    lg = next(c for c in wd_view["sections"][1]["cards"]
              if c["type"] == "conditional" and c["conditions"][0]["state"] == "LG")
    names = [r["name"] for r in lg["card"]["entities"]]
    assert names[:2] == ["Watching", "Status"] and any(n.startswith("Reload") for n in names), names


async def test_dashboard_switch_removes_and_restores(hass: HomeAssistant) -> None:
    await _box(hass)
    sw = "switch.auto_maintenance_dashboard_show_in_sidebar"
    await hass.services.async_call("switch", "turn_off", {"entity_id": sw}, blocking=True)
    await hass.async_block_till_done()
    assert URL not in hass.data[DATA_PANELS]
    await hass.services.async_call("switch", "turn_on", {"entity_id": sw}, blocking=True)
    await hass.async_block_till_done()
    assert URL in hass.data[DATA_PANELS]


async def test_no_lovelace_no_crash(hass: HomeAssistant) -> None:
    await _setup(hass, _opts())  # dashboards not loaded: integration still sets up
    assert hass.states.get("switch.auto_maintenance_dashboard_show_in_sidebar").state == "on"


async def test_new_install_defaults(hass: HomeAssistant) -> None:
    entry = await _setup(hass, dict(DEFAULT_OPTIONS))
    o = entry.runtime_data.options
    assert (o["os_age"], o["other_addon_age"], o["other_marketplace_age"], o["other_int_age_default"]) == (1, 1, 1, 1)
    assert o["other_anytime_days"] == 7


async def test_existing_box_keeps_age_0_and_anytime_5(hass: HomeAssistant) -> None:
    old = {k: v for k, v in DEFAULT_OPTIONS.items()
           if k not in ("os_age", "other_addon_age", "other_marketplace_age", "other_int_age_default",
                        "other_anytime_days")}
    old["defaults_version"] = 6
    entry = await _setup(hass, old)
    o = entry.options
    assert (o["os_age"], o["other_addon_age"], o["other_marketplace_age"], o["other_int_age_default"]) == (0, 0, 0, 0)
    assert o["other_anytime_days"] == 5 and o["defaults_version"] == 7


async def test_01x_health_ids_move(hass: HomeAssistant) -> None:
    entry = MockConfigEntry(domain=DOMAIN, title="HA Auto Maintenance", data={}, options=_opts())
    entry.add_to_hass(hass)
    reg = er.async_get(hass)
    reg.async_get_or_create("switch", DOMAIN, f"{entry.entry_id}_cfg_health_check",
                            suggested_object_id="ha_auto_maintenance_update_health_check", config_entry=entry)
    reg.async_get_or_create("number", DOMAIN, f"{entry.entry_id}_cfg_health_wait",
                            suggested_object_id="ha_auto_maintenance_update_health_wait", config_entry=entry)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get("switch.auto_maintenance_runs_health_check_after_each_update")
    assert hass.states.get("number.auto_maintenance_runs_health_wait_time")
    assert reg.async_get("switch.ha_auto_maintenance_update_health_check") is None
