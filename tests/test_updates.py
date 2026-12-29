"""Tests for the 0.2 update engine: OS / Other Updates, phases, lanes."""

from __future__ import annotations

import asyncio
from datetime import timedelta
from unittest.mock import AsyncMock, patch

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.helpers import issue_registry as ir
from homeassistant.util import dt as dt_util

from custom_components.ha_auto_maintenance.const import DOMAIN

from .conftest import BACKUP, INSTALL, SUP, _add_device_update, _add_update, _Clock, _opts, _setup, _wd_sub


@pytest.fixture
def lane_install(hass: HomeAssistant):
    """Fake update.install that takes a moment and records overlap."""
    state = {"active": set(), "max_overall": 0, "order": [], "calls": []}

    async def _install(call: ServiceCall) -> None:
        eid = call.data["entity_id"]
        eid = eid[0] if isinstance(eid, list) else eid
        state["calls"].append(dict(call.data))
        state["order"].append(eid)
        state["active"].add(eid)
        state["max_overall"] = max(state["max_overall"], len(state["active"]))
        st = hass.states.get(eid)
        hass.states.async_set(eid, "on", {**st.attributes, "in_progress": True})
        await asyncio.sleep(0.02)
        st = hass.states.get(eid)
        hass.states.async_set(eid, "off", {**st.attributes, "in_progress": False, "installed_version": st.attributes["latest_version"]})
        state["active"].discard(eid)

    hass.services.async_register("update", "install", _install)
    return state


async def _run(upd) -> None:
    assert upd.start(kind="manual")
    await upd._task


# ----------------------------------------------------------- OS Updates
async def test_os_updates_core_then_os_only(hass: HomeAssistant, install_calls) -> None:
    _add_update(hass, "update.home_assistant_core_update", "hassio", "home_assistant_core_version_latest", features=INSTALL | BACKUP)
    _add_update(hass, "update.home_assistant_operating_system_update", "hassio", "home_assistant_os_version_latest")
    _add_update(hass, "update.mosquitto_update", "hassio", "core_mosquitto_version_latest")
    entry = await _setup(hass)
    await _run(entry.runtime_data.updaters["os"])
    assert [c["entity_id"] for c in install_calls] == [
        "update.home_assistant_core_update", "update.home_assistant_operating_system_update"
    ]
    assert install_calls[0]["backup"] is True
    assert entry.runtime_data.updaters["os"].run["state"] == "done"
    assert entry.runtime_data.store.data["history_os"][-1]["result"] == "done"


# -------------------------------------------------------- Other Updates
async def test_phase1_then_reboot_then_lanes(hass: HomeAssistant, lane_install) -> None:
    _add_update(hass, "update.mosquitto_update", "hassio", "core_mosquitto_version_latest", features=INSTALL | BACKUP)
    _add_update(hass, "update.card_update", "marketplace", "card1")
    z2m = MockConfigEntry(domain="mqtt", title="Mosquitto broker")
    z2m.add_to_hass(hass)
    await _add_device_update(hass, "update.bridge_a_fw", "mqtt", "ba", entry=z2m, device_ident="bridge_a")
    await _add_device_update(hass, "update.kitchen_fw", "mqtt", "k1", entry=z2m, device_ident="kitchen", via="bridge_a")
    entry = await _setup(hass)
    mgr = entry.runtime_data
    upd = mgr.updaters["other"]
    with patch(f"{SUP}.reboot_host", new=AsyncMock()) as reboot, patch(f"{SUP}.is_supervised", return_value=True):
        await _run(upd)
        reboot.assert_awaited_once()
    # phase 1 done, firmware not started yet, run waiting to resume
    assert lane_install["order"] == ["update.mosquitto_update", "update.card_update"]
    assert lane_install["calls"][0]["backup"] is True
    assert upd.run["state"] == "running" and upd.run["planned_restart"]
    await upd.async_on_started()
    await upd._task
    assert set(lane_install["order"][2:]) == {"update.bridge_a_fw", "update.kitchen_fw"}
    assert upd.run["state"] == "done"
    assert upd.run["resumes"] == 0  # planned reboot doesn't count


