"""Tests for HA Auto Maintenance."""

from __future__ import annotations

from datetime import timedelta
from types import MappingProxyType
from unittest.mock import AsyncMock, patch

import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from homeassistant.config_entries import ConfigSubentry
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er, issue_registry as ir
from homeassistant.util import dt as dt_util

from custom_components.ha_auto_maintenance import updates as upd_mod
from custom_components.ha_auto_maintenance.updates import reboot_near_updates
from custom_components.ha_auto_maintenance.const import DEFAULT_OPTIONS, DOMAIN, WD_DEFAULTS

SUP = "custom_components.ha_auto_maintenance.supervisor"

INSTALL = 1
BACKUP = 8


def _opts(**kw):
    o = dict(DEFAULT_OPTIONS)
    o.update({"upd_pause": 0, "upd_min_age_system": 0, "upd_min_age_apps": 0})
    o.update(kw)
    return o


def _wd_sub(name="Shop", entity="binary_sensor.z2m_shop_bridge_connection_state", addon="z2m_shop", **kw):
    data = {**WD_DEFAULTS, "name": name, "entity_id": entity, "addon": addon, **kw}
    return ConfigSubentry(data=MappingProxyType(data), subentry_type="watchdog", title=name, unique_id=None)


async def _setup(hass: HomeAssistant, options=None, subentries=None) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="HA Auto Maintenance",
        data={},
        options=options or _opts(),
        subentries_data=[s.as_dict() for s in (subentries or [])],
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def _add_update(hass, entity_id, platform, unique_id, installed="1.0", latest="1.1", features=INSTALL, name=None):
    reg = er.async_get(hass)
    reg.async_get_or_create(
        "update", platform, unique_id, suggested_object_id=entity_id.split(".", 1)[1]
    )
    hass.states.async_set(
        entity_id,
        "on",
        {
            "installed_version": installed,
            "latest_version": latest,
            "supported_features": features,
            "in_progress": False,
            "friendly_name": name or entity_id,
        },
    )


@pytest.fixture
def install_calls(hass: HomeAssistant):
    """Fake update.install: marks the entity up to date."""
    calls: list[dict] = []

    async def _install(call: ServiceCall) -> None:
        calls.append(dict(call.data))
        eid = call.data["entity_id"]
        if isinstance(eid, list):
            eid = eid[0]
        st = hass.states.get(eid)
        attrs = dict(st.attributes)
        if "fail" in eid:
            raise RuntimeError("boom")
        attrs["installed_version"] = attrs["latest_version"]
        hass.states.async_set(eid, "off", attrs)

    hass.services.async_register("update", "install", _install)
    return calls


@pytest.fixture(autouse=True)
def fast(monkeypatch):
    monkeypatch.setattr(upd_mod, "POLL", 0)


# ------------------------------------------------------------------ setup
async def test_setup_creates_entities(hass: HomeAssistant) -> None:
    await _setup(hass)
    for eid in (
        "sensor.ha_auto_maintenance_status",
        "binary_sensor.ha_auto_maintenance_updating",
        "switch.ha_auto_maintenance_auto_update",
        "sensor.ha_auto_maintenance_update_status",
        "sensor.ha_auto_maintenance_next_update",
        "sensor.ha_auto_maintenance_pending_updates",
        "button.ha_auto_maintenance_run_updates_now",
        "button.ha_auto_maintenance_stop_updates",
        "switch.ha_auto_maintenance_maintenance_reboot",
        "sensor.ha_auto_maintenance_next_reboot",
        "sensor.ha_auto_maintenance_last_reboot",
        "button.ha_auto_maintenance_reboot_now",
    ):
        assert hass.states.get(eid) is not None, eid
    assert hass.states.get("sensor.ha_auto_maintenance_status").state == "OK"
    assert hass.states.get("switch.ha_auto_maintenance_auto_update").state == "on"


async def test_modules_off_removes_entities(hass: HomeAssistant) -> None:
    await _setup(hass, _opts(mod_updates=False, mod_reboot=False))
    assert hass.states.get("switch.ha_auto_maintenance_auto_update") is None
    assert hass.states.get("switch.ha_auto_maintenance_maintenance_reboot") is None
    assert hass.states.get("sensor.ha_auto_maintenance_status") is not None


