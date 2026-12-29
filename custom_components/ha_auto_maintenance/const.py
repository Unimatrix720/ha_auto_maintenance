"""Constants for HA Auto Maintenance."""

from __future__ import annotations

DOMAIN = "ha_auto_maintenance"
NAME = "HA Auto Maintenance"
VERSION = "0.3.5"

SIGNAL_UPDATE = f"{DOMAIN}_update"
STORAGE_VERSION = 1

# Seconds to wait after Home Assistant starts before resuming an update run
STARTUP_DELAY = 600
# After an OS install: seconds to wait for the Supervisor to reboot the host
# before the run reboots it to switch to the new version
OS_REBOOT_WAIT = 180
# A lane that has waited this long for another install is logged
WAIT_LOG_AFTER = 60
# Watchdogs do nothing for this many seconds after Home Assistant starts
WATCHDOG_STARTUP_GRACE = 600
# Days an integration update may wait in the Marketplace before a Repair is raised
SELF_UPDATE_WAIT_DAYS = 3
# Months in a row an item may fail before a Repair is raised
FAIL_STREAK_LIMIT = 3
# Attempts per item within one monthly run
ITEM_ATTEMPTS = 2
# Maintenance reboot keeps retrying (while updates run) until this hour
REBOOT_GIVE_UP_HOUR = 5
REBOOT_RETRY_MINUTES = 15

# ---- option keys -------------------------------------------------------
# main device (shared)
CONF_NOTIFY = "notify_progress"
CONF_KEEP_SUMMARY = "keep_summary"
CONF_NOTIFY_WATCHDOGS = "notify_watchdogs"
CONF_HEALTH_CHECK = "health_check"
CONF_HEALTH_WAIT = "health_wait"
CONF_MAX_RESUMES = "max_resumes"
CONF_EMAIL_PROBLEMS = "email_problems"
CONF_EMAIL_SUMMARY = "email_summary"
CONF_EMAIL_WD_REBOOT = "email_wd_reboot"
CONF_EMAIL_UPS = "email_ups"
CONF_EMAIL_HEADSUP = "email_heads_up"
CONF_EMAIL_HEADSUP_TIME = "email_heads_up_time"

# gear
CONF_EXCLUDE = "exclude"
CONF_HEALTH_ENTITIES = "health_entities"
CONF_UPS_ENTITY = "ups_entity"
CONF_UPS_STATES = "ups_states"
CONF_EMAIL_TO = "email_to"
CONF_SMTP_HOST = "smtp_host"
CONF_SMTP_PORT = "smtp_port"
CONF_SMTP_SECURITY = "smtp_security"
CONF_SMTP_USER = "smtp_user"
CONF_SMTP_PASSWORD = "smtp_password"
CONF_EMAIL_FROM = "email_from"
CONF_LOCATION_NAME = "location_name"
CONF_NOTIFY_SERVICE = "notify_service"

# modules
CONF_MOD_OS = "mod_os"
CONF_MOD_OTHER = "mod_other"
CONF_MOD_REBOOT = "mod_reboot"
CONF_MOD_WATCHDOGS = "mod_watchdogs"
CONF_MOD_HEALTH = "mod_health"  # Integration Health Notifications

