"""0.3.4: Email & Health device, ihn_* -> health_* IDs, Send report now shows everything open."""

from __future__ import annotations

from datetime import timedelta

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.ha_auto_maintenance.const import DEFAULT_OPTIONS, DOMAIN

from .conftest import _opts
from .test_ihn import EMAIL, _entry, _names, _report

OLD = {  # (platform, unique-id key, old object id) -> new object id
    ("select", "cfg_ihn_watch", "ihn_watch_mode"): "health_watch_mode",
    ("number", "cfg_ihn_after", "ihn_watch_alert_after"): "health_alert_after",
    ("time", "cfg_ihn_time", "ihn_email_time"): "health_report_time",
    ("button", "ihn_send_report", "ihn_send_report"): "health_send_report_now",
    ("sensor", "ihn_problems", "ihn_problems"): "health_problems",
    ("select", "cfg_ihn_reminders", "ihn_reminders"): "health_reminders",
    ("switch", "ihn_watch_fakebot", "ihn_fakebot"): "health_fakebot",
    ("switch", "ihn_back_fakebot", "ihn_fakebot_back_to_normal"): "health_fakebot_back_to_normal",
}


def _old_entry(hass, **opts) -> MockConfigEntry:
    old = {k: v for k, v in DEFAULT_OPTIONS.items() if k not in ("defaults_version", "email_heads_up_time", "ihn_repairs")}
    old.update(defaults_version=3, **opts)
    entry = MockConfigEntry(domain=DOMAIN, title="HA Auto Maintenance", data={}, options=old)
    entry.add_to_hass(hass)
    return entry


async def test_ihn_ids_move_to_health(hass: HomeAssistant) -> None:
    _entry(hass, "fakebot", "Lock", ConfigEntryState.LOADED)
    entry = _old_entry(hass, mod_ihn=True, ihn_watch="pick", ihn_repairs=True)
    reg = er.async_get(hass)
    for (platform, key, obj), _new in OLD.items():
        reg.async_get_or_create(platform, DOMAIN, f"{entry.entry_id}_{key}",
                                suggested_object_id=f"{DOMAIN}_{obj}", config_entry=entry)
    reg.async_get_or_create("switch", DOMAIN, f"{entry.entry_id}_cfg_ihn_repairs",
                            suggested_object_id="my_own_id", config_entry=entry)  # renamed by hand
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    for (platform, key, _obj), new in OLD.items():
        assert reg.async_get_entity_id(platform, DOMAIN, f"{entry.entry_id}_{key}") == f"{platform}.{DOMAIN}_{new}"
    assert reg.async_get_entity_id("switch", DOMAIN, f"{entry.entry_id}_cfg_ihn_repairs") == "switch.my_own_id"


async def test_upgrade_keeps_what_the_box_had(hass: HomeAssistant) -> None:
    on = _old_entry(hass, mod_ihn=True, other_int_order={}, other_int_mode={"esphome": "night"})
    assert await hass.config_entries.async_setup(on.entry_id)
    await hass.async_block_till_done()
    o = on.options
    assert o["ihn_repairs"] is True  # repairs were reported with the module on
    assert o["email_heads_up_time"] == "07:00:00"  # its old default, not 07:30
    assert o["other_int_order"] == {}  # 0.3.3 box: nothing pinned to 0.3.2 values (esphome stays on 2)
    assert o["defaults_version"] == 5


async def test_upgrade_module_off_means_repairs_off(hass: HomeAssistant) -> None:
    off = _old_entry(hass, mod_ihn=False, ihn_repairs=True)  # 0.3.3 saved True, but it never reported
    assert await hass.config_entries.async_setup(off.entry_id)
    await hass.async_block_till_done()
    assert off.options["ihn_repairs"] is False
    assert hass.states.get("switch.ha_auto_maintenance_health_watch_repairs").state == "off"


async def test_send_report_now_shows_everything_open(hass: HomeAssistant, freezer) -> None:
    from .conftest import _setup

    freezer.move_to("2026-12-06T13:00:00+00:00")
    _entry(hass, "fakebot", "Front Door Lock", ConfigEntryState.SETUP_RETRY, "Device not found")
    entry = await _setup(hass, _opts(mod_ihn=True, ihn_repairs=False, **EMAIL))
    mgr = entry.runtime_data
    _names(mgr)
    mgr.ihn.poll()
    freezer.tick(timedelta(minutes=4))
    subject, body = await _report(mgr, "Manual", manual=True)
    assert subject == "Health report: 1 new problem"
    assert "new, not in scheduled emails until 30 min" in body
    # the scheduled email still reports it as new once past Alert after
    freezer.tick(timedelta(minutes=30))
    subject, body = await _report(mgr)
    assert subject == "Health report: 1 new problem"
    assert "not in scheduled emails" not in body


