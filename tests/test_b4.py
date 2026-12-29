"""Tests for 0.2.0b4: test-box findings (Dec 5 2026)."""

from __future__ import annotations

import asyncio
from datetime import timedelta
import logging
from types import SimpleNamespace
from unittest.mock import AsyncMock, PropertyMock, patch

from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

from homeassistant.const import EVENT_HOMEASSISTANT_STARTED
from homeassistant.core import CoreState, HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import issue_registry as ir
from homeassistant.util import dt as dt_util

from custom_components.ha_auto_maintenance import updates as upd_mod
from custom_components.ha_auto_maintenance.const import DOMAIN, ITEM_ATTEMPTS

from .conftest import SUP, _add_device_update, _add_update, _opts, _setup
from .test_updates import _run, lane_install  # noqa: F401 (fixture)


def _local_hhmm(delta: timedelta) -> str:
    return f"{dt_util.as_local(dt_util.now() + delta):%H:%M:00}"


# ------------------------------------------------- 1. Find watchdogs
async def test_find_watchdogs_never_drops_a_ticked_item(hass: HomeAssistant) -> None:
    hass.states.async_set("binary_sensor.fake_bridge_connection_state", "on", {"friendly_name": "Fake Bridge Connection state"})
    entry = await _setup(hass)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"next_step_id": "find_watchdogs"})
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"watchdogs": ["binary_sensor.fake_bridge_connection_state"]}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"watchdogs": "no_addon"}
    assert "Fake Bridge" in result["description_placeholders"]["names"]
    assert not [s for s in entry.subentries.values() if s.subentry_type == "watchdog"]


# --------------------------------------------- 2. add-on dropdown names
async def test_add_watchdog_dropdown_shows_names(hass: HomeAssistant) -> None:
    entry = await _setup(hass)
    with patch(f"{SUP}.addons", return_value={"core_configurator": "File editor", "core_mosquitto": "Mosquitto broker"}):
        result = await hass.config_entries.subentries.async_init((entry.entry_id, "watchdog"), context={"source": "user"})
        result = await hass.config_entries.subentries.async_configure(result["flow_id"], {"next_step_id": "addon"})
    field = next(v for k, v in result["data_schema"].schema.items() if str(k) == "addon")
    cfg = field.config
    assert {o["label"] for o in cfg["options"]} == {"File editor", "Mosquitto broker"}
    assert cfg["custom_value"] is False


# ------------------------------------------ 3. finished lanes say done
async def test_finished_lane_shows_done(hass: HomeAssistant, lane_install) -> None:  # noqa: F811
    mqtt = MockConfigEntry(domain="mqtt", title="Mosquitto broker")
    mqtt.add_to_hass(hass)
    await _add_device_update(hass, "update.a_bridge", "mqtt", "ab", entry=mqtt, device_ident="a_bridge", device_name="Bridge A")
    await _add_device_update(hass, "update.a1", "mqtt", "a1", entry=mqtt, device_ident="a1", via="a_bridge")
    await _add_device_update(hass, "update.lamp", "shelly", "s1")
    entry = await _setup(hass)
    upd = entry.runtime_data.updaters["other"]
    texts: list[str] = []
    orig = entry.runtime_data.tracker.progress

    def capture(kind, title, message, done=False):
        texts.append(message)
        return orig(kind, title, message, done=done)

    with patch.object(entry.runtime_data.tracker, "progress", side_effect=capture):
        await _run(upd)
    assert any("**Bridge A**: ✓ done – 2 installed" in t for t in texts)
    assert any("**Other devices**: ✓ done – 1 installed" in t for t in texts)


# ------------------------------------ 4. startup listener removed once
async def test_no_listener_error_on_unload_after_start(hass: HomeAssistant, caplog) -> None:
    hass.set_state(CoreState.starting)
    entry = await _setup(hass)
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await hass.async_block_till_done()
    hass.set_state(CoreState.running)
    caplog.set_level(logging.ERROR)
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert "Unable to remove unknown job listener" not in caplog.text