async def test_lanes_parallel_one_per_network(hass: HomeAssistant, lane_install) -> None:
    mqtt = MockConfigEntry(domain="mqtt", title="Mosquitto broker")
    mqtt.add_to_hass(hass)
    for bridge in ("pool", "barn"):
        await _add_device_update(hass, f"update.{bridge}_bridge", "mqtt", f"{bridge}b", entry=mqtt, device_ident=f"{bridge}_bridge")
        for n in range(3):
            await _add_device_update(hass, f"update.{bridge}_{n}", "mqtt", f"{bridge}{n}", entry=mqtt,
                                     device_ident=f"{bridge}_{n}", via=f"{bridge}_bridge")
    zha = MockConfigEntry(domain="zha", title="ZBT-1")
    zha.add_to_hass(hass)
    for n in range(3):
        await _add_device_update(hass, f"update.house_{n}", "zha", f"h{n}", entry=zha, device_ident=f"h{n}")
    await _add_device_update(hass, "update.lamp_fw", "shelly", "s1")
    entry = await _setup(hass)
    upd = entry.runtime_data.updaters["other"]
    lanes = {it["lane_name"] for it in upd._items()}
    assert lanes == {"pool_bridge", "barn_bridge", "ZHA ZBT-1", "Other devices"}

    per_lane_max: dict[str, int] = {}
    orig = lane_install

    async def watch():
        while upd.active:
            active = list(orig["active"])
            counts: dict[str, int] = {}
            for eid in active:
                lane = upd.lane_for(eid, "integration")[0]
                counts[lane] = counts.get(lane, 0) + 1
            for k, v in counts.items():
                per_lane_max[k] = max(per_lane_max.get(k, 0), v)
            await asyncio.sleep(0.001)

    assert upd.start(kind="manual")
    watcher = asyncio.create_task(watch())
    await upd._task
    await watcher
    assert len(lane_install["order"]) == 12
    assert max(per_lane_max.values()) == 1  # one at a time per network
    assert lane_install["max_overall"] > 1  # networks in parallel
    assert upd.run["state"] == "done"


async def test_mode_off_and_anytime_window(hass: HomeAssistant, lane_install) -> None:
    await _add_device_update(hass, "update.kitchen_fw", "mqtt", "k1", device_ident="kitchen")
    await _add_device_update(hass, "update.u7", "unifi", "u7")
    await _add_device_update(hass, "update.lamp", "shelly", "s1")
    entry = await _setup(hass, _opts(other_int_mode={"mqtt": "anytime", "unifi": "off", "shelly": "night"}))
    upd = entry.runtime_data.updaters["other"]
    # scheduled run whose night window is already over, any-time days still left
    now = dt_util.utcnow()
    assert upd.start(kind="manual")
    upd.run["nights"] = [((now - timedelta(hours=10)).isoformat(), (now - timedelta(hours=5)).isoformat())]
    upd.run["anytime_until"] = (now + timedelta(days=3)).isoformat()
    upd.run["kind"] = "scheduled"
    await upd._task
    assert lane_install["order"] == ["update.kitchen_fw"]  # any time only; UniFi off; Shelly waits for night
    assert upd.run["state"] == "unfinished"
    assert "left for next time" in upd.run["reason"]


async def test_age_per_version_and_catchup(hass: HomeAssistant, lane_install) -> None:
    for n in range(2):
        await _add_device_update(hass, f"update.sw_{n}", "mqtt", f"sw{n}", device_ident=f"sw{n}", latest="16909060")
    await _add_device_update(hass, "update.new_sw", "mqtt", "new", device_ident="new", latest="17000000")
    entry = await _setup(hass, _opts(other_int_age={"mqtt": 5}, other_catchup=2))
    mgr = entry.runtime_data
    upd = mgr.updaters["other"]
    upd.record_seen()
    old = (dt_util.utcnow() - timedelta(days=6)).isoformat()
    mgr.store.data["seen_v"]["i:mqtt:16909060"] = old  # shared by every device on that version
    mgr.store.data["waiting_since"]["update.new_sw"] = (dt_util.utcnow() - timedelta(days=11)).isoformat()
    plans = {p["name"]: p["plan"] for p in upd.preview()}
    assert plans["update.sw_0"] == plans["update.sw_1"] == "will install (any time)"
    assert plans["update.new_sw"].startswith("will install") and "catch-up" in plans["update.new_sw"]
    await _run(upd)
    assert set(lane_install["order"]) == {"update.sw_0", "update.sw_1", "update.new_sw"}
    assert upd.run["results"]["update.new_sw"]["catchup"] is True
    assert any("catch-up" in x for x in upd.history[-1]["installed"])


async def test_catchup_zero_means_never(hass: HomeAssistant, lane_install) -> None:
    await _add_device_update(hass, "update.new_sw", "mqtt", "new", device_ident="new", latest="17000000")
    entry = await _setup(hass, _opts(other_int_age={"mqtt": 5}, other_catchup=0))
    mgr = entry.runtime_data
    upd = mgr.updaters["other"]
    upd.record_seen()
    mgr.store.data["waiting_since"]["update.new_sw"] = (dt_util.utcnow() - timedelta(days=60)).isoformat()
    await _run(upd)
    assert lane_install["order"] == []
    assert upd.run["results"]["update.new_sw"]["result"] == "waiting (too new)"


