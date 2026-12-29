"""Tests for HA Auto Maintenance – setup, settings, watchdogs, UPS, reboot."""

from __future__ import annotations

from datetime import timedelta
from unittest.mock import AsyncMock, patch

from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er, issue_registry as ir
from homeassistant.util import dt as dt_util

from custom_components.ha_auto_maintenance.const import DEFAULT_OPTIONS, DOMAIN
from custom_components.ha_auto_maintenance.updates import reboot_near_updates

from .conftest import SUP, _add_device_update, _add_update, _opts, _set_ups, _setup, _wd_sub


async def test_config_flow_single(hass: HomeAssistant) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["options"]["os_day"] == 26
    await hass.async_block_till_done()
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert result["type"] is FlowResultType.ABORT


async def test_module_change_reloads(hass: HomeAssistant) -> None:
    entry = await _setup(hass)
    with patch.object(hass.config_entries, "async_schedule_reload") as reload:
        hass.config_entries.async_update_entry(entry, options={**entry.options, "mod_reboot": False})
        await hass.async_block_till_done()
        reload.assert_called_once()


async def test_watchdog_restarts_addon(hass: HomeAssistant) -> None:
    eid = "binary_sensor.z2m_shop_bridge_connection_state"
    hass.states.async_set(eid, "on")
    entry = await _setup(hass, subentries=[_wd_sub()])
    mgr = entry.runtime_data
    assert hass.states.get("switch.auto_maintenance_watchdog_shop_watching").state == "on"
    assert hass.states.get("sensor.auto_maintenance_watchdog_shop_status").state == "OK"
    with patch(f"{SUP}.restart_addon", new=AsyncMock()) as restart:
        hass.states.async_set(eid, "off")
        await hass.async_block_till_done()
        assert hass.states.get("sensor.auto_maintenance_watchdog_shop_status").state == "Down"
        async_fire_time_changed(hass, dt_util.utcnow() + timedelta(minutes=6))
        await hass.async_block_till_done()
        restart.assert_awaited_once_with(hass, "z2m_shop")
    assert hass.states.get("sensor.auto_maintenance_watchdog_shop_restarts_today").state == "1"
    hass.states.async_set(eid, "on")
    await hass.async_block_till_done()
    assert mgr.watchdogs[next(iter(mgr.watchdogs))].status == "OK"


async def test_watchdog_limit_raises_repair(hass: HomeAssistant, freezer) -> None:
    eid = "binary_sensor.z2m_shop_bridge_connection_state"
    hass.states.async_set(eid, "on")
    entry = await _setup(hass, subentries=[_wd_sub(max_per_hour=1, cooldown=1)])
    mgr = entry.runtime_data
    sub_id = next(iter(mgr.watchdogs))
    with patch(f"{SUP}.restart_addon", new=AsyncMock()) as restart:
        hass.states.async_set(eid, "off")
        await hass.async_block_till_done()
        freezer.tick(timedelta(minutes=6))
        async_fire_time_changed(hass)
        await hass.async_block_till_done()
        freezer.tick(timedelta(minutes=2))
        async_fire_time_changed(hass)
        await hass.async_block_till_done()
        assert restart.await_count == 1
    assert mgr.watchdogs[sub_id].status == "Gave up"
    assert ir.async_get(hass).async_get_issue(DOMAIN, f"watchdog_limit_{sub_id}") is not None


async def test_watchdog_switch_off(hass: HomeAssistant) -> None:
    eid = "binary_sensor.z2m_shop_bridge_connection_state"
    hass.states.async_set(eid, "on")
    await _setup(hass, subentries=[_wd_sub()])
    await hass.services.async_call("switch", "turn_off", {"entity_id": "switch.auto_maintenance_watchdog_shop_watching"}, blocking=True)
    with patch(f"{SUP}.restart_addon", new=AsyncMock()) as restart:
        hass.states.async_set(eid, "off")
        await hass.async_block_till_done()
        async_fire_time_changed(hass, dt_util.utcnow() + timedelta(minutes=6))
        await hass.async_block_till_done()
        restart.assert_not_awaited()


async def test_watchdog_subentry_flow(hass: HomeAssistant) -> None:
    entry = await _setup(hass)
    with patch(f"{SUP}.addons", return_value={"z2m_barn": "Zigbee2MQTT Barn"}):
        result = await hass.config_entries.subentries.async_init((entry.entry_id, "watchdog"), context={"source": "user"})
        assert result["type"] is FlowResultType.MENU
        result = await hass.config_entries.subentries.async_configure(result["flow_id"], {"next_step_id": "addon"})
        assert result["type"] is FlowResultType.FORM
        result = await hass.config_entries.subentries.async_configure(
            result["flow_id"],
            {"name": "Barn", "entity_id": "binary_sensor.barn_bridge", "bad_states": ["off"], "addon": "z2m_barn",
             "down_for": 5, "cooldown": 10, "max_per_hour": 3, "escalate": False},
        )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert hass.states.get("switch.auto_maintenance_watchdog_barn_watching") is not None


