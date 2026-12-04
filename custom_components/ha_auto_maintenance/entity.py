"""Shared entity base and device definitions."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import Entity

from .const import DOMAIN, NAME, SIGNAL_UPDATE, VERSION
from .manager import Manager

DEV_CORE = "core"
DEV_UPDATES = "updates"
DEV_UTILITIES = "utilities"

DEVICE_NAMES = {
    DEV_CORE: NAME,
    DEV_UPDATES: f"{NAME} – Updates",
    DEV_UTILITIES: f"{NAME} – Utilities",
}


def device_info(entry_id: str, key: str, name: str | None = None) -> DeviceInfo:
    """Device for one part of the integration."""
    info = DeviceInfo(
        identifiers={(DOMAIN, f"{entry_id}_{key}")},
        name=name or DEVICE_NAMES[key],
        manufacturer="Plot AV",
        model="HA Auto Maintenance",
        sw_version=VERSION,
        entry_type=DeviceEntryType.SERVICE,
    )
    if key != DEV_CORE:
        info["via_device"] = (DOMAIN, f"{entry_id}_{DEV_CORE}")
    return info


class HamEntity(Entity):
    """Base entity: refreshes when the manager signals."""

    _domain = ""
    _attr_should_poll = False
    _attr_has_entity_name = True

    def __init__(self, manager: Manager, device: str, key: str, name: str, object_id: str,
                 device_name: str | None = None) -> None:
        self.mgr = manager
        self._attr_unique_id = f"{manager.entry.entry_id}_{key}"
        self._attr_name = name
        self._attr_device_info = device_info(manager.entry.entry_id, device, device_name)
        # Preferred entity ID (users can still rename it)
        self.entity_id = f"{self._domain}.{DOMAIN}_{object_id}"

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(
            async_dispatcher_connect(self.hass, SIGNAL_UPDATE, self.async_write_ha_state)
        )