async def test_refresh_before_failed(hass: HomeAssistant) -> None:
    await _add_device_update(hass, "update.slzb_core", "smlight", "slzb")
    refreshed = []

    async def _install(call: ServiceCall) -> None:
        pass  # installs, but the entity keeps showing the old version

    async def _refresh(call: ServiceCall) -> None:
        refreshed.append(call.data["entity_id"])
        st = hass.states.get("update.slzb_core")
        hass.states.async_set("update.slzb_core", "off", {**st.attributes, "installed_version": "1.1"})

    hass.services.async_register("update", "install", _install)
    hass.services.async_register("homeassistant", "update_entity", _refresh)
    entry = await _setup(hass)
    upd = entry.runtime_data.updaters["other"]
    await _run(upd)
    assert refreshed
    assert upd.run["results"]["update.slzb_core"]["result"] == "installed"


async def test_os_and_other_never_together(hass: HomeAssistant, lane_install) -> None:
    _add_update(hass, "update.home_assistant_core_update", "hassio", "home_assistant_core_version_latest")
    await _add_device_update(hass, "update.lamp", "shelly", "s1")
    entry = await _setup(hass)
    mgr = entry.runtime_data
    await hass.services.async_call(DOMAIN, "run_updates", {"include": "all"}, blocking=True)
    await asyncio.gather(mgr.updaters["os"]._task, mgr.updaters["other"]._task)
    assert lane_install["order"] == ["update.home_assistant_core_update", "update.lamp"]
    assert lane_install["max_overall"] == 1


async def test_health_failure_stops_all_lanes(hass: HomeAssistant, lane_install) -> None:
    eid = "binary_sensor.z2m_shop_bridge_connection_state"
    hass.states.async_set(eid, "on")
    mqtt = MockConfigEntry(domain="mqtt", title="Mosquitto broker")
    mqtt.add_to_hass(hass)
    from homeassistant.helpers import device_registry as dr

    dr.async_get(hass).async_get_or_create(config_entry_id=mqtt.entry_id, identifiers={("mqtt", "bridge")}, name="Bridge")
    for n in range(3):
        await _add_device_update(hass, f"update.z_{n}", "mqtt", f"z{n}", entry=mqtt, device_ident=f"z{n}", via="bridge")
    entry = await _setup(hass, _opts(health_wait=1), subentries=[_wd_sub()])
    upd = entry.runtime_data.updaters["other"]

    with patch.object(type(entry.runtime_data), "unhealthy_entities",
                      lambda self: [eid] if lane_install["order"] else []), \
         patch("custom_components.ha_auto_maintenance.updates.dt_util.utcnow", side_effect=_Clock()), \
         patch(f"{SUP}.reboot_host", new=AsyncMock()) as reboot:
        await _run(upd)
    assert len(lane_install["order"]) == 1
    assert upd.run["state"] == "stopped"
    reboot.assert_not_awaited()
    assert ir.async_get(hass).async_get_issue(DOMAIN, "health_check_failed") is not None


async def test_ups_postpones_run(hass: HomeAssistant, lane_install) -> None:
    await _add_device_update(hass, "update.lamp", "shelly", "s1")
    hass.states.async_set("binary_sensor.ups_on_battery", "on", {"friendly_name": "UPS on battery"})
    entry = await _setup(hass, _opts(ups_entity="binary_sensor.ups_on_battery"))
    upd = entry.runtime_data.updaters["other"]
    await _run(upd)
    assert lane_install["order"] == []
    assert upd.run["state"] == "unfinished" and "battery" in upd.run["reason"]


async def test_run_end_email_on_problems(hass: HomeAssistant) -> None:
    _add_update(hass, "update.fail_update", "hassio", "fail_version_latest", name="Fail")

    async def _install(call: ServiceCall) -> None:
        raise RuntimeError("boom")

    hass.services.async_register("update", "install", _install)
    entry = await _setup(hass, _opts(smtp_host="smtp.example.com", email_to="t@example.com", email_enabled=True))
    mgr = entry.runtime_data
    with patch.object(mgr.notifier, "async_send", AsyncMock(return_value=True)) as send:
        await _run(mgr.updaters["other"])
        await hass.async_block_till_done()
    assert send.await_count == 1
    subject, body = send.await_args.args
    assert subject.startswith("Other Updates:")
    assert "Fail" in body