async def test_find_watchdogs(hass: HomeAssistant) -> None:
    hass.states.async_set("binary_sensor.zigbee2mqtt_shop_bridge_connection_state", "on", {"friendly_name": "Zigbee2MQTT Shop Bridge Connection state"})
    hass.states.async_set("binary_sensor.zigbee2mqtt_bridge_connection_state", "on", {"friendly_name": "Zigbee2MQTT Bridge Connection state"})
    entry = await _setup(hass)
    addons = {"45df7312_zigbee2mqtt": "Zigbee2MQTT", "local_zigbee2mqtt_shop": "Zigbee2MQTT Shop"}
    with patch(f"{SUP}.addons", return_value=addons):
        sugg = {s["entity_id"]: s["addon"] for s in entry.runtime_data.detect_watchdogs()}
        assert sugg["binary_sensor.zigbee2mqtt_shop_bridge_connection_state"] == "local_zigbee2mqtt_shop"
        result = await hass.config_entries.options.async_init(entry.entry_id)
        result = await hass.config_entries.options.async_configure(result["flow_id"], {"next_step_id": "find_watchdogs"})
        assert result["step_id"] == "find_watchdogs"
        result = await hass.config_entries.options.async_configure(result["flow_id"], {"watchdogs": list(sugg)})
        assert result["type"] is FlowResultType.CREATE_ENTRY
        await hass.async_block_till_done()
    assert len([s for s in entry.subentries.values() if s.subentry_type == "watchdog"]) == 2


async def test_maintenance_reboot_skip_and_run(hass: HomeAssistant) -> None:
    entry = await _setup(hass)
    mgr = entry.runtime_data
    with patch(f"{SUP}.reboot_host", new=AsyncMock()) as reboot, patch(f"{SUP}.is_supervised", return_value=True):
        mgr.store.data["last_reboot"] = (dt_util.utcnow() - timedelta(days=1)).isoformat()
        assert await mgr.reboot.async_attempt(scheduled=True) == "skipped"
        mgr.store.data["last_reboot"] = (dt_util.utcnow() - timedelta(days=10)).isoformat()
        assert await mgr.reboot.async_attempt(scheduled=True) == "rebooted"
        reboot.assert_awaited_once()


async def test_maintenance_reboot_busy(hass: HomeAssistant) -> None:
    hass.states.async_set("update.zigbee_ota", "on", {"in_progress": True})
    entry = await _setup(hass)
    with patch(f"{SUP}.reboot_host", new=AsyncMock()) as reboot:
        assert await entry.runtime_data.reboot.async_attempt(scheduled=False) == "busy"
        reboot.assert_not_awaited()


async def test_not_haos_falls_back(hass: HomeAssistant) -> None:
    entry = await _setup(hass)
    with patch(f"{SUP}.restart_ha", new=AsyncMock()) as restart, patch(f"{SUP}.is_supervised", return_value=False):
        assert await entry.runtime_data.reboot.async_attempt(scheduled=False) == "restarted"
        restart.assert_awaited_once()
    assert ir.async_get(hass).async_get_issue(DOMAIN, "not_haos") is not None


async def test_old_yaml_repair(hass: HomeAssistant) -> None:
    hass.states.async_set("automation.plotav_update_os_trigger", "on")
    hass.states.async_set("automation.plotav_update_self_update", "on")
    entry = await _setup(hass)
    issue = ir.async_get(hass).async_get_issue(DOMAIN, "old_yaml")
    assert issue is not None
    assert "self_update" not in issue.translation_placeholders["automations"]
    hass.states.async_set("automation.plotav_update_os_trigger", "off")
    entry.runtime_data._hourly(None)
    assert ir.async_get(hass).async_get_issue(DOMAIN, "old_yaml") is None


async def test_progress_action(hass: HomeAssistant) -> None:
    await _setup(hass)
    with patch("homeassistant.components.persistent_notification.async_create") as create:
        await hass.services.async_call(
            DOMAIN, "progress", {"id": "x", "title": "T", "message": "Step", "step": 2, "total": 4}, blocking=True
        )
        assert create.call_count == 1
        assert "2/4" in create.call_args.args[1]


async def test_unload(hass: HomeAssistant) -> None:
    entry = await _setup(hass)
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_watchdog_device_settings(hass: HomeAssistant) -> None:
    eid = "binary_sensor.z2m_shop_bridge_connection_state"
    hass.states.async_set(eid, "on")
    entry = await _setup(hass, subentries=[_wd_sub()])
    mgr = entry.runtime_data
    for e in ("number.auto_maintenance_watchdog_shop_restart_down_for", "number.auto_maintenance_watchdog_shop_restart_cooldown",
              "number.auto_maintenance_watchdog_shop_restart_maximum_per_hour",
              "switch.auto_maintenance_watchdog_shop_restart_reboot_host_if_they_keep_failing"):
        assert hass.states.get(e) is not None, e
    with patch.object(hass.config_entries, "async_schedule_reload") as reload:
        await hass.services.async_call("number", "set_value", {"entity_id": "number.auto_maintenance_watchdog_shop_restart_down_for", "value": 2}, blocking=True)
        await hass.async_block_till_done()
        reload.assert_not_called()
    wd = next(iter(mgr.watchdogs.values()))
    assert wd.cfg["down_for"] == 2
    with patch(f"{SUP}.restart_addon", new=AsyncMock()) as restart:
        hass.states.async_set(eid, "off")
        await hass.async_block_till_done()
        async_fire_time_changed(hass, dt_util.utcnow() + timedelta(minutes=3))
        await hass.async_block_till_done()
        restart.assert_awaited_once()


