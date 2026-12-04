<p align="center"><img src="docs/images/icon.png" width="128" alt="HA Auto Maintenance icon"></p>

# HA Auto Maintenance

Hands-off monthly maintenance for Home Assistant boxes:

- **Auto Update**: Core, OS, add-ons, HACS items and device firmware, one at a time, once a month, followed by a single reboot.
- **Maintenance Reboot**: a monthly host reboot (or HA restart).
- **Watchdogs**: restart an add-on (e.g. Zigbee2MQTT) when the thing it serves goes down. You can have as many as you need, e.g. one per Zigbee coordinator.
- **Progress tracker**: an in-place progress notification, plus a logbook entry for every action.

Everything is set up in the UI. Nothing goes in `configuration.yaml`. The integration never contacts any outside server; the only network traffic is HACS checking GitHub for new versions.

> **Version:** 0.1.0b1 (pre-release). Screenshots will be added in a later release.

---

## Contents
1. [Requirements](#requirements)
2. [Installation](#installation)
3. [First setup](#first-setup)
4. [What you get](#what-you-get)
5. [Options](#options)
   - [Auto Update](#auto-update)
   - [Maintenance Reboot](#maintenance-reboot)
   - [Notifications](#notifications)
   - [Modules](#modules)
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

Setup is one click. It starts with these defaults, which you can change at any time under **Configure**:

| Module | Default |
|---|---|
| Auto Update | 26th of each month, 1:00am to 6:00am, everything on |
| Maintenance Reboot | 13th of each month at 2:00am, host reboot |
| Watchdogs | None yet. Use **Configure → Find watchdogs** or the **Add watchdog** button |

## What you get

The integration page shows these devices:

| Device | Contains |
|---|---|
| **HA Auto Maintenance** | Overall status and the "Updating" sensor |
| **HA Auto Maintenance – Updates** | Auto Update on/off, status, next run, pending updates, Run now / Stop buttons |
| **HA Auto Maintenance – Utilities** | Maintenance reboot on/off, next/last reboot, Reboot now button |
| **HA Auto Maintenance – Watchdog: *name*** | One per watchdog: on/off, status, last restart, restarts today |

Entity IDs all start with `ha_auto_maintenance_`, so they're easy to filter, and they don't clash with the older `plotav_*` YAML items.

---

## Options

**Settings → Devices & services → HA Auto Maintenance → Configure** opens a menu:

```
Auto Update · Maintenance Reboot · Find watchdogs · Notifications · Modules
```

### Auto Update

The page has four sections.

**Schedule**

| Option | Default | What it does |
|---|---|---|
| Day of month | 26 | Day the monthly run starts (1–28, so it exists every month) |
| Start time | 01:00 | When the run starts |
| Stop-by time | 06:00 | No new item starts after this. Anything left waits for a retry night. If it's earlier than the start time, it means the next morning. |
| Retry nights | 1 | How many following nights to try again if the run didn't finish (0–3). Retry nights only run if something is left. |

**System (Core and OS)**

| Option | Default | What it does |
|---|---|---|
| Update Home Assistant Core | On | |
| Back up before updating Core | On | Uses the Core update's own backup option |
| Update Home Assistant OS | On | |
| Minimum release age | 3 days | A new Core/OS version must have been available this long before it's installed. This skips day-one bug releases. The age counts from when this box first saw the version, so no outside lookup is needed. |

**Apps**

| Option | Default | What it does |
|---|---|---|
| Update add-ons | On | Every add-on with an update (the Supervisor itself is never touched; it updates itself) |
| Update HACS items | On | Integrations, cards and themes from HACS. **This integration is always skipped**; see [Keeping this integration updated](#keeping-this-integration-updated). |
| Update device firmware and other update entities | On | Zigbee2MQTT / ZHA / ESPHome / Matter firmware and anything else with an `update.` entity |
| Minimum release age | 0 days | As above, for apps |
| Never update these | none | Choose update entities from a list to skip them every month |
| Timeout per item | 30 min | Gives up on one item after this long and moves on |
| Pause between items | 30 s | Breathing room between installs |
| Wait for installs already running | On | If something is already installing (e.g. a Zigbee OTA started by hand), wait for it first |

**Finish and recovery**

| Option | Default | What it does |
|---|---|---|
| Reboot the host at the end if anything was installed | On | One reboot covers add-ons, HACS integrations and firmware. Core and OS restart by themselves when they install, so they don't count towards this. |
| Maximum resume attempts | 3 | How many times a run may continue after Home Assistant restarts mid-run (Core and OS updates restart it on purpose). After that the run stops and reports. |

### Maintenance Reboot

| Option | Default | What it does |
|---|---|---|
| Day of month | 13 | |
| Time | 02:00 | |
| Type | Reboot the host | Or *Restart Home Assistant only* |
| Skip if the host rebooted in the last (days) | 3 | Avoids a second reboot right after update night. 0 = always reboot. |

If the reboot falls within 24 hours of the update window (including retry nights), you'll be asked to confirm before saving. While updates are installing, the reboot waits and retries every 15 minutes until 5:00am, then skips that month.

### Notifications

| Option | Default | What it does |
|---|---|---|
| Show progress notifications | On | The in-place notification during update runs. Logbook entries are always written. |
| Keep the summary notification after a run | On | Off removes the notification when the run ends. |

### Modules

Turns **Auto Update**, **Maintenance Reboot** and **Watchdogs** on or off. Turning a module off removes its entities. To pause a module without removing anything, use its switch instead (e.g. `switch.ha_auto_maintenance_auto_update`).

---

## Watchdogs

A watchdog watches one entity and restarts one add-on when that entity stays "down". Add as many as you need, e.g. one per Zigbee2MQTT coordinator (Main House, Shop, Barn).

### Adding one automatically
**Configure → Find watchdogs** lists what it found on this box:
- every Zigbee2MQTT **bridge connection state** sensor, paired with the most likely Z2M add-on
- add-on **running** sensors for Mosquitto, Z-Wave JS, Zigbee and Matter add-ons (only if you've enabled those sensors on the Supervisor add-on devices)

Tick the ones you want and submit. Each becomes a watchdog with default settings. Check the add-on pairing afterwards with **Reconfigure**, especially when there are several Z2M instances.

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
| Reboot the host at most once every (hours) | 12 | Prevents reboot loops |

Each watchdog has **Reconfigure** and **Delete** on the integration page.

### Rules every watchdog follows
- It only restarts its own add-on.
- It does nothing in the first 10 minutes after Home Assistant starts.
- It holds off while anything is actually installing (worked out live, so there's no flag to get stuck).
- It clears its Repair automatically when the watched entity recovers.

---

## How an update run works

1. **Start**: at the start time on the update day (or a retry night, or when you press **Run updates now**).
2. **Order**: Core → OS → add-ons → HACS → firmware, one at a time.
3. For each item:
   - skip it if it's on the exclude list or too new (minimum release age)
   - wait for any other install that's in progress
   - install it (Core with a backup first), wait for it to finish, record the result
4. **Core and OS** restart Home Assistant or reboot the host. Progress is saved first, and the run continues automatically 10 minutes after Home Assistant is back.
5. **Stop-by**: if the stop-by time passes, the run stops cleanly and the next retry night continues where it left off.
6. **Finish**: if any add-on, HACS item or firmware was installed, the host reboots once. A summary notification lists what was installed, failed, skipped or is still waiting.

The progress notification updates in place with a progress bar and the current item. **Stop updates** finishes the current item and then stops.

**Run updates now** ignores the schedule (and the stop-by time) but follows every other setting.

---

## Entities

| Entity | Type | Notes |
|---|---|---|
| `sensor.ha_auto_maintenance_status` | Sensor | OK / Updating / Attention needed / Integration update available. Attributes: version, Repairs, old YAML automations still on, modules |
| `binary_sensor.ha_auto_maintenance_updating` | Binary sensor | On while anything is installing (live) |
| `switch.ha_auto_maintenance_auto_update` | Switch | Pauses or resumes the monthly schedule |
| `sensor.ha_auto_maintenance_update_status` | Sensor | Idle / Installing *item* / Rebooting / Finished / Stopped / Unfinished. Attributes: last run results |
| `sensor.ha_auto_maintenance_next_update` | Timestamp | Next scheduled start |
| `sensor.ha_auto_maintenance_pending_updates` | Sensor | Number of updates waiting (minus excluded). Attribute `items` lists them |
| `button.ha_auto_maintenance_run_updates_now` | Button | |
| `button.ha_auto_maintenance_stop_updates` | Button | |
| `switch.ha_auto_maintenance_maintenance_reboot` | Switch | Pauses or resumes the monthly reboot |
| `sensor.ha_auto_maintenance_next_reboot` | Timestamp | Attribute `status` |
| `sensor.ha_auto_maintenance_last_reboot` | Timestamp | Host boot time, or the last reboot this integration did |
| `button.ha_auto_maintenance_reboot_now` | Button | Waits if updates are installing |
| `switch.ha_auto_maintenance_watchdog_<name>` | Switch | One per watchdog |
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

It watches `update.ha_auto_maintenance_update`. If HACS gives the entity a different ID on your box, change the `integration_update` variable in that automation.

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
