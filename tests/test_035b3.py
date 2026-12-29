"""0.3.5b3: dashboard YAML export, no header toggles, reloads unit."""
import yaml

from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.setup import async_setup_component

from custom_components.ha_auto_maintenance.dashboard import build, to_yaml, valid_url
from tests.test_035b2 import _box, _cards


async def test_gear_link_downloads_yaml(hass: HomeAssistant, hass_client_no_auth) -> None:
    assert await async_setup_component(hass, "http", {})
    entry = await _box(hass)
    flow = await hass.config_entries.options.async_init(entry.entry_id)
    flow = await hass.config_entries.options.async_configure(flow["flow_id"], {"next_step_id": "dashboard_yaml"})
    assert flow["type"] == FlowResultType.FORM
    bad = await hass.config_entries.options.async_configure(flow["flow_id"], {"url": "nohyphen"})
    assert bad["errors"] == {"url": "invalid_url"}
    done = await hass.config_entries.options.async_configure(flow["flow_id"], {"url": "am-copy"})
    assert done["type"] == FlowResultType.ABORT and done["reason"] == "dashboard_yaml_ready"
    link = done["description_placeholders"]["link"]
    client = await hass_client_no_auth()
    resp = await client.get(link)
    assert resp.status == 200 and 'filename="am-copy.yaml"' in resp.headers["Content-Disposition"]
    doc = yaml.safe_load(await resp.text())
    paths = [c["tap_action"]["navigation_path"] for c in _cards(doc) if c.get("tap_action", {}).get("action") == "navigate"
             and not c["tap_action"]["navigation_path"].startswith("/config")]
    assert paths and all(p.startswith("/am-copy/") for p in paths)
    assert (await client.get(link.split("=")[0] + "=nope")).status == 404


async def test_get_yaml_button_notifies(hass: HomeAssistant) -> None:
    assert await async_setup_component(hass, "http", {})
    await _box(hass)
    await hass.services.async_call("button", "press", {"entity_id": "button.ha_auto_maintenance_dashboard_get_yaml"},
                                   blocking=True)
    from homeassistant.components.persistent_notification import _async_get_or_create_notifications

    notes = _async_get_or_create_notifications(hass)
    msg = notes["ha_auto_maintenance_dashboard_yaml"]["message"]
    assert "/api/ha_auto_maintenance/dashboard_yaml?token=" in msg and "auto-maintenance-test" in msg


async def test_yaml_default_url_and_round_trip(hass: HomeAssistant) -> None:
    entry = await _box(hass)
    doc = yaml.safe_load(to_yaml(entry.runtime_data))
    assert doc == build(entry.runtime_data, "auto-maintenance-test")
    assert valid_url("auto-maintenance-test") and not valid_url("Auto") and not valid_url("a--b")


async def test_titled_cards_have_no_header_toggle(hass: HomeAssistant) -> None:
    entry = await _box(hass)
    titled = [c for c in _cards(build(entry.runtime_data)) if c.get("type") == "entities" and c.get("title")]
    assert titled and all(c.get("show_header_toggle") is False for c in titled)


async def test_integration_watchdog_counts_reloads(hass: HomeAssistant) -> None:
    await _box(hass)
    assert hass.states.get("sensor.ha_auto_maintenance_watchdog_lg_reloads_today").attributes["unit_of_measurement"] == "reloads"
    assert hass.states.get("sensor.ha_auto_maintenance_watchdog_shop_restarts_today").attributes["unit_of_measurement"] == "restarts"