async def test_config_flow_single(hass: HomeAssistant) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["options"]["upd_day"] == 26
    await hass.async_block_till_done()
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert result["type"] is FlowResultType.ABORT


async def test_device_settings_entities(hass: HomeAssistant) -> None:
    await _setup(hass, dict(DEFAULT_OPTIONS))
    expected = {
        "number.ha_auto_maintenance_update_day": "26",
        "time.ha_auto_maintenance_update_start": "01:00:00",
        "time.ha_auto_maintenance_update_stop": "06:00:00",
        "number.ha_auto_maintenance_update_retry_nights": "1",
        "switch.ha_auto_maintenance_update_core": "on",
        "switch.ha_auto_maintenance_update_core_backup": "on",
        "switch.ha_auto_maintenance_update_os": "on",
        "number.ha_auto_maintenance_update_min_age_system": "3",
        "switch.ha_auto_maintenance_update_addons": "on",
        "switch.ha_auto_maintenance_update_hacs": "on",
        "switch.ha_auto_maintenance_update_firmware": "on",
        "number.ha_auto_maintenance_update_min_age_apps": "0",
        "number.ha_auto_maintenance_update_timeout": "30",
        "number.ha_auto_maintenance_update_pause": "30",
        "switch.ha_auto_maintenance_update_wait_inprogress": "on",
        "switch.ha_auto_maintenance_update_reboot": "on",
        "number.ha_auto_maintenance_update_max_resumes": "3",
        "number.ha_auto_maintenance_reboot_day": "13",
        "time.ha_auto_maintenance_reboot_time": "02:00:00",
        "select.ha_auto_maintenance_reboot_type": "Reboot the host",
        "number.ha_auto_maintenance_reboot_skip_days": "3",
        "switch.ha_auto_maintenance_notify_progress": "on",
        "switch.ha_auto_maintenance_keep_summary": "on",
    }
    for eid, state in expected.items():
        st = hass.states.get(eid)
        assert st is not None, eid
        assert st.state in (state, f"{state}.0"), (eid, st.state)
    reg = er.async_get(hass)
    assert reg.async_get("number.ha_auto_maintenance_update_day").entity_category == "config"
    assert reg.async_get("number.ha_auto_maintenance_update_day").original_name == "Schedule – Day of month"


async def test_settings_apply_live_without_reload(hass: HomeAssistant) -> None:
    entry = await _setup(hass)
    mgr = entry.runtime_data
    with patch.object(hass.config_entries, "async_schedule_reload") as reload:
        await hass.services.async_call("number", "set_value", {"entity_id": "number.ha_auto_maintenance_update_day", "value": 20}, blocking=True)
        await hass.services.async_call("time", "set_value", {"entity_id": "time.ha_auto_maintenance_update_start", "time": "02:30:00"}, blocking=True)
        await hass.services.async_call("switch", "turn_off", {"entity_id": "switch.ha_auto_maintenance_update_os"}, blocking=True)
        await hass.services.async_call("select", "select_option", {"entity_id": "select.ha_auto_maintenance_reboot_type", "option": "Restart Home Assistant"}, blocking=True)
        await hass.async_block_till_done()
        reload.assert_not_called()
    assert mgr is entry.runtime_data
    assert entry.options["upd_day"] == 20 and mgr.options["upd_day"] == 20
    assert mgr.options["upd_start"] == "02:30:00"
    assert mgr.options["upd_os"] is False
    assert mgr.options["rb_type"] == "ha"
    assert hass.states.get("number.ha_auto_maintenance_update_day").state == "20.0"
    from datetime import datetime
    nxt = mgr.updater.next_run(datetime(2026, 12, 1, tzinfo=dt_util.get_default_time_zone()))
    assert (nxt.day, nxt.hour, nxt.minute) == (20, 2, 30)


async def test_module_change_reloads(hass: HomeAssistant) -> None:
    entry = await _setup(hass)
    with patch.object(hass.config_entries, "async_schedule_reload") as reload:
        hass.config_entries.async_update_entry(entry, options={**entry.options, "mod_reboot": False})
        await hass.async_block_till_done()
        reload.assert_called_once()


