# HA Auto Maintenance — Design

**Status:** Approved Dec 3 2026 · current build **0.2.0** (first full release, for select client boxes)
**Repo:** `Unimatrix720/ha_auto_maintenance` (private while building; switched to public before adding to HACS)
**Domain:** `ha_auto_maintenance`

---

## 1. Purpose

This is a single HACS custom integration that replaces the PlotAV update and utility YAML (automations, scripts, helpers) on client boxes. Everything is set up in the UI, with nothing in configuration.yaml.

**Goals**
- Monthly automatic updates for Core, OS, add-ons, HACS and device firmware, with one reboot at the end.
- A monthly maintenance reboot.
- Watchdogs that restart a failed add-on (as many as needed, e.g. one per Zigbee coordinator).
- A built-in progress tracker, with every action written to the logbook.
- Behaviour that is always worked out live, so no "updates running" flag can get stuck again.

**Non-goals**
- No calls home, telemetry or external services. The only network traffic is HACS checking GitHub, which HACS already does.
- No Supervisor updates (it updates itself).
- No disk-space check (client boxes have 128 GB+ drives).
- No configuration.yaml or packages.
- No client push notifications. Progress appears only as a persistent notification on the box.

---

## 2. Naming

All entities use the `ha_auto_maintenance_` prefix. This keeps them separate from the `plotav_update_*` / `plotav_utility_*` items installed by the Python installer, so it's always clear what came from HACS and what came from the local script, and both can run side by side on the test box. (Section 10 covers how to stop them both acting at once.)

| Device (groups the entities) | Contents |
|---|---|
| **HA Auto Maintenance** | Status, "Updating" sensor |
| **HA Auto Maintenance – Updates** | Auto Update module |
| **HA Auto Maintenance – Utilities** | Maintenance reboot |
| **HA Auto Maintenance – Watchdog: <name>** | One device per watchdog (e.g. "Watchdog: Shop") |

Integration categories and labels are left alone. Clients can still organise items themselves.

**Icon:** an original design (house with a gear, circled by update arrows, teal tile), shipped in `custom_components/ha_auto_maintenance/brand/`. It shows on HA 2026.3+. Custom integrations may not use Home Assistant's own logo.

---

## 3. Structure

There is one config entry (single instance per box), with modules switched on or off in Options.

```
custom_components/ha_auto_maintenance/
  __init__.py        setup, platforms, debounced reload on option/watchdog changes
  manifest.json      version 0.1.0b1, after_dependencies: hassio, hacs, update
  config_flow.py     one-click setup + options menu + watchdog subentries
  const.py
  manager.py         runtime object: storage, live "busy" check, hourly checks,
                     old-YAML + self-update Repairs, watchdog auto-detect
  tracker.py         progress notification + logbook helpers
  updates.py         Auto Update engine (schedule, run, resume, stop-by)
  maintenance.py     maintenance reboot
  watchdog.py        watchdog engine
  supervisor.py      safe wrapper around the hassio integration
  services.py        actions
  entity.py          shared entity base + devices
  switch.py sensor.py button.py binary_sensor.py
  services.yaml  strings.json  translations/en.json  brand/
hacs.json  README.md  CHANGELOG.md  docs/  tests/
```

**Shared state.** "Is anything installing right now?" is calculated every time from live sources: our own install call, and the `in_progress` attribute on every update entity. It is never stored as a flag. Watchdogs and the maintenance reboot use this same check to hold off.

**Persistent run state.** An update run saves its progress (current item, results, attempts) to `.storage/ha_auto_maintenance`, flushed to disk before Core/OS installs and the final reboot. Ten minutes after HA restarts, the integration reads that file and carries on. This replaces the YAML "resume" counter and the running flag.

---

## 4. Core (always on)

