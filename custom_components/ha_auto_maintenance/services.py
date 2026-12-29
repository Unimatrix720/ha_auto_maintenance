"""Actions (services)."""

from __future__ import annotations

import voluptuous as vol

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv

from .const import DOMAIN, REBOOT_HA, REBOOT_HOST

SERVICE_RUN = "run_updates"
SERVICE_STOP = "stop_updates"
SERVICE_REBOOT = "reboot"
SERVICE_PROGRESS = "progress"

RUN_SCHEMA = vol.Schema({
    vol.Optional("include", default="all"): vol.In(["all", "system", "apps"]),
    vol.Optional("release_ages", default="follow"): vol.In(["follow", "ignore"]),
})
REBOOT_SCHEMA = vol.Schema(
    {
        vol.Optional("type", default=REBOOT_HOST): vol.In([REBOOT_HOST, REBOOT_HA]),
        vol.Optional("force", default=False): cv.boolean,
    }
)
PROGRESS_SCHEMA = vol.Schema(
    {
        vol.Required("id"): cv.string,
        vol.Optional("title", default="Progress"): cv.string,
        vol.Optional("message", default=""): cv.string,
        vol.Optional("step"): vol.Coerce(int),
        vol.Optional("total"): vol.Coerce(int),
        vol.Optional("done", default=False): cv.boolean,
    }
)


def _manager(hass: HomeAssistant):
    for entry in hass.config_entries.async_entries(DOMAIN):
        if entry.state is ConfigEntryState.LOADED:
            return entry.runtime_data
    raise ServiceValidationError(
        translation_domain=DOMAIN, translation_key="not_loaded"
    )


@callback
def async_register_services(hass: HomeAssistant) -> None:
    """Register the integration's actions."""

    def _targets(mgr, include: str) -> list:
        kinds = {"system": ["os"], "apps": ["other"]}.get(include, ["os", "other"])
        return [mgr.updaters[k] for k in kinds if mgr.module_on(k)]

    async def run_updates(call: ServiceCall) -> None:
        mgr = _manager(hass)
        targets = _targets(mgr, call.data["include"])
        if not targets:
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="module_off")
        # "all": OS starts first; Other waits for it automatically
        ignore = call.data.get("release_ages") == "ignore"
        started = [upd.start(kind="manual", ignore_age=ignore) for upd in targets]
        if not any(started):
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="already_running")

    async def stop_updates(call: ServiceCall) -> None:
        mgr = _manager(hass)
        for upd in mgr.updaters.values():
            upd.request_stop()

    async def reboot(call: ServiceCall) -> None:
        mgr = _manager(hass)
        await mgr.reboot.async_attempt(
            scheduled=False, force=call.data["force"], kind=call.data["type"]
        )

    async def progress(call: ServiceCall) -> None:
        mgr = _manager(hass)
        mgr.tracker.progress(
            f"custom_{call.data['id']}",
            call.data["title"],
            call.data["message"],
            call.data.get("step"),
            call.data.get("total"),
            call.data["done"],
        )

    hass.services.async_register(DOMAIN, SERVICE_RUN, run_updates, RUN_SCHEMA)
    hass.services.async_register(DOMAIN, SERVICE_STOP, stop_updates)
    hass.services.async_register(DOMAIN, SERVICE_REBOOT, reboot, REBOOT_SCHEMA)
    hass.services.async_register(DOMAIN, SERVICE_PROGRESS, progress, PROGRESS_SCHEMA)
