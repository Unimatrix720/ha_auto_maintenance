"""Constants for HA Auto Maintenance."""

from __future__ import annotations

DOMAIN = "ha_auto_maintenance"
NAME = "HA Auto Maintenance"
VERSION = "0.1.0b6"

SIGNAL_UPDATE = f"{DOMAIN}_update"
STORAGE_VERSION = 1

# Seconds to wait after Home Assistant starts before resuming an update run
STARTUP_DELAY = 600
# Watchdogs do nothing for this many seconds after Home Assistant starts
WATCHDOG_STARTUP_GRACE = 600
# Days an integration update may wait in HACS before a Repair is raised
SELF_UPDATE_WAIT_DAYS = 3
# Months in a row an item may fail before a Repair is raised
FAIL_STREAK_LIMIT = 3
# Attempts per item within one monthly run
ITEM_ATTEMPTS = 2
# Maintenance reboot keeps retrying (while updates run) until this hour
REBOOT_GIVE_UP_HOUR = 5
REBOOT_RETRY_MINUTES = 15

# ---- option keys -------------------------------------------------------
CONF_NOTIFY = "notify_progress"
CONF_KEEP_SUMMARY = "keep_summary"
CONF_NOTIFY_WATCHDOGS = "notify_watchdogs"

CONF_MOD_UPDATES = "mod_updates"
CONF_MOD_REBOOT = "mod_reboot"
CONF_MOD_WATCHDOGS = "mod_watchdogs"

CONF_UPD_DAY = "upd_day"
CONF_UPD_START = "upd_start"
CONF_UPD_STOP = "upd_stop"
CONF_UPD_RETRY_NIGHTS = "upd_retry_nights"
CONF_UPD_CORE = "upd_core"
CONF_UPD_CORE_BACKUP = "upd_core_backup"
CONF_UPD_OS = "upd_os"
CONF_UPD_AGE_SYSTEM = "upd_min_age_system"
CONF_UPD_ADDONS = "upd_addons"
CONF_UPD_HACS = "upd_hacs"
CONF_UPD_FIRMWARE = "upd_firmware"
CONF_UPD_AGE_APPS = "upd_min_age_apps"
CONF_UPD_EXCLUDE = "upd_exclude"
CONF_UPD_TIMEOUT = "upd_timeout"
CONF_UPD_PAUSE = "upd_pause"
CONF_UPD_WAIT_INPROGRESS = "upd_wait_inprogress"
CONF_UPD_REBOOT = "upd_reboot"
CONF_UPD_MAX_RESUMES = "upd_max_resumes"

CONF_UPD_AGE_FIRMWARE = "upd_min_age_firmware"
CONF_UPD_ADDON_BACKUP = "upd_addon_backup"
CONF_HEALTH_CHECK = "health_check"
CONF_HEALTH_WAIT = "health_wait"
CONF_HEALTH_ENTITIES = "health_entities"
CONF_UPS_ENTITY = "ups_entity"
CONF_UPS_STATES = "ups_states"
CONF_WD_HOST_REBOOT_HOURS = "wd_host_reboot_hours"

CONF_RB_DAY = "rb_day"
CONF_RB_TIME = "rb_time"
CONF_RB_TYPE = "rb_type"
CONF_RB_SKIP_DAYS = "rb_skip_days"

REBOOT_HOST = "host"
REBOOT_HA = "ha"