async def test_watchdog_reconfigure_keeps_timings(hass: HomeAssistant) -> None:
    entry = await _setup(hass, subentries=[_wd_sub(down_for=7)])
    sub_id = next(iter(entry.subentries))
    with patch(f"{SUP}.addons", return_value={"z2m_shop": "Z2M Shop", "z2m_new": "Z2M New"}):
        result = await entry.start_subentry_reconfigure_flow(hass, sub_id)
        assert set(map(str, result["data_schema"].schema)) == {"name", "entity_id", "bad_states", "addon"}
        result = await hass.config_entries.subentries.async_configure(
            result["flow_id"], {"name": "Shop", "entity_id": "binary_sensor.z2m_shop_bridge_connection_state", "bad_states": ["off"], "addon": "z2m_new"}
        )
    assert result["type"] is FlowResultType.ABORT
    data = entry.subentries[sub_id].data
    assert data["addon"] == "z2m_new" and data["down_for"] == 7


async def test_watchdog_global_reboot_cooldown(hass: HomeAssistant) -> None:
    hass.states.async_set("binary_sensor.a", "on")
    hass.states.async_set("binary_sensor.b", "on")
    entry = await _setup(
        hass,
        subentries=[
            _wd_sub("A", "binary_sensor.a", "z2m_a", max_per_hour=1, escalate=True),
            _wd_sub("B", "binary_sensor.b", "z2m_b", max_per_hour=1, escalate=True),
        ],
    )
    mgr = entry.runtime_data
    with patch(f"{SUP}.reboot_host", new=AsyncMock()) as reboot, patch(f"{SUP}.is_supervised", return_value=True):
        for wd in mgr.watchdogs.values():
            await wd._give_up()
        assert reboot.await_count == 1


async def test_find_watchdogs_unsure_match(hass: HomeAssistant) -> None:
    hass.states.async_set("binary_sensor.zigbee2mqtt_barn_bridge_connection_state", "on", {"friendly_name": "Zigbee2MQTT Barn Bridge Connection state"})
    entry = await _setup(hass)
    addons = {"a_zigbee2mqtt_shop": "Zigbee2MQTT Shop", "b_zigbee2mqtt_house": "Zigbee2MQTT House"}
    with patch(f"{SUP}.addons", return_value=addons):
        sugg = entry.runtime_data.detect_watchdogs()
        assert sugg[0]["sure"] is False
        result = await hass.config_entries.options.async_init(entry.entry_id)
        result = await hass.config_entries.options.async_configure(result["flow_id"], {"next_step_id": "find_watchdogs"})
        schema = result["data_schema"].schema
        default = next(k for k in schema if str(k) == "watchdogs").default()
        assert default == []


async def test_watchdog_summary_status_and_notice(hass: HomeAssistant) -> None:
    eid = "binary_sensor.z2m_shop_bridge_connection_state"
    hass.states.async_set(eid, "on")
    hass.states.async_set("binary_sensor.barn", "on")
    entry = await _setup(hass, subentries=[_wd_sub(), _wd_sub("Barn", "binary_sensor.barn", "z2m_barn")])
    mgr = entry.runtime_data
    shop = next(w for w in mgr.watchdogs.values() if w.name == "Shop")
    nid = f"{DOMAIN}_watchdog_{shop.subentry_id}"
    assert hass.states.get("sensor.auto_maintenance_watchdogs").state == "All OK"
    with patch(f"{SUP}.restart_addon", new=AsyncMock()), \
         patch("custom_components.ha_auto_maintenance.watchdog.persistent_notification") as pn:
        hass.states.async_set(eid, "off")
        await hass.async_block_till_done()
        assert hass.states.get("sensor.auto_maintenance_watchdogs").state == "Shop: Down"
        assert hass.states.get("sensor.auto_maintenance_status").state == "Watchdog: Shop down"
        assert hass.states.get("sensor.auto_maintenance_watchdogs").attributes["Barn"] == "OK"
        assert pn.async_create.call_args.kwargs["notification_id"] == nid
        assert "is down" in pn.async_create.call_args.args[1]
        async_fire_time_changed(hass, dt_util.utcnow() + timedelta(minutes=6))
        await hass.async_block_till_done()
        assert "Restarted" in pn.async_create.call_args.args[1]
        assert "restart 1 of 3" in pn.async_create.call_args.args[1]
        hass.states.async_set(eid, "on")
        await hass.async_block_till_done()
        assert "back online" in pn.async_create.call_args.args[1]
        assert hass.states.get("sensor.auto_maintenance_watchdogs").state == "All OK"
        async_fire_time_changed(hass, dt_util.utcnow() + timedelta(minutes=20))
        await hass.async_block_till_done()
        pn.async_dismiss.assert_called_with(hass, nid)


