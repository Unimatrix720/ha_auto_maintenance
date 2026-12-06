"""Tests for Integration Health Notifications (0.3.0)."""

from __future__ import annotations

from datetime import timedelta
from unittest.mock import AsyncMock, patch

from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.util import dt as dt_util

from .conftest import _opts, _setup

EMAIL = {"email_to": "t@example.com", "smtp_host": "smtp.example.com"}
NAMES = {"fakebot": "SwitchBot Bluetooth", "fakenvr": "UniFi Protect"}


def _names(mgr) -> None:
    mgr.integration_names.update(NAMES)


def _entry(hass, domain: str, title: str, state: ConfigEntryState, reason: str | None = None) -> MockConfigEntry:
    e = MockConfigEntry(domain=domain, title=title)
    e.add_to_hass(hass)
    e.mock_state(hass, state, reason=reason)
    return e


async def _report(mgr, kind="Daily", **kw):
    with patch.object(mgr.notifier, "async_send", AsyncMock(return_value=True)) as send:
        sent = await mgr.ihn.async_report(kind, **kw)
    if not sent:
        return None
    subject, body = send.await_args.args[:2]
    assert send.await_args.kwargs.get("footer") is False
    return subject, body


async def test_module_off_by_default_no_entities(hass: HomeAssistant) -> None:
    await _setup(hass)
    assert hass.states.get("sensor.ha_auto_maintenance_ihn_problems") is None
    assert hass.states.get("select.ha_auto_maintenance_ihn_watch") is None


async def test_device_settings_created(hass: HomeAssistant) -> None:
    await _setup(hass, _opts(mod_ihn=True, **EMAIL))
    assert hass.states.get("select.ha_auto_maintenance_ihn_watch").state == "All integrations"
    assert hass.states.get("select.ha_auto_maintenance_ihn_email_schedule").state == "Daily"
    assert hass.states.get("number.ha_auto_maintenance_ihn_alert_after").state == "30.0"
    assert hass.states.get("time.ha_auto_maintenance_ihn_daily_time").state == "07:00:00"
    assert hass.states.get("switch.ha_auto_maintenance_ihn_reminders").state == "on"
    assert hass.states.get("switch.ha_auto_maintenance_ihn_back_to_normal").state == "on"
    assert hass.states.get("button.ha_auto_maintenance_ihn_send_report") is not None
    assert hass.states.get("sensor.ha_auto_maintenance_ihn_problems").state == "0"


async def test_report_new_still_back_to_normal(hass: HomeAssistant, freezer) -> None:
    freezer.move_to("2026-12-06T13:00:00+00:00")
    _entry(hass, "fakebot", "Front Door Lock", ConfigEntryState.SETUP_RETRY, "Device not found")
    _entry(hass, "fakebot", "Hall Bot", ConfigEntryState.LOADED)
    nvr = _entry(hass, "fakenvr", "Protect NVR", ConfigEntryState.SETUP_ERROR, "Cannot connect")
    entry = await _setup(hass, _opts(mod_ihn=True, **EMAIL))
    mgr = entry.runtime_data
    _names(mgr)
    ihn = mgr.ihn

    ihn.poll()
    assert ihn.problems() == []  # not past Alert after yet
    assert len(ihn.problems(qualified=False)) == 2
    assert await _report(mgr) is None  # nothing to say yet

    freezer.tick(timedelta(minutes=31))
    subject, body = await _report(mgr)
    assert subject == "Integration health: 2 new problems"
    assert "NEW PROBLEMS (2)" in body and "STILL FAILING" not in body
    assert "SwitchBot Bluetooth – 1 of 2 entries" in body
    assert "  - Front Door Lock" in body
    assert "Failed to set up, retrying – since" in body and "(31 min)" in body
    assert "Error: Device not found" in body
    assert "UniFi Protect – 1 of 1 entry" in body and "Failed to set up – since" in body
    assert "Where to look: Settings → Devices & services." in body
    assert "Watching: all integrations · Alert after 30 min · Daily at 07:00 · Reminders on" in body

    # next report: reminders list them again
    freezer.tick(timedelta(hours=1))
    subject, body = await _report(mgr)
    assert subject == "Integration health: 2 still failing"
    assert "STILL FAILING (2)" in body and "NEW PROBLEMS" not in body
    assert "(1 h 31 min)" in body

    # the NVR recovers
    nvr.mock_state(hass, ConfigEntryState.LOADED)
    freezer.tick(timedelta(minutes=5))
    ihn.poll()
    subject, body = await _report(mgr)
    assert subject == "Integration health: 1 still failing, 1 back to normal"
    assert "BACK TO NORMAL (1)" in body and "  - Protect NVR" in body
    assert "Working again at" in body and "was down 1 h 36 min" in body

    # reminders off and nothing new: no email
    mgr.async_set_option("ihn_reminders", False)
    await hass.async_block_till_done()
    assert await _report(mgr) is None


async def test_short_blip_never_reported(hass: HomeAssistant, freezer) -> None:
    freezer.move_to("2026-12-06T13:00:00+00:00")
    e = _entry(hass, "fakebot", "Front Door Lock", ConfigEntryState.SETUP_RETRY)
    entry = await _setup(hass, _opts(mod_ihn=True, **EMAIL))
    ihn = entry.runtime_data.ihn
    ihn.poll()
    freezer.tick(timedelta(minutes=10))
    e.mock_state(hass, ConfigEntryState.LOADED)
    ihn.poll()
    assert ihn.data["recovered"] == [] and ihn.data["problems"] == {}
    assert await _report(entry.runtime_data) is None