DEFAULT_OPTIONS: dict = {
    CONF_NOTIFY: True,
    CONF_KEEP_SUMMARY: True,
    CONF_NOTIFY_WATCHDOGS: True,
    CONF_MOD_UPDATES: True,
    CONF_MOD_REBOOT: True,
    CONF_MOD_WATCHDOGS: True,
    CONF_UPD_DAY: 26,
    CONF_UPD_START: "01:00:00",
    CONF_UPD_STOP: "06:00:00",
    CONF_UPD_RETRY_NIGHTS: 1,
    CONF_UPD_CORE: True,
    CONF_UPD_CORE_BACKUP: True,
    CONF_UPD_OS: True,
    CONF_UPD_AGE_SYSTEM: 3,
    CONF_UPD_ADDONS: True,
    CONF_UPD_HACS: True,
    CONF_UPD_FIRMWARE: True,
    CONF_UPD_AGE_APPS: 0,
    CONF_UPD_EXCLUDE: [],
    CONF_UPD_TIMEOUT: 30,
    CONF_UPD_PAUSE: 30,
    CONF_UPD_WAIT_INPROGRESS: True,
    CONF_UPD_REBOOT: True,
    CONF_UPD_MAX_RESUMES: 3,
    CONF_UPD_AGE_FIRMWARE: 0,
    CONF_UPD_ADDON_BACKUP: True,
    CONF_HEALTH_CHECK: True,
    CONF_HEALTH_WAIT: 5,
    CONF_HEALTH_ENTITIES: [],
    CONF_UPS_ENTITY: "",
    CONF_UPS_STATES: [],
    CONF_WD_HOST_REBOOT_HOURS: 12,
    CONF_RB_DAY: 13,
    CONF_RB_TIME: "02:00:00",
    CONF_RB_TYPE: REBOOT_HOST,
    CONF_RB_SKIP_DAYS: 3,
}

# ---- watchdog subentry keys -------------------------------------------
SUBENTRY_WATCHDOG = "watchdog"
WD_NAME = "name"
WD_ENTITY = "entity_id"
WD_BAD_STATES = "bad_states"
WD_ADDON = "addon"
WD_DOWN_FOR = "down_for"
WD_COOLDOWN = "cooldown"
WD_MAX_PER_HOUR = "max_per_hour"
WD_ESCALATE = "escalate"
WD_ESCALATE_HOURS = "escalate_hours"

WD_DEFAULTS: dict = {
    WD_BAD_STATES: ["off", "unavailable", "offline"],
    WD_DOWN_FOR: 5,
    WD_COOLDOWN: 10,
    WD_MAX_PER_HOUR: 3,
    WD_ESCALATE: False,
    WD_ESCALATE_HOURS: 12,
}

# ---- update groups (run order) -----------------------------------------
GROUP_CORE = "core"
GROUP_OS = "os"
GROUP_ADDON = "addon"
GROUP_HACS = "hacs"
GROUP_FIRMWARE = "firmware"
GROUP_ORDER = [GROUP_CORE, GROUP_OS, GROUP_ADDON, GROUP_HACS, GROUP_FIRMWARE]
SYSTEM_GROUPS = {GROUP_CORE, GROUP_OS}
APP_GROUPS = {GROUP_ADDON, GROUP_HACS, GROUP_FIRMWARE}

# ---- item results ------------------------------------------------------
R_INSTALLING = "installing"
R_INSTALLED = "installed"
R_FAILED = "failed"
R_TIMED_OUT = "timed out"
R_TOO_NEW = "waiting (too new)"
R_EXCLUDED = "excluded"
R_NOT_INSTALLABLE = "not installable"
R_UP_TO_DATE = "already up to date"

DONE_RESULTS = {R_INSTALLED, R_EXCLUDED, R_NOT_INSTALLABLE, R_UP_TO_DATE}

# ---- repair issue ids --------------------------------------------------
ISSUE_OLD_YAML = "old_yaml"
ISSUE_CORE_FAILED = "core_update_failed"
ISSUE_ITEM_FAILING = "item_failing"
ISSUE_WATCHDOG_LIMIT = "watchdog_limit"
ISSUE_SELF_UPDATE = "integration_update_waiting"
ISSUE_NOT_HAOS = "not_haos"
ISSUE_REBOOT_NEAR_UPDATES = "reboot_near_updates"
ISSUE_HEALTH_FAILED = "health_check_failed"

HISTORY_LENGTH = 12
# watchdog "back online" notification is removed after this many seconds
WATCHDOG_NOTICE_CLEAR = 600

OLD_YAML_PREFIXES = ("automation.plotav_update_", "automation.plotav_utility_")
OLD_YAML_KEEP = ("automation.plotav_update_self_update",)