async def test_options_menu_exclude_list(hass: HomeAssistant) -> None:
    entry = await _setup(hass)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.MENU
    assert result["menu_options"] == ["exclude_list", "find_watchdogs", "modules"]
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"next_step_id": "exclude_list"})
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"upd_exclude": ["update.foo"]})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert entry.options["upd_exclude"] == ["update.foo"]
    assert entry.options["upd_day"] == 26


async def test_reboot_near_updates_repair(hass: HomeAssistant) -> None:
    await _setup(hass)
    assert ir.async_get(hass).async_get_issue(DOMAIN, "reboot_near_updates") is None
    await hass.services.async_call("number", "set_value", {"entity_id": "number.ha_auto_maintenance_reboot_day", "value": 27}, blocking=True)
    await hass.async_block_till_done()
    assert ir.async_get(hass).async_get_issue(DOMAIN, "reboot_near_updates") is not None
    await hass.services.async_call("number", "set_value", {"entity_id": "number.ha_auto_maintenance_reboot_day", "value": 13}, blocking=True)
    await hass.async_block_till_done()
    assert ir.async_get(hass).async_get_issue(DOMAIN, "reboot_near_updates") is None


def test_reboot_near_updates() -> None:
    assert not reboot_near_updates(dict(DEFAULT_OPTIONS))
    assert reboot_near_updates({**DEFAULT_OPTIONS, "rb_day": 25, "rb_time": "03:00:00"})
    assert reboot_near_updates({**DEFAULT_OPTIONS, "rb_day": 28})  # retry night 27 + 24h


# ---------------------------------------------------------------- updates
async def test_update_run_order_and_reboot(hass: HomeAssistant, install_calls) -> None:
    _add_update(hass, "update.home_assistant_core_update", "hassio", "home_assistant_core_version_latest", features=INSTALL | BACKUP)
    _add_update(hass, "update.home_assistant_supervisor_update", "hassio", "home_assistant_supervisor_version_latest")
    _add_update(hass, "update.mosquitto_update", "hassio", "core_mosquitto_version_latest", name="Mosquitto")
    _add_update(hass, "update.cool_card_update", "hacs", "12345", name="Cool card")
    _add_update(hass, "update.ha_auto_maintenance_update", "hacs", "999", name="HA Auto Maintenance update")
    _add_update(hass, "update.kitchen_switch_firmware", "mqtt", "kitchen_fw", name="Kitchen")
    entry = await _setup(hass)
    mgr = entry.runtime_data
    with patch(f"{SUP}.reboot_host", new=AsyncMock()) as reboot, patch(f"{SUP}.is_supervised", return_value=True):
        assert mgr.updater.start(kind="manual")
        await mgr.updater._task
        await hass.async_block_till_done()
    order = [c["entity_id"] for c in install_calls]
    assert order == [
        "update.home_assistant_core_update",
        "update.mosquitto_update",
        "update.cool_card_update",
        "update.kitchen_switch_firmware",
    ]
    assert install_calls[0].get("backup") is True
    reboot.assert_awaited_once()
    assert mgr.store.data["run"]["state"] == "rebooting"
    # after the reboot HA comes back and the run is marked done
    await mgr.updater.async_on_started()
    assert mgr.store.data["run"]["state"] == "done"


async def test_update_excluded_too_new_and_failed(hass: HomeAssistant, install_calls) -> None:
    _add_update(hass, "update.a_update", "hassio", "a_version_latest", name="A")
    _add_update(hass, "update.fail_update", "hassio", "fail_version_latest", name="Fail")
    _add_update(hass, "update.b_update", "hacs", "1", name="B")
    entry = await _setup(hass, _opts(upd_exclude=["update.b_update"], upd_reboot=False, upd_min_age_apps=0))
    mgr = entry.runtime_data
    mgr.updater.start(kind="manual")
    await mgr.updater._task
    results = {eid: r["result"] for eid, r in mgr.store.data["run"]["results"].items()}
    assert results["update.a_update"] == "installed"
    assert results["update.fail_update"] == "failed"
    assert results["update.b_update"] == "excluded"
    assert mgr.store.data["run"]["state"] == "done"
    assert len([c for c in install_calls if c["entity_id"] == "update.fail_update"]) == 2


