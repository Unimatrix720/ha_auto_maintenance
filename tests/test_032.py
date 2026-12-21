"""0.3.2: OTA timing, new defaults, Other Updates follows OS Updates, existing boxes unchanged."""

from __future__ import annotations

import asyncio
from homeassistant.core import HomeAssistant, ServiceCall
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.ha_auto_maintenance import const, updates as upd_mod
from custom_components.ha_auto_maintenance.const import DEFAULT_OPTIONS, DOMAIN

from .conftest import _add_device_update, _opts, _setup


async def _run(upd) -> None:
    assert upd.start(kind="manual")
    await upd._task


# ------------------------------------------------------------------ 1. OTA timing
async def test_ota_that_starts_late_and_runs_long_is_installed(hass: HomeAssistant, monkeypatch) -> None:
    """Zigbee OTA: the service returns, "installing" shows up a bit later and
    runs longer than the idle limit – it's installed, not failed."""
    monkeypatch.setattr(upd_mod, "POLL", 0.01)
    monkeypatch.setattr(upd_mod, "REFRESH_WAIT", 0.3)
    monkeypatch.setattr(upd_mod, "REFRESH_POLL", 0.05)
    await _add_device_update(hass, "update.sw_0", "fakebee", "sw0", device_ident="sw0")

    async def _ota() -> None:
        await asyncio.sleep(0.15)  # idle, but less than REFRESH_WAIT
        st = hass.states.get("update.sw_0")
        hass.states.async_set("update.sw_0", "on", {**st.attributes, "in_progress": True})
        await asyncio.sleep(2.0)  # installing far longer than REFRESH_WAIT
        st = hass.states.get("update.sw_0")
        hass.states.async_set("update.sw_0", "off", {**st.attributes, "in_progress": False, "installed_version": "1.1"})

    async def _install(call: ServiceCall) -> None:
        hass.async_create_task(_ota())

    async def _refresh(call: ServiceCall) -> None:
        pass

    hass.services.async_register("update", "install", _install)
    hass.services.async_register("homeassistant", "update_entity", _refresh)
    entry = await _setup(hass)
    upd = entry.runtime_data.updaters["other"]
    await _run(upd)
    assert upd.run["results"]["update.sw_0"]["result"] == "installed"


async def test_ota_idle_too_long_fails(hass: HomeAssistant, monkeypatch) -> None:
    monkeypatch.setattr(upd_mod, "POLL", 0.01)
    monkeypatch.setattr(upd_mod, "REFRESH_WAIT", 0.2)
    monkeypatch.setattr(upd_mod, "REFRESH_POLL", 0.05)
    await _add_device_update(hass, "update.sw_0", "fakebee", "sw0", device_ident="sw0")
    refreshed = []

    async def _install(call: ServiceCall) -> None:
        pass  # never starts, never finishes

    async def _refresh(call: ServiceCall) -> None:
        refreshed.append(call.data["entity_id"])

    hass.services.async_register("update", "install", _install)
    hass.services.async_register("homeassistant", "update_entity", _refresh)
    entry = await _setup(hass)
    upd = entry.runtime_data.updaters["other"]
    await _run(upd)
    res = upd.run["results"]["update.sw_0"]
    assert res["result"] == "failed"
    assert len(refreshed) >= 2  # kept refreshing while it waited


# ------------------------------------------------------------------ 2/3. defaults
async def test_new_integrations_get_new_defaults(hass: HomeAssistant, monkeypatch) -> None:
    for domain in ("mqtt", "zha", "zwave_js", "matter"):
        assert const.default_int_mode(domain) == "anytime"
        assert const.default_int_order(domain) == 4
    assert const.default_int_mode("esphome") == "night"
    assert const.default_int_order("esphome") == 2
    assert const.default_int_order("smlight") == 1
    entry = await _setup(hass)
    assert entry.options["other_marketplace_order"] == 3
    assert entry.options["os_age"] == 0
    # a newly found integration is saved with its defaults ("fakebee" stands
    # in for a Zigbee integration; real domains linger in the test harness)
    monkeypatch.setattr(const, "SLOW_NETWORK_DOMAINS", ("fakebee",))
    await _add_device_update(hass, "update.sw_0", "fakebee", "sw0", device_ident="sw0")
    await _add_device_update(hass, "update.lamp", "fakeplug", "p1", device_ident="p1")
    entry.runtime_data._check_new_integrations()
    await hass.async_block_till_done()
    assert entry.options["other_int_mode"]["fakebee"] == "anytime"
    assert entry.options["other_int_order"]["fakebee"] == 4
    assert entry.options["other_int_mode"]["fakeplug"] == "night"
    assert entry.options["other_int_order"]["fakeplug"] == 1


