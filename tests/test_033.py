"""0.3.3: integration watchdogs – reload an integration whose entities have gone unavailable."""

from __future__ import annotations

from datetime import timedelta
from types import MappingProxyType
from unittest.mock import AsyncMock, patch

from homeassistant.config_entries import ConfigEntryState, ConfigSubentry
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er, issue_registry as ir
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

from custom_components.ha_auto_maintenance.const import DOMAIN

from .conftest import _setup

ENTS = ("sensor.washer_state", "sensor.dryer_state", "sensor.dishwasher_state")


def _cloud(hass: HomeAssistant, state=ConfigEntryState.LOADED) -> MockConfigEntry:
    cloud = MockConfigEntry(domain="fakecloud", title="LG ThinQ")
    cloud.add_to_hass(hass)
    cloud.mock_state(hass, state)
    reg = er.async_get(hass)
    for eid in ENTS:
        reg.async_get_or_create("sensor", "fakecloud", eid, suggested_object_id=eid.split(".")[1], config_entry=cloud)
        hass.states.async_set(eid, "idle")
    return cloud


def _int_sub(cloud: MockConfigEntry, name="LG", **kw) -> ConfigSubentry:
    data = {"kind": "integration", "name": name, "config_entry": cloud.entry_id, **kw}
    return ConfigSubentry(data=MappingProxyType(data), subentry_type="watchdog", title=name, unique_id=None)


def _all(hass: HomeAssistant, state: str, ents=ENTS) -> None:
    for eid in ents:
        hass.states.async_set(eid, state)


async def _tick(hass: HomeAssistant, freezer, minutes: float) -> None:
    freezer.tick(timedelta(minutes=minutes))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()


def _wd(entry):
    return next(iter(entry.runtime_data.watchdogs.values()))


async def test_reloads_when_all_entities_unavailable(hass: HomeAssistant, freezer) -> None:
    cloud = _cloud(hass)
    entry = await _setup(hass, subentries=[_int_sub(cloud)])
    wd = _wd(entry)
    assert wd.kind == "integration" and set(wd.watched) == set(ENTS)
    with patch.object(hass.config_entries, "async_reload", new=AsyncMock()) as reload:
        # one appliance switched off is normal – not down with "all"
        _all(hass, "unavailable", ENTS[:1])
        await _tick(hass, freezer, 31)
        reload.assert_not_awaited()
        assert wd.status == "OK"
        # everything unavailable while the integration still looks loaded
        _all(hass, "unavailable")
        await hass.async_block_till_done()
        assert wd.status == "Down"
        await _tick(hass, freezer, 29)
        reload.assert_not_awaited()  # 30 min default
        await _tick(hass, freezer, 2)
        reload.assert_awaited_once_with(cloud.entry_id)
    assert wd.status == "Cooling down"
    assert hass.states.get("sensor.ha_auto_maintenance_watchdog_lg_reloads_today").state == "1"
    assert hass.states.get("number.ha_auto_maintenance_watchdog_lg_reload_max_within").state == "6.0"
    _all(hass, "idle")
    await hass.async_block_till_done()
    assert wd.status == "OK"


async def test_any_mode_and_picked_entities(hass: HomeAssistant, freezer) -> None:
    cloud = _cloud(hass)
    entry = await _setup(hass, subentries=[_int_sub(cloud, down_mode="any", entities=[ENTS[0]])])
    wd = _wd(entry)
    assert wd.watched == [ENTS[0]]
    with patch.object(hass.config_entries, "async_reload", new=AsyncMock()) as reload:
        _all(hass, "unavailable", ENTS[1:])  # not watched
        await _tick(hass, freezer, 31)
        reload.assert_not_awaited()
        _all(hass, "unavailable", ENTS[:1])
        await hass.async_block_till_done()
        await _tick(hass, freezer, 31)
        reload.assert_awaited_once()


async def test_required_entity_holds_off(hass: HomeAssistant, freezer) -> None:
    cloud = _cloud(hass)
    hass.states.async_set("binary_sensor.internet", "off")
    entry = await _setup(hass, subentries=[_int_sub(cloud, required_entity="binary_sensor.internet")])
    wd = _wd(entry)
    with patch.object(hass.config_entries, "async_reload", new=AsyncMock()) as reload:
        _all(hass, "unavailable")
        await hass.async_block_till_done()
        await _tick(hass, freezer, 31)
        reload.assert_not_awaited()
        assert wd.status == "Waiting (internet down)"
        # a broken check (unavailable) doesn't block reloads
        hass.states.async_set("binary_sensor.internet", "unavailable")
        await _tick(hass, freezer, 2)
        reload.assert_awaited_once()