async def test_min_release_age(hass: HomeAssistant, install_calls) -> None:
    _add_update(hass, "update.home_assistant_core_update", "hassio", "home_assistant_core_version_latest")
    entry = await _setup(hass, _opts(upd_min_age_system=3, upd_reboot=False))
    mgr = entry.runtime_data
    mgr.updater.start(kind="manual")
    await mgr.updater._task
    assert install_calls == []
    assert mgr.store.data["run"]["results"]["update.home_assistant_core_update"]["result"] == "waiting (too new)"
    # pretend it was first seen 4 days ago
    mgr.store.data["seen"]["update.home_assistant_core_update"]["first"] = (dt_util.utcnow() - timedelta(days=4)).isoformat()
    mgr.updater.start(kind="manual")
    await mgr.updater._task
    assert len(install_calls) == 1


async def test_resume_after_core_restart(hass: HomeAssistant, install_calls) -> None:
    _add_update(hass, "update.home_assistant_core_update", "hassio", "home_assistant_core_version_latest", latest="2.0")
    _add_update(hass, "update.mosquitto_update", "hassio", "core_mosquitto_version_latest")
    entry = await _setup(hass, _opts(upd_reboot=False))
    mgr = entry.runtime_data
    # simulate: run saved with Core installing, then HA restarted and Core is now 2.0
    mgr.store.data["run"] = {
        "kind": "scheduled", "include": "all", "month": "2026-12", "started": dt_util.utcnow().isoformat(),
        "deadline": (dt_util.utcnow() + timedelta(hours=2)).isoformat(), "state": "running",
        "results": {"update.home_assistant_core_update": {"name": "Core", "group": "core", "from": "1.0", "to": "2.0", "result": "installing", "attempts": 1}},
        "current": "update.home_assistant_core_update", "resumes": 0, "installed_any": False, "installed_since_restart": False,
    }
    hass.states.async_set("update.home_assistant_core_update", "off", {"installed_version": "2.0", "latest_version": "2.0", "supported_features": 1})
    await mgr.updater.async_on_started()
    await mgr.updater._task
    run = mgr.store.data["run"]
    assert run["results"]["update.home_assistant_core_update"]["result"] == "installed"
    assert run["results"]["update.mosquitto_update"]["result"] == "installed"
    assert run["resumes"] == 1
    assert run["state"] == "done"


async def test_resume_limit(hass: HomeAssistant) -> None:
    entry = await _setup(hass, _opts(upd_max_resumes=1))
    mgr = entry.runtime_data
    mgr.store.data["run"] = {"kind": "manual", "month": "2026-12", "state": "running", "results": {}, "current": None,
                             "resumes": 1, "deadline": None}
    await mgr.updater.async_on_started()
    assert mgr.store.data["run"]["state"] == "stopped"


async def test_stop_by_deadline(hass: HomeAssistant, install_calls) -> None:
    _add_update(hass, "update.a_update", "hassio", "a_version_latest")
    entry = await _setup(hass)
    mgr = entry.runtime_data
    with patch.object(type(mgr.updater), "_past_deadline", return_value=True):
        mgr.updater.start(kind="manual")
        await mgr.updater._task
    assert mgr.store.data["run"]["state"] == "unfinished"
    assert install_calls == []


async def test_should_start_schedule(hass: HomeAssistant) -> None:
    entry = await _setup(hass)
    up = entry.runtime_data.updater
    tz = dt_util.get_default_time_zone()
    from datetime import datetime
    day26 = datetime(2026, 12, 26, 1, 0, tzinfo=tz)
    day27 = datetime(2026, 12, 27, 1, 0, tzinfo=tz)
    assert up.should_start(day26)
    assert not up.should_start(day27)  # nothing unfinished
    entry.runtime_data.store.data["run"] = {"kind": "scheduled", "month": "2026-12", "state": "unfinished", "results": {}}
    assert up.should_start(day27)
    entry.runtime_data.store.data["run"]["state"] = "done"
    assert not up.should_start(day26)
    entry.runtime_data.set_switch("auto_update", False)
    entry.runtime_data.store.data["run"] = None
    assert not up.should_start(day26)


