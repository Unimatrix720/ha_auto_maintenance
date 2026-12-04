"""Device-page settings (configuration entities).

Names start with their section so Home Assistant's alphabetical list keeps
each section together on the device page.
"""

from __future__ import annotations

from dataclasses import dataclass

from .const import (
    CONF_KEEP_SUMMARY,
    CONF_NOTIFY,
    CONF_RB_DAY,
    CONF_RB_SKIP_DAYS,
    CONF_RB_TIME,
    CONF_RB_TYPE,
    CONF_UPD_ADDONS,
    CONF_UPD_AGE_APPS,
    CONF_UPD_AGE_SYSTEM,
    CONF_UPD_CORE,
    CONF_UPD_CORE_BACKUP,
    CONF_UPD_DAY,
    CONF_UPD_FIRMWARE,
    CONF_UPD_HACS,
    CONF_UPD_MAX_RESUMES,
    CONF_UPD_OS,
    CONF_UPD_PAUSE,
    CONF_UPD_REBOOT,
    CONF_UPD_RETRY_NIGHTS,
    CONF_UPD_START,
    CONF_UPD_STOP,
    CONF_UPD_TIMEOUT,
    CONF_UPD_WAIT_INPROGRESS,
    WD_COOLDOWN,
    WD_DOWN_FOR,
    WD_ESCALATE,
    WD_ESCALATE_HOURS,
    WD_MAX_PER_HOUR,
)

DEV_CORE = "core"
DEV_UPDATES = "updates"
DEV_UTILITIES = "utilities"
# module each device belongs to (None = always there)
DEVICE_MODULE = {DEV_CORE: None, DEV_UPDATES: "updates", DEV_UTILITIES: "reboot"}


@dataclass(frozen=True)
class NumberSetting:
    key: str
    device: str
    name: str
    object_id: str
    icon: str
    minimum: int
    maximum: int
    unit: str | None = None


@dataclass(frozen=True)
class SwitchSetting:
    key: str
    device: str
    name: str
    object_id: str
    icon: str


@dataclass(frozen=True)
class TimeSetting:
    key: str
    device: str
    name: str
    object_id: str
    icon: str


NUMBERS = [
    NumberSetting(CONF_UPD_DAY, DEV_UPDATES, "Schedule – Day of month", "update_day", "mdi:calendar", 1, 28),
    NumberSetting(CONF_UPD_RETRY_NIGHTS, DEV_UPDATES, "Schedule – Retry nights", "update_retry_nights", "mdi:calendar-refresh", 0, 3, "nights"),
    NumberSetting(CONF_UPD_AGE_SYSTEM, DEV_UPDATES, "System – Minimum release age", "update_min_age_system", "mdi:timer-sand", 0, 30, "days"),
    NumberSetting(CONF_UPD_AGE_APPS, DEV_UPDATES, "Apps – Minimum release age", "update_min_age_apps", "mdi:timer-sand", 0, 30, "days"),
    NumberSetting(CONF_UPD_TIMEOUT, DEV_UPDATES, "Apps – Timeout per item", "update_timeout", "mdi:timer-alert-outline", 5, 240, "min"),
    NumberSetting(CONF_UPD_PAUSE, DEV_UPDATES, "Apps – Pause between items", "update_pause", "mdi:pause-circle-outline", 0, 600, "s"),
    NumberSetting(CONF_UPD_MAX_RESUMES, DEV_UPDATES, "Finish – Maximum resume attempts", "update_max_resumes", "mdi:restore", 0, 10),
    NumberSetting(CONF_RB_DAY, DEV_UTILITIES, "Reboot – Day of month", "reboot_day", "mdi:calendar", 1, 28),
    NumberSetting(CONF_RB_SKIP_DAYS, DEV_UTILITIES, "Reboot – Skip if rebooted within", "reboot_skip_days", "mdi:debug-step-over", 0, 27, "days"),
]

SWITCHES = [
    SwitchSetting(CONF_UPD_CORE, DEV_UPDATES, "System – Update Core", "update_core", "mdi:home-assistant"),
    SwitchSetting(CONF_UPD_CORE_BACKUP, DEV_UPDATES, "System – Back up before Core", "update_core_backup", "mdi:backup-restore"),
    SwitchSetting(CONF_UPD_OS, DEV_UPDATES, "System – Update OS", "update_os", "mdi:chip"),
    SwitchSetting(CONF_UPD_ADDONS, DEV_UPDATES, "Apps – Update add-ons", "update_addons", "mdi:puzzle"),
    SwitchSetting(CONF_UPD_HACS, DEV_UPDATES, "Apps – Update HACS", "update_hacs", "mdi:package-variant"),
    SwitchSetting(CONF_UPD_FIRMWARE, DEV_UPDATES, "Apps – Update firmware", "update_firmware", "mdi:memory"),
    SwitchSetting(CONF_UPD_WAIT_INPROGRESS, DEV_UPDATES, "Apps – Wait for running installs", "update_wait_inprogress", "mdi:progress-clock"),
    SwitchSetting(CONF_UPD_REBOOT, DEV_UPDATES, "Finish – Reboot at end", "update_reboot", "mdi:restart"),
    SwitchSetting(CONF_NOTIFY, DEV_CORE, "Notifications – Progress", "notify_progress", "mdi:bell-ring-outline"),
    SwitchSetting(CONF_KEEP_SUMMARY, DEV_CORE, "Notifications – Keep summary", "keep_summary", "mdi:text-box-check-outline"),
]

TIMES = [
    TimeSetting(CONF_UPD_START, DEV_UPDATES, "Schedule – Start time", "update_start", "mdi:clock-start"),
    TimeSetting(CONF_UPD_STOP, DEV_UPDATES, "Schedule – Stop-by time", "update_stop", "mdi:clock-end"),
    TimeSetting(CONF_RB_TIME, DEV_UTILITIES, "Reboot – Time", "reboot_time", "mdi:clock-outline"),
]

REBOOT_TYPE_KEY = CONF_RB_TYPE
REBOOT_TYPE_LABELS = {"host": "Reboot the host", "ha": "Restart Home Assistant"}

WATCHDOG_NUMBERS = [
    NumberSetting(WD_DOWN_FOR, "", "Down for before restart", "down_for", "mdi:timer-outline", 1, 120, "min"),
    NumberSetting(WD_COOLDOWN, "", "Cooldown after restart", "cooldown", "mdi:timer-sand", 1, 240, "min"),
    NumberSetting(WD_MAX_PER_HOUR, "", "Maximum restarts per hour", "max_per_hour", "mdi:counter", 1, 10),
    NumberSetting(WD_ESCALATE_HOURS, "", "Reboot host at most every", "escalate_hours", "mdi:timer-cog-outline", 1, 168, "h"),
]
WATCHDOG_SWITCHES = [
    SwitchSetting(WD_ESCALATE, "", "Reboot host if restarts keep failing", "escalate", "mdi:restart-alert"),
]


def device_enabled(manager, device: str) -> bool:
    module = DEVICE_MODULE.get(device)
    if module == "updates":
        return manager.updates_module
    if module == "reboot":
        return manager.reboot_module
    return True
