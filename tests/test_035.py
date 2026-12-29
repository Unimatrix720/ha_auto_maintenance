"""0.3.5: flapping integrations / repairs are one problem; Alert after defaults to 60 min."""

from __future__ import annotations

from datetime import timedelta

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir

from .conftest import _opts, _setup
from .test_health import EMAIL, _entry, _names, _report


async def _flap(hass, freezer, health, entries, cycles: int) -> None:
    """Like the TP-Link switches: down ~3 h, working for 1 min, down again."""
    for _ in range(cycles):
        freezer.tick(timedelta(hours=3))
        health.poll()
        for e in entries:
            e.mock_state(hass, ConfigEntryState.LOADED)
        freezer.tick(timedelta(minutes=1))
        health.poll()
        for e in entries:
            e.mock_state(hass, ConfigEntryState.SETUP_RETRY)
        freezer.tick(timedelta(minutes=1))
        health.poll()


async def test_flapping_entry_is_one_problem(hass: HomeAssistant, freezer) -> None:
    freezer.move_to("2026-12-27T12:55:00+00:00")  # 05:55 local
    a = _entry(hass, "fakebot", "Laundry Room Light", ConfigEntryState.SETUP_RETRY, "Connect call failed")
    b = _entry(hass, "fakebot", "Master Closet", ConfigEntryState.SETUP_RETRY, "Connect call failed")
    entry = await _setup(hass, _opts(mod_health=True, health_repairs=False, health_reminders="off",
                                     **{**EMAIL, "health_after": 60}))
    mgr = entry.runtime_data
    _names(mgr)
    health = mgr.health
    health.poll()
    await _flap(hass, freezer, health, [a, b], 8)  # a day of it
    subject, body = await _report(mgr)
    assert subject == "Health report: 1 new problem"  # counted per integration
    assert "BACK TO NORMAL" not in body
    assert "SwitchBot Bluetooth – 2 of 2 entries" in body
    assert {p["since"] for p in health.data["problems"].values()} == {"2026-12-27T12:55:00+00:00"}  # first failure
    # the next day: still flapping, reminders off – no email
    await _flap(hass, freezer, health, [a, b], 8)
    assert await _report(mgr) is None
    assert {p["times"] for p in health.data["problems"].values()} == {17}
    # really fixed: back to normal once it stays working for Alert after – one line each
    for e in (a, b):
        e.mock_state(hass, ConfigEntryState.LOADED)
    freezer.tick(timedelta(minutes=1))
    health.poll()
    freezer.tick(timedelta(minutes=61))
    subject, body = await _report(mgr)
    assert subject == "Health report: 1 back to normal"
    assert "SwitchBot Bluetooth – 2 of 2 entries" in body
    assert body.count("  - Laundry Room Light") == 1 and body.count("  - Master Closet") == 1
    assert "kept failing: down 17 times since Sun Dec 27," in body


async def test_back_to_normal_merges_old_records_and_counts_entries(hass: HomeAssistant, freezer) -> None:
    """Records stored by 0.3.4 (one per recovery) come out as one line per entry."""
    freezer.move_to("2026-12-28T14:00:00+00:00")
    e = _entry(hass, "fakebot", "Laundry Room Light", ConfigEntryState.LOADED)
    entry = await _setup(hass, _opts(mod_health=True, health_repairs=False, **EMAIL))
    mgr = entry.runtime_data
    _names(mgr)
    mgr.health.data["recovered"] = [
        {"domain": "fakebot", "title": "Laundry Room Light", "since": f"2026-12-27T{h:02d}:00:00+00:00",
         "until": f"2026-12-27T{h + 2:02d}:59:00+00:00"}
        for h in (6, 9, 12, 15)
    ]
    assert e is not None
    subject, body = await _report(mgr)
    assert subject == "Health report: 1 back to normal"
    assert "SwitchBot Bluetooth – 1 of 1 entry" in body
    assert body.count("  - Laundry Room Light") == 1
    assert "down 4 times since" in body


async def test_flapping_repair_is_one_repair(hass: HomeAssistant, freezer) -> None:
    freezer.move_to("2026-12-06T13:00:00+00:00")
    entry = await _setup(hass, _opts(mod_health=True, health_repairs=True, health_reminders="off", **EMAIL))
    mgr = entry.runtime_data
    _names(mgr)
    reg = ir.async_get(hass)
    for d, i in list(reg.issues):
        reg.async_delete(d, i)

    def raise_it():
        ir.async_create_issue(hass, "fakebot", "jammed", is_fixable=False,
                              severity=ir.IssueSeverity.WARNING, translation_key="jammed")

    raise_it()
    mgr.health.poll()
    freezer.tick(timedelta(minutes=31))
    subject, _ = await _report(mgr)
    assert subject == "Health report: 1 new repair"
    for _ in range(5):  # cleared and raised again a few minutes later, over and over
        reg.async_delete("fakebot", "jammed")
        freezer.tick(timedelta(minutes=2))
        mgr.health.poll()
        raise_it()
        freezer.tick(timedelta(hours=2))
        mgr.health.poll()
    assert await _report(mgr) is None  # not "new" again


async def test_alert_after_default_60_new_installs_only(hass: HomeAssistant) -> None:
    from custom_components.ha_auto_maintenance.const import DEFAULT_OPTIONS
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    assert DEFAULT_OPTIONS["health_after"] == 60
    old = {k: v for k, v in DEFAULT_OPTIONS.items() if k not in ("defaults_version", "health_after")}
    old["defaults_version"] = 5  # a 0.3.4 box that never changed Alert after
    box = MockConfigEntry(domain="ha_auto_maintenance", title="HA Auto Maintenance", data={}, options=old)
    box.add_to_hass(hass)
    assert await hass.config_entries.async_setup(box.entry_id)
    await hass.async_block_till_done()
    assert box.options["health_after"] == 30 and box.options["defaults_version"] == 7