# ------------------------------------------------------------------ 5. follow OS
def _logs(hass: HomeAssistant) -> list[str]:
    msgs: list[str] = []
    hass.bus.async_listen("logbook_entry", lambda e: msgs.append(e.data["message"]))
    return msgs


async def test_other_follows_os_start(hass: HomeAssistant) -> None:
    entry = await _setup(hass)
    mgr = entry.runtime_data
    logs = _logs(hass)
    assert entry.options["other_follow_os"] is True
    mgr.async_set_option("os_start", "00:30:00")
    await hass.async_block_till_done()
    o = entry.options
    assert (o["other_day"], o["other_start"], o["other_stop"]) == (26, "02:30:00", "06:30:00")  # 4 h window kept
    mgr.async_set_option("other_follow_hours", 3)
    await hass.async_block_till_done()
    assert entry.options["other_start"] == "03:30:00"
    mgr.async_set_option("os_day", 10)
    await hass.async_block_till_done()
    assert entry.options["other_day"] == 10
    assert any("follows OS Updates" in m for m in logs)


async def test_other_follows_past_midnight(hass: HomeAssistant) -> None:
    entry = await _setup(hass)
    mgr = entry.runtime_data
    mgr.async_set_option("os_start", "23:00:00")
    await hass.async_block_till_done()
    o = entry.options
    assert (o["other_day"], o["other_start"], o["other_stop"]) == (27, "01:00:00", "05:00:00")


async def test_other_never_moves_past_the_28th(hass: HomeAssistant) -> None:
    entry = await _setup(hass, _opts(os_day=28, other_day=28))
    mgr = entry.runtime_data
    logs = _logs(hass)
    mgr.async_set_option("os_start", "23:00:00")
    await hass.async_block_till_done()
    o = entry.options
    assert (o["other_day"], o["other_start"]) == (28, "01:00:00")
    assert any("28th" in m for m in logs)


async def test_changing_other_by_hand_stops_following(hass: HomeAssistant) -> None:
    entry = await _setup(hass)
    mgr = entry.runtime_data
    logs = _logs(hass)
    mgr.async_set_option("other_start", "04:00:00")
    await hass.async_block_till_done()
    assert entry.options["other_follow_os"] is False
    assert entry.options["other_start"] == "04:00:00"
    assert any("no longer follows" in m for m in logs)
    mgr.async_set_option("os_start", "00:00:00")  # no longer moves Other
    await hass.async_block_till_done()
    assert entry.options["other_start"] == "04:00:00"
    # turning it back on lines it up again
    mgr.async_set_option("other_follow_os", True)
    await hass.async_block_till_done()
    assert entry.options["other_start"] == "02:00:00"


async def test_follow_off_leaves_other_alone(hass: HomeAssistant) -> None:
    entry = await _setup(hass, _opts(other_follow_os=False))
    entry.runtime_data.async_set_option("os_start", "00:00:00")
    await hass.async_block_till_done()
    assert entry.options["other_start"] == "03:00:00"


