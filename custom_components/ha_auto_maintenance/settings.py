"""Device-page settings (configuration entities).

Names start with their section so Home Assistant's alphabetical list keeps
each section together on the device page.
"""

from __future__ import annotations

from dataclasses import dataclass

from .const import (
    CONF_EMAIL_PROBLEMS,
    CONF_EMAIL_UPS,
    CONF_EMAIL_HEADSUP,
    CONF_EMAIL_HEADSUP_TIME,
    CONF_EMAIL_WD_REBOOT,
    CONF_DASHBOARD,
    CONF_HEALTH_CHECK,
    CONF_HEALTH_AFTER,
    CONF_OTHER_FOLLOW_HOURS,
    CONF_OTHER_FOLLOW_OS,
    CONF_HEALTH_BACK,
    CONF_HEALTH_REPAIRS,
    CONF_MOD_HEALTH,
    CONF_EMAIL_ENABLED,
    CONF_APP_ENABLED,
    CONF_HEALTH_TIME,
    CONF_HEALTH_WAIT,
    CONF_KEEP_SUMMARY,
    CONF_MAX_RESUMES,
    CONF_NOTIFY,
    CONF_NOTIFY_WATCHDOGS,
    CONF_OS_AGE,
    CONF_OS_CORE,
    CONF_OS_CORE_BACKUP,
    CONF_OS_OS,
    CONF_OTHER_ADDON_AGE,
    CONF_OTHER_ADDON_BACKUP,
    CONF_OTHER_ADDON_ORDER,
    CONF_OTHER_ADDONS,
    CONF_OTHER_ANYTIME_DAYS,
    CONF_OTHER_MARKETPLACE,
    CONF_OTHER_MARKETPLACE_AGE,
    CONF_OTHER_MARKETPLACE_ORDER,
    CONF_OTHER_PAUSE,
    CONF_OTHER_REBOOT,
    CONF_OTHER_TIMEOUT,
    CONF_RB_DAY,
    CONF_RB_SKIP_DAYS,
    CONF_RB_TIME,
    CONF_WD_HOST_REBOOT_HOURS,
    WD_COOLDOWN,
    WD_DOWN_FOR,
    WD_ESCALATE,
    WD_MAX_PER_HOUR,
    WD_WINDOW_HOURS,
    WD_INTERNET,
)

DEV_CORE = "core"
DEV_OS = "os_updates"
DEV_OTHER = "other_updates"
DEV_UTILITIES = "utilities"
DEV_HEALTH = "health"  # Email & Health (key kept so the device stays the same)
# module each device belongs to (None = always there)
DEVICE_MODULE = {DEV_CORE: None, DEV_OS: "os", DEV_OTHER: "other", DEV_UTILITIES: "reboot", DEV_HEALTH: None}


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
    module: str | None = None  # overrides the device's module


@dataclass(frozen=True)
class SwitchSetting:
    key: str
    device: str
    name: str
    object_id: str
    icon: str
    module: str | None = None


@dataclass(frozen=True)
class TimeSetting:
    key: str
    device: str
    name: str
    object_id: str
    icon: str
    module: str | None = None


def _schedule(kind: str, dev: str) -> tuple[list, list]:
    """Schedule settings for an update device."""
    numbers = [
        NumberSetting(f"{kind}_day", dev, "Schedule – Day of month", f"{kind}_day", "mdi:calendar", 1, 28),
        NumberSetting(f"{kind}_retry_nights", dev, "Schedule – Retry nights", f"{kind}_retry_nights", "mdi:calendar-refresh", 0, 3, "nights"),
        NumberSetting(f"{kind}_catchup", dev, "Release age – Catch-up (× age)", f"{kind}_release_age_catchup", "mdi:timer-play-outline", 0, 10),
    ]
    times = [
        TimeSetting(f"{kind}_start", dev, "Schedule – Start time", f"{kind}_start", "mdi:clock-start"),
        TimeSetting(f"{kind}_stop", dev, "Schedule – Stop-by time", f"{kind}_stop", "mdi:clock-end"),
    ]
    return numbers, times


_OS_NUM, _OS_TIME = _schedule("os", DEV_OS)
_OTHER_NUM, _OTHER_TIME = _schedule("other", DEV_OTHER)

