"""Switches."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import slugify

from . import HamConfigEntry
from .const import CONF_HEALTH_INT_BACK, CONF_HEALTH_INT_WATCH
from .entity import DEV_HEALTH, DEV_OS, DEV_OTHER, DEV_UTILITIES, HamEntity, watchdog_device_name, OptionEntity, WatchdogOptionEntity
from .manager import Manager
from .settings import CONTROL_SWITCHES, SWITCHES, device_enabled, watchdog_switches
from .watchdog import Watchdog


async def async_setup_entry(
    hass: HomeAssistant, entry: HamConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    mgr = entry.runtime_data
    entities: list[SwitchEntity] = []
    for upd in mgr.active_updaters:
        dev = DEV_OS if upd.kind == "os" else DEV_OTHER
        entities.append(
            HamSwitch(mgr, dev, f"auto_{upd.kind}", "Auto update", f"{upd.kind}_auto_update", "mdi:update")
        )
    if mgr.reboot_module:
        entities.append(
            HamSwitch(mgr, DEV_UTILITIES, "maintenance_reboot", "Reboot – Monthly",
                      "reboot_monthly", "mdi:restart")
        )
    entities += [OptionSwitch(mgr, s) for s in SWITCHES if device_enabled(mgr, s)]
    entities += [ControlSwitch(mgr, s) for s in CONTROL_SWITCHES]
    if mgr.health_module and mgr.health.pick_mode:  # Health – Watch integrations on, Pick list
        for domain in mgr.health.domains():
            entities += [HealthIntegrationSwitch(mgr, domain, back=False), HealthIntegrationSwitch(mgr, domain, back=True)]
    async_add_entities(entities)
    for sub_id, wd in mgr.watchdogs.items():
        async_add_entities(
            [WatchdogSwitch(mgr, wd)] + [WatchdogOptionSwitch(mgr, wd, s) for s in watchdog_switches(wd)],
            config_subentry_id=sub_id,
        )
    mgr_ = entry.runtime_data
    mgr_.platforms_ok.add("switch")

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
            "Watching",
            f"watchdog_{slugify(wd.name)}",
            "mdi:dog-service",
            device_name=watchdog_device_name(wd.name),
        )


class _OptionSwitchBase(SwitchEntity):
    _domain = "switch"

    @property
    def is_on(self) -> bool:
        return bool(self.option)

    async def async_turn_on(self, **kwargs: Any) -> None:
        self.save(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        self.save(False)


class HealthIntegrationSwitch(HamEntity, SwitchEntity):
    """Integration Health Notifications, Pick list: watch an integration /
    list it under Back to normal. On unless turned off."""

    _domain = "switch"

    def __init__(self, mgr: Manager, domain: str, back: bool) -> None:
        from homeassistant.helpers.entity import EntityCategory

        name = mgr.integration_name(domain)
        super().__init__(
            mgr, DEV_HEALTH,
            f"health_{'back' if back else 'watch'}_{domain}",
            f"Health – {name}" + (" – Back to normal" if back else ""),
            f"health_{slugify(domain)}" + ("_back_to_normal" if back else ""),
            id_name=f"Health {domain}" + (" Back to normal" if back else ""),
        )
        self._attr_entity_category = EntityCategory.CONFIG
        self._attr_icon = "mdi:email-check-outline" if back else "mdi:heart-pulse"
        self.int_domain = domain
        self._key = CONF_HEALTH_INT_BACK if back else CONF_HEALTH_INT_WATCH

    @property
    def is_on(self) -> bool:
        return bool((self.mgr.options.get(self._key) or {}).get(self.int_domain, True))

    async def async_turn_on(self, **kwargs: Any) -> None:
        self.mgr.async_set_integration_option(self._key, self.int_domain, True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        self.mgr.async_set_integration_option(self._key, self.int_domain, False)


class OptionSwitch(OptionEntity, _OptionSwitchBase):
    """A yes/no setting on a device page."""
    _domain = "switch"


class ControlSwitch(OptionSwitch):
    """A main switch shown under Controls (Send emails / Send app notifications)."""

    _attr_entity_category = None


class WatchdogOptionSwitch(WatchdogOptionEntity, _OptionSwitchBase):
    """A yes/no watchdog setting."""
    _domain = "switch"
