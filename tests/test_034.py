"""0.3.4: Email & Health device, health_* -> health_* IDs, Send report now shows everything open."""

from __future__ import annotations

from datetime import timedelta

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.ha_auto_maintenance.const import DEFAULT_OPTIONS, DOMAIN

from .conftest import _opts
from .test_health import EMAIL, _entry, _names, _report

OLD = {  # (platform, unique-id key, old object id) -> new object id
    ("select", "cfg_health_watch", "health_watch_mode"): "health_watch_mode",
    ("number", "cfg_health_after", "health_watch_alert_after"): "health_alert_after",
    ("time", "cfg_health_time", "health_email_time"): "health_report_time",
    ("button", "health_send_report", "health_send_report"): "health_send_report_now",
    ("sensor", "health_problems", "health_problems"): "health_problems",
    ("select", "cfg_health_reminders", "health_reminders"): "health_reminders",
    ("switch", "health_watch_fakebot", "health_fakebot"): "health_fakebot",
    ("switch", "health_back_fakebot", "health_fakebot_back_to_normal"): "health_fakebot_back_to_normal",
}


def _old_entry(hass, **opts) -> MockConfigEntry:
    old = {k: v for k, v in DEFAULT_OPTIONS.items() if k not in ("defaults_version", "email_heads_up_time", "health_repairs")}
    old.update(defaults_version=3, **opts)
    entry = MockConfigEntry(domain=DOMAIN, title="HA Auto Maintenance", data={}, options=old)
    entry.add_to_hass(hass)
    return entry


async def test_health_ids_move_to_health(hass: HomeAssistant) -> None:
    _entry(hass, "fakebot", "Lock", ConfigEntryState.LOADED)
    entry = _old_entry(hass, mod_health=True, health_watch="pick", health_repairs=True)
    reg = er.async_get(hass)
    for (platform, key, obj), _new in OLD.items():
        reg.async_get_or_create(platform, DOMAIN, f"{entry.entry_id}_{key}",
                                suggested_object_id=f"{DOMAIN}_{obj}", config_entry=entry)
    reg.async_get_or_create("switch", DOMAIN, f"{entry.entry_id}_cfg_health_repairs",
                            suggested_object_id="my_own_id", config_entry=entry)  # renamed by hand
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    want = entry.runtime_data.preferred_ids
    for (platform, key, _obj), _new in OLD.items():
        uid = f"{entry.entry_id}_{key}"
        assert reg.async_get_entity_id(platform, DOMAIN, uid) == want[(platform, uid)]  # 0.3.6: device + name
    assert reg.async_get_entity_id("switch", DOMAIN, f"{entry.entry_id}_cfg_health_repairs") == "switch.my_own_id"


async def test_upgrade_keeps_what_the_box_had(hass: HomeAssistant) -> None:
    on = _old_entry(hass, mod_health=True, other_int_order={}, other_int_mode={"esphome": "night"})
    assert await hass.config_entries.async_setup(on.entry_id)
    await hass.async_block_till_done()
    o = on.options
    assert o["health_repairs"] is True  # repairs were reported with the module on
    assert o["email_heads_up_time"] == "07:00:00"  # its old default, not 07:30
    assert o["other_int_order"] == {}  # 0.3.3 box: nothing pinned to 0.3.2 values (esphome stays on 2)
    assert o["defaults_version"] == 7


async def test_upgrade_module_off_means_repairs_off(hass: HomeAssistant) -> None:
    off = _old_entry(hass, mod_health=False, health_repairs=True)  # 0.3.3 saved True, but it never reported
    assert await hass.config_entries.async_setup(off.entry_id)
    await hass.async_block_till_done()
    assert off.options["health_repairs"] is False
    assert hass.states.get("switch.auto_maintenance_email_health_watch_repairs").state == "off"


async def test_send_report_now_shows_everything_open(hass: HomeAssistant, freezer) -> None:
    from .conftest import _setup

    freezer.move_to("2026-12-06T13:00:00+00:00")
    _entry(hass, "fakebot", "Front Door Lock", ConfigEntryState.SETUP_RETRY, "Device not found")
    entry = await _setup(hass, _opts(mod_health=True, health_repairs=False, **EMAIL))
    mgr = entry.runtime_data
    _names(mgr)
    mgr.health.poll()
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
    with patch.object(mgr.health, "async_report") as report:
        from homeassistant.util import dt as dt_util

        mgr.health._tick(dt_util.parse_datetime("2026-12-06T14:00:00+00:00"))  # 07:00 local, a report slot
        report.assert_not_called()


# ================================================================ 0.3.4b2
async def test_upgrade_turns_main_switches_on_where_set_up(hass: HomeAssistant) -> None:
    on = _old_entry(hass, mod_health=False, smtp_host="smtp.example.com", email_to="t@example.com",
                    notify_service="notify.mobile_app_phone")
    opts = {k: v for k, v in on.options.items() if k not in ("email_enabled", "app_enabled", "mod_health")}
    hass.config_entries.async_update_entry(on, options=opts)
    assert await hass.config_entries.async_setup(on.entry_id)
    await hass.async_block_till_done()
    o = on.options
    assert o["email_enabled"] is True and o["app_enabled"] is True
    assert o["mod_health"] is False and o["health_repairs"] is False  # health report stays as it was (off)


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
            "button", "press", {"entity_id": "button.auto_maintenance_email_health_send_test"}, blocking=True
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
        "switch", "turn_on", {"entity_id": "switch.auto_maintenance_email_health_send_app_notifications"}, blocking=True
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
