"""Select settings on the device pages."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import slugify

from . import HamConfigEntry
from .const import (
    CONF_EMAIL_SUMMARY,
    CONF_IHN_SCHEDULE,
    CONF_IHN_WATCH,
    IHN_SCHEDULE_LABELS,
    IHN_WATCH_LABELS,
    CONF_OTHER_INT_MODE,
    CONF_RB_TYPE,
    MODE_LABELS,
    MODE_NIGHT,
    SUMMARY_LABELS,
    UPD_OTHER,
)
from .entity import HamEntity, OptionEntity
from .settings import DEV_CORE, DEV_IHN, DEV_OTHER, DEV_UTILITIES, REBOOT_TYPE_LABELS, SwitchSetting


async def async_setup_entry(
    hass: HomeAssistant, entry: HamConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    mgr = entry.runtime_data
    entities: list[SelectEntity] = [
        LabelSelect(
            mgr,
            SwitchSetting(CONF_EMAIL_SUMMARY, DEV_CORE, "Email – Run summary", "email_summary", "mdi:email-newsletter"),
            SUMMARY_LABELS,
        )
    ]
    if mgr.reboot_module:
        entities.append(
            LabelSelect(
                mgr,
                SwitchSetting(CONF_RB_TYPE, DEV_UTILITIES, "Reboot – Type", "reboot_type", "mdi:restart"),
                REBOOT_TYPE_LABELS,
            )
        )
    if mgr.module_on(UPD_OTHER):
        for domain in mgr.integration_domains():
            entities.append(IntegrationModeSelect(mgr, domain))
    if mgr.ihn_module:
        entities += [
            LabelSelect(mgr, SwitchSetting(CONF_IHN_WATCH, DEV_IHN, "Watch", "ihn_watch", "mdi:format-list-checks"),
                        IHN_WATCH_LABELS),
            LabelSelect(mgr, SwitchSetting(CONF_IHN_SCHEDULE, DEV_IHN, "Email schedule", "ihn_email_schedule",
                                           "mdi:calendar-clock"), IHN_SCHEDULE_LABELS),
        ]
    async_add_entities(entities)
    mgr_ = entry.runtime_data
    mgr_.platforms_ok.add("select")

class LabelSelect(OptionEntity, SelectEntity):
    """A setting stored as a key, shown as a friendly label."""

    _domain = "select"

    def __init__(self, mgr, setting, labels: dict[str, str]) -> None:
        super().__init__(mgr, setting)
        self._labels = labels
        self._attr_options = list(labels.values())

    @property
    def current_option(self) -> str | None:
        return self._labels.get(self.option)

    async def async_select_option(self, option: str) -> None:
        for key, label in self._labels.items():
            if label == option:
                self.save(key)
                return


class IntegrationModeSelect(HamEntity, SelectEntity):
    """Integrations – <name>: Off / Night window / Any time."""

    _domain = "select"
    _attr_entity_category = EntityCategory.CONFIG
    _attr_icon = "mdi:update"
    _attr_options = list(MODE_LABELS.values())

    def __init__(self, mgr, domain: str) -> None:
        super().__init__(
            mgr, DEV_OTHER, f"int_mode_{domain}", f"Integrations – {mgr.integration_name(domain)}",
            f"other_integration_{slugify(domain)}",
        )
        self.int_domain = domain

    @property
    def current_option(self) -> str | None:
        mode = (self.mgr.options.get(CONF_OTHER_INT_MODE) or {}).get(self.int_domain, MODE_NIGHT)
        return MODE_LABELS.get(mode)

    async def async_select_option(self, option: str) -> None:
        for key, label in MODE_LABELS.items():
            if label == option:
                self.mgr.async_set_integration_option(CONF_OTHER_INT_MODE, self.int_domain, key)
                return