async def test_run_end_no_email_when_all_good(hass: HomeAssistant, lane_install) -> None:
    await _add_device_update(hass, "update.lamp", "shelly", "s1")
    entry = await _setup(hass, _opts(smtp_host="smtp.example.com", email_to="t@example.com", email_enabled=True))
    mgr = entry.runtime_data
    with patch.object(mgr.notifier, "async_send", AsyncMock(return_value=True)) as send:
        await _run(mgr.updaters["other"])
        await hass.async_block_till_done()
    send.assert_not_awaited()
    mgr.options["email_summary"] = "every"
    _ = await _add_device_update(hass, "update.lamp2", "shelly", "s2")
    with patch.object(mgr.notifier, "async_send", AsyncMock(return_value=True)) as send:
        await _run(mgr.updaters["other"])
        await hass.async_block_till_done()
    assert send.await_count == 1


# -------------------------------------------------------------- watchdogs
async def test_watchdog_holds_off_only_for_own_network(hass: HomeAssistant, freezer) -> None:
    mqtt = MockConfigEntry(domain="mqtt", title="Mosquitto broker")
    mqtt.add_to_hass(hass)
    from homeassistant.helpers import device_registry as dr, entity_registry as er

    for b in ("pool", "barn"):
        dev = dr.async_get(hass).async_get_or_create(config_entry_id=mqtt.entry_id, identifiers={("mqtt", f"{b}_bridge")}, name=f"{b} bridge")
        er.async_get(hass).async_get_or_create("binary_sensor", "mqtt", f"{b}_conn", config_entry=mqtt, device_id=dev.id,
                                               suggested_object_id=f"{b}_bridge_connection_state")
        hass.states.async_set(f"binary_sensor.{b}_bridge_connection_state", "on")
    await _add_device_update(hass, "update.pool_light", "mqtt", "pl", entry=mqtt, device_ident="pool_light", via="pool_bridge")
    st = hass.states.get("update.pool_light")
    hass.states.async_set("update.pool_light", "on", {**st.attributes, "in_progress": 40})  # OTA on Pool
    entry = await _setup(hass, subentries=[
        _wd_sub("Pool", "binary_sensor.pool_bridge_connection_state", "z2m_pool"),
        _wd_sub("Barn", "binary_sensor.barn_bridge_connection_state", "z2m_barn"),
    ])
    mgr = entry.runtime_data
    assert mgr.busy_for_watchdog("binary_sensor.pool_bridge_connection_state")
    assert not mgr.busy_for_watchdog("binary_sensor.barn_bridge_connection_state")
    with patch(f"{SUP}.restart_addon", new=AsyncMock()) as restart:
        hass.states.async_set("binary_sensor.pool_bridge_connection_state", "off")
        hass.states.async_set("binary_sensor.barn_bridge_connection_state", "off")
        await hass.async_block_till_done()
        freezer.tick(timedelta(minutes=6))
        async_fire_time_changed(hass)
        await hass.async_block_till_done()
        assert [c.args[1] for c in restart.await_args_list] == ["z2m_barn"]
        # OTA flag stuck longer than the item timeout: the Pool watchdog acts
        freezer.tick(timedelta(minutes=31))
        async_fire_time_changed(hass)
        await hass.async_block_till_done()
        assert "z2m_pool" in [c.args[1] for c in restart.await_args_list]


# ----------------------------------------------------- carried over from 0.1
async def test_resume_after_core_restart(hass: HomeAssistant, install_calls) -> None:
    _add_update(hass, "update.home_assistant_core_update", "hassio", "home_assistant_core_version_latest", latest="2.0")
    _add_update(hass, "update.home_assistant_operating_system_update", "hassio", "home_assistant_os_version_latest")
    entry = await _setup(hass)
    upd = entry.runtime_data.updaters["os"]
    upd.run = {
        "kind": "scheduled", "month": "2026-12", "started": dt_util.utcnow().isoformat(), "nights": [],
        "anytime_until": None, "state": "running", "resumes": 0, "installed_since_restart": False,
        "results": {"update.home_assistant_core_update": {"name": "Core", "group": "core", "domain": "hassio",
                                                           "from": "1.0", "to": "2.0", "result": "installing", "attempts": 1}},
        "current": {"system": "update.home_assistant_core_update"},
    }
    st = hass.states.get("update.home_assistant_core_update")
    hass.states.async_set("update.home_assistant_core_update", "off", {**st.attributes, "installed_version": "2.0"})
    await upd.async_on_started()
    await upd._task
    assert upd.run["results"]["update.home_assistant_core_update"]["result"] == "installed"
    assert [c["entity_id"] for c in install_calls] == ["update.home_assistant_operating_system_update"]
    assert upd.run["resumes"] == 1 and upd.run["state"] == "done"


