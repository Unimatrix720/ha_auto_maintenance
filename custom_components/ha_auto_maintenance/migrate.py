"""Move settings and stored state from older versions."""

from __future__ import annotations

from .const import DEFAULT_OPTIONS, MODE_NIGHT, MODE_OFF

# 0.1.x keys that are copied / converted, then dropped
OLD_KEYS = (
    "mod_updates", "upd_day", "upd_start", "upd_stop", "upd_retry_nights", "upd_core",
    "upd_core_backup", "upd_os", "upd_min_age_system", "upd_addons", "upd_hacs",
    "upd_firmware", "upd_min_age_apps", "upd_exclude", "upd_timeout", "upd_pause",
    "upd_wait_inprogress", "upd_reboot", "upd_max_resumes", "upd_min_age_firmware",
    "upd_addon_backup",
)


# 0.2.0b4: HACS is called the Marketplace
RENAMED_KEYS = {"other_hacs": "other_marketplace", "other_hacs_age": "other_marketplace_age"}


def needs_migration(options: dict) -> bool:
    return (
        any(k in options for k in OLD_KEYS)
        or any(k in options for k in RENAMED_KEYS)
        or isinstance(options.get("health_reminders"), bool)  # 0.3.0 switch
    )


def rename_keys(options: dict) -> dict:
    """0.2.0b4: other_hacs* -> other_marketplace* (values kept)."""
    new = dict(options)
    for old, key in RENAMED_KEYS.items():
        if old in new:
            value = new.pop(old)
            new.setdefault(key, value)
    # 0.3.1: Reminders switch -> Off / Every report / Weekly
    if isinstance(new.get("health_reminders"), bool):
        new["health_reminders"] = "every" if new["health_reminders"] else "off"
    return new


def migrate_options(old: dict, integration_domains: list[str]) -> dict:
    """Return current options built from older options."""
    if not any(k in old for k in OLD_KEYS):
        return {**DEFAULT_OPTIONS, **rename_keys(old)}
    new = {k: v for k, v in old.items() if k not in OLD_KEYS}

    def get(key, default=None):
        return old.get(key, default)

    updates_on = get("mod_updates", True)
    new.setdefault("mod_os", updates_on)
    new.setdefault("mod_other", updates_on)

    # schedule -> both devices (OS keeps start, stop = start + 2 h default)
    for kind in ("os", "other"):
        if "upd_day" in old:
            new[f"{kind}_day"] = old["upd_day"]
        if "upd_retry_nights" in old:
            new[f"{kind}_retry_nights"] = old["upd_retry_nights"]
    if "upd_start" in old:
        new["os_start"] = old["upd_start"]
        h, m, *_ = (int(p) for p in str(old["upd_start"]).split(":") + ["0"])
        new["os_stop"] = f"{(h + 2) % 24:02d}:{m:02d}:00"
        new["other_start"] = f"{(h + 1) % 24:02d}:{m:02d}:00"
    if "upd_stop" in old:
        new["other_stop"] = old["upd_stop"]

    pairs = {
        "upd_core": "os_core",
        "upd_core_backup": "os_core_backup",
        "upd_os": "os_os",
        "upd_min_age_system": "os_age",
        "upd_addons": "other_addons",
        "upd_addon_backup": "other_addon_backup",
        "upd_min_age_apps": ("other_addon_age", "other_marketplace_age"),
        "upd_hacs": "other_marketplace",
        "upd_timeout": "other_timeout",
        "upd_pause": "other_pause",
        "upd_reboot": "other_reboot",
        "upd_max_resumes": "max_resumes",
        "upd_exclude": "exclude",
    }
    for src, dst in pairs.items():
        if src in old:
            for d in (dst if isinstance(dst, tuple) else (dst,)):
                new[d] = old[src]

    mode = MODE_NIGHT if get("upd_firmware", True) else MODE_OFF
    fw_age = get("upd_min_age_firmware", 0)
    new["other_int_mode"] = {d: mode for d in integration_domains}
    new["other_int_age"] = {d: fw_age for d in integration_domains}
    return {**DEFAULT_OPTIONS, **rename_keys(new)}


def migrate_store(data: dict) -> bool:
    """Move stored state from older versions. Returns True if anything changed."""
    changed = False
    if "ihn" in data:  # 0.3.6: the health report's state was kept under its old short name
        data.setdefault("health", data.pop("ihn"))
        changed = True
    if "run" in data:
        run = data.pop("run")
        if run and run.get("state") in ("running", "rebooting"):
            # an interrupted 0.1.x run is not resumed by the new engine
            run["state"] = "unfinished"
            run["reason"] = "Upgraded to 0.2 – continues on the next run"
        data["run_other"] = run
        changed = True
    if "history" in data:
        data["history_other"] = data.pop("history")
        changed = True
    seen = data.pop("seen", None)
    if seen:
        sv = data.setdefault("seen_v", {})
        for eid, rec in seen.items():
            if rec.get("version") and rec.get("first"):
                sv.setdefault(f"e:{eid}:{rec['version']}", rec["first"])
        changed = True
    # 0.2.0b4: results of the HACS group are Marketplace results
    for key in ("run_os", "run_other"):
        run = data.get(key) or {}
        for res in (run.get("results") or {}).values():
            if res.get("group") == "hacs":
                res["group"] = "marketplace"
                changed = True
    switches = data.get("switches", {})
    if "auto_update" in switches:
        val = switches.pop("auto_update")
        switches.setdefault("auto_os", val)
        switches.setdefault("auto_other", val)
        changed = True
    return changed
