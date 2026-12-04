"""Binary sensors."""

from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.const import EVENT_STATE_CHANGED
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
    mgr_ = entry.runtime_data
    mgr_.platforms_ok.add("binary_sensor")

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
        return self.mgr.busy() or self.mgr.any_run_active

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
    """On while the UPS entity picked in Configure → UPS says on battery.

    Follows whichever entity is currently picked, so changing it in the gear
    takes effect straight away (no reload).
    """

    _domain = "binary_sensor"
    _attr_icon = "mdi:battery-alert"

    def __init__(self, mgr: Manager) -> None:
        super().__init__(mgr, DEV_CORE, "on_battery", "On UPS battery", "on_battery")

    @property
    def is_on(self) -> bool:
        return self.mgr.on_battery()

    @property
    def extra_state_attributes(self) -> dict:
        eid = self.mgr.options.get("ups_entity") or None
        state = self.hass.states.get(eid) if eid else None
        return {
            "ups_entity": eid,
            "ups_state": state.state if state else None,
            "on_battery_states": self.mgr.options.get("ups_states") or "built-in rules",
        }

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(
            self.hass.bus.async_listen(
                EVENT_STATE_CHANGED, self._on_ups_change, event_filter=self._is_ups_event
            )
        )

    @callback
    def _is_ups_event(self, event_data) -> bool:
        return event_data["entity_id"] == (self.mgr.options.get("ups_entity") or None)

    @callback
    def _on_ups_change(self, _event) -> None:
        self.async_write_ha_state()