async def test_resume_limit(hass: HomeAssistant) -> None:
    entry = await _setup(hass, _opts(max_resumes=1))
    upd = entry.runtime_data.updaters["other"]
    upd.run = {"kind": "manual", "month": "2026-12", "state": "running", "results": {}, "current": {}, "resumes": 1, "nights": []}
    await upd.async_on_started()
    assert upd.run["state"] == "stopped"


async def test_own_entity_and_marketplace(hass: HomeAssistant, install_calls) -> None:
    _add_update(hass, "update.sonos_card_update", "marketplace", "sonos1", name="Sonos card")
    _add_update(hass, "update.ha_auto_maintenance", "marketplace", "ham1", name="HA Auto Maintenance")
    entry = await _setup(hass)
    mgr = entry.runtime_data
    upd = mgr.updaters["other"]
    assert upd.classify("update.sonos_card_update") == ("marketplace", "marketplace")
    assert upd.classify("update.ha_auto_maintenance") is None
    mgr._hourly(None)
    assert mgr.own_update_entity == "update.ha_auto_maintenance"
    await _run(upd)
    assert [c["entity_id"] for c in install_calls] == ["update.sonos_card_update"]


async def test_health_before_start_postpones(hass: HomeAssistant, install_calls) -> None:
    eid = "binary_sensor.z2m_shop_bridge_connection_state"
    hass.states.async_set(eid, "off")
    await _add_device_update(hass, "update.lamp", "shelly", "s1")
    entry = await _setup(hass, _opts(health_wait=1), subentries=[_wd_sub()])
    upd = entry.runtime_data.updaters["other"]
    with patch("custom_components.ha_auto_maintenance.updates.dt_util.utcnow", side_effect=_Clock()):
        await _run(upd)
    assert install_calls == []
    assert upd.run["state"] == "unfinished"
    assert upd.run["reason"].startswith("Postponed: health check failed before starting")


async def test_timed_out_install_never_restarted(hass: HomeAssistant) -> None:
    await _add_device_update(hass, "update.kitchen_fw", "mqtt", "k1", device_ident="kitchen")
    calls = []

    async def slow_install(call):
        calls.append(call.data["entity_id"])
        st = hass.states.get("update.kitchen_fw")
        hass.states.async_set("update.kitchen_fw", "on", {**st.attributes, "in_progress": 50})
        raise TimeoutError

    hass.services.async_register("update", "install", slow_install)
    entry = await _setup(hass)
    upd = entry.runtime_data.updaters["other"]
    with patch("custom_components.ha_auto_maintenance.updates.dt_util.utcnow", side_effect=_Clock()):
        await _run(upd)
    assert calls == ["update.kitchen_fw"]
    run = upd.run
    assert run["state"] == "unfinished"
    st = hass.states.get("update.kitchen_fw")
    hass.states.async_set("update.kitchen_fw", "off", {**st.attributes, "in_progress": False, "installed_version": "1.1"})
    upd.settle_timed_out(run)
    assert run["results"]["update.kitchen_fw"]["result"] == "installed"


async def test_exclude_read_each_item(hass: HomeAssistant, install_calls) -> None:
    _add_update(hass, "update.a_update", "hassio", "a_version_latest", name="A")
    _add_update(hass, "update.b_update", "hassio", "b_version_latest", name="B")
    entry = await _setup(hass, _opts(other_reboot=False))
    mgr = entry.runtime_data
    upd = mgr.updaters["other"]
    orig = upd._install

    async def install_then_exclude(eid, group, target):
        mgr.options["exclude"] = ["update.b_update"]
        return await orig(eid, group, target)

    with patch.object(upd, "_install", install_then_exclude):
        await _run(upd)
    assert [c["entity_id"] for c in install_calls] == ["update.a_update"]
    assert upd.run["results"]["update.b_update"]["result"] == "excluded"


async def test_schedule_should_start(hass: HomeAssistant) -> None:
    from datetime import datetime

    entry = await _setup(hass)
    mgr = entry.runtime_data
    tz = dt_util.get_default_time_zone()
    os_upd, other = mgr.updaters["os"], mgr.updaters["other"]
    assert os_upd.should_start(datetime(2026, 12, 26, 1, 0, tzinfo=tz))
    assert other.should_start(datetime(2026, 12, 26, 3, 0, tzinfo=tz))
    assert not other.should_start(datetime(2026, 12, 27, 3, 0, tzinfo=tz))
    other.run = {"kind": "scheduled", "month": "2026-12", "state": "unfinished", "results": {}}
    assert other.should_start(datetime(2026, 12, 27, 3, 0, tzinfo=tz))
    mgr.set_switch("auto_os", False)
    assert not os_upd.should_start(datetime(2026, 12, 26, 1, 0, tzinfo=tz))
    nxt = other.next_run(datetime(2026, 12, 1, tzinfo=tz))
    assert (nxt.day, nxt.hour) == (27, 3)  # unfinished this month: next is the retry night
    other.run = None
    nxt = other.next_run(datetime(2026, 12, 1, tzinfo=tz))
    assert (nxt.day, nxt.hour) == (26, 3)


