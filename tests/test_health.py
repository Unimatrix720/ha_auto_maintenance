"""Tests for Integration Health Notifications (0.3.0)."""

from __future__ import annotations

from datetime import datetime, timedelta
from unittest.mock import AsyncMock, patch

from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.util import dt as dt_util
from homeassistant.helpers import device_registry as dr, entity_registry as er, issue_registry as ir

from custom_components.ha_auto_maintenance.const import DOMAIN

from .conftest import _opts, _setup

EMAIL = {"email_to": "t@example.com", "smtp_host": "smtp.example.com", "email_enabled": True, "health_after": 30}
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
        sent = await mgr.health.async_report(kind, **kw)
    if not sent:
        return None
    subject, body = send.await_args.args[:2]
    assert send.await_args.kwargs.get("footer") is False
    return subject, body


async def test_email_and_health_device_always_there_watching_on(hass: HomeAssistant) -> None:
    await _setup(hass)
    assert hass.states.get("sensor.auto_maintenance_email_health_problems") is not None
    assert hass.states.get("switch.auto_maintenance_email_health_watch_integrations").state == "on"
    assert hass.states.get("switch.auto_maintenance_email_health_watch_repairs").state == "on"
    assert hass.states.get("switch.auto_maintenance_email_health_send_emails").state == "off"
    assert hass.states.get("switch.auto_maintenance_email_health_send_app_notifications").state == "off"
    assert hass.states.get("button.auto_maintenance_email_health_send_report_now") is not None
    assert hass.states.get("button.auto_maintenance_email_health_send_test") is not None
    assert hass.states.get("time.auto_maintenance_email_health_heads_up_time").state == "07:30:00"
    dev = dr.async_get(hass).async_get_device(
        identifiers={(DOMAIN, f"{hass.config_entries.async_entries(DOMAIN)[0].entry_id}_health")}
    )
    assert dev.name == "Auto Maintenance Email & Health"
    ents = {e.entity_id for e in er.async_entries_for_device(er.async_get(hass), dev.id)}
    assert {"switch.auto_maintenance_email_health_problems", "select.auto_maintenance_email_health_run_summary",
            "switch.auto_maintenance_email_health_heads_up_day_before"} <= ents
    assert ir.async_get(hass).async_get_issue(DOMAIN, "health_email_missing") is None


async def test_device_settings_created(hass: HomeAssistant) -> None:
    await _setup(hass, _opts(mod_health=True, health_repairs=False, **EMAIL))
    assert hass.states.get("select.auto_maintenance_email_health_watch_mode").state == "All integrations"
    assert hass.states.get("select.auto_maintenance_email_health_report_schedule").state == "Daily"
    assert hass.states.get("number.auto_maintenance_email_health_alert_after").state == "30.0"
    assert hass.states.get("time.auto_maintenance_email_health_report_time").state == "07:00:00"
    assert hass.states.get("select.auto_maintenance_email_health_report_weekly_day").state == "Monday"
    assert hass.states.get("select.auto_maintenance_email_health_reminders").state == "Every report"
    assert hass.states.get("select.auto_maintenance_email_health_reminders_day").state == "Monday"
    assert hass.states.get("switch.auto_maintenance_email_health_reminders") is None
    assert hass.states.get("switch.auto_maintenance_email_health_back_to_normal").state == "on"
    assert hass.states.get("button.auto_maintenance_email_health_send_report_now") is not None
    assert hass.states.get("sensor.auto_maintenance_email_health_problems").state == "0"


