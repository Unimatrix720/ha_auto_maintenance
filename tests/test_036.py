"""0.3.6: the last clean-up before 0.4.0."""
from datetime import datetime
from unittest.mock import AsyncMock, patch
from zoneinfo import ZoneInfo

from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er, issue_registry as ir
from homeassistant.helpers.entity_registry import DeletedRegistryEntry
from homeassistant.helpers.template import Template
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.ha_auto_maintenance.const import DEFAULT_OPTIONS, DOMAIN
from custom_components.ha_auto_maintenance.dashboard import build
from tests.conftest import _add_device_update, _opts, _setup, _wd_sub
from tests.test_033 import _int_sub
from tests.test_035b2 import _box, _cards

OLD = "ih" + "n"


def _old_box(hass: HomeAssistant, hass_storage: dict):
    """A 0.3.5 box: old short-name keys, old entity IDs, one watchdog of each kind."""
    opts = {k.replace("health_", f"{OLD}_") if k.startswith("health_") and k not in ("health_check", "health_wait",
            "health_entities") else k: v for k, v in DEFAULT_OPTIONS.items()}
    opts[f"mod_{OLD}"] = opts.pop("mod_health")
    opts[f"{OLD}_watch"] = "pick"
    lg = MockConfigEntry(domain="fakecloud", title="LG")
    lg.add_to_hass(hass)
    wd_int = _int_sub(lg, name="LG", required_entity="binary_sensor.wan")
    wd_add = _wd_sub(escalate_hours=12)
    entry = MockConfigEntry(domain=DOMAIN, title="HA Auto Maintenance", data={}, options=opts, version=1,
                            minor_version=1, subentries_data=[wd_int.as_dict(), wd_add.as_dict()])
    entry.add_to_hass(hass)
    eid = entry.entry_id
    subs = {s.title: s.subentry_id for s in entry.subentries.values()}
    reg = er.async_get(hass)

    def make(domain, uid, obj):
        reg.async_get_or_create(domain, DOMAIN, f"{eid}_{uid}", config_entry=entry,
                                suggested_object_id=f"ha_auto_maintenance_{obj}")

    make("number", f"cfg_{OLD}_after", "health_alert_after")
    make("sensor", f"{OLD}_problems", "health_problems")
    make("switch", f"{OLD}_watch_fakebee", "health_fakebee")
    make("number", f"watchdog_{subs['LG']}_down_for", "watchdog_lg_reload_restart_down_for")
    make("switch", f"watchdog_{subs['Shop']}", "watchdog_shop")
    make("sensor", "status", "status")
    dreg = dr.async_get(hass)
    dreg.async_get_or_create(config_entry_id=eid, identifiers={(DOMAIN, f"{eid}_{OLD}")},
                             name="HA Auto Maintenance – Email & Health")
    reg.deleted_entities[("switch", DOMAIN, f"{eid}_{OLD}_watch_gone")] = DeletedRegistryEntry(
        entity_id="switch.ha_auto_maintenance_ihn_gone", unique_id=f"{eid}_{OLD}_watch_gone",
        platform=DOMAIN, config_entry_id=eid, config_subentry_id=None, id="x", orphaned_timestamp=None, aliases=set(),
        created_at=dt_util.utcnow(), modified_at=dt_util.utcnow(), area_id=None, categories={}, device_class=None,
        disabled_by=None, hidden_by=None, icon=None, labels=set(), name=None, options={},
    )
    hass_storage[DOMAIN] = {"version": 1, "minor_version": 1, "key": DOMAIN, "data": {
        OLD: {"problems": {"x1": {"domain": "fakebee", "title": "Old one", "state": "setup_retry", "reason": "",
                                  "since": "2026-12-20T10:00:00+00:00", "reported": True}},
              "repairs": {}, "recovered": [], "repairs_resolved": []},
        "watchdogs": {"deleted_sub": {"restarts": []}}, "switches": {"watchdog_deleted_sub": False},
    }}
    ir.async_create_issue(hass, DOMAIN, "watchdog_limit_deletedsub", is_fixable=False,
                          severity=ir.IssueSeverity.WARNING, translation_key="watchdog_limit")
    return entry


