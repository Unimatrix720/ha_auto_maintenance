"""Fixable Repairs: set up the internet check (Ping) and create / update the
Self Update automation."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant import data_entry_flow
from homeassistant.components.repairs import RepairsFlow
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import selector

from .const import (
    DOMAIN,
    ISSUE_APP_MISSING,
    ISSUE_HEALTH_EMAIL,
    ISSUE_INTERNET_MISSING,
    ISSUE_SELF_UPDATE_MISSING,
    ISSUE_SELF_UPDATE_LEGACY,
    ISSUE_SELF_UPDATE_OUTDATED,
)

DEFAULT_PING_HOST = "1.1.1.1"


def _manager(hass: HomeAssistant):
    entry = next(iter(hass.config_entries.async_loaded_entries(DOMAIN)), None)
    return entry.runtime_data if entry else None


class InternetCheckFix(RepairsFlow):
    """Sets up Home Assistant's Ping (ICMP) integration for an IP address."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> data_entry_flow.FlowResult:
        # Home Assistant starts a fix flow with the issue's data – that isn't a submit
        return await self.async_step_confirm()

    async def async_step_confirm(self, user_input: dict[str, Any] | None = None) -> data_entry_flow.FlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            host = str(user_input["host"]).strip()
            try:
                result = await self.hass.config_entries.flow.async_init(
                    "ping", context={"source": "user"}, data={"host": host}
                )
            except Exception:  # noqa: BLE001 – Ping missing / failed to load
                result = None
            ok = result is not None and (
                result["type"] is data_entry_flow.FlowResultType.CREATE_ENTRY
                or (result["type"] is data_entry_flow.FlowResultType.ABORT
                    and result.get("reason") == "already_configured")
            )
            if ok:
                await self.hass.async_block_till_done()
                mgr = _manager(self.hass)
                if mgr is not None:
                    mgr.tracker.log(f"Internet check set up: Ping (ICMP) for {host}")
                    mgr._check_internet()
                return self.async_create_entry(data={})
            errors["host"] = "invalid_ip" if result is not None and result.get("errors") else "ping_failed"
        return self.async_show_form(
            step_id="confirm",
            data_schema=vol.Schema(
                {vol.Required("host", default=(user_input or {}).get("host", DEFAULT_PING_HOST)): selector.TextSelector()}
            ),
            errors=errors,
        )


class SelfUpdateFix(RepairsFlow):
    """Creates the Self Update automation (or replaces it with this release's version)."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> data_entry_flow.FlowResult:
        # Home Assistant starts a fix flow with the issue's data – that isn't a submit
        return await self.async_step_confirm()

    async def async_step_confirm(self, user_input: dict[str, Any] | None = None) -> data_entry_flow.FlowResult:
        if user_input is not None:
            mgr = _manager(self.hass)
            if mgr is None:
                return self.async_abort(reason="not_loaded")
            try:
                await mgr.async_write_self_update_automation()
            except HomeAssistantError as err:
                return self.async_abort(reason="self_update_failed", description_placeholders={"error": str(err)})
            return self.async_create_entry(data={})
        return self.async_show_form(step_id="confirm", data_schema=vol.Schema({}))


class HealthEmailFix(RepairsFlow):
    """A Health watch switch is on but nothing can send: the email form."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> data_entry_flow.FlowResult:
        # Home Assistant starts a fix flow with the issue's data – that isn't a submit
        return await self.async_step_confirm()

    async def async_step_confirm(self, user_input: dict[str, Any] | None = None) -> data_entry_flow.FlowResult:
        from .config_flow import email_data, email_schema

        entry = next(iter(self.hass.config_entries.async_loaded_entries(DOMAIN)), None)
        if entry is None:
            return self.async_abort(reason="not_loaded")
        opts = dict(entry.options)
        if user_input is not None:
            self.hass.config_entries.async_update_entry(entry, options={**opts, **email_data(user_input, opts)})
            await self.hass.async_block_till_done()
            return self.async_create_entry(data={})
        return self.async_show_form(step_id="confirm", data_schema=email_schema(opts))


class AppNotifyFix(RepairsFlow):
    """Send app notifications is on but no notify service is picked."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> data_entry_flow.FlowResult:
        # Home Assistant starts a fix flow with the issue's data – that isn't a submit
        return await self.async_step_confirm()

    async def async_step_confirm(self, user_input: dict[str, Any] | None = None) -> data_entry_flow.FlowResult:
        entry = next(iter(self.hass.config_entries.async_loaded_entries(DOMAIN)), None)
        if entry is None:
            return self.async_abort(reason="not_loaded")
        targets = entry.runtime_data.notifier.notify_targets()
        if user_input is not None and user_input.get("notify_service"):
            self.hass.config_entries.async_update_entry(
                entry, options={**entry.options, "notify_service": user_input["notify_service"]}
            )
            await self.hass.async_block_till_done()
            return self.async_create_entry(data={})
        phones = [t for t in targets if t.startswith("notify.mobile_app_")]
        return self.async_show_form(
            step_id="confirm",
            data_schema=vol.Schema({
                vol.Required("notify_service", default=phones[0] if phones else vol.UNDEFINED): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=targets, custom_value=True, mode=selector.SelectSelectorMode.DROPDOWN
                    )
                )
            }),
        )


async def async_create_fix_flow(
    hass: HomeAssistant, issue_id: str, data: dict[str, Any] | None
) -> RepairsFlow:
    if issue_id == ISSUE_HEALTH_EMAIL:
        return HealthEmailFix()
    if issue_id == ISSUE_APP_MISSING:
        return AppNotifyFix()
    if issue_id == ISSUE_INTERNET_MISSING:
        return InternetCheckFix()
    if issue_id in (ISSUE_SELF_UPDATE_MISSING, ISSUE_SELF_UPDATE_OUTDATED, ISSUE_SELF_UPDATE_LEGACY):
        return SelfUpdateFix()
    raise ValueError(f"No fix for {issue_id}")