async def test_disabled_entries_and_own_entry_ignored(hass: HomeAssistant, freezer) -> None:
    from homeassistant.config_entries import ConfigEntryDisabler

    freezer.move_to("2026-12-06T13:00:00+00:00")
    e = MockConfigEntry(domain="fakebot", title="Old Bot", disabled_by=ConfigEntryDisabler.USER)
    e.add_to_hass(hass)
    e.mock_state(hass, ConfigEntryState.SETUP_ERROR)
    entry = await _setup(hass, _opts(mod_ihn=True, **EMAIL))
    entry.runtime_data.ihn.poll()
    assert entry.runtime_data.ihn.data["problems"] == {}


async def test_nothing_judged_during_startup(hass: HomeAssistant, freezer) -> None:
    freezer.move_to("2026-12-06T13:00:00+00:00")
    _entry(hass, "fakebot", "Front Door Lock", ConfigEntryState.SETUP_RETRY)
    entry = await _setup(hass, _opts(mod_ihn=True, **EMAIL))
    mgr = entry.runtime_data
    mgr.started_at = dt_util.utcnow() - timedelta(minutes=5)
    mgr.ihn.poll()
    assert mgr.ihn.data["problems"] == {}
    freezer.tick(timedelta(minutes=11))
    mgr.ihn.poll()
    assert len(mgr.ihn.data["problems"]) == 1


async def test_pick_list_switches(hass: HomeAssistant, freezer) -> None:
    freezer.move_to("2026-12-06T13:00:00+00:00")
    _entry(hass, "fakebot", "Front Door Lock", ConfigEntryState.SETUP_RETRY)
    nvr = _entry(hass, "fakenvr", "Protect NVR", ConfigEntryState.SETUP_ERROR)
    entry = await _setup(hass, _opts(mod_ihn=True, ihn_watch="pick", **EMAIL))
    mgr = entry.runtime_data
    # one pair per integration, on by default; no global Back to normal
    assert hass.states.get("switch.ha_auto_maintenance_ihn_fakebot").state == "on"
    assert hass.states.get("switch.ha_auto_maintenance_ihn_fakebot_back_to_normal").state == "on"
    assert hass.states.get("switch.ha_auto_maintenance_ihn_fakenvr").state == "on"
    assert hass.states.get("switch.ha_auto_maintenance_ihn_back_to_normal") is None

    await hass.services.async_call("switch", "turn_off", {"entity_id": "switch.ha_auto_maintenance_ihn_fakebot"}, blocking=True)
    await hass.services.async_call(
        "switch", "turn_off", {"entity_id": "switch.ha_auto_maintenance_ihn_fakenvr_back_to_normal"}, blocking=True
    )
    await hass.async_block_till_done()
    mgr.ihn.poll()
    assert {p["domain"] for p in mgr.ihn.data["problems"].values()} == {"fakenvr"}

    freezer.tick(timedelta(minutes=40))
    subject, _ = await _report(mgr)
    assert subject == "Integration health: 1 new problem"
    nvr.mock_state(hass, ConfigEntryState.LOADED)
    mgr.ihn.poll()
    # recovered, but its Back to normal switch is off: reminders on, nothing failing -> no email
    assert await _report(mgr) is None


async def test_send_report_now_with_nothing_to_report(hass: HomeAssistant) -> None:
    entry = await _setup(hass, _opts(mod_ihn=True, **EMAIL))
    mgr = entry.runtime_data
    with patch.object(mgr.notifier, "async_send", AsyncMock(return_value=True)) as send:
        await hass.services.async_call(
            "button", "press", {"entity_id": "button.ha_auto_maintenance_ihn_send_report"}, blocking=True
        )
    subject, body = send.await_args.args[:2]
    assert subject == "Integration health: no problems"
    assert "Manual report" in body and "No integration problems right now." in body


async def test_daily_schedule_sends_at_the_set_time(hass: HomeAssistant, freezer) -> None:
    entry = await _setup(hass, _opts(mod_ihn=True, ihn_time="07:00:00", **EMAIL))
    ihn = entry.runtime_data.ihn
    with patch.object(ihn, "async_report", AsyncMock(return_value=True)) as report:
        local = dt_util.as_local(dt_util.utcnow())
        target = (local + timedelta(days=1)).replace(hour=7, minute=0, second=0, microsecond=0)
        freezer.move_to(target - timedelta(minutes=1))
        async_fire_time_changed(hass, dt_util.utcnow())
        await hass.async_block_till_done()
        assert not report.await_count
        freezer.move_to(target)
        async_fire_time_changed(hass, dt_util.utcnow())
        await hass.async_block_till_done()
        assert report.await_count == 1 and report.await_args.args[0] == "Daily"


async def test_turning_on_without_email_goes_to_email(hass: HomeAssistant) -> None:
    entry = await _setup(hass)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"next_step_id": "modules"})
    form = {"mod_os": True, "mod_other": True, "mod_reboot": True, "mod_watchdogs": True, "mod_ihn": True}
    result = await hass.config_entries.options.async_configure(result["flow_id"], form)
    assert result["type"] is FlowResultType.FORM and result["step_id"] == "ihn_email"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"email_to": "t@example.com", "smtp_host": "smtp.example.com", "smtp_port": 587}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert entry.options["mod_ihn"] is True and entry.options["smtp_host"] == "smtp.example.com"
    assert hass.states.get("sensor.ha_auto_maintenance_ihn_problems") is not None


async def test_turning_on_with_email_saves_straight_away(hass: HomeAssistant) -> None:
    entry = await _setup(hass, _opts(**EMAIL))
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"next_step_id": "modules"})
    form = {"mod_os": True, "mod_other": True, "mod_reboot": True, "mod_watchdogs": True, "mod_ihn": True}
    result = await hass.config_entries.options.async_configure(result["flow_id"], form)
    assert result["type"] is FlowResultType.CREATE_ENTRY