async def test_report_new_still_back_to_normal(hass: HomeAssistant, freezer) -> None:
    freezer.move_to("2026-12-06T13:00:00+00:00")
    _entry(hass, "fakebot", "Front Door Lock", ConfigEntryState.SETUP_RETRY, "Device not found")
    _entry(hass, "fakebot", "Hall Bot", ConfigEntryState.LOADED)
    nvr = _entry(hass, "fakenvr", "Protect NVR", ConfigEntryState.SETUP_ERROR, "Cannot connect")
    entry = await _setup(hass, _opts(mod_health=True, health_repairs=False, **EMAIL))
    mgr = entry.runtime_data
    _names(mgr)
    health = mgr.health

    health.poll()
    assert health.problems() == []  # not past Alert after yet
    assert len(health.problems(qualified=False)) == 2
    assert await _report(mgr) is None  # nothing to say yet

    freezer.tick(timedelta(minutes=31))
    subject, body = await _report(mgr)
    assert subject == "Health report: 2 new problems"
    assert "NEW PROBLEMS (2)" in body and "STILL FAILING" not in body
    assert "SwitchBot Bluetooth – 1 of 2 entries" in body
    assert "  - Front Door Lock" in body
    assert "Failed to set up, retrying – since" in body and "(31 min)" in body
    assert "Error: Device not found" in body
    assert "UniFi Protect – 1 of 1 entry" in body and "Failed to set up – since" in body
    assert "Where to look: Settings → Devices & services." in body
    assert "Watching: all integrations · Alert after 30 min · Daily at 07:00 · Reminders every report" in body

    # next report: reminders list them again
    freezer.tick(timedelta(hours=1))
    subject, body = await _report(mgr)
    assert subject == "Health report: 2 still failing"
    assert "STILL FAILING (2)" in body and "NEW PROBLEMS" not in body
    assert "(1 h 31 min)" in body

    # the NVR recovers
    nvr.mock_state(hass, ConfigEntryState.LOADED)
    freezer.tick(timedelta(minutes=5))
    health.poll()
    # working again – back to normal once it has stayed working for Alert after
    assert health.data["recovered"] == [] and health.problems(qualified=True)[0]["title"] == "Front Door Lock"
    freezer.tick(timedelta(minutes=31))
    health.poll()
    subject, body = await _report(mgr)
    assert subject == "Health report: 1 still failing, 1 back to normal"
    assert "BACK TO NORMAL (1)" in body and "  - Protect NVR" in body
    assert "Working again at" in body and "was down 1 h 36 min" in body

    # reminders off and nothing new: no email
    mgr.async_set_option("health_reminders", "off")
    await hass.async_block_till_done()
    assert await _report(mgr) is None


async def test_short_blip_never_reported(hass: HomeAssistant, freezer) -> None:
    freezer.move_to("2026-12-06T13:00:00+00:00")
    e = _entry(hass, "fakebot", "Front Door Lock", ConfigEntryState.SETUP_RETRY)
    entry = await _setup(hass, _opts(mod_health=True, health_repairs=False, **EMAIL))
    health = entry.runtime_data.health
    health.poll()
    freezer.tick(timedelta(minutes=10))
    e.mock_state(hass, ConfigEntryState.LOADED)
    health.poll()
    freezer.tick(timedelta(minutes=31))
    health.poll()
    assert health.data["recovered"] == [] and health.data["problems"] == {}
    assert await _report(entry.runtime_data) is None


async def test_disabled_entries_and_own_entry_ignored(hass: HomeAssistant, freezer) -> None:
    from homeassistant.config_entries import ConfigEntryDisabler

    freezer.move_to("2026-12-06T13:00:00+00:00")
    e = MockConfigEntry(domain="fakebot", title="Old Bot", disabled_by=ConfigEntryDisabler.USER)
    e.add_to_hass(hass)
    e.mock_state(hass, ConfigEntryState.SETUP_ERROR)
    entry = await _setup(hass, _opts(mod_health=True, health_repairs=False, **EMAIL))
    entry.runtime_data.health.poll()
    assert entry.runtime_data.health.data["problems"] == {}


async def test_nothing_judged_during_startup(hass: HomeAssistant, freezer) -> None:
    freezer.move_to("2026-12-06T13:00:00+00:00")
    _entry(hass, "fakebot", "Front Door Lock", ConfigEntryState.SETUP_RETRY)
    entry = await _setup(hass, _opts(mod_health=True, health_repairs=False, **EMAIL))
    mgr = entry.runtime_data
    mgr.started_at = dt_util.utcnow() - timedelta(minutes=5)
    mgr.health.poll()
    assert mgr.health.data["problems"] == {}
    freezer.tick(timedelta(minutes=11))
    mgr.health.poll()
    assert len(mgr.health.data["problems"]) == 1