# ------------------------------------------------------------------ 0.2.0b2
async def test_order_is_strict(hass: HomeAssistant, lane_install) -> None:
    await _add_device_update(hass, "update.slzb_core", "smlight", "slzb")
    mqtt = MockConfigEntry(domain="mqtt", title="Mosquitto broker")
    mqtt.add_to_hass(hass)
    from homeassistant.helpers import device_registry as dr

    dr.async_get(hass).async_get_or_create(config_entry_id=mqtt.entry_id, identifiers={("mqtt", "bridge")}, name="Bridge")
    for n in range(2):
        await _add_device_update(hass, f"update.sw_{n}", "mqtt", f"sw{n}", entry=mqtt, device_ident=f"sw{n}", via="bridge")
    await _add_device_update(hass, "update.lamp", "shelly", "s1")
    entry = await _setup(hass, _opts(other_int_order={"smlight": 1, "mqtt": 2, "shelly": 3}))
    upd = entry.runtime_data.updaters["other"]
    order = {p["name"]: p["order"] for p in upd.preview()}
    assert order == {"update.slzb_core": 1, "update.sw_0": 2, "update.sw_1": 2, "update.lamp": 3}
    await _run(upd)
    seq = lane_install["order"]
    assert seq[0] == "update.slzb_core"
    assert set(seq[1:3]) == {"update.sw_0", "update.sw_1"}
    assert seq[3] == "update.lamp"
    assert lane_install["max_overall"] == 1  # each stage had one lane at a time here


async def test_order_default_zigbee_after_everything_else(hass: HomeAssistant, lane_install) -> None:
    await _add_device_update(hass, "update.slzb_core", "smlight", "slzb")
    await _add_device_update(hass, "update.sw_0", "mqtt", "sw0", device_ident="sw0")
    entry = await _setup(hass)
    upd = entry.runtime_data.updaters["other"]
    assert hass.states.get("number.auto_maintenance_other_updates_integrations_smlight_order").state == "1.0"
    assert hass.states.get("number.auto_maintenance_other_updates_integrations_mqtt_order").state == "4.0"
    await _run(upd)
    assert lane_install["order"] == ["update.slzb_core", "update.sw_0"]
    assert lane_install["max_overall"] == 1


async def test_same_order_runs_lanes_in_parallel(hass: HomeAssistant, lane_install) -> None:
    await _add_device_update(hass, "update.slzb_core", "smlight", "slzb")
    await _add_device_update(hass, "update.sw_0", "mqtt", "sw0", device_ident="sw0")
    entry = await _setup(hass, _opts(other_int_order={"mqtt": 1}))
    await _run(entry.runtime_data.updaters["other"])
    assert lane_install["max_overall"] == 2


async def test_halt_lets_other_lanes_finish(hass: HomeAssistant) -> None:
    mqtt = MockConfigEntry(domain="mqtt", title="Mosquitto broker")
    mqtt.add_to_hass(hass)
    await _add_device_update(hass, "update.fast", "mqtt", "fast", entry=mqtt, device_ident="a")
    await _add_device_update(hass, "update.slow", "zha", "slow", device_ident="b")
    started = asyncio.Event()

    async def _install(call: ServiceCall) -> None:
        eid = call.data["entity_id"]
        st = hass.states.get(eid)
        if eid == "update.slow":
            started.set()
            await asyncio.sleep(0.2)
        else:
            await started.wait()
        hass.states.async_set(eid, "off", {**st.attributes, "installed_version": "1.1"})

    hass.services.async_register("update", "install", _install)
    entry = await _setup(hass)
    upd = entry.runtime_data.updaters["other"]
    with patch.object(upd, "_health_gate", AsyncMock(side_effect=lambda run, when, **kw: (
            not when.startswith("after update.fast")) or (run.__setitem__("halt", "Stopped: health check failed") or run.__setitem__("halt_state", "stopped") or False))):
        await _run(upd)
    res = upd.run["results"]
    assert res["update.fast"]["result"] == "installed"
    assert res["update.slow"]["result"] == "installed"  # finished, not cut off
    assert upd.run["state"] == "stopped"