async def test_upgrade_from_035_is_clean(hass: HomeAssistant, hass_storage) -> None:
    await _add_device_update(hass, "update.bee", "fakebee", "b1", device_ident="b1")
    entry = _old_box(hass, hass_storage)
    eid = entry.entry_id
    assert await hass.config_entries.async_setup(eid)
    await hass.async_block_till_done()
    assert (entry.version, entry.minor_version) == (1, 2)
    assert not [k for k in entry.options if OLD in k]
    assert entry.options["health_watch"] == "pick" and "mod_health" in entry.options
    reg = er.async_get(hass)
    ents = er.async_entries_for_config_entry(reg, eid)
    assert not [e for e in ents if OLD in e.unique_id]
    assert not [e.entity_id for e in ents if ".ha_auto_maintenance_" in e.entity_id]
    ids = {e.entity_id for e in ents}
    assert {"number.auto_maintenance_email_health_alert_after", "sensor.auto_maintenance_email_health_problems",
            "switch.auto_maintenance_email_health_fakebee", "number.auto_maintenance_watchdog_lg_reload_down_for",
            "switch.auto_maintenance_watchdog_shop_watching", "sensor.auto_maintenance_status"} <= ids
    dev = dr.async_get(hass).async_get_device({(DOMAIN, f"{eid}_health")})
    assert dev is not None and dev.name == "Auto Maintenance Email & Health"
    assert not [k for k, d in reg.deleted_entities.items() if d.platform == DOMAIN]
    data = entry.runtime_data.store.data
    assert OLD not in data and "health" in data
    assert hass_storage[DOMAIN]["data"].get(OLD) is None or entry.runtime_data.store.data.get(OLD) is None
    assert "deleted_sub" not in data["watchdogs"] and "watchdog_deleted_sub" not in data["switches"]
    assert ir.async_get(hass).async_get_issue(DOMAIN, "watchdog_limit_deletedsub") is None
    subs = {s.title: dict(s.data) for s in entry.subentries.values()}
    assert "escalate_hours" not in subs["Shop"] and "required_entity" not in subs["LG"]
    assert entry.options["internet_entity"] == "binary_sensor.wan"
    # a second start changes nothing
    await hass.config_entries.async_reload(eid)
    await hass.async_block_till_done()
    assert {e.entity_id for e in er.async_entries_for_config_entry(reg, eid)} == ids


async def test_renamed_watchdog_moves_its_ids(hass: HomeAssistant) -> None:
    entry = await _setup(hass, _opts(), subentries=[_wd_sub()])
    sub = next(iter(entry.subentries.values()))
    hass.config_entries.async_update_subentry(entry, sub, title="Garage", data={**sub.data, "name": "Garage"})
    await hass.async_block_till_done()
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    ids = {e.entity_id for e in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)}
    assert "switch.auto_maintenance_watchdog_garage_watching" in ids
    assert not [i for i in ids if "_watchdog_shop_" in i]


async def test_duplicate_watchdog_name_refused(hass: HomeAssistant) -> None:
    entry = await _setup(hass, _opts(), subentries=[_wd_sub()])
    flow = await hass.config_entries.subentries.async_init((entry.entry_id, "watchdog"), context={"source": "user"})
    flow = await hass.config_entries.subentries.async_configure(flow["flow_id"], {"next_step_id": "addon"})
    res = await hass.config_entries.subentries.async_configure(flow["flow_id"], {
        "name": "shop", "entity_id": "binary_sensor.x", "bad_states": ["off"], "addon": "a1"})
    assert res["errors"] == {"name": "name_taken"}


async def test_failed_send_keeps_it_for_next_time(hass: HomeAssistant) -> None:
    entry = await _box(hass)
    ihn = entry.runtime_data.health
    ihn.data["problems"]["x1"] = {"domain": "fakebee", "title": "Bee", "state": "setup_retry", "reason": "",
                                  "since": "2026-12-20T10:00:00+00:00", "reported": False}
    no_poll = patch.object(ihn, "poll", lambda *a, **k: None)
    with no_poll, patch.object(entry.runtime_data.notifier, "async_send", AsyncMock(return_value=False)), \
            patch.object(type(entry.runtime_data.notifier), "configured", property(lambda s: True)):
        assert await ihn.async_report("Daily") is False
    assert ihn.data["problems"]["x1"]["reported"] is False and "emailed" not in ihn.data["problems"]["x1"]
    with patch.object(ihn, "poll", lambda *a, **k: None), \
            patch.object(entry.runtime_data.notifier, "async_send", AsyncMock(return_value=True)), \
            patch.object(type(entry.runtime_data.notifier), "configured", property(lambda s: True)):
        assert await ihn.async_report("Daily") is True
    assert ihn.data["problems"]["x1"]["reported"] is True and ihn.data["problems"]["x1"]["emailed"]


