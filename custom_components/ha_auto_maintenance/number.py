"""Number settings on the device pages."""

from __future__ import annotations

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import HamConfigEntry
from homeassistant.helpers.entity import EntityCategory
from homeassistant.util import slugify

from .const import CONF_OTHER_INT_AGE, CONF_OTHER_INT_AGE_DEFAULT, CONF_OTHER_INT_ORDER, UPD_OTHER, default_int_order
from .entity import HamEntity, OptionEntity, WatchdogOptionEntity
from .settings import DEV_OTHER
from .settings import NUMBERS, device_enabled, watchdog_numbers


async def async_setup_entry(
    hass: HomeAssistant, entry: HamConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    mgr = entry.runtime_data
    entities: list[NumberEntity] = [OptionNumber(mgr, s) for s in NUMBERS if device_enabled(mgr, s)]
    if mgr.module_on(UPD_OTHER):
        entities += [IntegrationAgeNumber(mgr, d) for d in mgr.integration_domains()]
        entities += [IntegrationOrderNumber(mgr, d) for d in mgr.integration_domains()]
    async_add_entities(entities)
    for sub_id, wd in mgr.watchdogs.items():
        async_add_entities(
            [WatchdogNumber(mgr, wd, s) for s in watchdog_numbers(wd)], config_subentry_id=sub_id
        )
    mgr_ = entry.runtime_data
    mgr_.platforms_ok.add("number")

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
            mgr, DEV_OTHER, f"int_age_{domain}", f"Integrations – {mgr.integration_name(domain)} – Minimum release age",
            f"other_integration_{slugify(domain)}_age", id_name=f"Integrations {domain} Minimum release age",
        )
        self.int_domain = domain

    @property
    def native_value(self) -> float:
        o = self.mgr.options
        return float((o.get(CONF_OTHER_INT_AGE) or {}).get(self.int_domain, o.get(CONF_OTHER_INT_AGE_DEFAULT, 0)))

    async def async_set_native_value(self, value: float) -> None:
        self.mgr.async_set_integration_option(CONF_OTHER_INT_AGE, self.int_domain, int(round(value)))


class IntegrationOrderNumber(HamEntity, NumberEntity):
    """Integrations – <name> order: stage 1–10. Every integration in a lower
    order is finished before a higher order starts."""

    _domain = "number"
    _attr_mode = NumberMode.BOX
    _attr_native_step = 1
    _attr_native_min_value = 1
    _attr_native_max_value = 10
    _attr_entity_category = EntityCategory.CONFIG
    _attr_icon = "mdi:order-numeric-ascending"

    def __init__(self, mgr, domain: str) -> None:
        super().__init__(
            mgr, DEV_OTHER, f"int_order_{domain}", f"Integrations – {mgr.integration_name(domain)} – Order",
            f"other_integration_{slugify(domain)}_order", id_name=f"Integrations {domain} Order",
        )
        self.int_domain = domain

    @property
    def native_value(self) -> float:
        return float((self.mgr.options.get(CONF_OTHER_INT_ORDER) or {}).get(self.int_domain, default_int_order(self.int_domain)))

    async def async_set_native_value(self, value: float) -> None:
        self.mgr.async_set_integration_option(CONF_OTHER_INT_ORDER, self.int_domain, int(round(value)))