async def test_watchdogs_hold_off_during_coordinator_firmware(hass: HomeAssistant) -> None:
    hass.states.async_set("binary_sensor.z2m_shop_bridge_connection_state", "on")
    await _add_device_update(hass, "update.slzb_core", "smlight", "slzb")
    entry = await _setup(hass, subentries=[_wd_sub()])
    mgr = entry.runtime_data
    assert not mgr.busy_for_watchdog("binary_sensor.z2m_shop_bridge_connection_state")
    st = hass.states.get("update.slzb_core")
    hass.states.async_set("update.slzb_core", "on", {**st.attributes, "in_progress": True})
    assert mgr.busy_for_watchdog("binary_sensor.z2m_shop_bridge_connection_state")
    hass.states.async_set("update.slzb_core", "on", {**st.attributes, "in_progress": False})
    mgr.updaters["other"]._installing["update.slzb_core"] = ("integration", "smlight")
    assert mgr.busy_for_watchdog("binary_sensor.z2m_shop_bridge_connection_state")


async def test_ups_postpone_sends_no_run_email(hass: HomeAssistant) -> None:
    await _add_device_update(hass, "update.lamp", "shelly", "s1")
    hass.states.async_set("binary_sensor.ups_on_battery", "on")
    entry = await _setup(hass, _opts(ups_entity="binary_sensor.ups_on_battery", smtp_host="smtp.example.com", email_to="t@example.com", email_enabled=True))
    mgr = entry.runtime_data
    with patch.object(mgr.notifier, "async_send", AsyncMock(return_value=True)) as send:
        await _run(mgr.updaters["other"])
        await hass.async_block_till_done()
    send.assert_not_awaited()  # Email – UPS on battery is off by default


async def test_resume_after_startup_delay(hass: HomeAssistant, install_calls, freezer) -> None:
    from homeassistant.const import EVENT_HOMEASSISTANT_STARTED
    from homeassistant.core import CoreState

    _add_update(hass, "update.home_assistant_operating_system_update", "hassio", "home_assistant_os_version_latest")
    hass.set_state(CoreState.not_running)
    entry = await _setup(hass)
    upd = entry.runtime_data.updaters["os"]
    upd.run = {"kind": "manual", "month": "2026-12", "state": "running", "results": {}, "current": {},
               "resumes": 0, "nights": [], "planned_restart": True, "started": dt_util.utcnow().isoformat()}
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await hass.async_block_till_done()
    assert not upd.active  # waits 10 minutes first
    freezer.tick(timedelta(minutes=11))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    if upd._task:
        await upd._task
    assert [c["entity_id"] for c in install_calls] == ["update.home_assistant_operating_system_update"]
    assert upd.run["state"] == "done" and upd.run["resumes"] == 0


# ------------------------------------------------------------------ 0.2.0b3
async def _spin(hass, n: int = 20) -> None:
    for _ in range(n):
        await asyncio.sleep(0)
    await hass.async_block_till_done(wait_background_tasks=False)


async def test_two_lanes_same_integration_tracked_per_item(hass: HomeAssistant) -> None:
    mqtt = MockConfigEntry(domain="mqtt", title="Mosquitto broker")
    mqtt.add_to_hass(hass)
    await _add_device_update(hass, "update.a_fw", "mqtt", "a", entry=mqtt, device_ident="bridge_a")
    await _add_device_update(hass, "update.b_fw", "mqtt", "b", entry=mqtt, device_ident="bridge_b")
    entry = await _setup(hass)
    upd = entry.runtime_data.updaters["other"]
    b_started, a_recorded = asyncio.Event(), asyncio.Event()
    seen: dict = {}

    async def _install(call: ServiceCall) -> None:
        eid = call.data["entity_id"]
        st = hass.states.get(eid)
        if eid == "update.a_fw":
            await b_started.wait()  # make sure the two really overlap
        else:
            b_started.set()
            await a_recorded.wait()
            # A has finished, B still installing: still counted as busy
            seen["groups"], seen["domains"] = set(upd.installing_groups), set(upd.installing_domains)
        hass.states.async_set(eid, "off", {**st.attributes, "installed_version": "1.1"})

    def _on_log(msg, *_a, **_k):
        if "update.a_fw" in msg and msg.startswith("Installed"):
            hass.loop.call_soon(a_recorded.set)  # after A's install bookkeeping

    hass.services.async_register("update", "install", _install)
    orig_log = upd.mgr.tracker.log
    with patch.object(upd.mgr.tracker, "log", side_effect=lambda m, *a, **k: (_on_log(m), orig_log(m, *a, **k))):
        await _run(upd)
    assert seen == {"groups": {"integration"}, "domains": {"mqtt"}}
    assert upd.installing_groups == set()


