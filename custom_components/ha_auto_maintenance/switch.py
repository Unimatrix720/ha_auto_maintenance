"""Switches."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import slugify

from . import HamConfigEntry
from .entity import DEV_UPDATES, DEV_UTILITIES, NAME, HamEntity
from .manager import Manager
from .watchdog import Watchdog


async def async_setup_entry(
    hass: HomeAssistant, entry: HamConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    mgr = entry.runtime_data
    entities: list[SwitchEntity] = []
    if mgr.updates_module:
        entities.append(
            HamSwitch(mgr, DEV_UPDATES, "auto_update", "Auto update", "auto_update", "mdi:update")
        )
    if mgr.reboot_module:
        entities.append(
            HamSwitch(mgr, DEV_UTILITIES, "maintenance_reboot", "Maintenance reboot",
                      "maintenance_reboot", "mdi:restart")
        )
    async_add_entities(entities)
    for sub_id, wd in mgr.watchdogs.items():
        async_add_entities([WatchdogSwitch(mgr, wd)], config_subentry_id=sub_id)


class HamSwitch(HamEntity, SwitchEntity):
    """On/off stored in the integration's storage (no reload needed)."""

    _domain = "switch"

    def __init__(self, mgr: Manager, device: str, key: str, name: str, object_id: str,
                 icon: str, device_name: str | None = None) -> None:
        super().__init__(mgr, device, key, name, object_id, device_name)
        self._key = key
        self._attr_icon = icon

    @property
    def is_on(self) -> bool:
        return self.mgr.switch_on(self._key)

    async def async_turn_on(self, **kwargs: Any) -> None:
        self.mgr.set_switch(self._key, True)
        self.mgr.tracker.log(f"{self.name} turned on", self.entity_id)

    async def async_turn_off(self, **kwargs: Any) -> None:
        self.mgr.set_switch(self._key, False)
        self.mgr.tracker.log(f"{self.name} turned off", self.entity_id)


class WatchdogSwitch(HamSwitch):
    def __init__(self, mgr: Manager, wd: Watchdog) -> None:
        super().__init__(
            mgr,
            f"watchdog_{wd.subentry_id}",
            f"watchdog_{wd.subentry_id}",
            "Watchdog",
            f"watchdog_{slugify(wd.name)}",
            "mdi:dog-service",
            device_name=f"{NAME} – Watchdog: {wd.name}",
        )