# Integration Health Notifications
CONF_HEALTH_WATCH = "health_watch"  # all / pick
CONF_HEALTH_AFTER = "health_after"  # minutes a problem must last before it's reported
CONF_HEALTH_SCHEDULE = "health_schedule"  # hourly / daily
CONF_HEALTH_TIME = "health_time"  # daily email time
CONF_HEALTH_REMINDERS = "health_reminders"  # off / every / weekly (was a switch: True/False)
CONF_HEALTH_REMINDER_DAY = "health_reminder_day"  # mon..sun, weekly reminders
CONF_HEALTH_WEEKLY_DAY = "health_weekly_day"  # mon..sun, weekly email schedule
CONF_HEALTH_BACK = "health_back"  # back-to-normal section (Watch = all)
CONF_HEALTH_REPAIRS = "health_repairs"  # report Settings → Repairs too
CONF_HEALTH_INT_WATCH = "health_int_watch"  # {domain: bool}, pick list (default on)
CONF_HEALTH_INT_BACK = "health_int_back"  # {domain: bool}, pick list (default on)
HEALTH_ALL = "all"
HEALTH_PICK = "pick"
HEALTH_WATCH_LABELS = {HEALTH_ALL: "All integrations", HEALTH_PICK: "Pick list"}
HEALTH_HOURLY = "hourly"
HEALTH_DAILY = "daily"
HEALTH_WEEKLY = "weekly"
HEALTH_SCHEDULE_LABELS = {HEALTH_HOURLY: "Hourly", HEALTH_DAILY: "Daily", HEALTH_WEEKLY: "Weekly"}
REMIND_OFF = "off"
REMIND_EVERY = "every"
REMIND_WEEKLY = "weekly"
HEALTH_REMINDER_LABELS = {REMIND_OFF: "Off", REMIND_EVERY: "Every report", REMIND_WEEKLY: "Weekly"}
WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")  # = datetime.weekday()
WEEKDAY_LABELS = dict(zip(WEEKDAYS, ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"), strict=True))
HEALTH_STARTUP_GRACE = 15 * 60  # seconds after start before anything is judged

# both update devices use "<kind>_<key>" (kind = os / other)
UPD_OS = "os"
UPD_OTHER = "other"
K_DAY = "day"
K_START = "start"
K_STOP = "stop"
K_RETRY = "retry_nights"
K_CATCHUP = "catchup"
# OS Updates
CONF_OS_CORE = "os_core"
CONF_OS_CORE_BACKUP = "os_core_backup"
CONF_OS_OS = "os_os"
CONF_OS_AGE = "os_age"
# Other Updates
CONF_OTHER_ADDONS = "other_addons"
CONF_OTHER_ADDON_BACKUP = "other_addon_backup"
CONF_OTHER_ADDON_AGE = "other_addon_age"
CONF_OTHER_ADDON_ORDER = "other_addon_order"
CONF_OTHER_MARKETPLACE = "other_marketplace"
CONF_OTHER_MARKETPLACE_AGE = "other_marketplace_age"
CONF_OTHER_MARKETPLACE_ORDER = "other_marketplace_order"
CONF_OTHER_INT_MODE = "other_int_mode"  # {integration domain: off/night/anytime}
CONF_OTHER_INT_AGE = "other_int_age"  # {integration domain: days}
CONF_OTHER_INT_AGE_DEFAULT = "other_int_age_default"
CONF_DASHBOARD = "dashboard"  # 0.3.5b2: built-in admin dashboard in the sidebar  # age for an integration not set yet
CONF_OTHER_INT_ORDER = "other_int_order"  # {integration domain: 1..10}
CONF_OTHER_ANYTIME_DAYS = "other_anytime_days"
CONF_OTHER_TIMEOUT = "other_timeout"
CONF_OTHER_PAUSE = "other_pause"
CONF_OTHER_REBOOT = "other_reboot"

# utilities
CONF_WD_HOST_REBOOT_HOURS = "wd_host_reboot_hours"
CONF_RB_DAY = "rb_day"
CONF_RB_TIME = "rb_time"
CONF_RB_TYPE = "rb_type"
CONF_RB_SKIP_DAYS = "rb_skip_days"

REBOOT_HOST = "host"
REBOOT_HA = "ha"

MODE_OFF = "off"
MODE_NIGHT = "night"
MODE_ANYTIME = "anytime"
INT_MODES = [MODE_OFF, MODE_NIGHT, MODE_ANYTIME]
MODE_LABELS = {MODE_OFF: "Off", MODE_NIGHT: "Night window", MODE_ANYTIME: "Any time"}

SUMMARY_OFF = "off"
SUMMARY_PROBLEMS = "problems"
SUMMARY_EVERY = "every"
SUMMARY_LABELS = {SUMMARY_OFF: "Off", SUMMARY_PROBLEMS: "Problems only", SUMMARY_EVERY: "Every run"}

SMTP_STARTTLS = "starttls"
SMTP_SSL = "ssl"
SMTP_NONE = "none"

# 0.3.2: Other Updates follows OS Updates (start = OS start + hours)
CONF_OTHER_FOLLOW_OS = "other_follow_os"
CONF_OTHER_FOLLOW_HOURS = "other_follow_hours"
# 0.3.2 changed defaults; boxes set up before keep what they had (see __init__)
CONF_DEFAULTS_VERSION = "defaults_version"
DEFAULTS_VERSION = 7
# Zigbee / Z-Wave / Matter networks: slow OTAs – any time, after everything else
SLOW_NETWORK_DOMAINS = ("mqtt", "zha", "zwave_js", "matter")


def default_int_mode(domain: str) -> str:
    return MODE_ANYTIME if domain in SLOW_NETWORK_DOMAINS else MODE_NIGHT


def default_int_order(domain: str) -> int:
    """0.3.3: add-ons / SMLIGHT / everything else 1, ESPHome 2, Marketplace 3
    (its own setting), Zigbee / Z-Wave / Matter 4."""
    if domain in SLOW_NETWORK_DOMAINS:
        return 4
    return 2 if domain == "esphome" else 1


CONF_INTERNET_ENTITY = "internet_entity"
CONF_EMAIL_ENABLED = "email_enabled"  # main switch: send emails
CONF_APP_ENABLED = "app_enabled"  # main switch: send app notifications
DEFAULT_OPTIONS: dict = {
    CONF_NOTIFY: True,
    CONF_KEEP_SUMMARY: True,
    CONF_NOTIFY_WATCHDOGS: True,
    CONF_HEALTH_CHECK: True,
    CONF_HEALTH_WAIT: 5,
    CONF_MAX_RESUMES: 3,
    CONF_EMAIL_PROBLEMS: True,
    CONF_EMAIL_SUMMARY: SUMMARY_PROBLEMS,
    CONF_EMAIL_WD_REBOOT: True,
    CONF_EMAIL_UPS: False,
    CONF_EMAIL_HEADSUP: True,
    CONF_EMAIL_HEADSUP_TIME: "07:30:00",
    CONF_EXCLUDE: [],
    CONF_HEALTH_ENTITIES: [],
    CONF_UPS_ENTITY: "",
    CONF_INTERNET_ENTITY: "",
    CONF_UPS_STATES: [],
    CONF_EMAIL_TO: "",
    CONF_SMTP_HOST: "",
    CONF_SMTP_PORT: 587,
    CONF_SMTP_SECURITY: SMTP_STARTTLS,
    CONF_SMTP_USER: "",
    CONF_SMTP_PASSWORD: "",
    CONF_EMAIL_FROM: "",
    CONF_LOCATION_NAME: "",
    CONF_NOTIFY_SERVICE: "",
    CONF_MOD_OS: True,
    CONF_MOD_OTHER: True,
    CONF_MOD_REBOOT: True,
    CONF_MOD_WATCHDOGS: True,
    CONF_MOD_HEALTH: True,
    CONF_EMAIL_ENABLED: False,
    CONF_APP_ENABLED: False,
    CONF_HEALTH_WATCH: "all",
    CONF_HEALTH_AFTER: 60,
    CONF_HEALTH_SCHEDULE: "daily",
    CONF_HEALTH_TIME: "07:00:00",
    CONF_HEALTH_REMINDERS: "every",
    CONF_HEALTH_REMINDER_DAY: "mon",
    CONF_HEALTH_WEEKLY_DAY: "mon",
    CONF_HEALTH_BACK: True,
    CONF_HEALTH_REPAIRS: True,
    CONF_HEALTH_INT_WATCH: {},
    CONF_HEALTH_INT_BACK: {},
    "os_day": 26,
    "os_start": "01:00:00",
    "os_stop": "03:00:00",
    "os_retry_nights": 1,
    "os_catchup": 2,
    CONF_OS_CORE: True,
    CONF_OS_CORE_BACKUP: True,
    CONF_OS_OS: True,
    CONF_OS_AGE: 1,
    "other_day": 26,
    "other_start": "03:00:00",
    "other_stop": "07:00:00",
    "other_retry_nights": 1,
    "other_catchup": 2,
    CONF_OTHER_ADDONS: True,
    CONF_OTHER_ADDON_BACKUP: True,
    CONF_OTHER_ADDON_AGE: 1,
    CONF_OTHER_ADDON_ORDER: 1,
    CONF_OTHER_MARKETPLACE: True,
    CONF_OTHER_MARKETPLACE_AGE: 1,
    CONF_OTHER_MARKETPLACE_ORDER: 3,
    CONF_OTHER_FOLLOW_OS: True,
    CONF_OTHER_FOLLOW_HOURS: 2,
    CONF_DEFAULTS_VERSION: DEFAULTS_VERSION,
    CONF_OTHER_INT_MODE: {},
    CONF_OTHER_INT_AGE: {},
    CONF_OTHER_INT_AGE_DEFAULT: 1,
    CONF_DASHBOARD: True,
    CONF_OTHER_INT_ORDER: {},
    CONF_OTHER_ANYTIME_DAYS: 7,
    CONF_OTHER_TIMEOUT: 30,
    CONF_OTHER_PAUSE: 30,
    CONF_OTHER_REBOOT: True,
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
WD_KIND = "kind"
WD_KIND_ADDON = "addon"
WD_KIND_INTEGRATION = "integration"
WD_CONFIG_ENTRY = "config_entry"
WD_ENTITIES = "entities"
WD_DOWN_MODE = "down_mode"
WD_DOWN_ALL = "all"
WD_DOWN_ANY = "any"
WD_REQUIRED = "required_entity"
WD_WINDOW_HOURS = "window_hours"
WD_INTERNET = "internet_check"

WD_DEFAULTS: dict = {
    WD_BAD_STATES: ["off", "unavailable", "offline"],
    WD_DOWN_FOR: 5,
    WD_COOLDOWN: 10,
    WD_MAX_PER_HOUR: 3,
    WD_ESCALATE: False,
    WD_ESCALATE_HOURS: 12,
    WD_WINDOW_HOURS: 1,
}

# integration watchdogs (reload a config entry): cloud services blip, so slower
WD_INT_DEFAULTS: dict = {
    WD_DOWN_MODE: WD_DOWN_ALL,
    WD_DOWN_FOR: 30,
    WD_COOLDOWN: 15,
    WD_MAX_PER_HOUR: 3,
    WD_WINDOW_HOURS: 6,
    WD_ESCALATE: False,
    WD_INTERNET: True,
}
ISSUE_WATCHDOG_INT_LIMIT = "watchdog_integration_limit"

# ---- update groups (run order) -----------------------------------------
GROUP_CORE = "core"
GROUP_OS = "os"
GROUP_ADDON = "addon"
GROUP_MARKETPLACE = "marketplace"
GROUP_INTEGRATION = "integration"
GROUP_ORDER = [GROUP_CORE, GROUP_OS, GROUP_ADDON, GROUP_MARKETPLACE, GROUP_INTEGRATION]
SYSTEM_GROUPS = {GROUP_CORE, GROUP_OS}
# add-ons and Marketplace items: one at a time with nothing else running,
# and a host reboot after the last of them
PHASE1_GROUPS = {GROUP_ADDON, GROUP_MARKETPLACE}
# update entities of the Marketplace (HACS); older installs still use "hacs"
MARKETPLACE_PLATFORMS = ("marketplace", "hacs")
# integrations whose devices form their own network (one OTA at a time each)
NETWORK_PLATFORMS = ("mqtt", "zha", "zwave_js")
# integrations whose update entities are Zigbee / Thread coordinators: while
# one installs, every watchdog holds off (its bridge goes offline)
COORDINATOR_PLATFORMS = (
    "smlight",
    "homeassistant_sky_connect",
    "homeassistant_connect_zbt2",
    "homeassistant_yellow",
    "homeassistant_hardware",
)

# ---- item results ------------------------------------------------------
R_INSTALLING = "installing"
R_INSTALLED = "installed"
R_FAILED = "failed"
R_TIMED_OUT = "timed out"
R_TOO_NEW = "waiting (too new)"
R_EXCLUDED = "excluded"
R_NOT_INSTALLABLE = "not installable"
R_UP_TO_DATE = "already up to date"
R_STAGED = "staged"  # OS installed but not started yet (no reboot)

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
ISSUE_EMAIL_FAILED = "email_failed"
ISSUE_BACKUPS_NOT_SET_UP = "backups_not_set_up"
ISSUE_INTERNET_MISSING = "internet_check_missing"
ISSUE_HEALTH_EMAIL = "health_email_missing"  # Send emails on, no email set up
ISSUE_APP_MISSING = "app_notify_missing"  # Send app notifications on, no notify service
ISSUE_SELF_UPDATE_MISSING = "self_update_missing"
ISSUE_SELF_UPDATE_OUTDATED = "self_update_outdated"
ISSUE_SELF_UPDATE_LEGACY = "self_update_legacy"  # 0.3.6: still on PlotAV Update Self Update

HISTORY_LENGTH = 12
# watchdog "back online" notification is removed after this many seconds
WATCHDOG_NOTICE_CLEAR = 600

OLD_YAML_PREFIXES = ("automation.plotav_update_", "automation.plotav_utility_")
OLD_YAML_KEEP = ("automation.plotav_update_self_update",)