async def test_watchdog_notice_switch_off(hass: HomeAssistant) -> None:
    eid = "binary_sensor.z2m_shop_bridge_connection_state"
    hass.states.async_set(eid, "on")
    await _setup(hass, subentries=[_wd_sub()])
    await hass.services.async_call("switch", "turn_off", {"entity_id": "switch.auto_maintenance_notifications_watchdogs"}, blocking=True)
    await hass.async_block_till_done()
    with patch("custom_components.ha_auto_maintenance.watchdog.persistent_notification") as pn:
        hass.states.async_set(eid, "off")
        await hass.async_block_till_done()
        pn.async_create.assert_not_called()
    assert hass.states.get("sensor.auto_maintenance_watchdogs").state == "Shop: Down"


async def test_ups_candidates_by_integration(hass: HomeAssistant) -> None:
    reg = er.async_get(hass)
    reg.async_get_or_create("sensor", "nut", "cps123_ups.status", suggested_object_id="server_equipment_status_data")
    reg.async_get_or_create("sensor", "nut", "cps123_ups.status.display", suggested_object_id="server_equipment_status")
    reg.async_get_or_create("sensor", "nut", "cps123_battery.charge", suggested_object_id="server_equipment_battery_charge")
    reg.async_get_or_create("sensor", "apcupsd", "apc1_status", suggested_object_id="rack_status")
    hass.states.async_set("sensor.server_equipment_status_data", "OL", {"friendly_name": "Server-Equipment Status data"})
    hass.states.async_set("sensor.server_equipment_status", "Online", {"friendly_name": "Server-Equipment Status"})
    hass.states.async_set("sensor.server_equipment_battery_charge", "100")
    hass.states.async_set("sensor.rack_status", "ONLINE", {"friendly_name": "Rack Status"})
    hass.states.async_set("binary_sensor.range_extender_ac_mains_re_connected", "off",
                          {"friendly_name": "Range Extender AC mains re-connected", "device_class": "power"})
    entry = await _setup(hass)
    mgr = entry.runtime_data
    found = mgr.ups_candidates()
    assert set(found) == {"sensor.server_equipment_status_data", "sensor.server_equipment_status", "sensor.rack_status"}
    mgr.options["ups_entity"] = "sensor.server_equipment_status_data"
    assert not mgr.on_battery()
    hass.states.async_set("sensor.server_equipment_status_data", "OB DISCHRG")
    assert mgr.on_battery()
    mgr.options["ups_entity"] = "sensor.server_equipment_status"
    hass.states.async_set("sensor.server_equipment_status", "On Battery Battery Discharging")
    assert mgr.on_battery()
    mgr.options["ups_entity"] = "sensor.rack_status"
    hass.states.async_set("sensor.rack_status", "ONBATT")
    assert mgr.on_battery()


async def test_on_battery_follows_new_pick_without_reload(hass: HomeAssistant) -> None:
    hass.states.async_set("sensor.server_equipment_status_data", "OL")
    entry = await _setup(hass)
    mgr = entry.runtime_data
    assert hass.states.get("select.ha_auto_maintenance_ups_entity") is None
    with patch.object(hass.config_entries, "async_schedule_reload") as reload:
        await _set_ups(hass, entry, "sensor.server_equipment_status_data")
        reload.assert_not_called()
    assert mgr is entry.runtime_data
    assert hass.states.get("binary_sensor.auto_maintenance_on_ups_battery").state == "off"
    hass.states.async_set("sensor.server_equipment_status_data", "OB DISCHRG")
    await hass.async_block_till_done()
    st = hass.states.get("binary_sensor.auto_maintenance_on_ups_battery")
    assert st.state == "on"
    assert st.attributes["ups_entity"] == "sensor.server_equipment_status_data"
    assert st.attributes["ups_state"] == "OB DISCHRG"
    hass.states.async_set("sensor.server_equipment_status_data", "OL CHRG")
    await hass.async_block_till_done()
    assert hass.states.get("binary_sensor.auto_maintenance_on_ups_battery").state == "off"


async def test_ups_custom_states(hass: HomeAssistant) -> None:
    hass.states.async_set("sensor.plug_power_source", "Mains")
    entry = await _setup(hass)
    await _set_ups(hass, entry, "sensor.plug_power_source", ["Battery", "discharging"])
    mgr = entry.runtime_data
    assert not mgr.on_battery()
    hass.states.async_set("sensor.plug_power_source", "battery")
    await hass.async_block_till_done()
    assert mgr.on_battery()
    assert hass.states.get("binary_sensor.auto_maintenance_on_ups_battery").state == "on"
    # clearing the entity turns the check off
    await _set_ups(hass, entry, None, [])
    assert mgr.options["ups_entity"] == ""
    assert not mgr.on_battery()



