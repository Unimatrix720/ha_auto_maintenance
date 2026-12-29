"""0.3.3: integration watchdogs – reload an integration whose entities have gone unavailable."""

from __future__ import annotations

from datetime import timedelta
from types import MappingProxyType
from unittest.mock import AsyncMock, patch

from homeassistant.config_entries import ConfigEntryState, ConfigSubentry
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er, issue_registry as ir
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

from custom_components.ha_auto_maintenance.const import DOMAIN

from .conftest import _opts, _setup

ENTS = ("sensor.washer_state", "sensor.dryer_state", "sensor.dishwasher_state")


def _cloud(hass: HomeAssistant, state=ConfigEntryState.LOADED) -> MockConfigEntry:
    cloud = MockConfigEntry(domain="fakecloud", title="LG ThinQ")
    cloud.add_to_hass(hass)
    cloud.mock_state(hass, state)
    reg = er.async_get(hass)
    for eid in ENTS:
        reg.async_get_or_create("sensor", "fakecloud", eid, suggested_object_id=eid.split(".")[1], config_entry=cloud)
        hass.states.async_set(eid, "idle")
    return cloud


def _int_sub(cloud: MockConfigEntry, name="LG", **kw) -> ConfigSubentry:
    data = {"kind": "integration", "name": name, "config_entry": cloud.entry_id, **kw}
    return ConfigSubentry(data=MappingProxyType(data), subentry_type="watchdog", title=name, unique_id=None)


def _all(hass: HomeAssistant, state: str, ents=ENTS) -> None:
    for eid in ents:
        hass.states.async_set(eid, state)


async def _tick(hass: HomeAssistant, freezer, minutes: float) -> None:
    freezer.tick(timedelta(minutes=minutes))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()


def _wd(entry):
    return next(iter(entry.runtime_data.watchdogs.values()))


async def test_reloads_when_all_entities_unavailable(hass: HomeAssistant, freezer) -> None:
    cloud = _cloud(hass)
    entry = await _setup(hass, subentries=[_int_sub(cloud)])
    wd = _wd(entry)
    assert wd.kind == "integration" and set(wd.watched) == set(ENTS)
    with patch.object(hass.config_entries, "async_reload", new=AsyncMock()) as reload:
        # one appliance switched off is normal – not down with "all"
        _all(hass, "unavailable", ENTS[:1])
        await _tick(hass, freezer, 31)
        reload.assert_not_awaited()
        assert wd.status == "OK"
        # everything unavailable while the integration still looks loaded
        _all(hass, "unavailable")
        await hass.async_block_till_done()
        assert wd.status == "Down"
        await _tick(hass, freezer, 29)
        reload.assert_not_awaited()  # 30 min default
        await _tick(hass, freezer, 2)
        reload.assert_awaited_once_with(cloud.entry_id)
    assert wd.status == "Cooling down"
    assert hass.states.get("sensor.auto_maintenance_watchdog_lg_reloads_today").state == "1"
    assert hass.states.get("number.auto_maintenance_watchdog_lg_reload_maximum_within").state == "6.0"
    _all(hass, "idle")
    await hass.async_block_till_done()
    assert wd.status == "OK"


async def test_any_mode_and_picked_entities(hass: HomeAssistant, freezer) -> None:
    cloud = _cloud(hass)
    entry = await _setup(hass, subentries=[_int_sub(cloud, down_mode="any", entities=[ENTS[0]])])
    wd = _wd(entry)
    assert wd.watched == [ENTS[0]]
    with patch.object(hass.config_entries, "async_reload", new=AsyncMock()) as reload:
        _all(hass, "unavailable", ENTS[1:])  # not watched
        await _tick(hass, freezer, 31)
        reload.assert_not_awaited()
        _all(hass, "unavailable", ENTS[:1])
        await hass.async_block_till_done()
        await _tick(hass, freezer, 31)
        reload.assert_awaited_once()


async def test_required_entity_holds_off(hass: HomeAssistant, freezer) -> None:
    cloud = _cloud(hass)
    hass.states.async_set("binary_sensor.internet", "off")
    entry = await _setup(hass, subentries=[_int_sub(cloud, required_entity="binary_sensor.internet")])
    wd = _wd(entry)
    with patch.object(hass.config_entries, "async_reload", new=AsyncMock()) as reload:
        _all(hass, "unavailable")
        await hass.async_block_till_done()
        await _tick(hass, freezer, 31)
        reload.assert_not_awaited()
        assert wd.status == "Waiting (internet down)"
        # a broken check (unavailable) doesn't block reloads
        hass.states.async_set("binary_sensor.internet", "unavailable")
        await _tick(hass, freezer, 2)
        reload.assert_awaited_once()


