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
    CONF_IHN_REMINDER_DAY,
    CONF_IHN_REMINDERS,
    CONF_IHN_SCHEDULE,
    CONF_IHN_WATCH,
    CONF_IHN_WEEKLY_DAY,
    IHN_REMINDER_LABELS,
    IHN_SCHEDULE_LABELS,
    IHN_WATCH_LABELS,
    WEEKDAY_LABELS,
    CONF_OTHER_INT_MODE,
    CONF_RB_TYPE,
    MODE_LABELS,
    default_int_mode,
    SUMMARY_LABELS,
    UPD_OTHER,
)
from .entity import HamEntity, OptionEntity
from .settings import DEV_IHN, DEV_OTHER, DEV_UTILITIES, REBOOT_TYPE_LABELS, SwitchSetting


async def async_setup_entry(
    hass: HomeAssistant, entry: HamConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    mgr = entry.runtime_data
    entities: list[SelectEntity] = [
        LabelSelect(
            mgr,
            SwitchSetting(CONF_EMAIL_SUMMARY, DEV_IHN, "Email – Run summary", "email_run_summary", "mdi:email-newsletter"),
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
    entities += [  # Email & Health device (always there)
        LabelSelect(mgr, SwitchSetting(CONF_IHN_WATCH, DEV_IHN, "Health – Watch mode", "health_watch_mode",
                                       "mdi:format-list-checks"), IHN_WATCH_LABELS),
        LabelSelect(mgr, SwitchSetting(CONF_IHN_SCHEDULE, DEV_IHN, "Health – Report schedule", "health_report_schedule",
                                       "mdi:calendar-clock"), IHN_SCHEDULE_LABELS),
        LabelSelect(mgr, SwitchSetting(CONF_IHN_WEEKLY_DAY, DEV_IHN, "Health – Report weekly day",
                                       "health_report_weekly_day", "mdi:calendar-week"), WEEKDAY_LABELS),
        LabelSelect(mgr, SwitchSetting(CONF_IHN_REMINDERS, DEV_IHN, "Health – Reminders", "health_reminders",
                                       "mdi:email-sync-outline"), IHN_REMINDER_LABELS),
        LabelSelect(mgr, SwitchSetting(CONF_IHN_REMINDER_DAY, DEV_IHN, "Health – Reminders day", "health_reminders_day",
                                       "mdi:calendar-week"), WEEKDAY_LABELS),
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
            mgr, DEV_OTHER, f"int_mode_{domain}", f"Integrations – {mgr.integration_name(domain)} mode",
            f"other_integration_{slugify(domain)}_mode",
        )
        self.int_domain = domain

    @property
    def current_option(self) -> str | None:
        mode = (self.mgr.options.get(CONF_OTHER_INT_MODE) or {}).get(self.int_domain, default_int_mode(self.int_domain))
        return MODE_LABELS.get(mode)

    async def async_select_option(self, option: str) -> None:
        for key, label in MODE_LABELS.items():
            if label == option:
                self.mgr.async_set_integration_option(CONF_OTHER_INT_MODE, self.int_domain, key)
                return
