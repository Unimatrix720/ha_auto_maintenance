<p align="center"><img src="docs/images/icon.png" width="128" alt="HA Auto Maintenance icon"></p>

# HA Auto Maintenance

Hands-off monthly maintenance for Home Assistant boxes:

- **OS Updates**: Home Assistant Core (with a backup first) and Home Assistant OS, once a month.
- **Other Updates**: add-ons, Marketplace (HACS) items and every integration's update entities (Zigbee2MQTT, ZHA, Z-Wave JS, Shelly, UniFi, ESPHome…), with a choice per integration of *Off*, *Night window* or *Any time*. Zigbee and Z-Wave networks update in parallel, one device at a time per coordinator.
- **Maintenance Reboot**: a monthly host reboot (or HA restart).
- **Watchdogs**: restart an add-on (e.g. Zigbee2MQTT) when the thing it serves goes down. As many as you need, e.g. one per Zigbee coordinator.
- **Alerts**: in-place progress notifications, logbook entries for every action, and optional **email** (your own SMTP server) and/or any **notify service**.

Everything is set up in the UI. Nothing goes in `configuration.yaml`. The integration never contacts any outside server: the Marketplace (HACS) checks GitHub for new versions, and alerts go only to the mail server / notify service you configure.

> **Version:** 0.2.0. Screenshots will be added in a later release.

---