| Feature | Detail |
|---|---|
| **Progress tracker** | A single persistent notification per run, updated in place: progress bar, current item, and a summary at the end. Also available to your own scripts through the `ha_auto_maintenance.progress` action. |
| **Logbook** | Every start, install, skip, restart, reboot and error is written to the logbook against the relevant entity. |
| **Self-check** | Hourly, finds this integration's HACS update entity. If an update is waiting, it shows on `sensor.ha_auto_maintenance_status`, and a Repair is raised once it has waited 3 days. Installing it remains the job of the YAML self-update automation (section 10). The run never updates this integration itself. |
| **Old-YAML detection** | Hourly: if `plotav_update_*` / `plotav_utility_*` automations are on (excluding the self-update automation), it raises a Repair listing them. Both keep running until you turn them off. |

**Core options:** show progress notifications (default on), keep the summary notification after a run (default on).

---

## 5. Auto Update module

### Settings (Updates device → Configuration; names start with the section)

| Section | Option | Default |
|---|---|---|
| **Schedule** | Day of month (1–28) | 26 |
| | Start time | 01:00 |
| | Stop-by time (nothing new starts after this) | 06:00 |
| | Retry nights | 1 |
| **System** | Update Core | On |
| | Back up before Core update | On |
| | Update OS | On |
| | Minimum release age, Core/OS (days) | **3** |
| **Apps** | Update add-ons | On |
| | Update HACS items | On |
| | Update device firmware (Z2M / ZHA / ESPHome / others with an update entity) | **On** |
| | Minimum release age, apps (days) | **0** |
| | Exclude list (choose update entities from a list) | none |
| | Timeout per item (minutes) | 30 |
| | Pause between items (seconds) | 30 |
| | Wait for installs already running (e.g. a Zigbee OTA) | On |
| **Finish and recovery** | Reboot the host at the end if anything was installed (HA restart on non-HAOS) | On |
| | Maximum resume attempts after an interruption | 3 |

The schedule on/off is `switch.ha_auto_maintenance_auto_update`.

**Minimum release age.** The integration records the date it first sees each new version (in `.storage`) and won't install it until it has been waiting that many days. This works without any outside service.

### Order of a run
1. **Core:** backup, install. HA restarts; the run continues 10 minutes after startup.
2. **OS:** install. The host reboots; the run continues after startup.
3. **Add-ons → HACS → firmware:** one at a time, with the pause between each. Each item is marked installed, failed (retried once), timed out, waiting (too new), excluded or not installable.
4. **Finish:** one host reboot if an add-on, HACS item or firmware was installed since the last restart, then a final summary notification and logbook entry.

If the run reaches stop-by or the resume limit, it stops cleanly, writes a summary of what's left, and continues on the retry night(s). **Run updates now** ignores the schedule and stop-by.

### Entities
| Entity | What it does |
|---|---|
| `switch.ha_auto_maintenance_auto_update` | Turns the monthly schedule on or off |
| `sensor.ha_auto_maintenance_update_status` | Idle / Installing <item> / Rebooting / Finished / Stopped / Unfinished, with the last run's results as attributes |
| `sensor.ha_auto_maintenance_next_update` | Timestamp of the next scheduled run |
| `sensor.ha_auto_maintenance_pending_updates` | Count, with the list as an attribute (minus exclusions) |
| `binary_sensor.ha_auto_maintenance_updating` | On while anything is actually installing (live) |
| `button.ha_auto_maintenance_run_updates_now` | Runs now |
| `button.ha_auto_maintenance_stop_updates` | Finishes the current item, then stops |

---

## 6. Utilities — Maintenance reboot

| Option | Default |
|---|---|
| Day of month (1–28) | 13 |
| Time | 02:00 |
| Type: host reboot / HA restart | Host reboot |
| Skip if the host rebooted in the last X days | 3 |
| Hold off while updates are installing (always on; retries every 15 minutes until 05:00) | — |

These are settings on the Utilities device. A reboot within 24 hours of the update window (including retry nights) raises a Repair until the days are further apart. The on/off is `switch.ha_auto_maintenance_maintenance_reboot`.

