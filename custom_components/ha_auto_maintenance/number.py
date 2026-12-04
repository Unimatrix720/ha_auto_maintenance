"""Number settings on the device pages."""

from __future__ import annotations

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import HamConfigEntry
from .entity import OptionEntity, WatchdogOptionEntity
from .settings import NUMBERS, WATCHDOG_NUMBERS, device_enabled


async def async_setup_entry(
    hass: HomeAssistant, entry: HamConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    mgr = entry.runtime_data
    async_add_entities(
        [OptionNumber(mgr, s) for s in NUMBERS if device_enabled(mgr, s.device)]
    )
    for sub_id, wd in mgr.watchdogs.items():
        async_add_entities(
            [WatchdogNumber(mgr, wd, s) for s in WATCHDOG_NUMBERS], config_subentry_id=sub_id
        )


class _NumberBase(NumberEntity):
    _domain = "number"
    _attr_mode = NumberMode.BOX
    _attr_native_step = 1

    def _setup_range(self) -> None:
        self._attr_native_min_value = self.setting.minimum
        self._attr_native_max_value = self.setting.maximum
        self._attr_native_unit_of_measurement = self.setting.unit

    @property
    def native_value(self) -> float | None:
        value = self.option
        return None if value is None else float(value)

    async def async_set_native_value(self, value: float) -> None:
        self.save(int(round(value)))


class OptionNumber(OptionEntity, _NumberBase):
    _domain = "number"
    def __init__(self, mgr, setting) -> None:
        super().__init__(mgr, setting)
        self._setup_range()


class WatchdogNumber(WatchdogOptionEntity, _NumberBase):
    _domain = "number"
    def __init__(self, mgr, wd, setting) -> None:
        super().__init__(mgr, wd, setting)
        self._setup_range()
