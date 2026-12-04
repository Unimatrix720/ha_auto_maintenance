"""Number settings on the device pages."""

from __future__ import annotations

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import HamConfigEntry
from homeassistant.helpers.entity import EntityCategory
from homeassistant.util import slugify

from .const import CONF_OTHER_INT_AGE, UPD_OTHER
from .entity import HamEntity, OptionEntity, WatchdogOptionEntity
from .settings import DEV_OTHER
from .settings import NUMBERS, WATCHDOG_NUMBERS, device_enabled


async def async_setup_entry(
    hass: HomeAssistant, entry: HamConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    mgr = entry.runtime_data
    entities: list[NumberEntity] = [OptionNumber(mgr, s) for s in NUMBERS if device_enabled(mgr, s)]
    if mgr.module_on(UPD_OTHER):
        entities += [IntegrationAgeNumber(mgr, d) for d in mgr.integration_domains()]
    async_add_entities(entities)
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


class IntegrationAgeNumber(HamEntity, NumberEntity):
    """Integrations – <name> age: minimum release age for that integration."""

    _domain = "number"
    _attr_mode = NumberMode.BOX
    _attr_native_step = 1
    _attr_native_min_value = 0
    _attr_native_max_value = 60
    _attr_native_unit_of_measurement = "days"
    _attr_entity_category = EntityCategory.CONFIG
    _attr_icon = "mdi:timer-sand"

    def __init__(self, mgr, domain: str) -> None:
        super().__init__(
            mgr, DEV_OTHER, f"int_age_{domain}", f"Integrations – {mgr.integration_name(domain)} age",
            f"other_integration_{slugify(domain)}_age",
        )
        self.int_domain = domain

    @property
    def native_value(self) -> float:
        return float((self.mgr.options.get(CONF_OTHER_INT_AGE) or {}).get(self.int_domain, 0))

    async def async_set_native_value(self, value: float) -> None:
        self.mgr.async_set_integration_option(CONF_OTHER_INT_AGE, self.int_domain, int(round(value)))