NUMBERS = [
    # main
    NumberSetting(CONF_HEALTH_WAIT, DEV_CORE, "Runs – Health wait time", "runs_health_wait", "mdi:heart-pulse", 1, 30, "min", module="updates"),
    NumberSetting(CONF_MAX_RESUMES, DEV_CORE, "Runs – Maximum resume attempts", "runs_max_resumes", "mdi:restore", 0, 10, module="updates"),
    # OS Updates
    *_OS_NUM,
    NumberSetting(CONF_OS_AGE, DEV_OS, "Release age – Minimum", "os_release_age", "mdi:timer-sand", 0, 60, "days"),
    # Other Updates
    *_OTHER_NUM,
    NumberSetting(CONF_OTHER_FOLLOW_HOURS, DEV_OTHER, "Schedule – Hours after OS Updates", "other_follow_hours",
                  "mdi:clock-plus-outline", 0, 12, "h"),
    NumberSetting(CONF_OTHER_ADDON_AGE, DEV_OTHER, "Add-ons – Minimum release age", "other_addon_age", "mdi:timer-sand", 0, 60, "days"),
    NumberSetting(CONF_OTHER_ADDON_ORDER, DEV_OTHER, "Add-ons – Order", "other_addon_order", "mdi:order-numeric-ascending", 1, 10),
    NumberSetting(CONF_OTHER_MARKETPLACE_AGE, DEV_OTHER, "Marketplace – Minimum release age", "other_marketplace_age", "mdi:timer-sand", 0, 60, "days"),
    NumberSetting(CONF_OTHER_MARKETPLACE_ORDER, DEV_OTHER, "Marketplace – Order", "other_marketplace_order", "mdi:order-numeric-ascending", 1, 10),
    NumberSetting(CONF_OTHER_ANYTIME_DAYS, DEV_OTHER, "Run – Any time keeps going for", "other_run_anytime_days", "mdi:calendar-clock", 1, 14, "days"),
    NumberSetting(CONF_OTHER_TIMEOUT, DEV_OTHER, "Run – Timeout per item", "other_run_timeout", "mdi:timer-alert-outline", 5, 240, "min"),
    NumberSetting(CONF_OTHER_PAUSE, DEV_OTHER, "Run – Pause between items", "other_run_pause", "mdi:pause-circle-outline", 0, 600, "s"),
    # Utilities
    NumberSetting(CONF_RB_DAY, DEV_UTILITIES, "Reboot – Day of month", "reboot_day", "mdi:calendar", 1, 28),
    NumberSetting(CONF_RB_SKIP_DAYS, DEV_UTILITIES, "Reboot – Skip if rebooted within", "reboot_skip_days", "mdi:debug-step-over", 0, 27, "days"),
    # Integration Health Notifications
    NumberSetting(CONF_HEALTH_AFTER, DEV_HEALTH, "Health – Alert after", "health_alert_after", "mdi:timer-alert-outline", 5, 1440, "min"),
    NumberSetting(CONF_WD_HOST_REBOOT_HOURS, DEV_UTILITIES, "Watchdogs – Host reboot at most every", "watchdog_host_reboot_hours", "mdi:timer-cog-outline", 1, 168, "h", module="watchdogs"),
]

SWITCHES = [
    # main
    SwitchSetting(CONF_HEALTH_CHECK, DEV_CORE, "Runs – Health check after each update", "runs_health_check", "mdi:heart-pulse", module="updates"),
    SwitchSetting(CONF_DASHBOARD, DEV_CORE, "Dashboard – Show in sidebar", "dashboard", "mdi:wrench-clock"),
    SwitchSetting(CONF_NOTIFY, DEV_CORE, "Notifications – Progress", "notifications_progress", "mdi:bell-ring-outline"),
    SwitchSetting(CONF_KEEP_SUMMARY, DEV_CORE, "Notifications – Keep summary", "notifications_keep_summary", "mdi:text-box-check-outline"),
    SwitchSetting(CONF_NOTIFY_WATCHDOGS, DEV_CORE, "Notifications – Watchdogs", "notifications_watchdogs", "mdi:dog-service", module="watchdogs"),
    SwitchSetting(CONF_EMAIL_PROBLEMS, DEV_HEALTH, "Email – Problems", "email_problems", "mdi:email-alert-outline"),
    SwitchSetting(CONF_EMAIL_WD_REBOOT, DEV_HEALTH, "Email – Watchdog host reboot", "email_watchdog_host_reboot", "mdi:email-outline", module="watchdogs"),
    SwitchSetting(CONF_EMAIL_HEADSUP, DEV_HEALTH, "Email – Heads-up day before", "email_heads_up",
                  "mdi:email-fast-outline", module="updates"),
    SwitchSetting(CONF_EMAIL_UPS, DEV_HEALTH, "Email – UPS on battery during a run", "email_ups_on_battery", "mdi:email-outline", module="updates"),
    # OS Updates
    SwitchSetting(CONF_OS_CORE, DEV_OS, "Core – Update", "os_core_update", "mdi:home-assistant"),
    SwitchSetting(CONF_OS_CORE_BACKUP, DEV_OS, "Core – Back up first", "os_core_backup", "mdi:backup-restore"),
    SwitchSetting(CONF_OS_OS, DEV_OS, "OS – Update", "os_os_update", "mdi:chip"),
    # Other Updates
    SwitchSetting(CONF_OTHER_FOLLOW_OS, DEV_OTHER, "Schedule – Follow OS Updates", "other_follow_os", "mdi:link-variant"),
    SwitchSetting(CONF_OTHER_ADDONS, DEV_OTHER, "Add-ons – Update", "other_addons_update", "mdi:puzzle"),
    SwitchSetting(CONF_OTHER_ADDON_BACKUP, DEV_OTHER, "Add-ons – Back up first", "other_addon_backup", "mdi:backup-restore"),
    SwitchSetting(CONF_OTHER_MARKETPLACE, DEV_OTHER, "Marketplace – Update", "other_marketplace_update", "mdi:package-variant"),
    SwitchSetting(CONF_OTHER_REBOOT, DEV_OTHER, "Run – Reboot after add-ons / Marketplace", "other_run_reboot", "mdi:restart"),
    # Integration Health Notifications
    SwitchSetting(CONF_MOD_HEALTH, DEV_HEALTH, "Health – Watch integrations", "health_watch_integrations", "mdi:heart-pulse"),
    SwitchSetting(CONF_HEALTH_REPAIRS, DEV_HEALTH, "Health – Watch repairs", "health_watch_repairs", "mdi:tools"),
    SwitchSetting(CONF_HEALTH_BACK, DEV_HEALTH, "Health – Back to normal", "health_back_to_normal", "mdi:email-check-outline", module="health_all"),
]

