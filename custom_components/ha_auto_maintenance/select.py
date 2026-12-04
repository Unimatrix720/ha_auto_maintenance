"""Select settings on the device pages."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import HamConfigEntry
from .entity import OptionEntity
from .settings import (
    DEV_CORE,
    DEV_UTILITIES,
    REBOOT_TYPE_KEY,
    REBOOT_TYPE_LABELS,
    UPS_KEY,
    UPS_NONE,
    SwitchSetting,
)


async def async_setup_entry(
    hass: HomeAssistant, entry: HamConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    mgr = entry.runtime_data
    entities: list[SelectEntity] = [UpsSelect(mgr)]
    if mgr.reboot_module:
        entities.append(RebootTypeSelect(mgr))
    async_add_entities(entities)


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


class UpsSelect(OptionEntity, SelectEntity):
    """Which UPS entity tells us the house is on battery."""

    _domain = "select"

    def __init__(self, mgr) -> None:
        super().__init__(
            mgr, SwitchSetting(UPS_KEY, DEV_CORE, "UPS – Battery entity", "ups_entity", "mdi:battery-charging")
        )

    def _labels(self) -> dict[str, str]:
        return {eid: f"{name} ({eid})" for eid, name in self.mgr.ups_candidates().items()}

    @property
    def options(self) -> list[str]:
        return [UPS_NONE, *self._labels().values()]

    @property
    def current_option(self) -> str | None:
        eid = self.option
        if not eid:
            return UPS_NONE
        return self._labels().get(eid, UPS_NONE)

    async def async_select_option(self, option: str) -> None:
        if option == UPS_NONE:
            self.save("")
            return
        for eid, label in self._labels().items():
            if label == option:
                self.save(eid)
                return