async def test_leaves_alone_an_integration_ha_is_retrying(hass: HomeAssistant, freezer) -> None:
    cloud = _cloud(hass, ConfigEntryState.SETUP_RETRY)
    entry = await _setup(hass, subentries=[_int_sub(cloud)])
    wd = _wd(entry)
    with patch.object(hass.config_entries, "async_reload", new=AsyncMock()) as reload:
        _all(hass, "unavailable")
        await hass.async_block_till_done()
        await _tick(hass, freezer, 31)
        reload.assert_not_awaited()
    assert wd.status == "Waiting (Home Assistant is retrying it)"


async def test_holds_off_while_updates_install(hass: HomeAssistant, freezer) -> None:
    cloud = _cloud(hass)
    entry = await _setup(hass, subentries=[_int_sub(cloud)])
    wd = _wd(entry)
    with patch.object(hass.config_entries, "async_reload", new=AsyncMock()) as reload, \
         patch.object(entry.runtime_data, "busy", return_value=True):
        _all(hass, "unavailable")
        await hass.async_block_till_done()
        await _tick(hass, freezer, 31)
        reload.assert_not_awaited()
    assert wd.status == "Waiting (updates installing)"


async def test_gives_up_after_limit_and_clears(hass: HomeAssistant, freezer) -> None:
    cloud = _cloud(hass)
    entry = await _setup(hass, subentries=[_int_sub(cloud)])
    wd = _wd(entry)
    issue_id = f"watchdog_integration_limit_{wd.subentry_id}"
    with patch.object(hass.config_entries, "async_reload", new=AsyncMock()) as reload, \
         patch.object(entry.runtime_data, "alert_problem") as alert:
        _all(hass, "unavailable")
        await hass.async_block_till_done()
        await _tick(hass, freezer, 31)  # reload 1
        await _tick(hass, freezer, 16)  # reload 2
        await _tick(hass, freezer, 16)  # reload 3
        assert reload.await_count == 3
        await _tick(hass, freezer, 16)
        assert reload.await_count == 3  # 3 in 6 h – stops
        assert wd.status == "Gave up"
        assert ir.async_get(hass).async_get_issue(DOMAIN, issue_id) is not None
        alert.assert_called_once()
    _all(hass, "idle")
    await hass.async_block_till_done()
    assert wd.status == "OK"
    assert ir.async_get(hass).async_get_issue(DOMAIN, issue_id) is None


async def test_not_in_update_health_checks(hass: HomeAssistant) -> None:
    cloud = _cloud(hass)
    entry = await _setup(hass, subentries=[_int_sub(cloud)])
    _all(hass, "unavailable")
    assert entry.runtime_data.health_entities() == []
    assert entry.runtime_data.unhealthy_entities() == []


async def test_add_integration_watchdog_flow(hass: HomeAssistant) -> None:
    cloud = _cloud(hass)
    entry = await _setup(hass)
    result = await hass.config_entries.subentries.async_init((entry.entry_id, "watchdog"), context={"source": "user"})
    assert result["type"] is FlowResultType.MENU
    assert result["menu_options"] == ["addon", "integration"]
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], {"next_step_id": "integration"})
    field = next(v for k, v in result["data_schema"].schema.items() if str(k) == "config_entry")
    assert {o["value"] for o in field.config["options"]} == {cloud.entry_id}  # not this integration itself
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        {"name": "LG", "config_entry": cloud.entry_id, "down_mode": "all", "entities": [],
         "down_for": 30, "cooldown": 15, "max_per_hour": 3, "window_hours": 6},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    sub = next(iter(entry.subentries.values()))
    assert sub.data["kind"] == "integration" and "required_entity" not in sub.data
    assert hass.states.get("sensor.ha_auto_maintenance_watchdog_lg_status").state == "OK"
    assert hass.states.get("switch.ha_auto_maintenance_watchdog_lg_restart_reboot_host") is None
    # reconfigure shows the integration form
    result = await entry.start_subentry_reconfigure_flow(hass, sub.subentry_id)
    assert result["step_id"] == "reconfigure_integration"