# ------------------------------------------------------------------ 6. existing boxes
async def test_existing_box_keeps_its_settings(hass: HomeAssistant) -> None:
    """A box set up on 0.3.1 (no defaults_version, nothing saved for the
    keys 0.3.2 changed) runs exactly as before."""
    old = {k: v for k, v in DEFAULT_OPTIONS.items()
           if k not in ("defaults_version", "other_follow_os", "other_follow_hours", "other_marketplace_order",
                        "os_age", "other_start", "other_stop")}
    old["other_int_mode"] = {"mqtt": "night"}
    old["other_int_age"] = {"mqtt": 0}
    entry = MockConfigEntry(domain=DOMAIN, title="HA Auto Maintenance", data={}, options=old)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    o = entry.options
    assert o["other_marketplace_order"] == 1
    assert o["os_age"] == 3
    assert (o["other_start"], o["other_stop"]) == ("02:00:00", "06:00:00")
    assert o["other_follow_os"] is False
    assert o["other_int_mode"]["mqtt"] == "night"
    assert o["other_int_order"]["mqtt"] == 1
    assert o["defaults_version"] == 5
    # and changing the OS start doesn't drag Other along
    entry.runtime_data.async_set_option("os_start", "00:00:00")
    await hass.async_block_till_done()
    assert entry.options["other_start"] == "02:00:00"


# ------------------------------------------------------------------ heads-up email
EMAIL = {"email_to": "t@example.com; u@example.com", "smtp_host": "smtp.example.com", "email_enabled": True}


def _at(y, mo, d, h, mi):
    from datetime import datetime

    from homeassistant.util import dt as dt_util

    return datetime(y, mo, d, h, mi, tzinfo=dt_util.get_default_time_zone())


async def test_heads_up_day_before_one_email(hass: HomeAssistant) -> None:
    from unittest.mock import patch

    from .conftest import _add_update

    _add_update(hass, "update.home_assistant_core_update", "hassio", "home_assistant_core_version_latest")
    await _add_device_update(hass, "update.lamp", "fakeplug", "p1", device_ident="p1")
    entry = await _setup(hass, _opts(**EMAIL))
    mgr = entry.runtime_data
    with patch.object(mgr.notifier, "send") as send:
        mgr._heads_up_tick(_at(2026, 12, 25, 7, 29))
        assert not send.called
        mgr._heads_up_tick(_at(2026, 12, 25, 7, 30))
        mgr._heads_up_tick(_at(2026, 12, 25, 7, 30))  # never twice
        assert send.call_count == 1
        subject, body = send.call_args.args
        assert subject == "Updates tomorrow – 2 to install"
        assert "\nOS Updates – starts 01:00" in body and "\nOther Updates – starts 03:00" in body
        assert body.count("Will install:") == 2


async def test_heads_up_skips_when_nothing_or_off(hass: HomeAssistant) -> None:
    from unittest.mock import patch

    await _add_device_update(hass, "update.lamp", "fakeplug", "p1", device_ident="p1")
    entry = await _setup(hass, _opts(other_exclude=["update.lamp"], exclude=["update.lamp"], **EMAIL))
    mgr = entry.runtime_data
    with patch.object(mgr.notifier, "send") as send:
        mgr._heads_up_tick(_at(2026, 12, 25, 7, 30))
        assert not send.called  # only excluded items
    entry2_opts = {**entry.options, "exclude": [], "email_heads_up": False}
    hass.config_entries.async_update_entry(entry, options=entry2_opts)
    await hass.async_block_till_done()
    mgr = entry.runtime_data
    mgr.store.data["heads_up_sent"] = None
    with patch.object(mgr.notifier, "send") as send:
        mgr._heads_up_tick(_at(2026, 12, 25, 7, 30))
        assert not send.called  # switched off
    # not the day before -> nothing
    hass.config_entries.async_update_entry(entry, options={**entry2_opts, "email_heads_up": True})
    await hass.async_block_till_done()
    mgr = entry.runtime_data
    with patch.object(mgr.notifier, "send") as send:
        mgr._heads_up_tick(_at(2026, 12, 20, 7, 30))
        assert not send.called


def test_semicolons_and_commas_both_split() -> None:
    from custom_components.ha_auto_maintenance.notifier import recipients

    assert recipients("a@x.com; b@y.com,c@z.com , ") == ["a@x.com", "b@y.com", "c@z.com"]