async def test_stop_while_waiting_for_busy_device_installs_nothing(hass: HomeAssistant, install_calls) -> None:
    await _add_device_update(hass, "update.lamp", "shelly", "s1")
    st = hass.states.get("update.lamp")
    hass.states.async_set("update.lamp", "on", {**st.attributes, "in_progress": True})  # earlier attempt still going
    entry = await _setup(hass)
    upd = entry.runtime_data.updaters["other"]
    assert upd.start(kind="manual")
    await _spin(hass)
    upd.request_stop()
    hass.states.async_set("update.lamp", "on", {**st.attributes, "in_progress": False})
    await upd._task
    assert install_calls == []
    assert upd.run["state"] == "stopped"


async def test_ups_while_waiting_for_busy_device_installs_nothing(hass: HomeAssistant, install_calls) -> None:
    await _add_device_update(hass, "update.lamp", "shelly", "s1")
    st = hass.states.get("update.lamp")
    hass.states.async_set("update.lamp", "on", {**st.attributes, "in_progress": True})
    hass.states.async_set("binary_sensor.ups_on_battery", "off")
    entry = await _setup(hass, _opts(ups_entity="binary_sensor.ups_on_battery"))
    upd = entry.runtime_data.updaters["other"]
    assert upd.start(kind="manual")
    await _spin(hass)
    hass.states.async_set("binary_sensor.ups_on_battery", "on")
    hass.states.async_set("update.lamp", "on", {**st.attributes, "in_progress": False})
    await upd._task
    assert install_calls == []
    assert upd.run["state"] == "unfinished"
    assert "UPS" in upd.run["reason"]


async def test_stop_while_waiting_skips_phase1_reboot(hass: HomeAssistant) -> None:
    _add_update(hass, "update.mosquitto_update", "hassio", "core_mosquitto_version_latest")
    await _add_device_update(hass, "update.lamp", "shelly", "s1", latest="1.0")  # nothing to install
    calls: list[str] = []

    async def _install(call: ServiceCall) -> None:
        eid = call.data["entity_id"]
        calls.append(eid)
        st = hass.states.get(eid)
        hass.states.async_set(eid, "off", {**st.attributes, "installed_version": st.attributes["latest_version"]})
        # a device starts its own OTA right after: the reboot has to wait for it
        lamp = hass.states.get("update.lamp")
        hass.states.async_set("update.lamp", "off", {**lamp.attributes, "in_progress": True})

    hass.services.async_register("update", "install", _install)
    entry = await _setup(hass)
    upd = entry.runtime_data.updaters["other"]
    with patch(f"{SUP}.reboot_host", new=AsyncMock()) as reboot, patch(f"{SUP}.is_supervised", return_value=True):
        assert upd.start(kind="manual")
        for _ in range(50):
            await _spin(hass)
            if calls:
                break
        await _spin(hass)
        upd.request_stop()
        lamp = hass.states.get("update.lamp")
        hass.states.async_set("update.lamp", "off", {**lamp.attributes, "in_progress": False})
        await upd._task
        reboot.assert_not_awaited()
    assert calls == ["update.mosquitto_update"]
    assert upd.run["state"] == "stopped"


async def test_failed_coordinator_with_bridge_down_stops_run(hass: HomeAssistant) -> None:
    hass.states.async_set("binary_sensor.z2m_shop_bridge_connection_state", "on")
    await _add_device_update(hass, "update.slzb_core", "smlight", "slzb")
    await _add_device_update(hass, "update.sw_0", "mqtt", "sw0", device_ident="sw0")
    calls: list[str] = []

    async def _install(call: ServiceCall) -> None:
        eid = call.data["entity_id"]
        calls.append(eid)
        if eid == "update.slzb_core":
            hass.states.async_set("binary_sensor.z2m_shop_bridge_connection_state", "off")
            raise RuntimeError("flash failed")
        st = hass.states.get(eid)
        hass.states.async_set(eid, "off", {**st.attributes, "installed_version": "1.1"})

    hass.services.async_register("update", "install", _install)
    entry = await _setup(hass, _opts(other_int_order={"smlight": 1, "mqtt": 2}, health_wait=0), subentries=[_wd_sub()])
    upd = entry.runtime_data.updaters["other"]
    await _run(upd)
    assert calls == ["update.slzb_core"]  # order 2 never started
    assert upd.run["state"] == "stopped"
    assert "health check failed" in upd.run["reason"]