# ------------------------------------------------------------------ 0.2.0b1
async def test_setup_creates_entities(hass: HomeAssistant) -> None:
    await _setup(hass, dict(DEFAULT_OPTIONS))
    expected = {
        # main
        "sensor.auto_maintenance_status": "OK",
        "binary_sensor.auto_maintenance_updating": "off",
        "binary_sensor.auto_maintenance_on_ups_battery": "off",
        "sensor.auto_maintenance_watchdogs": "No watchdogs",
        "switch.auto_maintenance_runs_health_check_after_each_update": "on",
        "number.auto_maintenance_runs_health_wait_time": "5.0",
        "number.auto_maintenance_runs_maximum_resume_attempts": "3.0",
        "switch.auto_maintenance_notifications_progress": "on",
        "switch.auto_maintenance_email_health_problems": "on",
        "select.auto_maintenance_email_health_run_summary": "Problems only",
        "switch.auto_maintenance_email_health_watchdog_host_reboot": "on",
        "switch.auto_maintenance_email_health_ups_on_battery_during_a_run": "off",
        "button.auto_maintenance_email_health_send_test": None,
        # OS Updates
        "switch.auto_maintenance_os_updates_auto_update": "on",
        "sensor.auto_maintenance_os_updates_status": "Idle",
        "sensor.auto_maintenance_os_updates_next_run": None,
        "sensor.auto_maintenance_os_updates_pending_updates": "0",
        "button.auto_maintenance_os_updates_run_now": None,
        "button.auto_maintenance_os_updates_stop": None,
        "number.auto_maintenance_os_updates_schedule_day_of_month": "26.0",
        "time.auto_maintenance_os_updates_schedule_start_time": "01:00:00",
        "time.auto_maintenance_os_updates_schedule_stop_by_time": "03:00:00",
        "number.auto_maintenance_os_updates_schedule_retry_nights": "1.0",
        "number.auto_maintenance_os_updates_release_age_catch_up_x_age": "2.0",
        "switch.auto_maintenance_os_updates_core_update": "on",
        "switch.auto_maintenance_os_updates_core_back_up_first": "on",
        "switch.auto_maintenance_os_updates_os_update": "on",
        "number.auto_maintenance_os_updates_release_age_minimum": "1.0",
        # Other Updates
        "switch.auto_maintenance_other_updates_auto_update": "on",
        "sensor.auto_maintenance_other_updates_status": "Idle",
        "time.auto_maintenance_other_updates_schedule_start_time": "03:00:00",
        "time.auto_maintenance_other_updates_schedule_stop_by_time": "07:00:00",
        "switch.auto_maintenance_other_updates_add_ons_update": "on",
        "switch.auto_maintenance_other_updates_add_ons_back_up_first": "on",
        "number.auto_maintenance_other_updates_add_ons_minimum_release_age": "1.0",
        "number.auto_maintenance_other_updates_add_ons_order": "1.0",
        "switch.auto_maintenance_other_updates_marketplace_update": "on",
        "number.auto_maintenance_other_updates_marketplace_minimum_release_age": "1.0",
        "number.auto_maintenance_other_updates_marketplace_order": "3.0",
        "switch.auto_maintenance_other_updates_schedule_follow_os_updates": "on",
        "number.auto_maintenance_other_updates_schedule_hours_after_os_updates": "2.0",
        "number.auto_maintenance_other_updates_run_any_time_keeps_going_for": "7.0",
        "number.auto_maintenance_other_updates_run_timeout_per_item": "30.0",
        "switch.auto_maintenance_other_updates_run_reboot_after_add_ons_marketplace": "on",
        # Utilities
        "switch.auto_maintenance_dashboard_show_in_sidebar": "on",
        "select.auto_maintenance_other_updates_dashboard_edit": "Add-ons",
        "number.auto_maintenance_utilities_reboot_day_of_month": "13.0",
        "select.auto_maintenance_utilities_reboot_type": "Reboot the host",
        "number.auto_maintenance_utilities_watchdogs_host_reboot_at_most_every": "12.0",
    }
    for eid, state in expected.items():
        st = hass.states.get(eid)
        assert st is not None, eid
        if state is not None:
            assert st.state == state, (eid, st.state)
    from homeassistant.helpers import device_registry as dr
    names = {d.name for d in dr.async_get(hass).devices.values()}
    assert {"Auto Maintenance", "Auto Maintenance OS Updates", "Auto Maintenance Other Updates",
            "Auto Maintenance Utilities"} <= names
    assert "HA Auto Maintenance – Updates" not in names


async def test_modules_off_removes_devices(hass: HomeAssistant) -> None:
    await _setup(hass, _opts(mod_os=False, mod_other=False, mod_reboot=False))
    assert hass.states.get("switch.auto_maintenance_os_updates_auto_update") is None
    assert hass.states.get("switch.auto_maintenance_other_updates_auto_update") is None
    assert hass.states.get("number.auto_maintenance_runs_health_wait_time") is None
    assert hass.states.get("sensor.auto_maintenance_status") is not None