async def test_leaves_alone_an_integration_ha_is_retrying(hass: HomeAssistant, freezer) -> None:
    cloud = _cloud(hass, ConfigEntryState.SETUP_RETRY)
    entry = await _setup(hass, subentries=[_int_sub(cloud)])
    wd = _wd(entry)
    with patch.object(hass.config_entries, "async_reload", new=AsyncMock()) as reload:
        _all(hass, "unavailable")
        await hass.async_block_till_done()
        await _tick(hass, freezer, 31)
        reload.assert_not_awaited()
    assert wd.status == "Waiting (Home Assistant is retrying it)"


async def test_holds_off_while_updates_install(hass: HomeAssistant, freezer) -> None:
    cloud = _cloud(hass)
    entry = await _setup(hass, subentries=[_int_sub(cloud)])
    wd = _wd(entry)
    with patch.object(hass.config_entries, "async_reload", new=AsyncMock()) as reload, \
         patch.object(entry.runtime_data, "busy", return_value=True):
        _all(hass, "unavailable")
        await hass.async_block_till_done()
        await _tick(hass, freezer, 31)
        reload.assert_not_awaited()
    assert wd.status == "Waiting (updates installing)"


async def test_gives_up_after_limit_and_clears(hass: HomeAssistant, freezer) -> None:
    cloud = _cloud(hass)
    entry = await _setup(hass, subentries=[_int_sub(cloud)])
    wd = _wd(entry)
    issue_id = f"watchdog_integration_limit_{wd.subentry_id}"
    with patch.object(hass.config_entries, "async_reload", new=AsyncMock()) as reload, \
         patch.object(entry.runtime_data, "alert_problem") as alert:
        _all(hass, "unavailable")
        await hass.async_block_till_done()
        await _tick(hass, freezer, 31)  # reload 1
        await _tick(hass, freezer, 16)  # reload 2
        await _tick(hass, freezer, 16)  # reload 3
        assert reload.await_count == 3
        await _tick(hass, freezer, 16)
        assert reload.await_count == 3  # 3 in 6 h – stops
        assert wd.status == "Gave up"
        assert ir.async_get(hass).async_get_issue(DOMAIN, issue_id) is not None
        alert.assert_called_once()
    _all(hass, "idle")
    await hass.async_block_till_done()
    assert wd.status == "OK"
    assert ir.async_get(hass).async_get_issue(DOMAIN, issue_id) is None


async def test_not_in_update_health_checks(hass: HomeAssistant) -> None:
    cloud = _cloud(hass)
    entry = await _setup(hass, subentries=[_int_sub(cloud)])
    _all(hass, "unavailable")
    assert entry.runtime_data.health_entities() == []
    assert entry.runtime_data.unhealthy_entities() == []