# -------------------------------------------- 5. waiting is explained
async def test_waiting_for_another_install_is_logged(hass: HomeAssistant, monkeypatch) -> None:
    monkeypatch.setattr(upd_mod, "WAIT_LOG_AFTER", 0)
    await _add_device_update(hass, "update.slow", "shelly", "slow", name="Slow firmware")
    entry = await _setup(hass)
    upd = entry.runtime_data.updaters["other"]
    st = hass.states.get("update.slow")
    hass.states.async_set("update.slow", "on", {**st.attributes, "in_progress": 42})
    logs: list[str] = []
    statuses: list[str] = []
    orig_status = upd._set_status

    def status(text):
        statuses.append(text)
        orig_status(text)

    async def finish():
        await asyncio.sleep(0.05)
        hass.states.async_set("update.slow", "off", {**st.attributes, "in_progress": False})

    task = asyncio.create_task(finish())
    with patch.object(entry.runtime_data.tracker, "log", side_effect=lambda m, *a: logs.append(m)), \
            patch.object(upd, "_set_status", side_effect=status), patch.object(upd_mod, "POLL", 0.01):
        assert await upd._wait_idle({}, "other", "Lamp")
    await task
    assert any("waiting for Slow firmware to finish before starting Lamp" in m for m in logs)
    assert "Waiting for Slow firmware to finish" in statuses
    assert statuses[-1] == "Installing"


# --------------------------------------------------- 6. backups repair
def _backup_manager(recurrence: str, agents: list[str]):
    from homeassistant.components.backup.config import ScheduleRecurrence

    data = SimpleNamespace(
        schedule=SimpleNamespace(recurrence=ScheduleRecurrence(recurrence)),
        create_backup=SimpleNamespace(agent_ids=agents),
    )
    return SimpleNamespace(config=SimpleNamespace(data=data))


async def test_backups_not_set_up_repair(hass: HomeAssistant) -> None:
    entry = await _setup(hass)
    mgr = entry.runtime_data
    reg = ir.async_get(hass)
    target = "homeassistant.components.backup.async_get_manager"
    with patch(target, return_value=_backup_manager("never", [])):
        mgr._check_backups()
    assert reg.async_get_issue(DOMAIN, "backups_not_set_up")
    with patch(target, return_value=_backup_manager("daily", ["backup.local"])):
        mgr._check_backups()
    assert reg.async_get_issue(DOMAIN, "backups_not_set_up") is None
    # backup integration not loaded: no opinion, nothing raised
    with patch(target, side_effect=RuntimeError("not loaded")):
        mgr._check_backups()
    assert reg.async_get_issue(DOMAIN, "backups_not_set_up") is None


# ------------------------------------------------ 7. next run explains
async def test_next_run_note_explains_done_month(hass: HomeAssistant) -> None:
    entry = await _setup(hass)
    upd = entry.runtime_data.updaters["other"]
    upd.run = {"kind": "scheduled", "month": f"{dt_util.now():%Y-%m}", "state": "done",
               "finished": dt_util.utcnow().isoformat(), "results": {}}
    entry.runtime_data.async_notify_entities()
    await hass.async_block_till_done()
    note = hass.states.get("sensor.auto_maintenance_other_updates_next_run").attributes["note"]
    assert "This month's run is done" in note and "Run now" in note


# ------------------------------------------- 8. missed start catch-up
async def test_missed_start_runs_when_ha_comes_back(hass: HomeAssistant, install_calls) -> None:
    await _add_device_update(hass, "update.lamp", "shelly", "s1")
    today = dt_util.now().day
    if today > 28:
        return  # day of month is limited to 1–28
    entry = await _setup(hass, _opts(other_day=today, other_start=_local_hhmm(timedelta(minutes=-30)),
                                     other_stop=_local_hhmm(timedelta(hours=2))))
    mgr = entry.runtime_data
    upd = mgr.updaters["other"]
    # set up while HA is running (install / reload): the missed start is
    # picked up straight away
    await hass.async_block_till_done()
    if upd.active:
        await upd._task
    assert upd.run["kind"] == "scheduled" and upd.run["state"] == "done"
    assert [c["entity_id"] for c in install_calls] == ["update.lamp"]
    # this month's run is done: no second start
    mgr._catch_up_missed()
    assert not upd.active


