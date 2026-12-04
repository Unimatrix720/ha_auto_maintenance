# HA Auto Maintenance 0.2.0b1 — Plan

**Status:** Plan for review – **not built**. Builds on 0.1.0b6.
**Version:** 0.2.0b1 (first pre-release of the 0.2 line). Self-update automation stays v1.3 unless noted.

---

## 1. What changes, in one view

| Area | 0.1.0b6 | 0.2.0b1 |
|---|---|---|
| Update devices | One: *Updates* | Two: **OS Updates** and **Other Updates**, each with its own schedule |
| Which updates | Core / OS / Add-ons / HACS / "Firmware" (everything else) switches | Core / OS / Add-ons / HACS + **one dropdown per integration** (Off / Night window / Any time) |
| Release age | System / Apps / Firmware | OS: one age · Other: add-ons, HACS and **one per integration**; counted **per version** |
| Too-new forever | Waits | **Catch-up at 2× age** (0 = never) |
| Order / speed | Strictly one at a time | Phase 1 one at a time · Phase 2 **one lane per Zigbee / Z-Wave network in parallel** |
| Hours | Start → stop-by, retry nights | Night window as before · **Any time** items keep going up to **5 days** |
| Watchdogs during updates | Hold off for any install | Hold off only for Core / OS / add-on installs and **OTAs on their own network** |
| Failure check | Pending after install = failed | **Refresh the entity and re-check** before calling it failed |
| Alerts | On-box notifications | + **Email** (built-in SMTP) and/or **any notify service** |

---

## 2. Devices and where everything lives

### HA Auto Maintenance (main) — shared
| Card | Entity | Type / default |
|---|---|---|
| Sensors | `sensor.ha_auto_maintenance_status` | OK / Watchdog: … down / Updating / Attention needed / Integration update available |
| | `binary_sensor.ha_auto_maintenance_updating` | On while anything installs (live) |
| | `binary_sensor.ha_auto_maintenance_on_battery` | From the UPS picked in the gear |
| | `sensor.ha_auto_maintenance_watchdogs` | All OK / name: status / N down |
| Configuration | Runs – Health check after each update | switch, on |
| | Runs – Health wait time | number, 5 min |
| | Runs – Maximum resume attempts | number, 3 |
| | Notifications – Progress | switch, on |
| | Notifications – Keep summary | switch, on |
| | Notifications – Watchdogs | switch, on |
| | Email – Problems | switch, on |
| | Email – Run summary | select: Off / **Problems only** / Every run |
| | Email – Watchdog host reboot | switch, on |
| | Email – UPS on battery during a run | switch, off |
| Controls | Send test email | button |

### HA Auto Maintenance – OS Updates
| Card | Entity (`ha_auto_maintenance_os_…`) | Default |
|---|---|---|
| Controls | `switch…_os_auto_update`, `button…_os_run_now`, `button…_os_stop` | on |
| Sensors | `sensor…_os_status` (+ `history`, last 12), `sensor…_os_next_run`, `sensor…_os_pending` (+ `preview`) | |
| Configuration | Schedule – Day of month | 26 |
| | Schedule – Start time / Stop-by time | 01:00 / 03:00 |
| | Schedule – Retry nights | 1 |
| | Update Core · Back up before Core · Update OS | on · on · on |
| | Minimum release age | 3 days |
| | Catch-up (× age) | 2 (0 = never) |

No end reboot – Core and OS restart by themselves. Supervisor is never touched.

### HA Auto Maintenance – Other Updates
| Card | Entity (`ha_auto_maintenance_other_…`) | Default |
|---|---|---|
| Controls | `switch…_other_auto_update`, `button…_other_run_now`, `button…_other_stop` | on |
| Sensors | `sensor…_other_status` (+ `history`), `sensor…_other_next_run`, `sensor…_other_pending` (+ `preview`, per lane) | |
| Configuration | Schedule – Day of month | 26 |
| | Schedule – Start time / Stop-by time | 02:00 / 06:00 |
| | Schedule – Retry nights | 1 |
| | Add-ons – Update · Back up first · Minimum release age | on · on · 0 |
| | HACS – Update · Minimum release age | on · 0 |
| | **Integrations – *name*** (one per integration found) | select: Off / **Night window** / Any time |
| | **Integrations – *name* age** (one per integration found) | number, 0 days |
| | Any time – Keep going for | 5 days |
| | Catch-up (× age) | 2 (0 = never) |
| | Timeout per item · Pause between items | 30 min · 30 s |
| | Reboot at end (if add-ons / HACS installed) | on |

