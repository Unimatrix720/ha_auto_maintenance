"""Buttons."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import HamConfigEntry
from .entity import DEV_UPDATES, DEV_UTILITIES, HamEntity
from .manager import Manager


async def async_setup_entry(
    hass: HomeAssistant, entry: HamConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    mgr = entry.runtime_data
    entities: list[ButtonEntity] = []
    if mgr.updates_module:
        entities += [RunUpdatesButton(mgr), StopUpdatesButton(mgr)]
    if mgr.reboot_module:
        entities.append(RebootNowButton(mgr))
    async_add_entities(entities)


class _Button(HamEntity, ButtonEntity):
    _domain = "button"


class RunUpdatesButton(_Button):
    _attr_icon = "mdi:play"

    def __init__(self, mgr: Manager) -> None:
        super().__init__(mgr, DEV_UPDATES, "run_updates_now", "Run updates now", "run_updates_now")

    async def async_press(self) -> None:
        if not self.mgr.updater.start(kind="manual"):
            self.mgr.tracker.log("Run updates now pressed, but a run is already going")


class StopUpdatesButton(_Button):
    _attr_icon = "mdi:stop"

    def __init__(self, mgr: Manager) -> None:
        super().__init__(mgr, DEV_UPDATES, "stop_updates", "Stop updates", "stop_updates")

    async def async_press(self) -> None:
        self.mgr.updater.request_stop()


class RebootNowButton(_Button):
    _attr_icon = "mdi:restart"

    def __init__(self, mgr: Manager) -> None:
        super().__init__(mgr, DEV_UTILITIES, "reboot_now", "Reboot now", "reboot_now")

    async def async_press(self) -> None:
        await self.mgr.reboot.async_attempt(scheduled=False)