async def test_add_integration_watchdog_flow(hass: HomeAssistant) -> None:
    cloud = _cloud(hass)
    entry = await _setup(hass)
    result = await hass.config_entries.subentries.async_init((entry.entry_id, "watchdog"), context={"source": "user"})
    assert result["type"] is FlowResultType.MENU
    assert result["menu_options"] == ["addon", "integration"]
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], {"next_step_id": "integration"})
    field = next(v for k, v in result["data_schema"].schema.items() if str(k) == "config_entry")
    assert {o["value"] for o in field.config["options"]} == {cloud.entry_id}  # not this integration itself
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        {"name": "LG", "config_entry": cloud.entry_id, "down_mode": "all",
         "down_for": 30, "cooldown": 15, "max_per_hour": 3, "window_hours": 6},
    )
    # step 2 lists only that integration's entities
    assert result["step_id"] == "integration_entities"
    field = next(v for k, v in result["data_schema"].schema.items() if str(k) == "entities")
    assert set(field.config["include_entities"]) == set(ENTS)
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    sub = next(iter(entry.subentries.values()))
    assert sub.data["kind"] == "integration" and "required_entity" not in sub.data
    assert hass.states.get("sensor.auto_maintenance_watchdog_lg_status").state == "OK"
    assert hass.states.get("switch.auto_maintenance_watchdog_lg_restart_reboot_host_if_they_keep_failing") is None
    # reconfigure shows the integration form
    result = await entry.start_subentry_reconfigure_flow(hass, sub.subentry_id)
    assert result["step_id"] == "reconfigure_integration"
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {"name": "LG", "config_entry": cloud.entry_id, "down_mode": "all"}
    )
    assert result["step_id"] == "reconfigure_entities"
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], {"entities": [ENTS[0]]})
    assert result["type"] is FlowResultType.ABORT and result["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()
    sub = next(iter(entry.subentries.values()))
    assert sub.data["entities"] == [ENTS[0]] and sub.data["down_for"] == 30


# ================================================================ 0.3.3b2
from custom_components.ha_auto_maintenance import repairs as rep, self_update  # noqa: E402

PING = "binary_sensor.1_1_1_1"


def _ping(hass: HomeAssistant, state="on") -> None:
    er.async_get(hass).async_get_or_create("binary_sensor", "ping", "1.1.1.1", suggested_object_id="1_1_1_1")
    hass.states.async_set(PING, state)


def _issue(hass, issue_id):
    return ir.async_get(hass).async_get_issue(DOMAIN, issue_id)


async def test_internet_check_repair_until_ping_exists(hass: HomeAssistant) -> None:
    cloud = _cloud(hass)
    entry = await _setup(hass, subentries=[_int_sub(cloud)])
    mgr = entry.runtime_data
    assert hass.states.get("switch.auto_maintenance_watchdog_lg_reload_only_while_the_internet_is_up").state == "on"
    issue = _issue(hass, "internet_check_missing")
    assert issue is not None and issue.is_fixable and issue.translation_placeholders == {"names": "LG"}
    _ping(hass)
    mgr._check_internet()
    assert mgr.internet_entity() == PING
    assert _issue(hass, "internet_check_missing") is None


async def test_no_repair_when_check_turned_off(hass: HomeAssistant) -> None:
    cloud = _cloud(hass)
    await _setup(hass, subentries=[_int_sub(cloud, internet_check=False)])
    assert _issue(hass, "internet_check_missing") is None


async def test_found_ping_holds_reloads_and_switch_off_ignores_it(hass: HomeAssistant, freezer) -> None:
    cloud = _cloud(hass)
    _ping(hass, "off")
    entry = await _setup(hass, subentries=[_int_sub(cloud)])
    wd = _wd(entry)
    with patch.object(hass.config_entries, "async_reload", new=AsyncMock()) as reload:
        _all(hass, "unavailable")
        await hass.async_block_till_done()
        await _tick(hass, freezer, 31)
        reload.assert_not_awaited()
        assert wd.status == "Waiting (internet down)"
        await hass.services.async_call(
            "switch", "turn_off", {"entity_id": "switch.auto_maintenance_watchdog_lg_reload_only_while_the_internet_is_up"},
            blocking=True,
        )
        assert wd.status == "Down"  # a settings change starts the count again
        await _tick(hass, freezer, 31)
        reload.assert_awaited_once()


async def test_gear_internet_entity_wins(hass: HomeAssistant) -> None:
    cloud = _cloud(hass)
    _ping(hass)
    hass.states.async_set("binary_sensor.wan", "on")
    entry = await _setup(hass, {**_opts(), "internet_entity": "binary_sensor.wan"}, subentries=[_int_sub(cloud)])
    assert entry.runtime_data.internet_entity() == "binary_sensor.wan"


async def test_internet_fix_sets_up_ping(hass: HomeAssistant) -> None:
    cloud = _cloud(hass)
    await _setup(hass, subentries=[_int_sub(cloud)])
    flow = rep.InternetCheckFix()
    flow.hass = hass
    flow.handler = DOMAIN
    flow.flow_id = "x"
    res = await flow.async_step_confirm()
    assert res["type"] is FlowResultType.FORM
    bad = {"type": FlowResultType.FORM, "errors": {"base": "invalid_ip_address"}}
    good = {"type": FlowResultType.CREATE_ENTRY}
    with patch.object(hass.config_entries.flow, "async_init", new=AsyncMock(side_effect=[bad, good])) as init:
        res = await flow.async_step_confirm({"host": "one.one"})
        assert res["errors"] == {"host": "invalid_ip"}
        _ping(hass)  # what Ping would create
        res = await flow.async_step_confirm({"host": " 1.1.1.1 "})
    assert res["type"] is FlowResultType.CREATE_ENTRY
    assert init.await_args.args == ("ping",) and init.await_args.kwargs["data"] == {"host": "1.1.1.1"}
    assert _issue(hass, "internet_check_missing") is None


# ---------------------------------------------------------------- Self Update automation
def _yaml(path):
    from homeassistant.util.yaml import load_yaml

    return load_yaml(str(path))


async def test_self_update_repair_create_and_update(hass: HomeAssistant, tmp_path, monkeypatch) -> None:
    path = tmp_path / "automations.yaml"
    path.write_text("- id: 'abc'\n  alias: Mine\n  triggers: []\n  actions: []\n")
    monkeypatch.setattr(self_update, "automations_path", lambda h: str(path))
    entry = await _setup(hass)
    mgr = entry.runtime_data
    await mgr.async_check_self_update_automation()
    assert _issue(hass, "self_update_missing").is_fixable
    # Fix creates it; the user's own automation stays
    flow = rep.SelfUpdateFix()
    flow.hass = hass
    assert (await flow.async_step_confirm())["type"] is FlowResultType.FORM
    res = await flow.async_step_confirm({})
    assert res["type"] is FlowResultType.CREATE_ENTRY
    items = _yaml(path)
    assert [a["id"] for a in items] == ["abc", "ha_auto_maintenance_self_update"]
    assert items[1]["description"].startswith("Version 1.1")
    assert mgr.self_update_status == "current"
    assert _issue(hass, "self_update_missing") is None
    # 0.3.6: a 1.0 copy uses the old entity IDs -> replaced in place by itself, no Repair
    text = path.read_text().replace("Version 1.1", "Version 1.0").replace(
        "sensor.auto_maintenance_status", "sensor.ha_auto_maintenance_status")
    path.write_text(text)
    await mgr.async_check_self_update_automation()
    items = _yaml(path)
    assert [a["id"] for a in items] == ["abc", "ha_auto_maintenance_self_update"]
    assert items[1]["description"].startswith("Version 1.1") and "sensor.auto_maintenance_status" in path.read_text()
    assert "binary_sensor.auto_maintenance_on_ups_battery" in path.read_text()
    assert _issue(hass, "self_update_outdated") is None


async def test_self_update_legacy_moves_to_ours(hass: HomeAssistant, tmp_path, monkeypatch) -> None:
    """0.3.6: the PlotAV installer's Self Update gets a Repair; Fix creates ours and turns the old one off."""
    path = tmp_path / "automations.yaml"
    path.write_text("- id: plotav_update_self_update\n  alias: PlotAV Update Self Update\n  triggers: []\n  actions: []\n")
    monkeypatch.setattr(self_update, "automations_path", lambda h: str(path))
    hass.states.async_set("automation.plotav_update_self_update", "on", {"id": "plotav_update_self_update"})
    off = []
    hass.services.async_register("automation", "turn_off", lambda call: off.append(call.data["entity_id"]))
    entry = await _setup(hass)
    await entry.runtime_data.async_check_self_update_automation()
    assert entry.runtime_data.self_update_status == "legacy"
    assert _issue(hass, "self_update_missing") is None
    assert _issue(hass, "self_update_legacy").is_fixable
    flow = rep.SelfUpdateFix()
    flow.hass = hass
    assert (await flow.async_step_confirm({}))["type"] is FlowResultType.CREATE_ENTRY
    assert [a["id"] for a in _yaml(path)] == ["plotav_update_self_update", "ha_auto_maintenance_self_update"]
    assert off == [["automation.plotav_update_self_update"]]
    assert _issue(hass, "self_update_legacy") is None


async def test_gear_self_update_step(hass: HomeAssistant, tmp_path, monkeypatch) -> None:
    path = tmp_path / "automations.yaml"
    monkeypatch.setattr(self_update, "automations_path", lambda h: str(path))
    entry = await _setup(hass)
    res = await hass.config_entries.options.async_init(entry.entry_id)
    res = await hass.config_entries.options.async_configure(res["flow_id"], {"next_step_id": "self_update"})
    assert res["step_id"] == "self_update"
    assert res["description_placeholders"]["status"] == "Not set up yet."
    res = await hass.config_entries.options.async_configure(res["flow_id"], {})
    assert res["type"] is FlowResultType.ABORT and res["reason"] == "self_update_written"
    assert _yaml(path)[0]["id"] == "ha_auto_maintenance_self_update"


async def test_bundled_automation_is_valid_and_aliased(hass: HomeAssistant) -> None:
    from homeassistant.components.automation.config import async_validate_config_item

    cfg = self_update._template()
    assert await async_validate_config_item(hass, "x", cfg) is not None

    def walk(node, path="actions"):
        if isinstance(node, list):
            for i, n in enumerate(node):
                walk(n, f"{path}[{i}]")
        elif isinstance(node, dict):
            if any(k in node for k in ("action", "choose", "if", "delay", "wait_template", "variables", "condition", "trigger")) \
               and path.count("[") and "value_template" not in path:
                assert "alias" in node, f"no alias at {path}"
            for k, v in node.items():
                if k in ("triggers", "conditions", "actions", "choose", "sequence", "then", "else"):
                    walk(v, f"{path}.{k}")

    walk(cfg["triggers"], "triggers")
    walk(cfg["actions"], "actions")


# ================================================================ 0.3.3b3
async def test_picker_only_integrations_and_searchable(hass: HomeAssistant) -> None:
    cloud = _cloud(hass)
    MockConfigEntry(domain="group", title="Downstairs lights").add_to_hass(hass)  # a helper
    MockConfigEntry(domain="template", title="Some template").add_to_hass(hass)  # a helper
    entry = await _setup(hass)
    result = await hass.config_entries.subentries.async_init((entry.entry_id, "watchdog"), context={"source": "user"})
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], {"next_step_id": "integration"})
    field = next(v for k, v in result["data_schema"].schema.items() if str(k) == "config_entry")
    assert field.config["custom_value"] is True  # type to search
    assert [o["value"] for o in field.config["options"]] == [cloud.entry_id]
    assert field.config["options"][0]["label"] == "LG ThinQ (fakecloud)"
    # something typed that isn't in the list
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        {"name": "LG", "config_entry": "thinq", "down_mode": "all",
         "down_for": 30, "cooldown": 15, "max_per_hour": 3, "window_hours": 6},
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"config_entry": "pick_integration"}


