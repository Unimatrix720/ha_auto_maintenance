"""Select settings on the device pages."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity
from homeassistant.util import slugify

from . import HamConfigEntry
from .const import (
    CONF_EMAIL_SUMMARY,
    CONF_HEALTH_REMINDER_DAY,
    CONF_HEALTH_REMINDERS,
    CONF_HEALTH_SCHEDULE,
    CONF_HEALTH_WATCH,
    CONF_HEALTH_WEEKLY_DAY,
    HEALTH_REMINDER_LABELS,
    HEALTH_SCHEDULE_LABELS,
    HEALTH_WATCH_LABELS,
    WEEKDAY_LABELS,
    CONF_OTHER_INT_MODE,
    CONF_RB_TYPE,
    MODE_LABELS,
    default_int_mode,
    SUMMARY_LABELS,
    UPD_OTHER,
)
from .entity import HamEntity, OptionEntity
from .settings import DEV_HEALTH, DEV_OTHER, DEV_UTILITIES, REBOOT_TYPE_LABELS, SwitchSetting


async def async_setup_entry(
    hass: HomeAssistant, entry: HamConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    mgr = entry.runtime_data
    entities: list[SelectEntity] = [
        LabelSelect(
            mgr,
            SwitchSetting(CONF_EMAIL_SUMMARY, DEV_HEALTH, "Email – Run summary", "email_run_summary", "mdi:email-newsletter"),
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
        entities.append(OtherPicker(mgr))
    if mgr.watchdog_module and mgr.watchdogs:
        entities.append(WatchdogPicker(mgr))
    entities += [  # Email & Health device (always there)
        LabelSelect(mgr, SwitchSetting(CONF_HEALTH_WATCH, DEV_HEALTH, "Health – Watch mode", "health_watch_mode",
                                       "mdi:format-list-checks"), HEALTH_WATCH_LABELS),
        LabelSelect(mgr, SwitchSetting(CONF_HEALTH_SCHEDULE, DEV_HEALTH, "Health – Report schedule", "health_report_schedule",
                                       "mdi:calendar-clock"), HEALTH_SCHEDULE_LABELS),
        LabelSelect(mgr, SwitchSetting(CONF_HEALTH_WEEKLY_DAY, DEV_HEALTH, "Health – Report weekly day",
                                       "health_report_weekly_day", "mdi:calendar-week"), WEEKDAY_LABELS),
        LabelSelect(mgr, SwitchSetting(CONF_HEALTH_REMINDERS, DEV_HEALTH, "Health – Reminders", "health_reminders",
                                       "mdi:email-sync-outline"), HEALTH_REMINDER_LABELS),
        LabelSelect(mgr, SwitchSetting(CONF_HEALTH_REMINDER_DAY, DEV_HEALTH, "Health – Reminders day", "health_reminders_day",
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
            mgr, DEV_OTHER, f"int_mode_{domain}", f"Integrations – {mgr.integration_name(domain)} – Mode",
            f"other_integration_{slugify(domain)}_mode", id_name=f"Integrations {domain} Mode",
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


class _Picker(HamEntity, SelectEntity, RestoreEntity):
    """Dashboard picker: which item's settings the dashboard shows. Only
    remembered for the dashboard – it changes nothing on its own."""

    _domain = "select"
    _attr_entity_category = EntityCategory.CONFIG
    _picked: str | None = None

    def _labels(self) -> list[str]:
        raise NotImplementedError

    @property
    def options(self) -> list[str]:
        return self._labels() or ["–"]

    @property
    def current_option(self) -> str | None:
        opts = self.options
        return self._picked if self._picked in opts else opts[0]

    async def async_select_option(self, option: str) -> None:
        self._picked = option
        self.async_write_ha_state()

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if (last := await self.async_get_last_state()) is not None:
            self._picked = last.state


class OtherPicker(_Picker):
    """Other Updates – Dashboard – Edit: Add-ons, Marketplace or an integration."""

    _attr_icon = "mdi:form-select"

    def __init__(self, mgr) -> None:
        super().__init__(mgr, DEV_OTHER, "dash_other_pick", "Dashboard – Edit", "other_dashboard_edit")

    def _labels(self) -> list[str]:
        return [label for label, _ in other_items(self.mgr)]


class WatchdogPicker(_Picker):
    """Utilities – Watchdogs – Dashboard – Edit: one watchdog."""

    _attr_icon = "mdi:dog-service"

    def __init__(self, mgr) -> None:
        super().__init__(mgr, DEV_UTILITIES, "dash_wd_pick", "Watchdogs – Dashboard – Edit", "watchdog_dashboard_edit")

    def _labels(self) -> list[str]:
        return sorted((wd.name for wd in self.mgr.watchdogs.values()), key=str.lower)


def other_items(mgr) -> list[tuple[str, str | None]]:
    """(label, integration domain or None) in run order, then by name.
    Add-ons and Marketplace are listed by their own order."""
    from .const import CONF_OTHER_ADDON_ORDER, CONF_OTHER_INT_ORDER, CONF_OTHER_MARKETPLACE_ORDER, default_int_order

    o = mgr.options
    orders = o.get(CONF_OTHER_INT_ORDER) or {}
    items = [
        (int(o.get(CONF_OTHER_ADDON_ORDER) or 1), "Add-ons", None),
        (int(o.get(CONF_OTHER_MARKETPLACE_ORDER) or 1), "Marketplace", None),
    ]
    items += [
        (int(orders.get(d, default_int_order(d))), mgr.integration_name(d), d)
        for d in mgr.integration_domains()
    ]
    items.sort(key=lambda i: (i[0], i[1].lower()))
    return [(label, d) for _, label, d in items]