async def test_integration_dropdowns_and_ages(hass: HomeAssistant) -> None:
    await _add_device_update(hass, "update.kitchen_fw", "mqtt", "k1", device_ident="kitchen")
    await _add_device_update(hass, "update.u7_pro", "unifi", "u7")
    _add_update(hass, "update.mosquitto_update", "hassio", "core_mosquitto_version_latest")
    entry = await _setup(hass)
    sel = hass.states.get("select.auto_maintenance_other_updates_integrations_mqtt_mode")
    assert sel.state == "Any time"  # Zigbee / Z-Wave / Matter default to any time
    assert hass.states.get("select.auto_maintenance_other_updates_integrations_unifi_mode").state == "Night window"
    assert sel.attributes["options"] == ["Off", "Night window", "Any time"]
    assert hass.states.get("select.auto_maintenance_other_updates_integrations_unifi_mode") is not None
    assert hass.states.get("select.auto_maintenance_other_updates_integrations_hassio_mode") is None
    assert hass.states.get("number.auto_maintenance_other_updates_integrations_unifi_minimum_release_age").state == "0.0"
    with patch.object(hass.config_entries, "async_schedule_reload") as reload:
        await hass.services.async_call("select", "select_option", {"entity_id": "select.auto_maintenance_other_updates_integrations_unifi_mode", "option": "Off"}, blocking=True)
        await hass.services.async_call("number", "set_value", {"entity_id": "number.auto_maintenance_other_updates_integrations_mqtt_minimum_release_age", "value": 14}, blocking=True)
        await hass.async_block_till_done()
        reload.assert_not_called()
    assert entry.options["other_int_mode"]["unifi"] == "off"
    assert entry.options["other_int_age"]["mqtt"] == 14
    preview = {p["name"]: p["plan"] for p in entry.runtime_data.updaters["other"].preview()}
    assert preview["update.u7_pro"].startswith("skipped")


async def test_new_integration_gets_dropdown(hass: HomeAssistant) -> None:
    entry = await _setup(hass)
    mgr = entry.runtime_data
    await _add_device_update(hass, "update.lamp_fw", "shelly", "s1")
    with patch.object(hass.config_entries, "async_schedule_reload") as reload:
        mgr._hourly(None)
        await hass.async_block_till_done()
        reload.assert_called_once()
    assert entry.options["other_int_mode"]["shelly"] == "night"


async def test_settings_apply_live(hass: HomeAssistant) -> None:
    entry = await _setup(hass)
    mgr = entry.runtime_data
    with patch.object(hass.config_entries, "async_schedule_reload") as reload:
        await hass.services.async_call("number", "set_value", {"entity_id": "number.auto_maintenance_other_updates_schedule_day_of_month", "value": 27}, blocking=True)
        await hass.services.async_call("time", "set_value", {"entity_id": "time.auto_maintenance_os_updates_schedule_start_time", "time": "00:30:00"}, blocking=True)
        await hass.async_block_till_done()
        reload.assert_not_called()
    assert mgr.options["other_day"] == 27 and mgr.options["os_start"] == "00:30:00"


async def test_options_menu(hass: HomeAssistant) -> None:
    entry = await _setup(hass)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert list(result["menu_options"]) == [
        "exclude_list", "health_entities", "ups", "email", "notify_service", "find_watchdogs", "internet", "self_update", "dashboard_yaml", "modules"
    ]
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"next_step_id": "exclude_list"})
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"exclude": ["update.foo"]})
    await hass.async_block_till_done()
    assert entry.options["exclude"] == ["update.foo"]


async def test_email_setup_and_test_button(hass: HomeAssistant) -> None:
    entry = await _setup(hass)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"next_step_id": "email"})
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {"email_to": "tech@example.com, boss@example.com", "smtp_host": "smtp.example.com", "smtp_port": 587,
         "smtp_security": "starttls", "smtp_user": "alerts@example.com", "smtp_password": "secret",
         "location_name": "Smith Residence"},
    )
    await hass.async_block_till_done()
    assert entry.options["smtp_password"] == "secret"
    with patch("custom_components.ha_auto_maintenance.notifier.smtplib.SMTP") as smtp:
        await hass.services.async_call("button", "press", {"entity_id": "button.auto_maintenance_email_health_send_test"}, blocking=True)
        server = smtp.return_value
        server.starttls.assert_called_once()
        server.login.assert_called_once_with("alerts@example.com", "secret")
        msg = server.send_message.call_args.args[0]
        assert msg["Subject"] == "[Smith Residence] Test email"
        assert "boss@example.com" in msg["To"]
    # blank password keeps the saved one
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"next_step_id": "email"})
    await hass.config_entries.options.async_configure(
        result["flow_id"], {"email_to": "tech@example.com", "smtp_host": "smtp.example.com", "smtp_port": 465, "smtp_security": "ssl"}
    )
    await hass.async_block_till_done()
    assert entry.options["smtp_password"] == "secret"
    with patch("custom_components.ha_auto_maintenance.notifier.smtplib.SMTP_SSL", side_effect=OSError("refused")):
        await hass.services.async_call("button", "press", {"entity_id": "button.auto_maintenance_email_health_send_test"}, blocking=False)
        await hass.async_block_till_done()
    assert ir.async_get(hass).async_get_issue(DOMAIN, "email_failed") is not None


async def test_notify_service_alert(hass: HomeAssistant) -> None:
    calls = []
    hass.services.async_register("notify", "pushover", lambda call: calls.append(call.data))
    entry = await _setup(hass)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"next_step_id": "notify_service"})
    await hass.config_entries.options.async_configure(result["flow_id"], {"notify_service": "notify.pushover"})
    await hass.async_block_till_done()
    assert not entry.runtime_data.notifier.configured  # Send app notifications is off
    await hass.services.async_call(
        "switch", "turn_on", {"entity_id": "switch.auto_maintenance_email_health_send_app_notifications"}, blocking=True
    )
    await hass.async_block_till_done()
    assert await entry.runtime_data.notifier.async_send("Hello", "Body")
    assert calls and calls[0]["title"].endswith("Hello")