def _register_automation(hass):
    return er.async_get(hass).async_get_or_create(
        "automation", "automation", "ha_auto_maintenance_self_update",
        suggested_object_id="ha_auto_maintenance_self_update",
    )


async def test_maintenance_label_green_and_kept(hass: HomeAssistant, tmp_path, monkeypatch) -> None:
    from homeassistant.helpers import label_registry as lr

    path = tmp_path / "automations.yaml"
    monkeypatch.setattr(self_update, "automations_path", lambda h: str(path))
    entry = await _setup(hass)
    mgr = entry.runtime_data
    reg = er.async_get(hass)
    ent = _register_automation(hass)
    reg.async_update_entity(ent.entity_id, labels={"mine"})
    await mgr.async_write_self_update_automation()
    label = lr.async_get(hass).async_get_label_by_name("Maintenance")
    assert (label.color, label.icon) == ("green", "mdi:wrench")
    assert reg.async_get(ent.entity_id).labels == {"mine", label.label_id}  # others kept
    # removed by hand: the hourly check doesn't put it back
    reg.async_update_entity(ent.entity_id, labels={"mine"})
    await mgr.async_check_self_update_automation()
    assert reg.async_get(ent.entity_id).labels == {"mine"}


async def test_existing_label_reused_and_added_once_after_upgrade(hass: HomeAssistant, tmp_path, monkeypatch) -> None:
    from homeassistant.helpers import label_registry as lr

    path = tmp_path / "automations.yaml"
    monkeypatch.setattr(self_update, "automations_path", lambda h: str(path))
    await hass.async_add_executor_job(self_update._write_sync, str(path))  # made on 0.3.3b2
    existing = lr.async_get(hass).async_create("Maintenance", color="red")
    ent = _register_automation(hass)
    entry = await _setup(hass)
    await entry.runtime_data.async_check_self_update_automation()
    assert er.async_get(hass).async_get(ent.entity_id).labels == {existing.label_id}
    assert lr.async_get(hass).async_get_label(existing.label_id).color == "red"  # left as is
    assert len(lr.async_get(hass).async_list_labels()) == 1
    assert entry.runtime_data.store.data["self_update_labelled"] is True