async def test_big_attributes_not_recorded(hass: HomeAssistant) -> None:
    from custom_components.ha_auto_maintenance.sensor import HealthProblemsSensor, PendingSensor

    assert {"table", "next_report", "next_reminder", "repairs"} <= HealthProblemsSensor._unrecorded_attributes
    assert "preview" in PendingSensor._unrecorded_attributes


async def test_failing_repair_clears_when_item_no_longer_pending(hass: HomeAssistant) -> None:
    entry = await _setup(hass)
    entry.runtime_data.store.data["fail_streak"] = {"update.gone": {"count": 3, "month": "2026-11"}}
    ir.async_create_issue(hass, DOMAIN, "item_failing_update_gone", is_fixable=False, is_persistent=True,
                          severity=ir.IssueSeverity.WARNING, translation_key="item_failing")
    entry.runtime_data.updaters["other"].sweep_failures()
    assert ir.async_get(hass).async_get_issue(DOMAIN, "item_failing_update_gone") is None
    assert "update.gone" not in entry.runtime_data.store.data["fail_streak"]


async def test_report_time_in_the_skipped_dst_hour_still_sends(hass: HomeAssistant) -> None:
    await hass.config.async_set_time_zone("America/Denver")
    entry = await _setup(hass, _opts(health_time="02:30:00"))
    h = entry.runtime_data.health
    tz = ZoneInfo("America/Denver")
    spring = datetime(2027, 3, 14, 3, 30, tzinfo=tz)  # 02:30 doesn't exist that day
    assert h.slots(dt_util.as_utc(spring))[0] is True
    normal = datetime(2027, 3, 15, 3, 30, tzinfo=tz)
    assert h.slots(dt_util.as_utc(normal))[0] is False


async def test_tables_safe_with_pipes_and_missing_entities(hass: HomeAssistant) -> None:
    entry = await _box(hass)
    mgr = entry.runtime_data
    mgr.health.data["repairs"]["r1"] = {"domain": "fakebee", "title": "A | B", "severity": None,
                                        "since": "2026-12-21T10:00:00+00:00", "reported": False}
    mgr.async_notify_entities()
    await hass.async_block_till_done()
    er.async_get(hass).async_update_entity("sensor.auto_maintenance_watchdog_lg_status",
                                           disabled_by=er.RegistryEntryDisabler.USER)
    cfg = build(mgr)
    assert "null" not in str([c.get("content") for c in _cards(cfg) if c.get("type") == "markdown"])
    card = next(c for c in _cards(cfg) if c.get("type") == "markdown" and "Problems & Repairs" in c.get("content", ""))
    out = Template(card["content"], hass).async_render(parse_result=False)
    row = next(ln for ln in out.splitlines() if ln.startswith("| A"))
    assert row.startswith("| A \\| B |")


async def test_setting_change_does_not_reload_open_dashboards(hass: HomeAssistant) -> None:
    from homeassistant.setup import async_setup_component

    assert await async_setup_component(hass, "lovelace", {})
    await _setup(hass)
    events = []
    hass.bus.async_listen("lovelace_updated", lambda e: events.append(e))
    for state in ("off", "on", "off"):
        await hass.services.async_call("switch", f"turn_{state}",
                                       {"entity_id": "switch.auto_maintenance_notifications_progress"}, blocking=True)
    await hass.async_block_till_done()
    assert events == []


def test_store_short_name_moves() -> None:
    from custom_components.ha_auto_maintenance.migrate import migrate_store

    data = {OLD: {"problems": {"x": {"title": "T"}}}}
    assert migrate_store(data) is True
    assert data == {"health": {"problems": {"x": {"title": "T"}}}} or data.get("health") == {"problems": {"x": {"title": "T"}}}
    assert OLD not in data


