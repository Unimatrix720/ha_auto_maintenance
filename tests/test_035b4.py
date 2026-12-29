"""0.3.5b4: order for add-ons / Marketplace, next emails, restart, layout."""
from datetime import timedelta

from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.template import Template
from homeassistant.util import dt as dt_util

from custom_components.ha_auto_maintenance.dashboard import build
from tests.conftest import _add_device_update, _add_update, _opts, _setup
from tests.test_035b2 import EMAIL, _box, _cards


async def test_pending_has_order_for_addons_and_marketplace_in_run_order(hass: HomeAssistant) -> None:
    _add_update(hass, "update.mosquitto_update", "hassio", "core_mosquitto_version_latest", name="Mosquitto")
    _add_update(hass, "update.card_update", "marketplace", "card1", name="Card")
    await _add_device_update(hass, "update.bee", "fakebee", "b1", device_ident="b1", name="Bee")
    entry = await _setup(hass, _opts(other_addon_order=1, other_marketplace_order=3, other_int_order={"fakebee": 2}))
    pre = entry.runtime_data.updaters["other"].preview()
    assert [(p["type"], p["order"]) for p in pre] == [("Add-ons", 1), ("fakebee", 2), ("Marketplace", 3)]
    attrs = hass.states.get("sensor.auto_maintenance_other_updates_pending_updates").attributes["preview"]
    assert [p["order"] for p in attrs] == [1, 2, 3]


def _problem(health, eid="x1", reported=False, since="2026-12-20T10:00:00+00:00", title="Bee hub"):
    health.data["problems"][eid] = {"domain": "fakebee", "title": title, "state": "setup_retry", "reason": "",
                                 "since": since, "reported": reported}


async def test_next_emails_daily_then_weekly(hass: HomeAssistant) -> None:
    entry = await _box(hass)
    mgr = entry.runtime_data
    hass.config_entries.async_update_entry(entry, options={**entry.options, "email_enabled": True, "health_reminders": "weekly",
                                                           "health_reminder_day": "mon", "health_schedule": "daily"})
    await hass.async_block_till_done()
    _problem(mgr.health, "x1", reported=False, title="New one")
    _problem(mgr.health, "x2", reported=True, title="Old one")
    nxt = mgr.health.next_emails()
    assert [p["name"] for p in nxt["report"]["new"]] == ["New one"] and nxt["report"]["still"] == []
    assert nxt["report"]["sends"] and nxt["report"]["schedule"] == "Daily"
    rem = nxt["reminder"]
    assert {p["name"] for p in rem["still"]} == {"New one", "Old one"} and rem["with_report"]
    assert dt_util.parse_datetime(rem["at"]).weekday() == 0
    # the dashboard card renders it
    cfg = build(mgr)
    eh = next(v for v in cfg["views"] if v["path"] == "email-health")
    mgr.async_notify_entities()
    await hass.async_block_till_done()
    card = next(c for c in _cards(eh) if c.get("type") == "markdown" and "Next Emails" in c["content"])
    out = Template(card["content"], hass).async_render(parse_result=False)
    assert "New problems (1)" in out and "**New one**" in out and "Next weekly reminder" in out
    assert "sent with that day's report" in out


async def test_next_emails_reminders_off(hass: HomeAssistant) -> None:
    entry = await _box(hass)
    hass.config_entries.async_update_entry(entry, options={**entry.options, "health_reminders": "off"})
    await hass.async_block_till_done()
    assert entry.runtime_data.health.next_emails()["reminder"] is None
    cfg = build(entry.runtime_data)
    card = next(c for c in _cards(cfg) if c.get("type") == "markdown" and "Next Emails" in c.get("content", ""))
    out = Template(card["content"], hass).async_render(parse_result=False)
    assert "Off – Reminders is set to *Off*" in out and "nothing new, no email" in out