**Integrations found automatically**: one dropdown + one age per integration that has update entities on that box (e.g. ESPHome, MQTT, Shelly, SMLIGHT, UniFi, WLED, Z-Wave JS, ZHA, Plex, Home Assistant Connect ZBT-1). The hourly check adds new ones (Night window) – the entry reloads once to create them. An integration that disappears keeps its setting (hidden) in case it comes back.

### Watchdog devices — unchanged from 0.1.0b6.

### Gear (Configure)
| Item | Contents |
|---|---|
| Exclude list | Entities never updated (unchanged) |
| Health check entities | Unchanged |
| UPS | Entity picker + on-battery states (unchanged) |
| **Email** | To address(es) · SMTP server · port · security (STARTTLS / SSL / none) · username · password · from address · **location name** used in subjects (default: HA location name) |
| **Notify service** | Optional `notify.*` service / notify entity – receives the same messages as email |
| Find watchdogs · Modules | Unchanged (Modules: OS Updates / Other Updates / Maintenance Reboot / Watchdogs) |

---

## 3. Release age (per version) and catch-up

- **Clock per version, per integration:** the first time a version is seen waiting on any entity of an integration, that date is stored for *(integration, version)*. Every entity waiting on the same version shares it, so a device added later doesn't restart the clock. Survives restarts. Core and OS use their own entity as before.
- **Waiting clock per item:** separately, the first time an item has *any* update waiting is stored. It resets only when the item is up to date again.
- **Catch-up:** if an item has been waiting continuously for **catch-up × its age** (default 2×; 0 = never), the next run installs the newest version even if it's too new. Shown in preview ("waiting – too new, catch-up on Feb 18") and history ("installed by catch-up").
- Age 0 = no waiting and no catch-up needed.

---

## 4. How a run works

### Rules between the two devices
- Never at the same time. If OS Updates is running when Other Updates is due, Other waits (inside its own window).
- Same night: OS first, then Other. Other's end reboot covers everything.
- UPS on battery pauses / postpones both. Health check before starting, after each item, after restarts and after the final reboot – both devices.

### OS Updates run
Core (backup first) → OS, one at a time, release age + catch-up, resume after restarts, health checks. As 0.1.0b6, minus add-ons / HACS / firmware.

### Other Updates run
**Phase 1 – one at a time, nothing else running, night window only**
1. Add-ons (backup first), then HACS items.
2. Reboot the host if anything in phase 1 needs it (after a busy / battery check), then resume after startup.

**Phase 2 – lanes, in parallel**
- **One lane per network**:
  - each **Zigbee2MQTT bridge** (devices are linked to their bridge device; all Z2M instances share the one MQTT integration, so one dropdown covers them, but each bridge is its own lane)
  - each **ZHA** coordinator (its own integration entry)
  - each **Z-Wave JS** controller (its own integration entry)
- **One lane for everything else** (UniFi, Shelly, ESPHome, WLED, SMLIGHT, ZBT-1, Plex…).
- Each lane: **one item at a time**, never starting an item already installing, health check after each item (any failure stops all lanes), UPS pauses all lanes.
- **Night window** items stop at stop-by and continue on retry nights.
- **Any time** items keep going around the clock for up to *Any time – Keep going for* (5 days from the start), then wait for next month.
- No reboot after firmware – devices restart themselves.
- SMLIGHT / ZBT-1 coordinator firmware is a regular integration in the "everything else" lane (decided Dec 4). Known side effect: it can run while its own Zigbee lane is mid-OTA; that OTA fails and is retried. A dedicated coordinator phase can be added later.