**Entities:** `switch.ha_auto_maintenance_maintenance_reboot`, `sensor.ha_auto_maintenance_next_reboot`, `sensor.ha_auto_maintenance_last_reboot`, `button.ha_auto_maintenance_reboot_now` (runs the same checks first).

---

## 7. Utilities — Watchdogs

Each watchdog is its own **config subentry**. On the integration page you get an **"Add watchdog"** button, and each watchdog has its own Reconfigure and Delete. You can have as many as you need (e.g. Main House, Shop, Barn coordinators).

### Adding a watchdog (all choices from dropdowns)
| Field | Default |
|---|---|
| Name | e.g. "Shop" |
| Watch (binary sensor / sensor / switch) | e.g. that Z2M instance's bridge connection state |
| Counts as down when | off, unavailable, offline (editable list, custom values allowed) |
| Restart | Picked from the add-ons actually installed (read live from the Supervisor) |
| Down for (minutes) before restarting | 5 |
| Cooldown after a restart (minutes) | 10 |
| Maximum restarts per hour | 3 |
| If restarts keep failing: reboot the host (once per X hours) | Off / 12 |

**Auto-detect** (Configure → Find watchdogs) lists every Z2M bridge connection state sensor, paired with the best-matching Z2M add-on by name, plus enabled add-on "running" sensors for Mosquitto / Z-Wave JS / Zigbee / Matter add-ons. Tick the ones you want and a watchdog is created for each.

**Rules:** a watchdog only restarts its own add-on. It holds off while anything is installing (the live check), never acts in the first 10 minutes after HA starts, raises a Repair when it hits the restart limit, and clears that Repair when the entity recovers.

**Entities per watchdog:** `switch.ha_auto_maintenance_watchdog_<name>`, `sensor.ha_auto_maintenance_watchdog_<name>_status` (OK / Down / Waiting / Restarting / Cooling down / Gave up / Off), `sensor.ha_auto_maintenance_watchdog_<name>_last_restart`, `sensor.ha_auto_maintenance_watchdog_<name>_restarts_today`.

---

## 8. Where settings live (0.1.0b2)

