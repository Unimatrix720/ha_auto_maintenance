"""Open each fixable Repair the way the UI does (HTTP), not by calling the flow."""

from __future__ import annotations

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir
from homeassistant.setup import async_setup_component

from custom_components.ha_auto_maintenance.const import DOMAIN

from .conftest import _opts, _setup
from .test_033 import _cloud, _int_sub


@pytest.mark.parametrize("issue_id", ["internet_check_missing", "self_update_missing", "health_email_missing",
                                      "app_notify_missing"])
async def test_fix_opens_from_ui(hass: HomeAssistant, hass_client, issue_id, tmp_path, monkeypatch) -> None:
    from custom_components.ha_auto_maintenance import self_update

    monkeypatch.setattr(self_update, "automations_path", lambda h: str(tmp_path / "automations.yaml"))
    assert await async_setup_component(hass, "http", {})
    assert await async_setup_component(hass, "repairs", {})
    cloud = _cloud(hass)
    await _setup(hass, _opts(email_enabled=True, app_enabled=True), subentries=[_int_sub(cloud)])
    await hass.async_block_till_done()
    assert ir.async_get(hass).async_get_issue(DOMAIN, issue_id) is not None, issue_id
    client = await hass_client()
    resp = await client.post("/api/repairs/issues/fix", json={"handler": DOMAIN, "issue_id": issue_id})
    text = await resp.text()
    assert resp.status == 200, text
    data = await resp.json()
    assert data["type"] == "form" and data["step_id"] == "confirm", data  # shows the form, does nothing yet
    assert not (tmp_path / "automations.yaml").exists()
    if issue_id == "health_email_missing":  # opening it must not touch the email settings
        entry = hass.config_entries.async_entries(DOMAIN)[0]
        assert entry.options.get("smtp_host", "") == "" and entry.options["email_enabled"] is True