# ================================================================ 0.3.3b4
async def test_box_from_032_keeps_its_orders(hass: HomeAssistant) -> None:
    """Set up on 0.3.2 (defaults_version 2): Marketplace stayed on the 0.3.2
    default, a Zigbee domain had no order saved – both keep 0.3.2's values."""
    from custom_components.ha_auto_maintenance.const import DEFAULT_OPTIONS

    old = {k: v for k, v in DEFAULT_OPTIONS.items() if k != "other_marketplace_order"}
    old.update(defaults_version=2, other_int_mode={"mqtt": "anytime", "esphome": "night"}, other_int_order={})
    entry = MockConfigEntry(domain=DOMAIN, title="HA Auto Maintenance", data={}, options=old)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    o = entry.options
    assert o["other_marketplace_order"] == 2
    assert o["other_int_order"] == {"mqtt": 3, "esphome": 1}
    assert o["defaults_version"] == 7


async def test_maintenance_category(hass: HomeAssistant, tmp_path, monkeypatch) -> None:
    from homeassistant.helpers import category_registry as cr

    path = tmp_path / "automations.yaml"
    monkeypatch.setattr(self_update, "automations_path", lambda h: str(path))
    entry = await _setup(hass)
    mgr = entry.runtime_data
    reg = er.async_get(hass)
    ent = _register_automation(hass)
    await mgr.async_write_self_update_automation()
    cats = list(cr.async_get(hass).async_list_categories(scope="automation"))
    assert [(c.name, c.icon) for c in cats] == [("Maintenance", "mdi:wrench")]
    assert reg.async_get(ent.entity_id).categories == {"automation": cats[0].category_id}
    # moved to the user's own category: left there, also on a later write
    mine = cr.async_get(hass).async_create(scope="automation", name="Mine")
    reg.async_update_entity(ent.entity_id, categories={"automation": mine.category_id})
    await mgr.async_write_self_update_automation()
    assert reg.async_get(ent.entity_id).categories == {"automation": mine.category_id}