async def test_pick_list_switches(hass: HomeAssistant, freezer) -> None:
    freezer.move_to("2026-12-06T13:00:00+00:00")
    _entry(hass, "fakebot", "Front Door Lock", ConfigEntryState.SETUP_RETRY)
    nvr = _entry(hass, "fakenvr", "Protect NVR", ConfigEntryState.SETUP_ERROR)
    entry = await _setup(hass, _opts(mod_health=True, health_repairs=False, health_watch="pick", **EMAIL))
    mgr = entry.runtime_data
    # one pair per integration, on by default; no global Back to normal
    assert hass.states.get("switch.auto_maintenance_email_health_fakebot").state == "on"
    assert hass.states.get("switch.auto_maintenance_email_health_fakebot_back_to_normal").state == "on"
    assert hass.states.get("switch.auto_maintenance_email_health_fakenvr").state == "on"
    assert hass.states.get("switch.auto_maintenance_email_health_back_to_normal") is None

    await hass.services.async_call("switch", "turn_off", {"entity_id": "switch.auto_maintenance_email_health_fakebot"}, blocking=True)
    await hass.services.async_call(
        "switch", "turn_off", {"entity_id": "switch.auto_maintenance_email_health_fakenvr_back_to_normal"}, blocking=True
    )
    await hass.async_block_till_done()
    mgr.health.poll()
    assert {p["domain"] for p in mgr.health.data["problems"].values()} == {"fakenvr"}

    freezer.tick(timedelta(minutes=40))
    subject, _ = await _report(mgr)
    assert subject == "Health report: 1 new problem"
    nvr.mock_state(hass, ConfigEntryState.LOADED)
    mgr.health.poll()
    # recovered, but its Back to normal switch is off: reminders on, nothing failing -> no email
    assert await _report(mgr) is None


async def test_send_report_now_with_nothing_to_report(hass: HomeAssistant) -> None:
    entry = await _setup(hass, _opts(mod_health=True, health_repairs=False, **EMAIL))
    mgr = entry.runtime_data
    with patch.object(mgr.notifier, "async_send", AsyncMock(return_value=True)) as send:
        await hass.services.async_call(
            "button", "press", {"entity_id": "button.auto_maintenance_email_health_send_report_now"}, blocking=True
        )
    subject, body = send.await_args.args[:2]
    assert subject == "Health report: no problems"
    assert "Manual report" in body and "No integration problems right now." in body


async def test_daily_schedule_sends_at_the_set_time(hass: HomeAssistant, freezer) -> None:
    # a fixed mid-month Tuesday, so no maintenance restart / update window lands in the jump
    freezer.move_to(dt_util.as_utc(datetime(2026, 6, 16, 12, 0, tzinfo=dt_util.get_default_time_zone())))
    entry = await _setup(hass, _opts(mod_health=True, health_repairs=False, health_time="07:00:00", **EMAIL))
    health = entry.runtime_data.health
    with patch.object(health, "async_report", AsyncMock(return_value=True)) as report:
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