Settings are **configuration entities** on the device they belong to (the device page's Configuration card). They save and apply immediately, with no reload and without interrupting a running update. Names start with their section so each section stays together in HA's alphabetical list.

| Device | Settings |
|---|---|
| HA Auto Maintenance – Updates | Schedule – Day of month / Start time / Stop-by time / Retry nights · System – Update Core / Back up before Core / Update OS / Minimum release age · Apps – Update add-ons / Update HACS / Update firmware / Minimum release age / Firmware minimum release age / Back up add-ons first / Timeout per item / Pause between items · Finish – Reboot at end / Maximum resume attempts · Health – Check after each update / Wait time |
| HA Auto Maintenance – Utilities | Reboot – Day of month / Time / Type / Skip if rebooted within · Watchdogs – Host reboot at most every |
| HA Auto Maintenance | Notifications – Progress / Keep summary / Watchdogs (UPS is in the gear; On UPS battery sensor stays here) |
| Watchdog: <name> | Down for before restart · Cooldown after restart · Maximum restarts per hour · Reboot host if restarts keep failing |

The gear (Configure) keeps what can't be a device setting:

```
HA Auto Maintenance → Configure
├── Exclude list       update entities never installed by the run
├── Health check entities  extra entities for the health checks
├── UPS                entity picker (any entity) + optional on-battery states
├── Find watchdogs     (auto-detect)
└── Modules            turn Auto Update / Maintenance Reboot / Watchdogs on or off (reloads)
Watchdogs: "Add watchdog" button on the integration page (subentries).
Reconfigure = name, watched entity, down states, add-on.
```

---

## 9. Actions and Repairs

**Actions**
| Action | Fields |
|---|---|
| `ha_auto_maintenance.run_updates` | `include` (all / system / apps) – always ignores the schedule |
| `ha_auto_maintenance.stop_updates` | — |
| `ha_auto_maintenance.reboot` | `type` (host / ha), `force` (skip the hold-off) |
| `ha_auto_maintenance.progress` | `id`, `title`, `message`, `step`, `total`, `done` (for your own scripts) |

**Repairs**
- Old PlotAV YAML automations are also on
- Core update (or its backup) failed
- An item failed 3 months in a row
- A watchdog hit its restart limit
- An integration update has been waiting more than 3 days
- Host reboot asked for on a non-HAOS box (HA restart used instead)
- Maintenance reboot within 24 hours of the update window

---

## 10. Moving from the YAML version

1. Install through HACS and set it up. Its defaults match today's YAML (26th at 1–6am, reboot on the 13th at 2am). Run Find watchdogs for Z2M.
2. The Repair flags the old `plotav_*` automations. Turn them off; delete them once you're happy.
3. **Self-update stays YAML:** `plotav_update_self_update.yaml` **v1.1** points at `update.ha_auto_maintenance_update` (confirm the ID after the first install; override with the `integration_update` Keep variable). Its helper is optional: it runs unless `input_boolean.plotav_update_self_update` exists and is off. It also holds off while `binary_sensor.ha_auto_maintenance_updating` is on. Still installed by the Python installer.
4. Future: an installer option, "switch client to HACS version", that turns off the old automations.

---

## 11. Releases and testing

- Versions start at **0.1.0**. Pre-releases are **0.x.ybN**. The first build is **0.1.0b1**.
- **Test box:** HACS → this repo → turn on its "Pre-release" switch. Only this repo; everything else stays on stable.
- **Process:** build → pytest (`pytest-homeassistant-custom-component`, 96 tests in 0.2.0b5) → GitHub pre-release → run on the test box for at least one update night and one forced watchdog failure → full release (manifest version without `bN`) → clients pick it up the next night at 12:15am.
- Every release gets a CHANGELOG entry. The manifest version matches the release tag.
- **HACS checklist:** repo public, `hacs.json`, a GitHub release (not just a tag), `manifest.json` with version, issue tracker and codeowners, `brand/` icon.

---

## 12. README

The README covers installation, each options page with every option explained, how a run works step by step, watchdogs, entities, actions (with a progress example), Repairs, moving from YAML, the self-update automation, pre-release testing, and troubleshooting.

**Screenshots: deferred to a later release.** When they're added (from the test box, stored in `docs/images/`): HACS custom repository, integration page, options menu and each page, Add watchdog and Find watchdogs, device pages, progress notification and summary, logbook, old-YAML Repair.

---

## 13. Decisions (Dec 3 2026)

1. **Scope:** everything in the first release (Core, Auto Update, Maintenance Reboot, Watchdogs).
2. **Firmware updates:** on by default.
3. **Minimum release age:** 3 days for Core/OS, 0 for apps.
4. **Disk space check:** not needed (128 GB+ drives).
5. **Screenshots:** not in this release.
6. **Naming:** keep `ha_auto_maintenance` for the domain and entity prefix, separate from the installer's `plotav_*` items.
7. **Settings on device pages** (0.1.0b2): settings move from the gear to each device's Configuration card, including watchdog timings.
8. **Firmware on by default, covering every exposed update entity** (0.1.0b3): if HA exposes it, it gets updated; disable the update entity or exclude it to opt out (e.g. UniFi).
9. **0.1.0b3 (after external review):** never start on top of a running install (timeout = unfinished, retry night); final-reboot re-check; live exclude list; unsure Find-watchdog matches unticked; UPS battery entity (main device) + on-battery sensor; health checks after each update (watchdog entities + gear list) that stop the run without rebooting; separate firmware release age; add-on backups; one shared watchdog host-reboot cooldown (Utilities device); preview and 12-run history attributes; self-update automation v1.2 (partial backup, UPS wait, load check after start).
10. **0.1.0b4:** Watchdogs summary sensor + main status shows a watchdog that's down; live in-place notification per watchdog (switch *Notifications – Watchdogs*); gear menu labels built in. b3 was not released separately.
11. **0.1.0b5:** UPS dropdown finds NUT / APC UPS Daemon entities by integration (not by name); excludes own entities.
12. **0.1.0b6:** UPS moved to the gear (any entity + optional states), On UPS battery follows the pick live; never re-run an install still in progress; health checks before starting and after the final reboot (four checkpoints); HACS recognised as `marketplace` too, so the integration skips its own update entity `update.ha_auto_maintenance`.
13. **0.2.0b1 (built Dec 4):** see `PLAN_0.2.0.md` – OS Updates / Other Updates devices with separate schedules, per-integration dropdowns (Off / Night window / Any time, default Night), age per version + catch-up at 2× (0 = never), lanes per Zigbee/Z-Wave network, watchdogs hold off only for their own network, refresh before failed, email (SMTP) + notify service with run summary option (default problems only).
14. **0.2.0b2 (built Dec 4):** strict per-integration order (1–10, default 1; failed / timed out = finished; add-ons/HACS always first); all watchdogs hold off during coordinator firmware (smlight, homeassistant_sky_connect / connect_zbt2 / yellow / hardware); halt lets each lane finish its current item; no problem email for UPS postponements; stale-entity cleanup only for platforms that set up OK; via_device removed; @callback for the startup-delay and reboot-retry timers (fixes resume after restart); Download diagnostics (redacts SMTP password/user and email addresses).
15. **0.2.0b3 (built Dec 4, after external review):** final pre-install gate (stop / halt / UPS / exclude / mode / window) after the idle wait; stop / halt re-checked before the phase-1 reboot; health check after failed and timed-out items; installs tracked per entity (groups / domains derived) so parallel lanes of one integration can't clear each other; diagnostics also redact SMTP host and location name. Deferred: per-integration "hold later orders if it fails" switch. Catch-up installing a too-new version is intentional (option C).
16. **0.2.0b4 (built Dec 5, from the test box):** HACS renamed **Marketplace** everywhere (names, entity IDs, option keys – migrated); **Add-ons – Order** and **Marketplace – Order** (one number each, default 1) – stages by order, within a stage add-ons → Marketplace → lanes, one host reboot after the last stage with add-ons / Marketplace items; OS switch-over (Supervisor 2026.12 only stages the OS: wait 3 min, then reboot unless on UPS battery, verify the running version after the reboot, fell back = failed and not retried); missed scheduled start runs when HA is back if the window is open; Other waits while OS waits to resume; Repair when automatic backups aren't set up (no email, no other backup checks); Next run `note`; logbook/status when a lane waits > 1 min; "Resuming at …" status; finished lanes shown as done; pending/preview follow update entities live; Find watchdogs reports items with no add-on; add-on dropdown shows names; startup listener error fixed.
17. **0.2.0b5 (built Dec 5):** *Schedule – Reset this month's run* button per updater (marks the run kind `reset` + `reset_at`; next run / should_start ignore it; a start before `reset_at` isn't caught up – option B; refused while active or awaiting resume); minimum HA 2026.11, `after_dependencies` hacs → marketplace; Core / OS installs set `planned_restart` (popped if nothing restarted); OS switch-over: stop and wait-for-idle checks, otherwise result `staged`; final pre-install gate copies fresh from/to/mode/order/catchup. Decided not to do: strict order when windows run out (keep windows long; if it happens something else is wrong); GitHub Actions CI (later); verifying daily backups (Repair only).
18. **0.2.0 (Dec 5):** first full release = 0.2.0b5 code + README "Installing on a client" checklist; for select production clients (Pre-release switch off). Defaults unchanged (26th, OS 1–3am, Other 2–6am).
19. **Later / not yet:** week-based schedule, installer "switch client to HACS" option, watchdog dependencies, screenshots, an order number per add-on (option B), a "last automatic backup too old" Repair.