async def test_reboot_near_updates_both_devices() -> None:
    assert not reboot_near_updates(dict(DEFAULT_OPTIONS))
    assert reboot_near_updates({**DEFAULT_OPTIONS, "rb_day": 25, "rb_time": "03:00:00"})
    assert reboot_near_updates({**DEFAULT_OPTIONS, "os_day": 12})
    assert reboot_near_updates({**DEFAULT_OPTIONS, "rb_day": 28, "other_int_mode": {"mqtt": "anytime"}})


async def test_migrate_from_0_1(hass: HomeAssistant) -> None:
    await _add_device_update(hass, "update.kitchen_fw", "mqtt", "k1")
    old = {
        "mod_updates": True, "mod_reboot": True, "mod_watchdogs": True,
        "upd_day": 20, "upd_start": "01:30:00", "upd_stop": "05:00:00", "upd_retry_nights": 2,
        "upd_core": True, "upd_core_backup": False, "upd_os": True, "upd_min_age_system": 7,
        "upd_addons": True, "upd_hacs": False, "upd_firmware": True, "upd_min_age_apps": 1,
        "upd_min_age_firmware": 4, "upd_exclude": ["update.x"], "upd_timeout": 45, "upd_pause": 10,
        "upd_reboot": True, "upd_max_resumes": 2, "upd_addon_backup": True, "health_check": True,
        "rb_day": 13, "rb_time": "02:00:00",
    }
    entry = MockConfigEntry(domain=DOMAIN, title="HA Auto Maintenance", data={}, options=old)
    entry.add_to_hass(hass)
    reg = er.async_get(hass)
    reg.async_get_or_create("switch", DOMAIN, f"{entry.entry_id}_auto_update", config_entry=entry,
                            suggested_object_id="ha_auto_maintenance_auto_update")
    from homeassistant.helpers import device_registry as dr
    dr.async_get(hass).async_get_or_create(config_entry_id=entry.entry_id, identifiers={(DOMAIN, f"{entry.entry_id}_updates")}, name="HA Auto Maintenance – Updates")
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    o = entry.options
    assert "upd_day" not in o
    assert (o["os_day"], o["other_day"], o["os_retry_nights"]) == (20, 20, 2)
    assert (o["os_start"], o["os_stop"], o["other_start"], o["other_stop"]) == ("01:30:00", "03:30:00", "02:30:00", "05:00:00")
    assert o["os_core_backup"] is False and o["os_age"] == 7
    assert o["other_marketplace"] is False and o["other_addon_age"] == 1 and o["other_marketplace_age"] == 1
    assert "other_hacs" not in o and "other_hacs_age" not in o
    assert o["other_int_mode"] == {"mqtt": "night"} and o["other_int_age"] == {"mqtt": 4}
    assert o["exclude"] == ["update.x"] and o["other_timeout"] == 45 and o["max_resumes"] == 2
    assert reg.async_get_entity_id("switch", DOMAIN, f"{entry.entry_id}_auto_update") is None
    names = {d.name for d in dr.async_get(hass).devices.values()}
    assert "HA Auto Maintenance – Updates" not in names
    assert hass.states.get("switch.auto_maintenance_os_updates_auto_update") is not None


async def test_migrate_store() -> None:
    from custom_components.ha_auto_maintenance.migrate import migrate_store

    data = {"run": {"state": "running", "results": {}}, "history": [{"x": 1}],
            "seen": {"update.a": {"version": "2", "first": "2026-01-01T00:00:00+00:00"}},
            "switches": {"auto_update": False}}
    assert migrate_store(data)
    assert data["run_other"]["state"] == "unfinished"
    assert data["history_other"] == [{"x": 1}]
    assert data["seen_v"]["e:update.a:2"] == "2026-01-01T00:00:00+00:00"
    assert data["switches"] == {"auto_os": False, "auto_other": False}


# ------------------------------------------------------------------ 0.2.0b2
async def test_diagnostics_redacts(hass: HomeAssistant) -> None:
    from custom_components.ha_auto_maintenance.diagnostics import async_get_config_entry_diagnostics

    await _add_device_update(hass, "update.kitchen_fw", "mqtt", "k1", device_ident="kitchen")
    entry = await _setup(hass, _opts(smtp_password="secret", smtp_user="me@example.com", email_to="t@example.com"))
    diag = await async_get_config_entry_diagnostics(hass, entry)
    assert diag["options"]["smtp_password"] == "**REDACTED**"
    assert diag["options"]["email_to"] == "**REDACTED**"
    assert diag["integrations"]["mqtt"]["order"] == 4
    assert "other" in diag["updaters"] and "preview" in diag["updaters"]["other"]
    assert any("kitchen" in k or "update.kitchen_fw" in v for k, v in diag["lanes_now"].items() for v in [", ".join(v)])


