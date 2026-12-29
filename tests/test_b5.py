"""Tests for 0.2.0b5 (Dec 5 2026)."""

from __future__ import annotations

import asyncio
import copy
from datetime import timedelta
from unittest.mock import AsyncMock, patch

from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.util import dt as dt_util

from custom_components.ha_auto_maintenance import updates as upd_mod

from .conftest import SUP, _add_device_update, _add_update, _opts, _setup
from .test_updates import _run, _spin

NOON_PACIFIC = "2026-12-05T20:00:00+00:00"  # Dec 5, a fixed time of day


def _hhmm(delta: timedelta) -> str:
    return f"{dt_util.as_local(dt_util.now() + delta):%H:%M:00}"


def _done_this_month() -> dict:
    return {"kind": "scheduled", "month": f"{dt_util.now():%Y-%m}", "state": "done",
            "started": dt_util.utcnow().isoformat(), "finished": dt_util.utcnow().isoformat(), "results": {}}


# ------------------------------------------- 1. Reset this month's run
async def test_reset_button_lets_the_schedule_run_again(hass: HomeAssistant, freezer) -> None:
    freezer.move_to(NOON_PACIFIC)
    entry = await _setup(hass, _opts(other_day=dt_util.now().day, other_start=_hhmm(timedelta(hours=2)),
                                     other_stop=_hhmm(timedelta(hours=4))))
    upd = entry.runtime_data.updaters["other"]
    upd.run = _done_this_month()
    history_before = len(upd.history)
    assert dt_util.as_local(upd.next_run()).month == 1  # done: next month

    await hass.services.async_call(
        "button", "press", {"entity_id": "button.auto_maintenance_other_updates_schedule_reset_this_month_s_run"}, blocking=True
    )
    await hass.async_block_till_done()
    nxt = dt_util.as_local(upd.next_run())
    assert (nxt.month, nxt.day) == (12, 5)
    assert nxt > dt_util.now()
    assert upd.should_start(nxt)
    assert len(upd.history) == history_before  # history kept
    assert upd.run["kind"] == "reset" and upd.run["reset_from"] == "scheduled"
    note = hass.states.get("sensor.auto_maintenance_other_updates_next_run").attributes["note"]
    assert "was reset" in note


async def test_reset_waits_for_the_next_start_when_today_has_passed(hass: HomeAssistant, freezer) -> None:
    freezer.move_to(NOON_PACIFIC)
    entry = await _setup(hass, _opts(other_day=dt_util.now().day, other_start=_hhmm(timedelta(minutes=-30)),
                                     other_stop=_hhmm(timedelta(hours=3))))
    mgr = entry.runtime_data
    upd = mgr.updaters["other"]
    await hass.async_block_till_done()
    if upd.active:  # set up inside the window: the missed start ran
        await upd._task
    upd.run = _done_this_month()
    assert upd.reset_month()
    # option B: the 30-minutes-ago start is not caught up (hourly check)
    mgr._catch_up_missed()
    await hass.async_block_till_done()
    assert upd.run["kind"] == "reset"  # no new run was started
    assert dt_util.as_local(upd.next_run()).month == 1


async def test_reset_refused_while_a_run_is_going(hass: HomeAssistant) -> None:
    entry = await _setup(hass)
    upd = entry.runtime_data.updaters["other"]
    upd.run = {**_done_this_month(), "state": "running"}  # waiting to resume after a restart
    assert upd.awaiting_resume
    assert not upd.reset_month()
    assert upd.run["kind"] == "scheduled"


# ------------------------------- 3. a Core restart is planned, not a resume
async def test_core_restart_does_not_count_as_a_resume(hass: HomeAssistant) -> None:
    _add_update(hass, "update.home_assistant_core_update", "hassio", "home_assistant_core_version_latest", latest="2.0")
    entry = await _setup(hass)
    upd = entry.runtime_data.updaters["os"]
    saved: dict = {}

    async def _install(call: ServiceCall) -> None:
        saved.update(copy.deepcopy(upd.run))  # what's on disk when HA restarts
        st = hass.states.get(call.data["entity_id"])
        hass.states.async_set(call.data["entity_id"], "off", {**st.attributes, "installed_version": "2.0"})

    hass.services.async_register("update", "install", _install)
    await _run(upd)
    assert saved["planned_restart"] is True
    assert "planned_restart" not in upd.run  # nothing restarted in the test

    # HA restarted during the Core install: carry on from the saved run
    upd.run = saved
    await upd.async_on_started()
    if upd._task:
        await upd._task
    assert upd.run["resumes"] == 0
    assert upd.run["results"]["update.home_assistant_core_update"]["result"] == "installed"


# ------------------------------- 5. OS switch-over: full reboot checks
def _os_entities(hass):
    _add_update(hass, "update.home_assistant_operating_system_update", "hassio",
                "home_assistant_os_version_latest", installed="18.3", latest="18.4")