TIMES = [
    *_OS_TIME,
    *_OTHER_TIME,
    TimeSetting(CONF_RB_TIME, DEV_UTILITIES, "Reboot – Time", "reboot_time", "mdi:clock-outline"),
    TimeSetting(CONF_EMAIL_HEADSUP_TIME, DEV_HEALTH, "Email – Heads-up time", "email_heads_up_time",
                "mdi:clock-outline", module="updates"),
    TimeSetting(CONF_HEALTH_TIME, DEV_HEALTH, "Health – Report time", "health_report_time", "mdi:clock-outline"),
]

REBOOT_TYPE_LABELS = {"host": "Reboot the host", "ha": "Restart Home Assistant"}

WATCHDOG_NUMBERS = [
    NumberSetting(WD_DOWN_FOR, "", "Restart – Down for", "restart_down_for", "mdi:timer-outline", 1, 120, "min"),
    NumberSetting(WD_COOLDOWN, "", "Restart – Cooldown", "restart_cooldown", "mdi:timer-sand", 1, 240, "min"),
    NumberSetting(WD_MAX_PER_HOUR, "", "Restart – Maximum per hour", "restart_max_per_hour", "mdi:counter", 1, 10),
]
WATCHDOG_SWITCHES = [
    SwitchSetting(WD_ESCALATE, "", "Restart – Reboot host if they keep failing", "restart_reboot_host", "mdi:restart-alert"),
]
# integration watchdogs (reload an integration)
INT_WATCHDOG_NUMBERS = [
    NumberSetting(WD_DOWN_FOR, "", "Reload – Down for", "reload_down_for", "mdi:timer-outline", 1, 240, "min"),
    NumberSetting(WD_COOLDOWN, "", "Reload – Wait after a reload", "reload_wait", "mdi:timer-sand", 1, 240, "min"),
    NumberSetting(WD_MAX_PER_HOUR, "", "Reload – Maximum", "reload_max", "mdi:counter", 1, 10),
    NumberSetting(WD_WINDOW_HOURS, "", "Reload – Maximum within", "reload_max_within", "mdi:calendar-clock", 1, 48, "h"),
]


def watchdog_numbers(wd) -> list:
    return INT_WATCHDOG_NUMBERS if wd.kind == "integration" else WATCHDOG_NUMBERS


# main switches – Controls on the Email & Health device (not settings)
CONTROL_SWITCHES = [
    SwitchSetting(CONF_EMAIL_ENABLED, DEV_HEALTH, "Send emails", "email_enabled", "mdi:email-arrow-right-outline"),
    SwitchSetting(CONF_APP_ENABLED, DEV_HEALTH, "Send app notifications", "app_notifications_enabled",
                  "mdi:cellphone-message"),
]

INT_WATCHDOG_SWITCHES = [
    SwitchSetting(WD_INTERNET, "", "Reload – Only while the internet is up", "reload_internet_check", "mdi:web-check"),
]


def watchdog_switches(wd) -> list:
    return INT_WATCHDOG_SWITCHES if wd.kind == "integration" else WATCHDOG_SWITCHES


def device_enabled(manager, device, module: str | None = None) -> bool:
    """Should a setting be created? Accepts a setting or a device key."""
    if not isinstance(device, str):
        module = device.module
        device = device.device
    module = module or DEVICE_MODULE.get(device)
    if module == "watchdogs":
        return manager.watchdog_module
    if module == "updates":
        return manager.updates_module
    if module in ("os", "other"):
        return manager.module_on(module)
    if module == "reboot":
        return manager.reboot_module
    if module == "health_all":  # only with Watch mode = All integrations
        return not manager.health.pick_mode
    return True
