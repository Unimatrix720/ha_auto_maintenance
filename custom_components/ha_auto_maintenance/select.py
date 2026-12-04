"""Select settings on the device pages."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import HamConfigEntry
from .entity import OptionEntity
from .settings import (
    DEV_UTILITIES,
    REBOOT_TYPE_KEY,
    REBOOT_TYPE_LABELS,
    SwitchSetting,
)


async def async_setup_entry(
    hass: HomeAssistant, entry: HamConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    mgr = entry.runtime_data
    if mgr.reboot_module:
        async_add_entities([RebootTypeSelect(mgr)])


class RebootTypeSelect(OptionEntity, SelectEntity):
    _domain = "select"
    _attr_options = list(REBOOT_TYPE_LABELS.values())

    def __init__(self, mgr) -> None:
        super().__init__(
            mgr,
            SwitchSetting(REBOOT_TYPE_KEY, DEV_UTILITIES, "Reboot – Type", "reboot_type", "mdi:restart"),
        )

    @property
    def current_option(self) -> str | None:
        return REBOOT_TYPE_LABELS.get(self.option)

    async def async_select_option(self, option: str) -> None:
        for key, label in REBOOT_TYPE_LABELS.items():
            if label == option:
                self.save(key)
                return