async def test_run_service_and_button(hass: HomeAssistant, install_calls) -> None:
    _add_update(hass, "update.home_assistant_core_update", "hassio", "home_assistant_core_version_latest")
    _add_update(hass, "update.a_update", "hassio", "a_version_latest")
    entry = await _setup(hass, _opts(upd_reboot=False))
    await hass.services.async_call(DOMAIN, "run_updates", {"include": "apps"}, blocking=True)
    await entry.runtime_data.updater._task
    assert [c["entity_id"] for c in install_calls] == ["update.a_update"]


# --------------------------------------------------------------- watchdog
async def test_watchdog_restarts_addon(hass: HomeAssistant) -> None:
    eid = "binary_sensor.z2m_shop_bridge_connection_state"
    hass.states.async_set(eid, "on")
    entry = await _setup(hass, subentries=[_wd_sub()])
    mgr = entry.runtime_data
    assert hass.states.get("switch.ha_auto_maintenance_watchdog_shop").state == "on"
    assert hass.states.get("sensor.ha_auto_maintenance_watchdog_shop_status").state == "OK"
    with patch(f"{SUP}.restart_addon", new=AsyncMock()) as restart:
        hass.states.async_set(eid, "off")
        await hass.async_block_till_done()
        assert hass.states.get("sensor.ha_auto_maintenance_watchdog_shop_status").state == "Down"
        async_fire_time_changed(hass, dt_util.utcnow() + timedelta(minutes=6))
        await hass.async_block_till_done()
        restart.assert_awaited_once_with(hass, "z2m_shop")
    assert hass.states.get("sensor.ha_auto_maintenance_watchdog_shop_restarts_today").state == "1"
    hass.states.async_set(eid, "on")
    await hass.async_block_till_done()
    assert mgr.watchdogs[next(iter(mgr.watchdogs))].status == "OK"


async def test_watchdog_holds_off_while_updating(hass: HomeAssistant) -> None:
    eid = "binary_sensor.z2m_shop_bridge_connection_state"
    hass.states.async_set(eid, "on")
    hass.states.async_set("update.zigbee_ota", "on", {"in_progress": 40})
    await _setup(hass, subentries=[_wd_sub()])
    with patch(f"{SUP}.restart_addon", new=AsyncMock()) as restart:
        hass.states.async_set(eid, "off")
        await hass.async_block_till_done()
        async_fire_time_changed(hass, dt_util.utcnow() + timedelta(minutes=6))
        await hass.async_block_till_done()
        restart.assert_not_awaited()
        assert hass.states.get("sensor.ha_auto_maintenance_watchdog_shop_status").state.startswith("Waiting")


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
    await hass.services.async_call("switch", "turn_off", {"entity_id": "switch.ha_auto_maintenance_watchdog_shop"}, blocking=True)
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
        assert result["type"] is FlowResultType.FORM
        result = await hass.config_entries.subentries.async_configure(
            result["flow_id"],
            {"name": "Barn", "entity_id": "binary_sensor.barn_bridge", "bad_states": ["off"], "addon": "z2m_barn",
             "down_for": 5, "cooldown": 10, "max_per_hour": 3, "escalate": False, "escalate_hours": 12},
        )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert hass.states.get("switch.ha_auto_maintenance_watchdog_barn") is not None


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


# --------------------------------------------------------- reboot / core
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
    for e in ("number.ha_auto_maintenance_watchdog_shop_down_for", "number.ha_auto_maintenance_watchdog_shop_cooldown",
              "number.ha_auto_maintenance_watchdog_shop_max_per_hour", "number.ha_auto_maintenance_watchdog_shop_escalate_hours",
              "switch.ha_auto_maintenance_watchdog_shop_escalate"):
        assert hass.states.get(e) is not None, e
    with patch.object(hass.config_entries, "async_schedule_reload") as reload:
        await hass.services.async_call("number", "set_value", {"entity_id": "number.ha_auto_maintenance_watchdog_shop_down_for", "value": 2}, blocking=True)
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