async def test_missed_start_not_after_window(hass: HomeAssistant) -> None:
    today = dt_util.now().day
    if today > 28:
        return
    entry = await _setup(hass, _opts(other_day=today, other_start=_local_hhmm(timedelta(hours=-3)),
                                     other_stop=_local_hhmm(timedelta(hours=-2))))
    entry.runtime_data._catch_up_missed()
    assert not entry.runtime_data.updaters["other"].active


async def test_other_waits_while_os_waits_to_resume(hass: HomeAssistant, install_calls) -> None:
    await _add_device_update(hass, "update.lamp", "shelly", "s1")
    entry = await _setup(hass)
    os_upd = entry.runtime_data.updaters["os"]
    other = entry.runtime_data.updaters["other"]
    os_upd.run = {"kind": "scheduled", "month": "2026-12", "state": "running", "results": {}, "current": {}}
    with patch.object(upd_mod, "POLL", 0.01):
        assert other.start()
        await asyncio.sleep(0.05)
        assert other.status == "Waiting for OS Updates to finish"
        assert install_calls == []
        os_upd.run["state"] = "done"
        await other._task
    assert [c["entity_id"] for c in install_calls] == ["update.lamp"]


# ------------------------------------- 9. resuming status after restart
async def test_status_says_resuming_after_restart(hass: HomeAssistant) -> None:
    entry = await _setup(hass)
    mgr = entry.runtime_data
    upd = mgr.updaters["os"]
    upd.run = {"kind": "scheduled", "month": "2026-12", "state": "running", "results": {}, "current": {}}
    mgr._start_running(resume=True)
    assert upd.status.startswith("Resuming at ") and upd.status.endswith("(after restart)")


# ----------------------------------------- 10. OS staged -> reboot -> check
def _os_entities(hass):
    _add_update(hass, "update.home_assistant_operating_system_update", "hassio",
                "home_assistant_os_version_latest", installed="18.3", latest="18.4")


async def test_os_staged_reboots_and_checks_version(hass: HomeAssistant, install_calls, monkeypatch) -> None:
    monkeypatch.setattr(upd_mod, "OS_REBOOT_WAIT", 0)
    _os_entities(hass)
    entry = await _setup(hass)
    upd = entry.runtime_data.updaters["os"]
    with patch(f"{SUP}.is_haos", return_value=True), patch(f"{SUP}.os_version", return_value="18.3"), \
            patch(f"{SUP}.reboot_host", new=AsyncMock()) as reboot:
        await _run(upd)
        reboot.assert_awaited_once()
    res = upd.run["results"]["update.home_assistant_operating_system_update"]
    assert res["result"] == "installing" and upd.run["state"] == "running" and upd.run["planned_restart"]
    with patch(f"{SUP}.is_haos", return_value=True), patch(f"{SUP}.os_version", return_value="18.4"):
        await upd.async_on_started()
        await upd._task
    res = upd.run["results"]["update.home_assistant_operating_system_update"]
    assert res["result"] == "installed" and upd.run["state"] == "done" and upd.run["resumes"] == 0
    assert len(install_calls) == 1