async def test_os_switch_over_stop_leaves_it_staged(hass: HomeAssistant, monkeypatch) -> None:
    monkeypatch.setattr(upd_mod, "OS_REBOOT_WAIT", 0)
    _os_entities(hass)
    entry = await _setup(hass)
    upd = entry.runtime_data.updaters["os"]

    async def _install(call: ServiceCall) -> None:
        st = hass.states.get(call.data["entity_id"])
        hass.states.async_set(call.data["entity_id"], "off", {**st.attributes, "installed_version": "18.4"})
        await asyncio.sleep(0)  # a real install always waits on something
        upd.request_stop()  # Stop pressed while the OS is being staged

    hass.services.async_register("update", "install", _install)
    with patch(f"{SUP}.is_haos", return_value=True), patch(f"{SUP}.os_version", return_value="18.3"), \
            patch(f"{SUP}.reboot_host", new=AsyncMock()) as reboot:
        await _run(upd)
        reboot.assert_not_awaited()
    res = upd.run["results"]["update.home_assistant_operating_system_update"]
    assert res["result"] == "staged"
    assert "starts at the next reboot" in res["error"]
    assert upd.run["state"] == "stopped"
    assert "planned_restart" not in upd.run and "os_switch" not in upd.run


async def test_os_switch_over_waits_for_another_install(hass: HomeAssistant, monkeypatch) -> None:
    monkeypatch.setattr(upd_mod, "OS_REBOOT_WAIT", 0)
    _os_entities(hass)
    await _add_device_update(hass, "update.lamp", "shelly", "s1", latest="1.0")  # nothing to install
    entry = await _setup(hass)
    upd = entry.runtime_data.updaters["os"]

    def _lamp(busy: bool) -> None:
        st = hass.states.get("update.lamp")
        hass.states.async_set("update.lamp", "off", {**st.attributes, "in_progress": busy})

    async def _install(call: ServiceCall) -> None:
        st = hass.states.get(call.data["entity_id"])
        hass.states.async_set(call.data["entity_id"], "off", {**st.attributes, "installed_version": "18.4"})
        _lamp(True)  # someone starts a firmware update by hand
        hass.loop.call_later(0.05, _lamp, False)

    lamp_busy_at_reboot: list[bool] = []

    async def _reboot(_hass) -> None:
        lamp_busy_at_reboot.append(hass.states.get("update.lamp").attributes["in_progress"])

    hass.services.async_register("update", "install", _install)
    with patch(f"{SUP}.is_haos", return_value=True), patch(f"{SUP}.os_version", return_value="18.3"), \
            patch(f"{SUP}.reboot_host", new=AsyncMock(side_effect=_reboot)):
        await _run(upd)
    assert lamp_busy_at_reboot == [False]  # rebooted only once the other install finished


async def test_os_switch_over_no_reboot_while_still_busy(hass: HomeAssistant, install_calls, monkeypatch) -> None:
    monkeypatch.setattr(upd_mod, "OS_REBOOT_WAIT", 0)
    _os_entities(hass)
    entry = await _setup(hass)
    upd = entry.runtime_data.updaters["os"]
    real_wait = upd._wait_idle

    async def _wait(run, lane, name, **kw):
        if name.startswith("the reboot"):
            return False  # another install still running when the timeout runs out
        return await real_wait(run, lane, name, **kw)

    with patch.object(upd, "_wait_idle", side_effect=_wait), \
            patch(f"{SUP}.is_haos", return_value=True), patch(f"{SUP}.os_version", return_value="18.3"), \
            patch(f"{SUP}.reboot_host", new=AsyncMock()) as reboot:
        await _run(upd)
        reboot.assert_not_awaited()
    res = upd.run["results"]["update.home_assistant_operating_system_update"]
    assert res["result"] == "staged" and "Another install" in res["error"]
    assert upd.run["state"] == "unfinished"


# ------------------------- 6. the final check uses fresh version details
async def test_final_check_uses_the_newest_version(hass: HomeAssistant) -> None:
    await _add_device_update(hass, "update.lamp", "shelly", "s1")  # 1.0 -> 1.1
    st = hass.states.get("update.lamp")
    hass.states.async_set("update.lamp", "on", {**st.attributes, "in_progress": True})  # earlier attempt busy
    entry = await _setup(hass)
    upd = entry.runtime_data.updaters["other"]

    async def _install(call: ServiceCall) -> None:
        cur = hass.states.get("update.lamp")
        hass.states.async_set("update.lamp", "off",
                              {**cur.attributes, "installed_version": cur.attributes["latest_version"]})

    hass.services.async_register("update", "install", _install)
    assert upd.start(kind="manual")
    await _spin(hass)
    # while it waited, a newer version came out and the busy install ended
    hass.states.async_set("update.lamp", "on", {**st.attributes, "latest_version": "1.2", "in_progress": False})
    await upd._task
    res = upd.run["results"]["update.lamp"]
    assert res["result"] == "installed" and res["to"] == "1.2"
    assert any("1.0 → 1.2" in line for line in upd.history[-1]["installed"])