async def test_no_scheduled_report_with_both_watches_off(hass: HomeAssistant, freezer) -> None:
    from unittest.mock import patch

    from .conftest import _setup

    entry = await _setup(hass, _opts(**EMAIL))
    mgr = entry.runtime_data
    with patch.object(mgr.ihn, "async_report") as report:
        from homeassistant.util import dt as dt_util

        mgr.ihn._tick(dt_util.parse_datetime("2026-12-06T14:00:00+00:00"))  # 07:00 local, a report slot
        report.assert_not_called()


# ================================================================ 0.3.4b2
async def test_upgrade_turns_main_switches_on_where_set_up(hass: HomeAssistant) -> None:
    on = _old_entry(hass, mod_ihn=False, smtp_host="smtp.example.com", email_to="t@example.com",
                    notify_service="notify.mobile_app_phone")
    opts = {k: v for k, v in on.options.items() if k not in ("email_enabled", "app_enabled", "mod_ihn")}
    hass.config_entries.async_update_entry(on, options=opts)
    assert await hass.config_entries.async_setup(on.entry_id)
    await hass.async_block_till_done()
    o = on.options
    assert o["email_enabled"] is True and o["app_enabled"] is True
    assert o["mod_ihn"] is False and o["ihn_repairs"] is False  # health report stays as it was (off)


async def test_upgrade_nothing_set_up_stays_off(hass: HomeAssistant) -> None:
    box = _old_entry(hass)
    opts = {k: v for k, v in box.options.items() if k not in ("email_enabled", "app_enabled")}
    hass.config_entries.async_update_entry(box, options=opts)
    assert await hass.config_entries.async_setup(box.entry_id)
    await hass.async_block_till_done()
    assert box.options["email_enabled"] is False and box.options["app_enabled"] is False


async def test_send_emails_off_sends_nothing_test_still_does(hass: HomeAssistant) -> None:
    from unittest.mock import patch

    from .conftest import _setup

    entry = await _setup(hass, _opts(smtp_host="smtp.example.com", email_to="t@example.com"))
    n = entry.runtime_data.notifier
    assert n.set_up and not n.configured
    with patch.object(n, "_smtp_send") as smtp:
        assert await n.async_send("Hi", "Body")  # nothing on: nothing sent, nothing failed
        smtp.assert_not_called()
        await hass.services.async_call(
            "button", "press", {"entity_id": "button.ha_auto_maintenance_email_send_test"}, blocking=True
        )
        await hass.async_block_till_done()
        assert smtp.call_count == 1  # the test goes out anyway


async def test_app_notification_is_short_with_tag_and_link(hass: HomeAssistant) -> None:
    from .conftest import _setup

    calls = []
    hass.services.async_register("notify", "mobile_app_phone", lambda call: calls.append(call.data))
    entry = await _setup(hass, _opts(notify_service="notify.mobile_app_phone", app_enabled=True))
    body = "Health report – Box\nDaily report – Mon\n\nNEW PROBLEMS (1)\n" + "\n".join(f"line {i}" for i in range(80))
    assert await entry.runtime_data.notifier.async_send(
        "Health report: 1 new problem", body, kind="health_report", url="/config/repairs"
    )
    msg = calls[0]
    assert len(msg["message"]) <= 240 and "line 50" not in msg["message"]
    assert msg["data"]["tag"] == "ha_auto_maintenance_health_report"
    assert msg["data"]["clickAction"] == msg["data"]["url"] == "/config/repairs"


async def test_app_repair_until_notify_service_picked(hass: HomeAssistant) -> None:
    from homeassistant.helpers import issue_registry as ir

    from custom_components.ha_auto_maintenance import repairs as rep

    from .conftest import _setup

    hass.services.async_register("notify", "mobile_app_phone", lambda call: None)
    entry = await _setup(hass)
    await hass.services.async_call(
        "switch", "turn_on", {"entity_id": "switch.ha_auto_maintenance_app_notifications_enabled"}, blocking=True
    )
    await hass.async_block_till_done()
    assert ir.async_get(hass).async_get_issue(DOMAIN, "app_notify_missing").is_fixable
    flow = rep.AppNotifyFix()
    flow.hass = hass
    res = await flow.async_step_confirm()
    field = next(v for k, v in res["data_schema"].schema.items() if str(k) == "notify_service")
    assert "notify.mobile_app_phone" in field.config["options"]
    res = await flow.async_step_confirm({"notify_service": "notify.mobile_app_phone"})
    await hass.async_block_till_done()
    assert entry.options["notify_service"] == "notify.mobile_app_phone"
    assert ir.async_get(hass).async_get_issue(DOMAIN, "app_notify_missing") is None


def test_short_text() -> None:
    from custom_components.ha_auto_maintenance.notifier import short_text

    assert short_text("A\n\n- B\nC\nD") == "A · B · C"
