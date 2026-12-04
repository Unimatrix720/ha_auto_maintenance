"""Binary sensors."""

from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.event import TrackStates, async_track_state_change_filtered
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import HamConfigEntry
from .entity import DEV_CORE, HamEntity
from .manager import Manager


async def async_setup_entry(
    hass: HomeAssistant, entry: HamConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    async_add_entities([UpdatingSensor(entry.runtime_data), OnBatterySensor(entry.runtime_data)])


class UpdatingSensor(HamEntity, BinarySensorEntity):
    """On while anything is actually installing (worked out live)."""

    _domain = "binary_sensor"
    _attr_device_class = BinarySensorDeviceClass.RUNNING
    _attr_icon = "mdi:progress-download"

    def __init__(self, mgr: Manager) -> None:
        super().__init__(mgr, DEV_CORE, "updating", "Updating", "updating")
        self._unsub_states = None

    @property
    def is_on(self) -> bool:
        return self.mgr.busy() or self.mgr.updater.active

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        # refresh when any update entity changes (in_progress)
        tracker = async_track_state_change_filtered(
            self.hass, TrackStates(False, set(), {"update"}), self._on_update_change
        )
        self.async_on_remove(tracker.async_remove)

    @callback
    def _on_update_change(self, _event) -> None:
        self.async_write_ha_state()


class OnBatterySensor(HamEntity, BinarySensorEntity):
    """On while the chosen UPS entity says the house is on battery."""

    _domain = "binary_sensor"
    _attr_icon = "mdi:battery-alert"

    def __init__(self, mgr: Manager) -> None:
        super().__init__(mgr, DEV_CORE, "on_battery", "On UPS battery", "on_battery")
        self._unsub_ups = None

    @property
    def is_on(self) -> bool:
        return self.mgr.on_battery()

    @property
    def extra_state_attributes(self) -> dict:
        return {"ups_entity": self.mgr.options.get("ups_entity") or None}

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        ups = self.mgr.options.get("ups_entity")
        if ups:
            from homeassistant.helpers.event import async_track_state_change_event

            self.async_on_remove(
                async_track_state_change_event(self.hass, [ups], self._on_update_change)
            )

    @callback
    def _on_update_change(self, _event) -> None:
        self.async_write_ha_state()