async def test_os_fell_back_is_failed_not_retried(hass: HomeAssistant, install_calls, monkeypatch) -> None:
    monkeypatch.setattr(upd_mod, "OS_REBOOT_WAIT", 0)
    _os_entities(hass)
    entry = await _setup(hass)
    upd = entry.runtime_data.updaters["os"]
    with patch(f"{SUP}.is_haos", return_value=True), patch(f"{SUP}.os_version", return_value="18.3"), \
            patch(f"{SUP}.reboot_host", new=AsyncMock()):
        await _run(upd)
        # came back on the old slot: the entity shows the update again
        hass.states.async_set("update.home_assistant_operating_system_update", "on",
                              {**hass.states.get("update.home_assistant_operating_system_update").attributes,
                               "installed_version": "18.3"})
        await upd.async_on_started()
        await upd._task
    res = upd.run["results"]["update.home_assistant_operating_system_update"]
    assert res["result"] == "failed" and res["attempts"] == ITEM_ATTEMPTS
    assert "Still running 18.3" in res["error"]
    assert len(install_calls) == 1  # not installed / rebooted again


async def test_os_already_running_new_version_no_reboot(hass: HomeAssistant, install_calls) -> None:
    _os_entities(hass)
    entry = await _setup(hass)
    upd = entry.runtime_data.updaters["os"]
    with patch(f"{SUP}.is_haos", return_value=True), patch(f"{SUP}.os_version", return_value="18.4"), \
            patch(f"{SUP}.reboot_host", new=AsyncMock()) as reboot:
        await _run(upd)
        reboot.assert_not_awaited()
    assert upd.run["state"] == "done"


async def test_os_reboot_waits_while_on_battery(hass: HomeAssistant, install_calls, monkeypatch) -> None:
    monkeypatch.setattr(upd_mod, "OS_REBOOT_WAIT", 0)
    _os_entities(hass)
    entry = await _setup(hass)
    mgr = entry.runtime_data
    upd = mgr.updaters["os"]
    on_batt = {"v": True}

    def battery():  # on battery only once the OS install has started
        return on_batt["v"] and "installing" in str((upd.run or {}).get("results"))

    with patch(f"{SUP}.is_haos", return_value=True), patch(f"{SUP}.os_version", return_value="18.3"), \
            patch(f"{SUP}.reboot_host", new=AsyncMock()) as reboot, \
            patch.object(mgr, "on_battery", side_effect=battery), patch.object(upd_mod, "POLL", 0.01):
        assert upd.start()
        for _ in range(500):
            if upd.status == "Reboot postponed: running on UPS battery":
                break
            await asyncio.sleep(0.005)
        assert upd.status == "Reboot postponed: running on UPS battery"
        reboot.assert_not_awaited()
        on_batt["v"] = False
        await upd._task
        reboot.assert_awaited_once()


async def test_os_staged_on_battery_too_long_is_failed(hass: HomeAssistant, install_calls, monkeypatch) -> None:
    monkeypatch.setattr(upd_mod, "OS_REBOOT_WAIT", 0)
    _os_entities(hass)
    entry = await _setup(hass)
    mgr = entry.runtime_data
    upd = mgr.updaters["os"]

    def battery():
        return "installing" in str((upd.run or {}).get("results"))

    # Run now (no window): gives up after the item timeout – 0 once the OS is staged
    timeout = PropertyMock(side_effect=lambda: 0 if "os_switch" in (upd.run or {}) else 30)
    with patch(f"{SUP}.is_haos", return_value=True), patch(f"{SUP}.os_version", return_value="18.3"), \
            patch(f"{SUP}.reboot_host", new=AsyncMock()) as reboot, patch.object(mgr, "on_battery", side_effect=battery), \
            patch.object(upd_mod.Updater, "timeout_min", new_callable=lambda: timeout):
        await _run(upd)
        reboot.assert_not_awaited()
    res = upd.run["results"]["update.home_assistant_operating_system_update"]
    assert res["result"] == "failed" and "UPS battery" in res["error"]
    assert "os_switch" not in upd.run and not upd.run.get("planned_restart")


