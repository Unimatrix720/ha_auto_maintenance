"""Time settings on the device pages."""

from __future__ import annotations

from datetime import time

from homeassistant.components.time import TimeEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import HamConfigEntry
from .entity import OptionEntity
from .settings import TIMES, device_enabled
from .updates import parse_time


async def async_setup_entry(
    hass: HomeAssistant, entry: HamConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    mgr = entry.runtime_data
    async_add_entities([OptionTime(mgr, s) for s in TIMES if device_enabled(mgr, s)])
    mgr_ = entry.runtime_data
    mgr_.platforms_ok.add("time")

class OptionTime(OptionEntity, TimeEntity):
    _domain = "time"

    @property
    def native_value(self) -> time | None:
        value = self.option
        return parse_time(value) if value else None

    async def async_set_value(self, value: time) -> None:
        self.save(value.strftime("%H:%M:%S"))