### Refresh before calling it failed (new)
After an install, if the update entity still shows an update waiting:
1. Ask the entity to refresh (`homeassistant.update_entity`).
2. Re-check every 30 s for up to **5 minutes**.
3. Only then mark it failed. If it reports the new version later in the run, it's recorded as installed.

### Progress notification
One per device. Other Updates shows one line per active lane, e.g.
*Pool House Zigbee: Barn office (12/40) · Barn Zigbee: Stables (3/9) · ZHA: Kitchen (20/78) · Other: Living Room Lamp 1 (1/6)*.

---

## 5. Watchdogs during updates

A watchdog holds off while:
- Core, OS or an add-on is installing, or Home Assistant is restarting (all watchdogs), or
- an OTA is in progress **on its own network** – matched by the bridge device (Z2M) or integration entry (ZHA / Z-Wave JS) of the entity it watches.

Limit: if its network still shows "in progress" for longer than *Timeout per item*, the OTA is treated as dead and the watchdog acts.

---

## 6. Email and notify

- **Built-in email** (gear → Email): sent from the client's box straight to the configured SMTP server. Nothing about your server is in the public code.
- **Notify service** (gear → Notify service): optional, same messages.
- **Subject:** `[Location name] What happened` e.g. `[Smith Residence] Other Updates stopped – Pool House Zigbee down`.
- **Sent for** (each controlled by the main-device settings):
  - Problems: health check failed, Core update failed, item keeps failing, watchdog gave up, run stopped by an error / too many interruptions
  - Watchdog rebooted the host
  - Run summary: Off / Problems only (failed, timed out, waiting on catch-up) / Every run
  - Optional: UPS on battery during a run
- **Send test email** button; failures to send go to the log and a Repair ("Email not sending").
- If the integration itself fails to load it can't send – the self-update automation's load check can, through the notify service only (possible v1.4 later).

---

## 7. Moving from 0.1.0b6

- Settings copied: Core / OS / backup / system age → OS Updates; add-ons / HACS / timeout / pause / reboot / add-on backup → Other Updates; schedule copied to **both** (OS gets start time + 2 h stop-by default if unchanged); apps age → add-ons and HACS age; firmware age → every integration age; firmware on/off → every integration dropdown (on = Night window).
- Health / resume / notifications move to the main device (same values).
- Old *Updates* device and its entities removed; run history kept (shown on Other Updates).
- Entity IDs change (`…_auto_update` → `…_os_auto_update` / `…_other_auto_update`, etc.). The self-update automation is unaffected (it uses `binary_sensor.ha_auto_maintenance_updating` and `binary_sensor.ha_auto_maintenance_on_battery`). Dashboard cards on the old entities need updating – listed in the changelog.

---

## 8. Tests to add
- Two devices: separate schedules, never concurrent, OS-then-Other on the same night.
- Integration dropdowns created per integration found; new integration added on the hourly check; Off / Night / Any time respected.
- Per-version age shared across entities; catch-up at 2×; 0 = never.
- Lanes: one at a time per Z2M bridge / ZHA entry / Z-Wave entry; lanes in parallel; health failure stops all lanes; UPS pauses all lanes; Any time continues past stop-by and stops after 5 days.
- Phase 1 before phase 2; reboot between.
- Watchdog holds off only for its own network; timeout limit.
- Refresh-before-failed.
- Email: SMTP send (mocked), notify service, test button, subject with location name, summary modes.
- Migration from 0.1.0b6 options and entity cleanup.

---

## 9. Open for later (not in 0.2.0b1)
- Coordinator firmware phase (SLZB / ZBT / Z-Wave controller first, nothing else running).
- Week-based schedule ("second Tuesday").
- Python installer: "switch this client to HACS" option.
- Watchdog dependencies (e.g. Z2M depends on Mosquitto).
- Self-update automation v1.4: load-failure alert through the notify service.
- Screenshots in the README.