async def test_reported_problem_survives_restart(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    entry = await _setup(hass, _opts(**EMAIL, health_reminders="off"))
    health = entry.runtime_data.health
    _problem(health, "x1", reported=True)
    entry.runtime_data.store.save()
    await hass.async_block_till_done()
    freezer.tick(timedelta(seconds=5))
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    health = entry.runtime_data.health
    assert health.data["problems"]["x1"]["reported"] is True
    assert health.data["problems"]["x1"]["since"] == "2026-12-20T10:00:00+00:00"
    # still reported after the restart: the next daily report has nothing new to say
    assert health.build_report("Daily", report_slot=True) is None


async def test_layout_titles_actions_and_day_rows(hass: HomeAssistant) -> None:
    entry = await _box(hass)
    cfg = build(entry.runtime_data)
    cards = list(_cards(cfg))
    assert not [c for c in cards if c.get("type") == "heading"]
    assert not [c for c in cards if c.get("type") == "button" and c.get("tap_action", {}).get("action") == "perform-action"]
    acts = [c for c in cards if c.get("type") == "tile" and c.get("tap_action", {}).get("action") == "perform-action"]
    assert acts and all(c["tap_action"].get("confirmation") and c["icon_tap_action"].get("confirmation") for c in acts)
    titled = [c for c in cards if c.get("type") == "markdown" and c["content"].startswith("## <ha-icon")]
    assert titled and all("\n---\n" in c["content"] for c in titled)
    assert "Updates Coming" in str(cfg) and "What's next" not in str(cfg)
    eh = next(v for v in cfg["views"] if v["path"] == "email-health")
    rows = next(c for c in _cards(eh) if c.get("type") == "entities" and any(
        r.get("type") == "conditional" for r in c["entities"]))["entities"]
    cond = {r["row"]["name"]: r["conditions"][0]["state"] for r in rows if r.get("type") == "conditional"}
    assert cond == {"Report weekly day": "Weekly", "Reminders day": "Weekly"}
    assert not hass.states.get("button.ha_auto_maintenance_dashboard_get_yaml")


async def test_system_page_download_link(hass: HomeAssistant, hass_client_no_auth) -> None:
    from homeassistant.setup import async_setup_component

    assert await async_setup_component(hass, "http", {})
    entry = await _box(hass)
    system = next(v for v in build(entry.runtime_data)["views"] if v["path"] == "system")
    md = next(c["content"] for c in _cards(system) if c.get("type") == "markdown" and "Download this dashboard" in c["content"])
    link = md.split('href="')[1].split('"')[0]
    assert 'target="_blank"' in md and "download=" in md
    resp = await (await hass_client_no_auth()).get(link)
    assert resp.status == 200
    # the exported copy has no link (it would be stale)
    from custom_components.ha_auto_maintenance.dashboard import to_yaml

    assert "Download this dashboard" not in to_yaml(entry.runtime_data)


# ------------------------------------------------------------- 0.3.5b5
async def test_problems_table_with_emailed_and_watchdog(hass: HomeAssistant) -> None:
    entry = await _box(hass)  # LG integration watchdog on a "fakecloud" entry
    mgr = entry.runtime_data
    health = mgr.health
    lg = next(e for e in hass.config_entries.async_entries("fakecloud"))
    health.data["problems"][lg.entry_id] = {"domain": "fakecloud", "title": "LG", "state": "setup_retry", "reason": "",
                                         "since": "2026-12-20T10:00:00+00:00", "reported": False, "times": 2}
    health.data["repairs"]["r1"] = {"domain": "fakebee", "title": "Bee needs a look", "severity": "warning",
                                 "since": "2026-12-21T10:00:00+00:00", "reported": False}
    report = health.build_report("Daily", report_slot=True)
    assert report is not None
    rows = {r["item"]: r for r in health.table()}
    assert rows["LG"]["status"] == "Emailed" and rows["LG"]["emailed"] and rows["LG"]["times"] == 2
    assert rows["Bee needs a look"]["kind"] == "Repair" and rows["Bee needs a look"]["emailed"]
    mgr.async_notify_entities()
    await hass.async_block_till_done()
    card = next(c for c in _cards(build(mgr)) if c.get("type") == "markdown" and "Problems & Repairs" in c.get("content", ""))
    out = Template(card["content"], hass).async_render(parse_result=False)
    lg_line = next(ln for ln in out.splitlines() if ln.startswith("| LG"))
    assert "Problem" in lg_line and "2×" in lg_line and "Emailed" in lg_line and "LG – last reload never" in lg_line
    bee_line = next(ln for ln in out.splitlines() if ln.startswith("| Bee needs a look"))
    assert bee_line.rstrip().endswith("| – |")  # no watchdog for that integration


async def test_problems_table_empty_and_waiting(hass: HomeAssistant) -> None:
    entry = await _box(hass)
    mgr = entry.runtime_data
    card = next(c for c in _cards(build(mgr)) if c.get("type") == "markdown" and "Problems & Repairs" in c.get("content", ""))
    assert "No problems or repairs right now." in Template(card["content"], hass).async_render(parse_result=False)
    mgr.health.data["problems"]["x9"] = {"domain": "fakebee", "title": "Just now", "state": "setup_retry", "reason": "",
                                      "since": dt_util.utcnow().isoformat(), "reported": False}
    assert mgr.health.table()[0]["status"] == "Waiting"