async def test_running_now_card(hass: HomeAssistant) -> None:
    entry = await _box(hass)
    cfg = build(entry.runtime_data)
    ov = cfg["views"][0]
    run = ov["sections"][3]
    assert run["cards"][0]["content"].startswith("## <ha-icon icon=\"mdi:progress-wrench\"></ha-icon>  Running Now")
    card = run["cards"][1]
    assert card["grid_options"] == {"columns": 12, "rows": 4}
    hass.states.async_set("sensor.auto_maintenance_watchdog_shop_status", "OK")
    out = Template(card["content"], hass).async_render(parse_result=False)
    assert "Nothing running right now." in out
    s = "sensor.auto_maintenance_other_updates_status"
    hass.states.async_set(s, "Updating", {"now": {"Add-ons": "Demo add-on 1.0.0 → 1.0.1"}, "last_run_state": "running",
                                          "last_run_started": "2026-12-29T19:40:00+00:00",
                                          "last_run_items": {"Panel Assistant": "installed", "Bad": "failed"}})
    hass.states.async_set("sensor.auto_maintenance_watchdog_lg_status", "Restarting")
    out = Template(card["content"], hass).async_render(parse_result=False)
    assert "**Other Updates** – Updating" in out and "2 done (1 failed)" in out and "- Add-ons: Demo add-on" in out
    assert "- LG: Restarting" in out and "Nothing running" not in out


async def test_run_all_runs_os_then_other(hass: HomeAssistant) -> None:
    entry = await _setup(hass)
    mgr = entry.runtime_data
    os_upd, other = mgr.updaters["os"], mgr.updaters["other"]
    order = []

    async def fake_run(self, resumed=False):
        if self.kind == "other":
            await self._wait_for_partner(self.run)
        order.append(self.kind)

    with patch("custom_components.ha_auto_maintenance.updates.Updater._run", fake_run):
        await hass.services.async_call("button", "press", {"entity_id": "button.auto_maintenance_run_all_now"},
                                       blocking=True)
        assert os_upd.run["kind"] == "manual" and other.run["kind"] == "manual"
        await hass.async_block_till_done()
    assert order[0] == "os"
    cards = list(_cards(build(mgr, live=False)["views"][0]))
    tile = next(c for c in cards if c.get("name") == "Run all")
    assert tile["tap_action"]["confirmation"]["text"].startswith("Run OS Updates now, then Other Updates?")
    acts = [c["name"] for c in cards if c.get("type") == "tile" and c.get("tap_action", {}).get("action") == "perform-action"]
    assert acts[:2] == ["Run all", "Run all – ignore ages"] and len(acts) == 8  # 4 rows of 2
    assert "ignore_age" not in os_upd.run


async def test_run_all_ignoring_release_ages(hass: HomeAssistant) -> None:
    await _add_device_update(hass, "update.bee", "fakebee", "b1", device_ident="b1", name="Bee")
    entry = await _setup(hass, _opts(other_int_age={"fakebee": 30}))
    other = entry.runtime_data.updaters["other"]
    assert other.preview()[0]["plan"].startswith("waiting")  # 30-day release age: not yet
    with patch("custom_components.ha_auto_maintenance.updates.Updater._run", AsyncMock()):
        await hass.services.async_call("button", "press",
                                       {"entity_id": "button.auto_maintenance_run_all_now_ignore_release_ages"},
                                       blocking=True)
    assert other.run["ignore_age"] is True and entry.runtime_data.updaters["os"].run["ignore_age"] is True
    # the run's own list: the young release is in, not "too new"
    todo = [i["entity_id"] for lane in {i["lane"] for i in other._items()} for i in other._todo(other.run, lane)]
    assert todo == ["update.bee"] and other.run["results"] == {}


async def test_run_updates_action_release_ages(hass: HomeAssistant) -> None:
    entry = await _setup(hass)
    with patch("custom_components.ha_auto_maintenance.updates.Updater._run", AsyncMock()):
        await hass.services.async_call(DOMAIN, "run_updates", {"include": "apps", "release_ages": "ignore"}, blocking=True)
    assert entry.runtime_data.updaters["other"].run["ignore_age"] is True