async def test_category_reused_and_once_after_upgrade(hass: HomeAssistant, tmp_path, monkeypatch) -> None:
    from homeassistant.helpers import category_registry as cr

    path = tmp_path / "automations.yaml"
    monkeypatch.setattr(self_update, "automations_path", lambda h: str(path))
    await hass.async_add_executor_job(self_update._write_sync, str(path))  # made on b2 / b3
    existing = cr.async_get(hass).async_create(scope="automation", name="maintenance", icon="mdi:hammer")
    ent = _register_automation(hass)
    entry = await _setup(hass)
    mgr = entry.runtime_data
    await mgr.async_check_self_update_automation()
    reg = er.async_get(hass)
    assert reg.async_get(ent.entity_id).categories == {"automation": existing.category_id}
    assert len(cr.async_get(hass).async_list_categories(scope="automation")) == 1
    # taken out by hand: the hourly check leaves it ungrouped
    reg.async_update_entity(ent.entity_id, categories={})
    await mgr.async_check_self_update_automation()
    assert reg.async_get(ent.entity_id).categories == {}


# ================================================================ 0.3.3b5
async def test_config_entities_dont_count(hass: HomeAssistant, freezer) -> None:
    """A setting the integration keeps on the box (scan interval) doesn't keep
    the watchdog at OK when everything else is unavailable."""
    from homeassistant.const import EntityCategory

    cloud = _cloud(hass)
    er.async_get(hass).async_get_or_create(
        "number", "fakecloud", "scan", suggested_object_id="scan_interval",
        config_entry=cloud, entity_category=EntityCategory.CONFIG,
    )
    hass.states.async_set("number.scan_interval", "300.0")
    entry = await _setup(hass, subentries=[_int_sub(cloud)])
    wd = _wd(entry)
    assert "number.scan_interval" not in wd.watched and len(wd.watched) == 3
    with patch.object(hass.config_entries, "async_reload", new=AsyncMock()) as reload:
        _all(hass, "unavailable")
        await hass.async_block_till_done()
        assert wd.status == "Down"
        await _tick(hass, freezer, 31)
        reload.assert_awaited_once()


async def test_picked_config_entity_is_still_watched(hass: HomeAssistant) -> None:
    from homeassistant.const import EntityCategory

    cloud = _cloud(hass)
    er.async_get(hass).async_get_or_create(
        "number", "fakecloud", "scan", suggested_object_id="scan_interval",
        config_entry=cloud, entity_category=EntityCategory.CONFIG,
    )
    entry = await _setup(hass, subentries=[_int_sub(cloud, entities=["number.scan_interval"])])
    assert _wd(entry).watched == ["number.scan_interval"]
