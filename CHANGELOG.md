# Changelog

## 0.1.0b2 – settings on the device pages

- Settings have moved from the gear (Configure) to the Configuration card of the device they belong to:
  - **Updates**: Schedule, System, Apps and Finish settings
  - **Utilities**: Reboot settings
  - **HA Auto Maintenance**: Notifications
  - **Each watchdog**: Down for, Cooldown, Maximum restarts per hour, and the reboot-host settings
- Names start with their section (e.g. "Schedule – Day of month") so each section stays together.
- Setting changes apply immediately, with no reload, and don't interrupt an update run in progress.
- The gear menu now has only Exclude list, Find watchdogs and Modules.
- Watchdog **Reconfigure** now only changes the name, watched entity, down states and add-on. Timings are on the device page.
- The reboot-near-update-night check is now a Repair (it was a confirm screen).
- Existing settings carry over unchanged.

## 0.1.0b1 – first pre-release (test box only)

- **Auto Update**: monthly run for Core (with backup), OS, add-ons, HACS items and device firmware, in that order and one at a time. Settings for day, start time, stop-by time and retry nights. Minimum release age (3 days for Core/OS, 0 for apps), exclude list, timeout per item, pause between items, and waiting for installs already running. Progress is saved before Core/OS installs, and the run continues after the restart. One host reboot at the end if anything was installed.
- **Maintenance Reboot**: monthly host reboot or HA restart. Skipped if the host rebooted recently. Waits while updates are installing. Warns if it's set close to update night.
- **Watchdogs**: as many as needed, added as subentries (Add watchdog) or by auto-detect (Find watchdogs). Each has a down-for time, cooldown, maximum restarts per hour, and an optional host reboot. Holds off while anything is installing.
- **Core**: in-place progress notifications, logbook entries for every action, the `ha_auto_maintenance.progress` action for your own scripts, a Repair when the old PlotAV YAML automations are still on, and a check that this integration's own HACS update gets installed.
- Repairs for: Core update failure, items failing 3 months in a row, watchdog limit reached, integration update waiting, host reboot not available.
- Icon included (`brand/`, shows from HA 2026.3).
