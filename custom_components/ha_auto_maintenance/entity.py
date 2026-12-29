"""Shared entity base and device definitions."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import Entity, EntityCategory

from .const import DOMAIN, NAME, SIGNAL_UPDATE, VERSION
from .manager import Manager

from .settings import DEV_CORE, DEV_IHN, DEV_OS, DEV_OTHER, DEV_UTILITIES

DEVICE_NAMES = {
    DEV_CORE: NAME,
    DEV_OS: f"{NAME} – OS Updates",
    DEV_OTHER: f"{NAME} – Other Updates",
    DEV_UTILITIES: f"{NAME} – Utilities",
    DEV_IHN: f"{NAME} – Email & Health",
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
        manager.created_unique_ids.add((self._domain, self._attr_unique_id))
        manager.entity_keys[(self._domain, object_id)] = self._attr_unique_id
        self._attr_name = name
        self._attr_device_info = device_info(manager.entry.entry_id, device, device_name)
        # Preferred entity ID (users can still rename it)
        self.entity_id = f"{self._domain}.{DOMAIN}_{object_id}"

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(
            async_dispatcher_connect(self.hass, SIGNAL_UPDATE, self.async_write_ha_state)
        )


class OptionEntity(HamEntity):
    """A setting stored in the config entry's options (device Configuration card)."""

    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, manager: Manager, setting) -> None:
        super().__init__(manager, setting.device, f"cfg_{setting.key}", setting.name, setting.object_id)
        self.setting = setting
        self._attr_icon = setting.icon

    @property
    def option(self):
        return self.mgr.options.get(self.setting.key)

    def save(self, value) -> None:
        self.mgr.async_set_option(self.setting.key, value)


class WatchdogOptionEntity(HamEntity):
    """A watchdog setting stored in its subentry (watchdog device page)."""

    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, manager: Manager, wd, setting) -> None:
        from homeassistant.util import slugify

        super().__init__(
            manager,
            f"watchdog_{wd.subentry_id}",
            f"watchdog_{wd.subentry_id}_{setting.key}",
            setting.name,
            f"watchdog_{slugify(wd.name)}_{setting.object_id}",
            device_name=f"{NAME} – Watchdog: {wd.name}",
        )
        self.wd = wd
        self.setting = setting
        self._attr_icon = setting.icon

    @property
    def option(self):
        return self.wd.cfg.get(self.setting.key)

    def save(self, value) -> None:
        self.mgr.async_set_watchdog_option(self.wd.subentry_id, self.setting.key, value)
