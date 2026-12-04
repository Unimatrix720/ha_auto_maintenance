<p align="center"><img src="docs/images/icon.png" width="128" alt="HA Auto Maintenance icon"></p>

# HA Auto Maintenance

Hands-off monthly maintenance for Home Assistant boxes:

- **Auto Update**: Core, OS, add-ons, HACS items and device firmware, one at a time, once a month, followed by a single reboot.
- **Maintenance Reboot**: a monthly host reboot (or HA restart).
- **Watchdogs**: restart an add-on (e.g. Zigbee2MQTT) when the thing it serves goes down. You can have as many as you need, e.g. one per Zigbee coordinator.
- **Progress tracker**: an in-place progress notification, plus a logbook entry for every action.

Everything is set up in the UI. Nothing goes in `configuration.yaml`. The integration never contacts any outside server; the only network traffic is HACS checking GitHub for new versions.

> **Version:** 0.1.0b6 (pre-release). Screenshots will be added in a later release.

---

## Contents
1. [Requirements](#requirements)
2. [Installation](#installation)
3. [First setup](#first-setup)
4. [What you get](#what-you-get)
5. [Settings](#settings)
   - [Updates device](#updates-device)
   - [Utilities device](#utilities-device)
   - [Main device](#main-device)
   - [Gear menu (Configure)](#gear-menu-configure)
6. [Watchdogs](#watchdogs)
7. [How an update run works](#how-an-update-run-works)
8. [Entities](#entities)
9. [Actions](#actions)
10. [Repairs](#repairs)
11. [Moving from the PlotAV YAML automations](#moving-from-the-plotav-yaml-automations)
12. [Keeping this integration updated](#keeping-this-integration-updated)
13. [Testing new versions (pre-releases)](#testing-new-versions-pre-releases)
14. [Troubleshooting](#troubleshooting)
15. [Changelog](#changelog)

---

## Requirements

| | |
|---|---|
| Home Assistant | 2025.6 or newer (the integration icon shows from 2026.3) |
| Install type | Home Assistant OS recommended. Supervised works. On Container/Core installs, add-on updates, watchdogs and host reboots are not available (HA restarts are used instead). |
| HACS | Needed to install the integration and to update HACS items |

## Installation

1. In HACS, open the **⋮** menu → **Custom repositories**.
2. Repository: `https://github.com/Unimatrix720/ha_auto_maintenance`, Type: **Integration** → **Add**.
3. Search HACS for **HA Auto Maintenance** → **Download**.
4. **Restart Home Assistant.**
5. **Settings → Devices & services → Add integration → HA Auto Maintenance.**

## First setup

Setup is one click. It starts with these defaults, which you can change at any time on each device page under **Configuration**:

| Module | Default |
|---|---|
| Auto Update | 26th of each month, 1:00am to 6:00am, everything on |
| Maintenance Reboot | 13th of each month at 2:00am, host reboot |
| Watchdogs | None yet. Use **Configure → Find watchdogs** or the **Add watchdog** button |

## What you get

The integration page shows these devices:

| Device | Contains |
|---|---|
| **HA Auto Maintenance** | Overall status, the "Updating" sensor, notification settings |
| **HA Auto Maintenance – Updates** | Auto Update on/off, status, next run, pending updates, Run now / Stop buttons, all update settings |
| **HA Auto Maintenance – Utilities** | Maintenance reboot on/off, next/last reboot, Reboot now button, reboot settings |
| **HA Auto Maintenance – Watchdog: *name*** | One per watchdog: on/off, status, last restart, restarts today, timing settings |

Entity IDs all start with `ha_auto_maintenance_`, so they're easy to filter, and they don't clash with the older `plotav_*` YAML items.

---

## Settings

Settings live on the device they belong to: **Settings → Devices & services → HA Auto Maintenance → *device* → Configuration**. Changes save the moment you make them and take effect straight away, without a restart, and without interrupting an update run that's in progress.

Each setting name starts with its section (Schedule, System, Apps, Finish, Reboot, Notifications) so a section's settings stay together in Home Assistant's alphabetical list. Because they're normal entities, settings can also be changed from a dashboard or an automation.

### Updates device
**HA Auto Maintenance – Updates → Configuration**

| Setting | Entity | Default | What it does |
|---|---|---|---|
| Schedule – Day of month | `number.ha_auto_maintenance_update_day` | 26 | Day the monthly run starts (1–28, so it exists every month) |
| Schedule – Start time | `time.ha_auto_maintenance_update_start` | 01:00 | When the run starts |
| Schedule – Stop-by time | `time.ha_auto_maintenance_update_stop` | 06:00 | No new item starts after this. Anything left waits for a retry night. If it's earlier than the start time, it means the next morning. |
| Schedule – Retry nights | `number.ha_auto_maintenance_update_retry_nights` | 1 | How many following nights to try again if the run didn't finish (0–3). Retry nights only run if something is left. |
| System – Update Core | `switch.ha_auto_maintenance_update_core` | On | |
| System – Back up before Core | `switch.ha_auto_maintenance_update_core_backup` | On | Uses the Core update's own backup option |
| System – Update OS | `switch.ha_auto_maintenance_update_os` | On | |
| System – Minimum release age | `number.ha_auto_maintenance_update_min_age_system` | 3 days | A new Core/OS version must have been available this long before it's installed (0 = install straight away). The age counts from when this box first saw the version, so no outside lookup is needed. |
| Apps – Update add-ons | `switch.ha_auto_maintenance_update_addons` | On | Every add-on with an update (the Supervisor itself is never touched; it updates itself) |
| Apps – Update HACS | `switch.ha_auto_maintenance_update_hacs` | On | Integrations, cards and themes from HACS (recognised whether HACS shows as `hacs` or `marketplace`). **This integration is always skipped**; see [Keeping this integration updated](#keeping-this-integration-updated). |
| Apps – Update firmware | `switch.ha_auto_maintenance_update_firmware` | On | Zigbee2MQTT / ZHA / ESPHome / Matter firmware and anything else with an `update.` entity |
| Apps – Minimum release age | `number.ha_auto_maintenance_update_min_age_apps` | 0 days | As above, for add-ons and HACS items |
| Apps – Firmware minimum release age | `number.ha_auto_maintenance_update_min_age_firmware` | 0 days | As above, for firmware and every other update entity |
| Apps – Back up add-ons first | `switch.ha_auto_maintenance_update_addon_backup` | On | Each add-on is backed up (its own backup option) before it updates |
| Apps – Timeout per item | `number.ha_auto_maintenance_update_timeout` | 30 min | Gives up on one item after this long and moves on |
| Apps – Pause between items | `number.ha_auto_maintenance_update_pause` | 30 s | Breathing room between installs |
| Finish – Reboot at end | `switch.ha_auto_maintenance_update_reboot` | On | One host reboot if an add-on, HACS item or firmware was installed. Core and OS restart by themselves when they install. HA restart on non-HAOS boxes. |
| Finish – Maximum resume attempts | `number.ha_auto_maintenance_update_max_resumes` | 3 | How many times a run may continue after Home Assistant restarts mid-run (Core and OS updates restart it on purpose). After that the run stops and reports. |
| Health – Check after each update | `switch.ha_auto_maintenance_update_health_check` | On | After each item (and after Core/OS restarts), check the [health entities](#health-checks). If any stay down, the run stops |
| Health – Wait time | `number.ha_auto_maintenance_update_health_wait` | 5 min | How long health entities get to come back before the run stops |

The **Auto update** switch in the device's Controls card pauses or resumes the monthly schedule.

### Utilities device
**HA Auto Maintenance – Utilities → Configuration**

| Setting | Entity | Default | What it does |
|---|---|---|---|
| Reboot – Day of month | `number.ha_auto_maintenance_reboot_day` | 13 | |
| Reboot – Time | `time.ha_auto_maintenance_reboot_time` | 02:00 | |
| Reboot – Type | `select.ha_auto_maintenance_reboot_type` | Reboot the host | Or *Restart Home Assistant* |
| Reboot – Skip if rebooted within | `number.ha_auto_maintenance_reboot_skip_days` | 3 days | Avoids a second reboot right after update night. 0 = always reboot. |
| Watchdogs – Host reboot at most every | `number.ha_auto_maintenance_watchdog_host_reboot_hours` | 12 h | One cooldown shared by **all** watchdogs, so several watchdogs can't each reboot the host for the same problem (e.g. MQTT down takes every Z2M bridge with it) |

The **Maintenance reboot** switch in the Controls card pauses or resumes it. If the reboot falls within 24 hours of the update window (including retry nights), a Repair appears until the days are further apart. While updates are installing, the reboot waits and retries every 15 minutes until 5:00am, then skips that month.

### Main device
**HA Auto Maintenance → Configuration**

| Setting | Entity | Default | What it does |
|---|---|---|---|
| Notifications – Progress | `switch.ha_auto_maintenance_notify_progress` | On | The in-place progress notification during update runs. Logbook entries are always written. |
| Notifications – Keep summary | `switch.ha_auto_maintenance_keep_summary` | On | Off removes the notification when the run ends |
| Notifications – Watchdogs | `switch.ha_auto_maintenance_notify_watchdogs` | On | The live notification while a watchdog is working (see [Seeing what a watchdog is doing](#seeing-what-a-watchdog-is-doing)) |

### Gear menu (Configure)
A few things can't be device settings, so they stay under **Configure**:

| Item | What it does |
|---|---|
| Exclude list | Choose update entities that are never installed by the monthly run (or disable an update entity in HA, e.g. UniFi devices you update yourself) |
| Health check entities | Extra entities the health check watches (every watchdog's watched entity is always included) |
| UPS | **UPS entity**: the normal entity picker – type to search, any entity. **Counts as on battery when the state is** (optional): pick or type states; when set, only these count. Left empty, built-in rules apply: NUT status data `OB…`, APC `ONBATT`, text containing "On Battery", "on battery" binary sensors (on) and mains-power binary sensors (off). Clear the entity to turn the check off. While on battery, update runs, the maintenance reboot and watchdog host reboots wait. `binary_sensor.ha_auto_maintenance_on_battery` on the main device shows the result (attributes: entity, its current state, the rule in use). |
| Find watchdogs | Auto-detect watchdogs (see below) |
| Modules | Turn **Auto Update**, **Maintenance Reboot** and **Watchdogs** on or off. Turning a module off removes its device and settings; to pause one instead, use its switch. |

---

## Watchdogs

A watchdog watches one entity and restarts one add-on when that entity stays "down". Add as many as you need, e.g. one per Zigbee2MQTT coordinator (Main House, Shop, Barn).

### Adding one automatically
**Configure → Find watchdogs** lists what it found on this box:
- every Zigbee2MQTT **bridge connection state** sensor, paired with the most likely Z2M add-on
- add-on **running** sensors for Mosquitto, Z-Wave JS, Zigbee and Matter add-ons (only if you've enabled those sensors on the Supervisor add-on devices)

Tick the ones you want and submit. Each becomes a watchdog with default settings. Matches it isn't sure about (several Z2M add-ons, no clear name match) start **unticked** and are marked **⚠ check the add-on**. Check the add-on pairing afterwards with **Reconfigure**, especially when there are several Z2M instances.

### Adding one by hand
On the integration page, click **Add watchdog**:

| Field | Default | What it does |
|---|---|---|
| Name | | Shown on the device and in the logbook, e.g. *Shop* |
| Watch this entity | | Pick from a list (binary sensors, sensors, switches). For Z2M, pick that instance's *Bridge connection state*. |
| Counts as down when the state is | off, unavailable, offline | Pick from the list or type your own |
| Add-on to restart | | Picked from the add-ons installed on this box |
| Down for (minutes) before restarting | 5 | Short blips are ignored |
| Cooldown after a restart (minutes) | 10 | Time the add-on gets to come back before it's tried again |
| Maximum restarts per hour | 3 | After this many, the watchdog gives up and raises a Repair |
| Reboot the host if restarts keep failing | Off | Only after the restart limit is hit |

After it's created:
- **Timings** are on the watchdog's device page under **Configuration**: Down for before restart, Cooldown after restart, Maximum restarts per hour, and Reboot host if restarts keep failing. How often the host may be rebooted is one shared setting on the Utilities device. Changes apply straight away.
- **Reconfigure** (integration page) changes the name, the watched entity, the down states and the add-on.
- **Delete** (integration page) removes it.

### Seeing what a watchdog is doing
- **Main device → Watchdogs** (`sensor.ha_auto_maintenance_watchdogs`): *All OK*, or the one that isn't (e.g. *Shop: Restarting*), or *2 down*. Its attributes list every watchdog and its status.
- **Main device → Status** shows *Watchdog: Shop down* (or *Watchdogs: 2 down*) while any watchdog isn't OK.
- **Live notification** (one per watchdog, updated in place – turn off with *Notifications – Watchdogs*):
  - ⚠️ *Shop is down since 2:14 AM – restarting Zigbee2MQTT Shop if it isn't back within 5 min*
  - 🔄 *Restarted Zigbee2MQTT Shop – giving it 10 min to come back (restart 1 of 3 this hour)*
  - ✅ *Shop is back online (down 6 min)* – removed after 10 minutes
  - ❌ *still down after 3 restarts … see Repairs* (stays until it recovers)
- **The watchdog's own device**: status, last restart, restarts today; and the **Logbook**.

The watchdog only ever restarts its own add-on. It reboots the host only if *Reboot host if restarts keep failing* is on (off by default), after the restart limit, once per *Watchdogs – Host reboot at most every*, and never while installing or on UPS battery.

### Health checks
The health check runs at four points:

| When | If something stays down |
|---|---|
| **Before starting** | Nothing is installed. The run is postponed to the retry night and a Repair says why |
| **After each update** | The run stops, nothing more is installed, no reboot |
| **After a Core/OS restart** | Same as above |
| **After the final reboot** | The run ends as *Finished – needs attention* (in history) and a Repair lists what's down |

Each time it checks:
- every watchdog's watched entity is up (using that watchdog's own "down" states), and
- every extra entity under **Configure → Health check entities** isn't `unavailable`/`unknown`.

Entities get up to **Health – Wait time** to come back before it counts as a failure.

### Rules every watchdog follows
- It only restarts its own add-on.
- It does nothing in the first 10 minutes after Home Assistant starts.
- It holds off while anything is actually installing (worked out live, so there's no flag to get stuck).
- A host reboot (if turned on) only happens once per **Watchdogs – Host reboot at most every** across all watchdogs, never while installing or on UPS battery.
- It clears its Repair automatically when the watched entity recovers.

---

## How an update run works

1. **Start**: at the start time on the update day (or a retry night, or when you press **Run updates now**).
2. **Order**: Core → OS → add-ons → HACS → firmware, one at a time.
3. For each item:
   - stop and continue on the retry night if the house is on UPS battery
   - skip it if it's on the exclude list (checked before every item) or too new (minimum release age)
   - wait for any install that's in progress – including this item itself, if an earlier attempt timed out but is still running on the device (e.g. a Zigbee OTA). **Nothing is ever started on top of another install**: if it's still going after the timeout, the run ends as unfinished and continues on the retry night. An item that timed out but finished later is recorded as installed
   - install it (Core and add-ons with a backup first), wait for it to finish, record the result
   - run the [health check](#health-checks)
4. **Core and OS** restart Home Assistant or reboot the host. Progress is saved first, and the run continues automatically 10 minutes after Home Assistant is back.
5. **Stop-by**: if the stop-by time passes, the run stops cleanly and the next retry night continues where it left off.
6. **Finish**: if any add-on, HACS item or firmware was installed, the host reboots once – after a last check that nothing is installing and the house isn't on battery (otherwise the reboot waits for the retry night). A summary notification lists what was installed, failed, skipped or is still waiting.

**Preview**: `sensor.ha_auto_maintenance_pending_updates` counts what the next run *will install*. Its `preview` attribute lists every pending update with its plan: will install / waiting – too new (N more days) / excluded / skipped (type off).

**History**: `sensor.ha_auto_maintenance_update_status` has a `history` attribute with the last 12 runs (newest first): when, result, reason, what was installed, what failed, what was waiting.

The progress notification updates in place with a progress bar and the current item. **Stop updates** finishes the current item and then stops.

**Run updates now** ignores the schedule (and the stop-by time) but follows every other setting. Changing settings during a run takes effect from the next item.

---

## Entities

| Entity | Type | Notes |
|---|---|---|
| `sensor.ha_auto_maintenance_status` | Sensor | OK / Watchdog: *name* down / Updating / Attention needed / Integration update available. Attributes: version, Repairs, old YAML automations still on, modules |
| `binary_sensor.ha_auto_maintenance_updating` | Binary sensor | On while anything is installing (live) |
| `binary_sensor.ha_auto_maintenance_on_battery` | Binary sensor | On while the chosen UPS entity says the house is on battery |
| `sensor.ha_auto_maintenance_watchdogs` | Sensor | All OK / *name: status* / *N down* / No watchdogs. Attributes: every watchdog's status |
| `switch.ha_auto_maintenance_auto_update` | Switch | Pauses or resumes the monthly schedule |
| `sensor.ha_auto_maintenance_update_status` | Sensor | Idle / Installing *item* / Rebooting / Finished / Stopped / Unfinished. Attributes: last run results, `history` (last 12 runs) |
| `sensor.ha_auto_maintenance_next_update` | Timestamp | Next scheduled start |
| `sensor.ha_auto_maintenance_pending_updates` | Sensor | Number the next run will install. Attribute `preview` lists every pending update and its plan |
| `button.ha_auto_maintenance_run_updates_now` | Button | |
| `button.ha_auto_maintenance_stop_updates` | Button | |
| `switch.ha_auto_maintenance_maintenance_reboot` | Switch | Pauses or resumes the monthly reboot |
| `sensor.ha_auto_maintenance_next_reboot` | Timestamp | Attribute `status` |
| `sensor.ha_auto_maintenance_last_reboot` | Timestamp | Host boot time, or the last reboot this integration did |
| `button.ha_auto_maintenance_reboot_now` | Button | Waits if updates are installing |
| `switch.ha_auto_maintenance_watchdog_<name>` | Switch | One per watchdog |
| `number.ha_auto_maintenance_watchdog_<name>_down_for` / `_cooldown` / `_max_per_hour`, `switch.ha_auto_maintenance_watchdog_<name>_escalate` | Settings | Watchdog timings (see above) |
| `sensor.ha_auto_maintenance_watchdog_<name>_status` | Sensor | OK / Down / Waiting (updates installing) / Restarting / Cooling down / Gave up / Off |
| `sensor.ha_auto_maintenance_watchdog_<name>_last_restart` | Timestamp | |
| `sensor.ha_auto_maintenance_watchdog_<name>_restarts_today` | Sensor | |

## Actions

| Action | Fields | What it does |
|---|---|---|
| `ha_auto_maintenance.run_updates` | `include`: all / system / apps | Starts a run now |
| `ha_auto_maintenance.stop_updates` | | Finishes the current item, then stops |
| `ha_auto_maintenance.reboot` | `type`: host / ha, `force` | Reboots now. Without `force` it won't reboot while updates are installing |
| `ha_auto_maintenance.progress` | `id`, `title`, `message`, `step`, `total`, `done` | An in-place progress notification for **your own scripts** (replaces `script.plotav_utility_status_tracker`) |

Example: progress from your own script:

```yaml
- alias: Show progress
  action: ha_auto_maintenance.progress
  data:
    id: inovelli_setup
    title: Inovelli setup
    message: "Configuring {{ light_name }}"
    step: "{{ repeat.index }}"
    total: "{{ lights | count }}"
- alias: Show summary
  action: ha_auto_maintenance.progress
  data:
    id: inovelli_setup
    title: Inovelli setup
    message: "Done – {{ lights | count }} switches configured"
    done: true
```

## Repairs

Problems that need you appear under **Settings → System → Repairs**:

| Repair | When | Clears |
|---|---|---|
| Old PlotAV automations are also running | `plotav_update_*` / `plotav_utility_*` automations are on (the self-update automation doesn't count) | When they're turned off |
| Home Assistant Core update failed | Core (or its backup) failed during a run | After a successful Core update |
| *Item* keeps failing to update | Same item failed 3 months in a row | After it installs |
| Watchdog *name* gave up | Restart limit reached | When the watched entity recovers |
| HA Auto Maintenance update not installed | A new version has waited in HACS for 3+ days | After it's installed |
| Host reboot not available | A host reboot was asked for on a non-HAOS box | Change the reboot type, or dismiss |
| Update run stopped: health check failed | A health entity stayed down after an update | After a run passes its health checks |
| Maintenance reboot is close to update night | Reboot day is within 24 hours of the update window | When the days are further apart |

---

## Moving from the PlotAV YAML automations

The integration and the old `plotav_*` automations can be installed side by side, which is useful on a test box, but **only one should be active**.

1. Install and set up the integration. Its defaults match the YAML setup (26th 1–6am, reboot on the 13th at 2am).
2. Run **Find watchdogs** to replace *PlotAV Utility Z2M Auto Recover*.
3. The **Old PlotAV automations are also running** Repair lists what's still on. Turn those automations off. Delete them once you're happy.
4. Keep **PlotAV Update Self Update** (next section).
5. Scripts and helpers from the YAML version can stay or be deleted; the integration doesn't use them.

## Keeping this integration updated

This integration never updates itself during a run; a broken update could stop it from loading at all. Instead, the YAML automation **PlotAV Update Self Update** (installed by the PlotAV Python installer) checks HACS nightly at 12:15am, installs a new version of this integration and restarts Home Assistant. Because it's a plain automation, it still works even if the integration fails to load.

From v1.2 it also takes a partial backup (Home Assistant only) before installing, waits while on UPS battery, and 5 minutes after every Home Assistant start checks the integration loaded – if not, it leaves a logbook entry and a persistent notification on the box.

It watches the integration's HACS update entity. On current HACS installs that's `update.ha_auto_maintenance`. The entity actually found is shown in the `integration_update_entity` attribute of `sensor.ha_auto_maintenance_status` – set the automation's `integration_update` variable to match.

## Testing new versions (pre-releases)

1. New versions are published as GitHub **pre-releases** first (e.g. `0.2.0b1`).
2. On the **test box only**: HACS → HA Auto Maintenance → turn on its **Pre-release** switch. This affects this repository only; everything else in HACS stays on stable releases.
3. Test for at least one update night and one forced watchdog failure.
4. Publish the full release. Client boxes install it the next night through the self-update automation.

## Troubleshooting

- **Logbook**: filter by *HA Auto Maintenance* to see every action with its reason.
- **Last run**: the attributes of `sensor.ha_auto_maintenance_update_status` show the result for every item.
- **Debug logs**: add to `configuration.yaml` if needed:
  ```yaml
  logger:
    logs:
      custom_components.ha_auto_maintenance: debug
  ```
- **A run seems stuck**: press **Stop updates**. The "updating" state is always worked out live, so nothing stays flagged after a restart.
- **Watchdog never fires**: check the watched entity actually changes to one of the *down* states, and that the watchdog switch is on.

## Changelog

See [CHANGELOG.md](CHANGELOG.md).