## Contents
1. [Requirements](#requirements)
2. [Installation](#installation)
3. [First setup](#first-setup)
4. [Devices](#devices)
5. [Settings](#settings)
6. [How updates run](#how-updates-run)
7. [Release age and catch-up](#release-age-and-catch-up)
8. [Health checks](#health-checks)
9. [Email and notify alerts](#email-and-notify-alerts)
10. [Watchdogs](#watchdogs)
11. [Entities](#entities)
12. [Actions](#actions)
13. [Repairs](#repairs)
14. [Installing on a client](#installing-on-a-client)
15. [Moving from 0.1.x](#moving-from-01x)
16. [Moving from the PlotAV YAML automations](#moving-from-the-plotav-yaml-automations)
17. [Keeping this integration updated](#keeping-this-integration-updated)
18. [Testing new versions (pre-releases)](#testing-new-versions-pre-releases)
19. [Troubleshooting](#troubleshooting)

---

## Requirements

| | |
|---|---|
| Home Assistant | 2026.11 or newer (the release that brought the Marketplace) |
| Install type | Home Assistant OS recommended. Supervised works. On Container/Core installs, add-on updates, watchdogs and host reboots are not available (HA restarts are used instead). |
| Marketplace (HACS) | Needed to install the integration and to update Marketplace items |

## Installation

1. **Settings → Marketplace**, open the **⋮** menu → **Custom repositories**.
2. Repository: `https://github.com/Unimatrix720/ha_auto_maintenance`, Type: **Integration** → **Add**.
3. Search the Marketplace for **HA Auto Maintenance** → **Download**.
4. **Restart Home Assistant.**
5. **Settings → Devices & services → Add integration → HA Auto Maintenance.**

## First setup

Setup is one click. Defaults (change any time on the device pages):

| | Default |
|---|---|
| OS Updates | 26th, 1:00–3:00am |
| Other Updates | 26th, 2:00–6:00am; every integration on *Night window* |
| Maintenance Reboot | 13th at 2:00am, host reboot |
| Watchdogs | None yet – **Configure → Find watchdogs** or **Add watchdog** |
| Email | Off until you fill in **Configure → Email** |

---

## Devices

| Device | What's on it |
|---|---|
| **HA Auto Maintenance** | Overall status, *Updating*, *On UPS battery*, *Watchdogs* summary; shared settings for runs, notifications and email; *Email – Send test* |
| **HA Auto Maintenance – OS Updates** | Auto update switch, Run now / Stop, status (+ history), next run, pending (+ preview), schedule and Core / OS settings |
| **HA Auto Maintenance – Other Updates** | The same controls and sensors, schedule, add-on / Marketplace settings and **one dropdown + one age + one order per integration** |
| **HA Auto Maintenance – Utilities** | Maintenance reboot, watchdog host-reboot cooldown |
| **HA Auto Maintenance – Watchdog: *name*** | One per watchdog |

Entity IDs all start with `ha_auto_maintenance_`, so they're easy to filter, and they don't clash with the older `plotav_*` YAML items.

---

## Settings

Settings live on the device they belong to, under **Configuration**. They save the moment you change them and apply straight away – no restart, and a run in progress isn't interrupted. Because they're normal entities, they can also be changed from a dashboard or an automation.

### HA Auto Maintenance (main)

| Setting | Default | What it does |
|---|---|---|
| Runs – Health check after each update | On | See [Health checks](#health-checks) |
| Runs – Health wait time | 5 min | How long health entities get to come back |
| Runs – Maximum resume attempts | 3 | How often a run may continue after an *unplanned* restart (planned Core / OS / add-on and Marketplace reboots don't count) |
| Notifications – Progress | On | In-place progress notification during runs |
| Notifications – Keep summary | On | Keep the summary notification after a run |
| Notifications – Watchdogs | On | Live watchdog notification |
| Email – Problems | On | Email when something goes wrong (see [Email](#email-and-notify-alerts)) |
| Email – Run summary | Problems only | Off / Problems only / Every run |
| Email – Watchdog host reboot | On | Email when a watchdog reboots the host |
| Email – UPS on battery during a run | Off | Email when a run is postponed because of the UPS |
| Email – Send test (button) | | Sends a test email / notification |

### OS Updates

| Setting | Default | What it does |
|---|---|---|
| Schedule – Day of month | 26 | 1–28 so it exists every month |
| Schedule – Start time / Stop-by time | 01:00 / 03:00 | Nothing new starts after stop-by |
| Schedule – Retry nights | 1 | Following nights that continue an unfinished run |
| Update Core / Back up before Core / Update OS | On / On / On | |
| Minimum release age | 3 days | See [Release age](#release-age-and-catch-up) |
| Catch-up (× age) | 2 | 0 = never |
| **Schedule – Reset this month's run** (button) | | Forgets this month's run so the schedule fires again at the Day / Start time set now – e.g. after changing the time for a test. A start time that has already passed today isn't caught up; it waits for the next start. Does nothing while a run is going (press Stop first). History is kept. |

The Supervisor is never touched – it updates itself.

### Other Updates

| Setting | Default | What it does |
|---|---|---|
| Schedule – Day / Start / Stop-by / Retry nights | 26 / 02:00 / 06:00 / 1 | Night window |
| Add-ons – Update / Back up first / Minimum release age | On / On / 0 | |
| **Add-ons – Order** | 1 | Stage 1–10 for all add-ons (see *How updates run*) |
| Marketplace – Update / Minimum release age | On / 0 | Marketplace (HACS) items; they show as `marketplace` or `hacs` – both work. This integration itself is always skipped |
| **Marketplace – Order** | 1 | Stage 1–10 for all Marketplace items |
| **Integrations – *name*** (one per integration) | Night window | **Off** never updated · **Night window** only between start and stop-by (and retry nights) · **Any time** keeps going around the clock after stop-by |
| **Integrations – *name* age** (one per integration) | 0 days | Minimum release age for that integration |
| **Integrations – *name* order** (one per integration) | 1 | Stage 1–10. **Every integration in a lower order is finished before a higher order starts** (see below) |
| Any time – Keep going for | 5 days | How long *Any time* items keep going after the start; the rest waits for next month |
| Catch-up (× age) | 2 | 0 = never |
| **Schedule – Reset this month's run** (button) | | Same as on OS Updates |
| Timeout per item / Pause between items | 30 min / 30 s | |
| Reboot after add-ons / Marketplace | On | One host reboot after the last stage with add-ons / Marketplace items, before that stage's device firmware |

Integrations are found automatically from the update entities on the box. A new one gets its dropdown (Night window), age 0 and order 1 within the hour. To keep one device out, disable its update entity or add it to the **Exclude list**.

### Utilities

| Setting | Default |
|---|---|
| Reboot – Day of month / Time / Type / Skip if rebooted within | 13 / 02:00 / Reboot the host / 3 days |
| Watchdogs – Host reboot at most every | 12 h – one cooldown shared by all watchdogs |

**Next run** has a `note` attribute that says why the next run is when it is – e.g. *"This month's run is done (Dec 5, 18:20) – the schedule runs once a month. Next run Jan 5 at 18:20. Press Run now to install sooner."* Each schedule runs once a month; a retry night only continues a run that ended unfinished. To run again this month at a new time, set the time and press **Schedule – Reset this month's run**.

A Repair warns if the reboot falls within 24 hours of an update window (including retry nights and any-time days). While updates are installing, the reboot waits and retries every 15 minutes until 5:00am.

### Gear menu (Configure)

| Item | What it does |
|---|---|
| Exclude list | Update entities never installed by any run |
| Health check entities | Extra entities the health check watches (watchdog entities are always included) |
| UPS | Entity picker (any entity) + optional *Counts as on battery when the state is*. Built-in rules: NUT `OB…`, APC `ONBATT`, "On Battery" text, on-battery binary sensors (on), mains-power binary sensors (off) |
| Email | Send to, SMTP server, port, security, username, password, from, location name |
| Notify service | Optional `notify.*` service or notify entity that gets every alert too |
| Find watchdogs | Auto-detect watchdogs |
| Modules | OS Updates / Other Updates / Maintenance Reboot / Watchdogs on or off (off removes the device) |

---

## How updates run

**The two update devices never run at the same time.** If OS Updates is still going – or waiting to carry on after a Core restart / OS reboot – when Other Updates is due, Other waits (within its own window). Same night: OS first, then Other.

**A missed start time still runs.** If Home Assistant wasn't running at the start time (a restart, a reboot, a power cut), the run starts as soon as HA is back – as long as that night's window is still open. Retry nights only continue a run that ended unfinished.

**While a run waits after a restart**, its status says *Resuming at HH:MM (after restart)*.

### OS Updates
Core (backup first) → OS, one at a time. Core restarts Home Assistant; progress is saved first and the run continues 10 minutes after Home Assistant is back.

**OS: the new version only runs after a reboot.** The Supervisor may just *stage* it (`version_pending` in `ha os info`) without rebooting. The run waits 3 minutes for the Supervisor to reboot; if it doesn't, the run reboots the host itself – with the same checks as every reboot: never on UPS battery (it waits, until stop-by), never on top of another install (it waits up to *Timeout per item*), and never after **Stop**. If it can't reboot, the OS is recorded as **staged** (*starts at the next reboot*) and the next run checks it again. After the reboot the **running** OS version is checked: only then is the OS recorded as installed. If the box came back on the old version (HAOS fell back), it's recorded as failed and isn't tried again that month.

### Other Updates
**Stages by order number.** Add-ons, Marketplace items and every integration have an order (1–10, default 1). Order 1 runs first; order 2 only starts when **everything in order 1 is finished** – installed, failed, timed out, too new, excluded or off all count as finished. If the night ends, a stage carries on the next night (retry night / any-time days) and later stages wait for it.

Within a stage:
1. **Add-ons**, then **Marketplace items** – one at a time with nothing else running (night window). Add-ons are backed up first.
2. **One host reboot** – after the **last** stage that has add-ons or Marketplace items, if anything was installed. The run continues after startup.
3. **Integrations in lanes** (below).

With everything at 1 (the default): add-ons → Marketplace → reboot → all device firmware. A typical setup:

| Order | What |
|---|---|
| 1 | Add-ons · coordinators (SMLIGHT, ZBT-1 / ZBT-2, Yellow) · UniFi, Shelly, ESPHome… |
| 2 | Marketplace → **reboot** |
| 3 | Zigbee / Z-Wave OTAs (MQTT, ZHA, Z-Wave JS) – the slow ones |

Within one stage, integration items go in **lanes**:

| Lane | Made of |
|---|---|
| One per **Zigbee2MQTT bridge** | All Z2M instances share the one MQTT integration (one dropdown), but each bridge is its own lane |
| One per **ZHA coordinator** | Its own integration entry |
| One per **Z-Wave JS controller** | Its own integration entry |
| **Everything else** | UniFi, Shelly, ESPHome, WLED, SMLIGHT, ZBT-1, Plex… |

Each lane installs **one item at a time**; lanes run **in parallel**. Example: a box with two Z2M bridges and a ZHA stick does up to three OTAs at once, one per network, plus one "everything else" item.

- *Night window* items stop at stop-by and continue on retry nights.
- *Any time* items keep going around the clock for up to *Any time – Keep going for* days.
- No reboot after firmware – devices restart themselves.
- SMLIGHT / ZBT-1 coordinator firmware is a normal integration in the "everything else" lane. Give coordinators a lower order than MQTT / ZHA so no OTA is running while a coordinator flashes. While coordinator firmware installs, **all watchdogs hold off**.

### Rules for every item
- **Never started on top of another install** – including the item itself, if an earlier attempt timed out but is still running on the device. If it's still busy after the timeout, the run ends as unfinished and continues next time. An item that timed out but finishes later is recorded as installed.
- **Refresh before calling it failed** – if an install finishes but the entity still shows an update waiting, the entity is asked to refresh and re-checked for up to 5 minutes (some integrations, e.g. SMLIGHT, report the new version slowly).
- **Checked again right before every install** – Stop, a halted run, UPS on battery, the exclude list, the integration's setting and the night window – because waiting for a busy device can take up to the item timeout.
- A health check runs after every item, **including failed and timed-out ones** (a coordinator that failed to flash can leave its network down – the run stops instead of going on to the next order).
- The add-on / Marketplace reboot checks Stop and the UPS again right before rebooting.
- **Waiting is explained** – if an item waits more than a minute for another install, the logbook says *waiting for X to finish before starting Y* and the status shows it.

**Progress** – one notification per device, one line per lane; a finished lane shows *✓ done – 3 installed, 1 failed*.

**Preview** – `sensor.ha_auto_maintenance_os_pending` / `…_other_pending` count what the next run will install; the `preview` attribute shows every pending update with its plan, lane and order. Both follow the update entities live (e.g. MQTT devices that load late after a reboot).
**History** – `sensor.ha_auto_maintenance_os_status` / `…_other_status` keep the last 12 runs in `history`.
**Run now** ignores the schedule and stop-by; everything else applies. **Stop** (and a failed health check or UPS on battery) lets **every lane finish the item it's on**, then stops – nothing is cut off mid-install.

---

## Release age and catch-up

- **Per version, per integration** – the first time a version is seen waiting on any device of an integration, that date is stored. Every device waiting on the same version shares it, so a device added later doesn't restart the clock. (Core, OS, add-ons and HACS items: per entity.) Survives restarts.
- **Catch-up** – if an item has been waiting continuously for *Catch-up × its age* (default 2×), the next run installs the newest version even if it's too new, so a vendor that releases faster than your age setting can't block it forever. 0 = never.

| Age | Catch-up after (2×) |
|---|---|
| 0 days | not needed |
| 15 days | 30 days |
| 30 days | 60 days |

The preview shows "waiting – too new (installs from Feb 18)" and history marks "(catch-up)".

---

## Health checks

| When | If something stays down |
|---|---|
| **Before starting** | Nothing is installed; postponed to the next night; Repair |
| **After each update** (installed, failed or timed out) | All lanes finish the item they're on, nothing more is installed, no reboot; Repair |
| **After a restart** (Core / OS / add-on and Marketplace reboot) | Same as above |

Each check looks at every watchdog's watched entity (with that watchdog's "down" states) and the extra **Health check entities** (not `unavailable` / `unknown`), allowing **Runs – Health wait time** to recover.

---

## Email and notify alerts

1. **Configure → Email**: *Send to* (comma-separated), SMTP server, port, security, username, password (blank keeps the saved one), from, **location name** (subject prefix, defaults to this HA's name). Gmail / Microsoft 365 work with an app password.
2. Optional: **Configure → Notify service** – e.g. `notify.pushover`, a notify entity, a mobile app.
3. **HA Auto Maintenance → Email – Send test**.

Subjects look like `[Smith Residence] Other Updates: Stopped: health check failed after Kitchen…`.

| Sent when | Setting |
|---|---|
| A run ended with a problem (failed / timed-out item, stopped, postponed, health check, too many interruptions) | Email – Problems, or Email – Run summary not Off |
| Every run | Email – Run summary = Every run |
| A watchdog gave up | Email – Problems |
| A watchdog rebooted the host (sent before the reboot) | Email – Watchdog host reboot |
| A run was postponed because of the UPS | Email – UPS on battery during a run |

If sending fails, the *alerts are not being sent* Repair appears. If the integration itself fails to load it can't send anything – the self-update automation's load check covers that with an on-box notification.

---

## Watchdogs

A watchdog watches one entity and restarts one add-on when that entity stays down.

### Adding
- **Configure → Find watchdogs** lists every Zigbee2MQTT bridge connection sensor (paired with the most likely Z2M add-on – unsure matches start unticked with ⚠) and enabled add-on *running* sensors for Mosquitto / Z-Wave JS / Zigbee / Matter. A sensor with **no add-on found** can't be created there (you get a message naming it) – use **Add watchdog** and pick the add-on.
- **Add watchdog** on the integration page: name, entity, *down* states, add-on, timings.
- Timings are on the watchdog's device page; **Reconfigure** changes name / entity / down states / add-on.

### Rules
- Only restarts its own add-on; nothing in the first 10 minutes after HA starts.
- **Holds off** while Core / OS / an add-on / a Marketplace item is installing (they restart what's being watched), while **coordinator firmware** is installing (SMLIGHT, ZBT-1 / ZBT-2, Yellow – all watchdogs, since HA can't tell which bridge a coordinator serves), and while an **OTA is running on its own network** (same Z2M bridge, ZHA or Z-Wave entry). Watchdogs for other networks keep working. If "in progress" sticks longer than *Timeout per item*, the OTA is treated as dead and the watchdog acts.
- Host reboot only if *Reboot host if restarts keep failing* is on, after the restart limit, once per *Watchdogs – Host reboot at most every* across all watchdogs, never while installing or on UPS battery.

### Seeing what's happening
- **Watchdogs** sensor on the main device; **Status** shows *Watchdog: name down*.
- Live notification per watchdog (down → restarting → back online / gave up).
- The watchdog's device: status, last restart, restarts today; and the Logbook.

---

## Entities

| Entity | Notes |
|---|---|
| `sensor.ha_auto_maintenance_status` | OK / Watchdog: … down / Updating / Attention needed / Integration update available. Attributes: version, integration update entity, Repairs, email status, modules |
| `binary_sensor.ha_auto_maintenance_updating` | On while anything installs or a run is active |
| `binary_sensor.ha_auto_maintenance_on_battery` | From the UPS picked in the gear |
| `sensor.ha_auto_maintenance_watchdogs` | All OK / name: status / N down |
| `switch.ha_auto_maintenance_os_auto_update` / `…_other_auto_update` | Pause / resume each schedule |
| `sensor.ha_auto_maintenance_os_status` / `…_other_status` | Idle / Installing / Waiting… / Finished / Stopped / Unfinished. Attributes: `now` (per lane), last run, `history` |
| `sensor.ha_auto_maintenance_os_next_run` / `…_other_next_run` | Next start; attribute `note` explains it |
| `sensor.ha_auto_maintenance_os_pending` / `…_other_pending` | Will install; attribute `preview` |
| `button.ha_auto_maintenance_os_run_now` / `…_other_run_now`, `…_os_stop` / `…_other_stop` | |
| `button.ha_auto_maintenance_os_reset_run` / `…_other_reset_run` | Schedule – Reset this month's run |
| `select.ha_auto_maintenance_other_integration_<domain>` | Off / Night window / Any time |
| `number.ha_auto_maintenance_other_integration_<domain>_age` | Days |
| `number.ha_auto_maintenance_other_integration_<domain>_order` | 1–10 |
| `number.ha_auto_maintenance_other_addon_order` / `…_other_marketplace_order` | 1–10 |
| `switch.ha_auto_maintenance_other_marketplace`, `number.…_other_marketplace_age` | Marketplace update on/off, age |
| `switch.ha_auto_maintenance_maintenance_reboot`, `sensor.ha_auto_maintenance_next_reboot` / `last_reboot`, `button.ha_auto_maintenance_reboot_now` | Utilities |
| `switch.ha_auto_maintenance_watchdog_<name>` + its sensors and timings | Per watchdog |

## Actions

| Action | Fields | What it does |
|---|---|---|
| `ha_auto_maintenance.run_updates` | `include`: all / system (OS Updates) / apps (Other Updates) | Runs now (all = OS first, then Other) |
| `ha_auto_maintenance.stop_updates` | | Finishes the current item(s), then stops both |
| `ha_auto_maintenance.reboot` | `type`: host / ha, `force` | Reboots now (waits for installs unless forced) |
| `ha_auto_maintenance.progress` | `id`, `title`, `message`, `step`, `total`, `done` | In-place progress notification for your own scripts |

```yaml
- alias: Show progress
  action: ha_auto_maintenance.progress
  data:
    id: inovelli_setup
    title: Inovelli setup
    message: "Configuring {{ light_name }}"
    step: "{{ repeat.index }}"
    total: "{{ lights | count }}"
```

## Repairs

| Repair | When | Clears |
|---|---|---|
| Old PlotAV automations are also running | `plotav_update_*` / `plotav_utility_*` automations are on (self-update excluded) | When they're off |
| Home Assistant Core update failed | Core (or its backup) failed | After Core updates |
| *Item* keeps failing to update | 3 months in a row | After it installs |
| Watchdog *name* gave up | Restart limit reached | When the entity recovers |
| HA Auto Maintenance update not installed | A new version waited 3+ days in the Marketplace | After it's installed |
| Automatic backups aren't set up | Home Assistant's automatic backups are off / never set up (read only – nothing is changed; updates still run) | Within an hour of setting them up (link in the Repair) |
| Host reboot not available | Host reboot asked for on a non-HAOS box | Change the type |
| Update run health check failed | Before starting / after an update / after a restart | After the next check passes |
| Maintenance reboot is close to update night | Within 24 h of an update window | When moved |
| Alerts are not being sent | Email / notify failed | After the next alert is sent |

---

## Moving from 0.2.0b3 or earlier

**HACS is called the Marketplace** (as in Home Assistant). Updating moves the settings automatically, keeping their values: `switch.…_other_hacs` → `switch.…_other_marketplace`, `number.…_other_hacs_age` → `number.…_other_marketplace_age`. The old entities are removed – update dashboard cards that used them.

## Installing on a client

A checklist for a production box (only full releases – leave the repository's **Pre-release** switch **off**):

1. **Install** (see [Installation](#installation)) and restart Home Assistant.
2. **Old YAML**: if the box had the PlotAV YAML automations, the *Old PlotAV automations are also running* Repair lists them – turn those off. **Keep PlotAV Update Self Update (v1.3+)**: it installs new full releases of this integration at 12:15am.
3. **Email** (gear → Email): your alerts mail account, a **new app password named after this client**, **Location name = the client's name** (it starts every subject). Press **Email – Send test**.
4. **Watchdogs** (gear → Find watchdogs): tick each Zigbee2MQTT bridge with its add-on. Add Mosquitto / Z-Wave JS if the box has them.
5. **UPS** (gear → UPS), if the client has one on this box.
6. **Automatic backups**: set them up in Settings → System → Backups (otherwise a Repair reminds you).
7. **Other Updates → Integrations**: check each integration's dropdown and order; disable or exclude anything that must not update.
8. **Schedule**: check the day and times on OS Updates, Other Updates and Utilities (defaults: 26th, OS 1–3am, Other 2–6am, reboot on the 13th at 2am).
9. After the first run: check the summary email / status history, and keep a **Download diagnostics** file if anything looks off.

## Moving from 0.1.x

Updating from 0.1.0b1–b6 moves everything automatically:

- The *Updates* device is replaced by **OS Updates** and **Other Updates**. The schedule is copied to both: OS keeps your start time with stop-by 2 hours later; Other starts 1 hour after it and keeps your stop-by.
- Core / OS / backup / system age → OS Updates. Add-ons / HACS (now Marketplace) / timeout / pause / reboot / add-on backup → Other Updates. Apps age → add-ons and Marketplace age. Firmware on/off and firmware age → every integration's dropdown (on = Night window) and age.
- Health check, wait time and resume attempts move to the main device. Exclude list, health entities and UPS stay in the gear.
- Run history is kept (on Other Updates). A run that was in progress when you updated is marked unfinished and continues on the next run.
- **Entity IDs change** (e.g. `switch.ha_auto_maintenance_auto_update` → `…_os_auto_update` / `…_other_auto_update`). Old entities and the old device are removed. Update dashboard cards that used them. The self-update automation is unaffected.

## Moving from the PlotAV YAML automations

The integration and the old `plotav_*` automations can be installed side by side (handy on a test box), but **only one should be active**.

1. Install and set up the integration.
2. Run **Find watchdogs** to replace *PlotAV Utility Z2M Auto Recover*.
3. The **Old PlotAV automations are also running** Repair lists what's still on – turn those off, delete them once you're happy.
4. Keep **PlotAV Update Self Update** (next section). Scripts and helpers from the YAML version aren't used.

## Keeping this integration updated

The integration never updates itself during a run. The YAML automation **PlotAV Update Self Update** (installed by the PlotAV Python installer, v1.3+) checks the Marketplace (HACS) nightly at 12:15am, takes a partial backup, installs a new version and restarts Home Assistant. It waits while anything is updating (`binary_sensor.ha_auto_maintenance_updating` – note this stays on while *Any time* firmware is still going) or the house is on UPS battery, and after every start it checks the integration loaded.

It uses `update.ha_auto_maintenance`, or the entity shown in the `integration_update_entity` attribute of `sensor.ha_auto_maintenance_status`.

## Testing new versions (pre-releases)

1. New versions are published as GitHub **pre-releases** first (e.g. `0.2.0b1`).
2. On the **test box only**: Marketplace (HACS) → HA Auto Maintenance → turn on its **Pre-release** switch.
3. Test at least one update night and one forced watchdog failure.
4. Publish the full release; clients install it the next night.

## Troubleshooting

- **Diagnostics**: *Settings → Devices & services → HA Auto Maintenance → ⋮ → Download diagnostics* gives one file with run state and history, preview, every integration's mode / age / order / lane, release-age clocks, watchdogs, UPS and email status, and open Repairs. Passwords, the SMTP login and server, email addresses and the location name are removed. Attach it when reporting a problem.
- **Logbook**: filter by *HA Auto Maintenance*.
- **Last run / lanes**: attributes of `sensor.ha_auto_maintenance_other_status` (`now`, `last_run_items`, `history`).
- **Debug logs**:
  ```yaml
  logger:
    logs:
      custom_components.ha_auto_maintenance: debug
  ```
- **A run seems stuck**: press **Stop** on that device. "Updating" is always worked out live.
- **No emails**: check the *alerts are not being sent* Repair and the `last_email_error` attribute of the status sensor; use **Email – Send test**.

## Changelog

See [CHANGELOG.md](CHANGELOG.md).