# ------------------------------------------ 11. Marketplace + order stages
async def test_marketplace_order_reboot_after_last_phase1_stage(hass: HomeAssistant, lane_install) -> None:  # noqa: F811
    _add_update(hass, "update.mosquitto_update", "hassio", "core_mosquitto_version_latest")
    _add_update(hass, "update.card_update", "marketplace", "card1")
    await _add_device_update(hass, "update.demo_fw", "demo", "d1")
    mqtt = MockConfigEntry(domain="mqtt", title="Mosquitto broker")
    mqtt.add_to_hass(hass)
    await _add_device_update(hass, "update.bridge_a", "mqtt", "ba", entry=mqtt, device_ident="bridge_a")
    await _add_device_update(hass, "update.a1", "mqtt", "a1", entry=mqtt, device_ident="a1", via="bridge_a")
    entry = await _setup(hass, _opts(other_addon_order=1, other_marketplace_order=2,
                                     other_int_order={"demo": 1, "mqtt": 3}))
    upd = entry.runtime_data.updaters["other"]
    with patch(f"{SUP}.reboot_host", new=AsyncMock()) as reboot, patch(f"{SUP}.is_supervised", return_value=True):
        await _run(upd)
        reboot.assert_awaited_once()
    # stage 1: add-on, then demo lane; stage 2: Marketplace, then the reboot
    assert lane_install["order"] == ["update.mosquitto_update", "update.demo_fw", "update.card_update"]
    await upd.async_on_started()
    await upd._task
    assert set(lane_install["order"][3:]) == {"update.bridge_a", "update.a1"}
    assert upd.run["state"] == "done"


async def test_marketplace_first_addons_later_one_reboot(hass: HomeAssistant, lane_install) -> None:  # noqa: F811
    _add_update(hass, "update.mosquitto_update", "hassio", "core_mosquitto_version_latest")
    _add_update(hass, "update.card_update", "marketplace", "card1")
    await _add_device_update(hass, "update.demo_fw", "demo", "d1")
    entry = await _setup(hass, _opts(other_addon_order=2, other_marketplace_order=1, other_int_order={"demo": 1}))
    upd = entry.runtime_data.updaters["other"]
    with patch(f"{SUP}.reboot_host", new=AsyncMock()) as reboot, patch(f"{SUP}.is_supervised", return_value=True):
        await _run(upd)
        reboot.assert_awaited_once()  # only after the add-on stage, not after the Marketplace
    assert lane_install["order"] == ["update.card_update", "update.demo_fw", "update.mosquitto_update"]
    await upd.async_on_started()
    await upd._task
    assert upd.run["state"] == "done"


async def test_hacs_options_and_results_move_to_marketplace(hass: HomeAssistant) -> None:
    entry = MockConfigEntry(domain=DOMAIN, title="HA Auto Maintenance", data={},
                            options={**_opts(), "other_hacs": False, "other_hacs_age": 2})
    for key in ("other_marketplace", "other_marketplace_age"):
        entry.options.pop(key, None) if isinstance(entry.options, dict) else None
    entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(
        entry, options={k: v for k, v in entry.options.items() if not k.startswith("other_marketplace")}
    )
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    o = entry.options
    assert o["other_marketplace"] is False and o["other_marketplace_age"] == 2
    assert "other_hacs" not in o and "other_hacs_age" not in o
    assert hass.states.get("switch.auto_maintenance_other_updates_marketplace_update").state == "off"
    assert hass.states.get("switch.ha_auto_maintenance_other_hacs") is None


def test_store_hacs_group_renamed() -> None:
    from custom_components.ha_auto_maintenance.migrate import migrate_store

    data = {"run_other": {"results": {"update.card": {"group": "hacs", "result": "installed"}}}, "switches": {}}
    assert migrate_store(data)
    assert data["run_other"]["results"]["update.card"]["group"] == "marketplace"


# ------------------------------------------------ 12. pending follows live
async def test_pending_recounts_when_update_entities_change(hass: HomeAssistant) -> None:
    entry = await _setup(hass)
    assert hass.states.get("sensor.auto_maintenance_other_updates_pending_updates").state == "0"
    await _add_device_update(hass, "update.lamp", "shelly", "s1")
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=5))
    await hass.async_block_till_done()
    assert hass.states.get("sensor.auto_maintenance_other_updates_pending_updates").state == "1"
    assert entry.runtime_data._refresh_unsub is None