async def test_cleanup_keeps_entities_of_unknown_platforms(hass: HomeAssistant) -> None:
    entry = MockConfigEntry(domain=DOMAIN, title="HA Auto Maintenance", data={}, options=_opts())
    entry.add_to_hass(hass)
    reg = er.async_get(hass)
    reg.async_get_or_create("light", DOMAIN, f"{entry.entry_id}_some_light", config_entry=entry)
    reg.async_get_or_create("switch", DOMAIN, f"{entry.entry_id}_auto_update", config_entry=entry)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    # switch platform set up fine -> its retired entity is removed
    assert reg.async_get_entity_id("switch", DOMAIN, f"{entry.entry_id}_auto_update") is None
    # no "light" platform loaded -> left alone
    assert reg.async_get_entity_id("light", DOMAIN, f"{entry.entry_id}_some_light") is not None


async def test_diagnostics_redacts_location_and_smtp_host(hass: HomeAssistant) -> None:
    from custom_components.ha_auto_maintenance.diagnostics import async_get_config_entry_diagnostics

    entry = await _setup(hass, _opts(smtp_host="mail.smith.example", location_name="Smith Residence"))
    diag = await async_get_config_entry_diagnostics(hass, entry)
    assert diag["options"]["smtp_host"] == "**REDACTED**"
    assert diag["options"]["location_name"] == "**REDACTED**"


# ------------------------------------------------------------------ 0.3.1
async def test_entity_ids_follow_the_new_names(hass: HomeAssistant) -> None:
    """IDs still on the old default move; an ID the user changed stays."""
    entry = MockConfigEntry(domain=DOMAIN, title="HA Auto Maintenance", data={}, options=_opts())
    entry.add_to_hass(hass)
    reg = er.async_get(hass)
    eid = entry.entry_id

    def old(domain, key, obj):
        return reg.async_get_or_create(domain, DOMAIN, f"{eid}_{key}", config_entry=entry,
                                       suggested_object_id=f"ha_auto_maintenance_{obj}").entity_id

    old("switch", "cfg_os_core", "os_core")
    old("number", "cfg_other_timeout", "other_timeout")
    old("switch", "maintenance_reboot", "maintenance_reboot")
    old("select", "cfg_email_summary", "email_summary")
    custom = reg.async_get_or_create("number", DOMAIN, f"{eid}_cfg_os_age", config_entry=entry,
                                     suggested_object_id="my_os_age").entity_id
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert reg.async_get_entity_id("switch", DOMAIN, f"{eid}_cfg_os_core") == "switch.auto_maintenance_os_updates_core_update"
    assert reg.async_get_entity_id("number", DOMAIN, f"{eid}_cfg_other_timeout") == "number.auto_maintenance_other_updates_run_timeout_per_item"
    assert reg.async_get_entity_id("switch", DOMAIN, f"{eid}_maintenance_reboot") == "switch.auto_maintenance_utilities_reboot_monthly"
    assert reg.async_get_entity_id("select", DOMAIN, f"{eid}_cfg_email_summary") == "select.auto_maintenance_email_health_run_summary"
    assert reg.async_get_entity_id("number", DOMAIN, f"{eid}_cfg_os_age") == custom == "number.my_os_age"
    # the name follows too
    assert hass.states.get("switch.auto_maintenance_os_updates_core_update").attributes["friendly_name"].endswith("Core – Update")


async def test_entity_ids_follow_device_and_name(hass: HomeAssistant) -> None:
    """0.3.6: every ID in the old ha_auto_maintenance_ namespace moves to device + name."""
    from tests.conftest import _wd_sub

    entry = MockConfigEntry(domain=DOMAIN, title="HA Auto Maintenance", data={}, options=_opts(), minor_version=2,
                            subentries_data=[_wd_sub().as_dict()])
    entry.add_to_hass(hass)
    sub = next(iter(entry.subentries))
    reg = er.async_get(hass)
    eid = entry.entry_id

    def make(domain, uid, obj):
        return reg.async_get_or_create(domain, DOMAIN, f"{eid}_{uid}", config_entry=entry,
                                       suggested_object_id=f"ha_auto_maintenance_{obj}").entity_id

    make("select", "int_mode_shelly", "other_integration_shelly")
    make("number", f"watchdog_{sub}_down_for", "watchdog_shop_down_for")
    make("switch", f"watchdog_{sub}_escalate", "watchdog_shop_escalate")
    make("number", "cfg_os_age", "os_age")
    reg.async_get_or_create("switch", DOMAIN, f"{eid}_cfg_notify_progress", config_entry=entry,
                            suggested_object_id="my_own_name")  # renamed by the user: stays
    await _add_device_update(hass, "update.lamp", "shelly", "s1")
    assert await hass.config_entries.async_setup(eid)
    await hass.async_block_till_done()
    ids = {e.entity_id for e in er.async_entries_for_config_entry(reg, eid)}
    assert {"select.auto_maintenance_other_updates_integrations_shelly_mode",
            "number.auto_maintenance_watchdog_shop_restart_down_for",
            "switch.auto_maintenance_watchdog_shop_restart_reboot_host_if_they_keep_failing",
            "number.auto_maintenance_os_updates_release_age_minimum", "switch.my_own_name"} <= ids
    assert not [i for i in ids if ".ha_auto_maintenance_" in i]