async def test_turning_on_without_email_raises_repair_and_fix_sets_it_up(hass: HomeAssistant) -> None:
    from custom_components.ha_auto_maintenance import repairs as rep

    entry = await _setup(hass)
    await hass.services.async_call(
        "switch", "turn_on", {"entity_id": "switch.auto_maintenance_email_health_send_emails"}, blocking=True
    )
    await hass.async_block_till_done()
    assert entry.options["email_enabled"] is True
    issue = ir.async_get(hass).async_get_issue(DOMAIN, "health_email_missing")
    assert issue is not None and issue.is_fixable
    flow = rep.HealthEmailFix()
    flow.hass = hass
    res = await flow.async_step_confirm()
    assert res["type"] is FlowResultType.FORM
    res = await flow.async_step_confirm({"email_to": "t@example.com; u@example.com", "smtp_host": "smtp.example.com"})
    assert res["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert entry.options["smtp_host"] == "smtp.example.com"
    assert ir.async_get(hass).async_get_issue(DOMAIN, "health_email_missing") is None


async def test_turning_on_with_email_no_repair(hass: HomeAssistant) -> None:
    await _setup(hass, _opts(**EMAIL))
    await hass.services.async_call(
        "switch", "turn_on", {"entity_id": "switch.auto_maintenance_email_health_watch_repairs"}, blocking=True
    )
    await hass.async_block_till_done()
    assert ir.async_get(hass).async_get_issue(DOMAIN, "health_email_missing") is None


async def test_weekly_schedule_and_weekly_reminders(hass: HomeAssistant, freezer) -> None:
    """Weekly email on Monday, reminders weekly on Thursday: Thursday only
    repeats what's still failing, never new problems early."""
    freezer.move_to("2026-12-07T15:00:00+00:00")  # Mon Dec 7, 07:00 Pacific
    _entry(hass, "fakebot", "Front Door Lock", ConfigEntryState.SETUP_RETRY)
    entry = await _setup(hass, _opts(mod_health=True, health_repairs=False, health_schedule="weekly", health_weekly_day="mon",
                                     health_reminders="weekly", health_reminder_day="thu", **EMAIL))
    mgr = entry.runtime_data
    _names(mgr)
    health = mgr.health
    health.poll()
    freezer.tick(timedelta(minutes=40))  # past Alert after

    # Tue 07:00: no slot at all
    tue = dt_util.parse_datetime("2026-12-08T15:00:00+00:00")
    assert health.slots(tue) == (False, False)
    # Thu 07:00: reminder only – the new problem isn't reported early
    thu = dt_util.parse_datetime("2026-12-10T15:00:00+00:00")
    assert health.slots(thu) == (False, True)
    assert health.build_report("Weekly reminder", thu, report_slot=False, reminder_slot=True) is None
    # next Mon 07:00: the weekly report
    mon = dt_util.parse_datetime("2026-12-14T15:00:00+00:00")
    assert health.slots(mon) == (True, False)
    subject, body = health.build_report("Weekly", mon, report_slot=True)
    assert subject == "Health report: 1 new problem" and "Weekly report" in body
    assert "Weekly on Monday at 07:00 · Reminders weekly on Thursday at 07:00" in body
    # following Thu: reminder-only email with just Still failing
    thu2 = dt_util.parse_datetime("2026-12-17T15:00:00+00:00")
    subject, body = health.build_report("Weekly reminder", thu2, report_slot=False, reminder_slot=True)
    assert subject == "Health report: 1 still failing"
    assert "STILL FAILING (1)" in body and "NEW PROBLEMS" not in body and "Weekly reminder report" in body


async def test_daily_with_weekly_reminders_on_the_same_day(hass: HomeAssistant, freezer) -> None:
    freezer.move_to("2026-12-07T15:00:00+00:00")
    _entry(hass, "fakebot", "Front Door Lock", ConfigEntryState.SETUP_RETRY)
    entry = await _setup(hass, _opts(mod_health=True, health_repairs=False, health_reminders="weekly", health_reminder_day="wed", **EMAIL))
    health = entry.runtime_data.health
    health.poll()
    freezer.tick(timedelta(minutes=40))
    assert health.build_report("Daily", report_slot=True) is not None  # Tue-ish: new problem reported
    tue = dt_util.parse_datetime("2026-12-08T15:00:00+00:00")
    assert health.slots(tue) == (True, False)
    assert health.build_report("Daily", tue, report_slot=True) is None  # no daily repeat
    wed = dt_util.parse_datetime("2026-12-09T15:00:00+00:00")
    assert health.slots(wed) == (True, True)  # one email for both
    subject, _ = health.build_report("Daily", wed, report_slot=True, reminder_slot=True)
    assert subject == "Health report: 1 still failing"


async def test_tick_sends_one_email_per_slot(hass: HomeAssistant, freezer) -> None:
    entry = await _setup(hass, _opts(mod_health=True, health_repairs=False, health_schedule="hourly", **EMAIL))
    health = entry.runtime_data.health
    with patch.object(health, "async_report", AsyncMock(return_value=True)) as report:
        health._tick(dt_util.parse_datetime("2026-12-07T15:30:00+00:00"))
        await hass.async_block_till_done()
        assert not report.await_count
        health._tick(dt_util.parse_datetime("2026-12-07T16:00:00+00:00"))
        await hass.async_block_till_done()
        assert report.await_count == 1 and report.await_args.args[0] == "Hourly"


async def test_reminders_switch_migrates_to_dropdown(hass: HomeAssistant) -> None:
    from homeassistant.helpers import entity_registry as er
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    from custom_components.ha_auto_maintenance.const import DOMAIN

    entry = MockConfigEntry(domain=DOMAIN, title="HA Auto Maintenance", data={},
                            options=_opts(mod_health=True, health_repairs=False, health_reminders=False, **EMAIL))
    entry.add_to_hass(hass)
    reg = er.async_get(hass)
    reg.async_get_or_create("switch", DOMAIN, f"{entry.entry_id}_cfg_health_reminders", config_entry=entry,
                            suggested_object_id="ha_auto_maintenance_health_reminders")
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.options["health_reminders"] == "off"
    assert hass.states.get("select.auto_maintenance_email_health_reminders").state == "Off"
    assert reg.async_get("switch.auto_maintenance_email_health_reminders") is None  # old switch gone


# ================================================================ 0.3.3b6: Repairs
def _repair(hass, domain, issue_id, severity=ir.IssueSeverity.WARNING, key=None, **ph):
    ir.async_create_issue(
        hass, domain, issue_id, is_fixable=False, severity=severity,
        translation_key=key or issue_id, translation_placeholders=ph or None,
    )


async def test_repairs_reported_new_still_resolved(hass: HomeAssistant, freezer) -> None:
    freezer.move_to("2026-12-06T13:00:00+00:00")
    entry = await _setup(hass, _opts(mod_health=True, health_repairs=True, **EMAIL))
    mgr = entry.runtime_data
    _names(mgr)
    health = mgr.health
    assert hass.states.get("switch.auto_maintenance_email_health_watch_repairs").state == "on"
    reg = ir.async_get(hass)
    for d, i in list(reg.issues):  # start clean (this integration's own suggestions)
        reg.async_delete(d, i)
    _repair(hass, "fakebot", "low_battery_front_door", ir.IssueSeverity.ERROR)
    _repair(hass, "fakenvr", "ignored_one")
    reg.async_ignore("fakenvr", "ignored_one", True)
    health.poll()
    assert health.repairs() == [] and len(health.repairs(qualified=False)) == 1  # ignored one skipped
    assert await _report(mgr) is None  # not past Alert after yet

    freezer.tick(timedelta(minutes=31))
    subject, body = await _report(mgr)
    assert subject == "Health report: 1 new repair"
    assert "NEW REPAIRS (1)" in body and "SwitchBot Bluetooth" in body
    assert "  - Low battery front door" in body and "Error – since" in body
    assert "Settings → Repairs" in body and "all integrations + Repairs" in body
    assert hass.states.get("sensor.auto_maintenance_email_health_problems").attributes["repairs_count"] == 1

    freezer.tick(timedelta(hours=1))
    subject, body = await _report(mgr)
    assert subject == "Health report: 1 repair still open"
    assert "REPAIRS STILL OPEN (1)" in body

    reg.async_delete("fakebot", "low_battery_front_door")
    freezer.tick(timedelta(minutes=5))
    health.poll()
    assert await _report(mgr) is None  # gone – resolved once it stays gone for Alert after
    freezer.tick(timedelta(minutes=31))
    subject, body = await _report(mgr)
    assert subject == "Health report: 1 repair resolved"
    assert "REPAIRS RESOLVED (1)" in body and "Resolved at" in body
    assert await _report(mgr) is None


async def test_repairs_not_limited_by_pick_list_and_can_be_off(hass: HomeAssistant, freezer) -> None:
    freezer.move_to("2026-12-06T13:00:00+00:00")
    entry = await _setup(hass, _opts(mod_health=True, health_repairs=True, health_watch="pick", health_int_watch={"fakebot": False}, **EMAIL))
    mgr = entry.runtime_data
    _names(mgr)
    reg = ir.async_get(hass)
    for d, i in list(reg.issues):
        reg.async_delete(d, i)
    _repair(hass, "fakebot", "jammed")
    mgr.health.poll()
    freezer.tick(timedelta(minutes=31))
    subject, _body = await _report(mgr)
    assert subject == "Health report: 1 new repair"  # reported though fakebot isn't picked
    await hass.services.async_call(
        "switch", "turn_off", {"entity_id": "switch.auto_maintenance_email_health_watch_repairs"}, blocking=True
    )
    _repair(hass, "fakebot", "another")
    freezer.tick(timedelta(hours=2))
    assert await _report(mgr) is None
    assert mgr.health.data["repairs"] == {}


async def test_repair_title_from_translations(hass: HomeAssistant, freezer) -> None:
    freezer.move_to("2026-12-06T13:00:00+00:00")
    entry = await _setup(hass, _opts(mod_health=True, health_repairs=True, **EMAIL))
    mgr = entry.runtime_data
    reg = ir.async_get(hass)
    for d, i in list(reg.issues):
        reg.async_delete(d, i)
    # this integration's own Repair: its real title comes from strings
    _repair(hass, "ha_auto_maintenance", "internet_check_missing", names="LG")
    mgr.health.poll()
    freezer.tick(timedelta(minutes=31))
    _subject, body = await _report(mgr)
    assert "  - Set up an internet check" in body
