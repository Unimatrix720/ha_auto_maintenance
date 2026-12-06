# Changelog

## 0.3.0

Full release of 0.3.0b1 (no code changes).


**New: Integration Health Notifications** (gear → Modules, off by default)
- Its own device. Watches every integration entry and emails a report **hourly** or **daily at a set time** (default daily 07:00) with **New problems**, **Still failing** (Reminders) and **Back to normal**, grouped by integration with the affected entries.
- Problems: failed to set up / retrying / migration error / failed to unload, lasting at least **Alert after** (default 30 min). Disabled entries ignored; nothing judged for 15 minutes after a start.
- **Watch:** all integrations, or a **Pick list** with a watch switch and a back-to-normal switch per integration (on by default).
- **Integration problems** sensor and **Send report now** button.
- Turning it on with no email or notify service set up goes straight to the Email page.

## 0.2.1

- The *HA Auto Maintenance update not installed* Repair now says to install the update from **Settings → Marketplace**, or to check the automation you use to keep it updated (it no longer names a specific automation).
- README: a **Recommended setup** checklist and a plain **Keeping this integration updated** section.

## 0.2.0 – First full release

The first full release: 0.2.0b5 with no code changes. Highlights of the 0.2 betas:

- **OS Updates** (Core with a backup first, then OS – rebooted into and verified) and **Other Updates** (add-ons, Marketplace items and every integration's update entities), each with its own monthly schedule; never at the same time.
- **Per integration:** Off / Night window / Any time, minimum release age with catch-up, and an **order** (1–10); add-ons and Marketplace have an order too. Zigbee / Z-Wave networks update in parallel lanes, one device at a time per network. One host reboot after the last add-on / Marketplace stage.
- **Safety:** health checks before, during and after a run; UPS pause; Stop lets every lane finish its current item; never starts on top of another install; missed starts run when HA is back.
- **Watchdogs** per Zigbee2MQTT bridge / add-on, holding off for their own network and during coordinator firmware.
- **Alerts:** progress notifications, logbook, email (SMTP) and/or a notify service; Repairs for problems; Download diagnostics.
- **Schedule – Reset this month's run** for testing a new time.
- Requires Home Assistant 2026.11 or newer.

## 0.2.0b5

**New**
- **Schedule – Reset this month's run** button on OS Updates and Other Updates. It forgets this month's run so the schedule fires again at the Day of month / Start time set now (no more "Run now trick"). A start time that has already passed isn't caught up – it waits for the next start. Does nothing while a run is going. History is kept; Next run's note says it was reset.
- **Minimum Home Assistant 2026.11** (the Marketplace release). The integration now loads after `marketplace` instead of `hacs`; Marketplace items from the old `hacs` platform are still recognised.

**Fixes**
- A **Core update counted as an interruption**: its restart used up one of the *Maximum resume attempts*. Core / OS restarts are now planned, as the README always said.
- **OS switch-over** reboot now uses the same checks as every reboot: no reboot after **Stop**, or while another install is still running (waits up to *Timeout per item*), as well as never on UPS battery. If it can't reboot, the OS is recorded as **staged – starts at the next reboot**, and the next run checks it again.
- The **final check before each install** now uses the newest version and settings: if a newer version came out while an item waited for a busy device, history shows the version actually installed.

## 0.2.0b4 – Test-box findings

**New**
- **HACS is now the Marketplace** everywhere (names, entity IDs, settings), as in Home Assistant. Settings move automatically with their values: `…_other_hacs` → `…_other_marketplace`, `…_other_hacs_age` → `…_other_marketplace_age`.
- **Add-ons – Order** and **Marketplace – Order** (1–10, default 1). Stages run by order; within a stage: add-ons, then Marketplace (one at a time, nothing else running), then the integration lanes. **One host reboot**, after the last stage that has add-ons / Marketplace items. Everything at 1 behaves as before.
- **OS updates are switched over**: when the Supervisor only stages a new OS and doesn't reboot, the run reboots the host after 3 minutes (never on UPS battery), then checks the **running** version before recording it as installed. Came back on the old version → failed, not retried that month.
- **Missed start time**: a scheduled run whose start time passed while Home Assistant was down starts when HA is back, if the window is still open.
- **Never at the same time, also across restarts**: Other Updates waits while OS Updates is waiting to carry on after a Core restart / OS reboot.
- **Repair: Automatic backups aren't set up** (reads HA's backup settings only; link to Backups settings; updates still run).
- **Next run** `note` attribute explains when / why (e.g. *this month's run is done – Run now to install sooner*).
- Logbook + status when an item waits more than a minute for another install (*waiting for X to finish before starting Y*).
- Status shows *Resuming at HH:MM (after restart)* while a run waits after a restart (was *Idle*).

**Fixes**
- **Find watchdogs** silently skipped ticked items with no add-on found – now the form says which ones and to use **Add watchdog**.
- The **Add watchdog** add-on dropdown showed the slug (`core_configurator`) – it shows the add-on's name.
- A finished lane stayed in the progress notification as if still installing – it shows *✓ done – n installed*.
- **Pending updates / preview** didn't recount after a reboot (e.g. MQTT devices loading late) – they follow the update entities live.
- *Unable to remove unknown job listener … _on_ha_started* error in the log when the entry reloaded after startup.

## 0.2.0b3 – Safety re-checks

- **Final check right before every install**: Stop, a halted run, UPS on battery, exclude list, integration setting and night window are checked again after waiting for a busy device (which can take up to the item timeout).
- **Phase-1 reboot** re-checks Stop / halt right before rebooting.
- **Health check after failed and timed-out items too**, so a coordinator that failed to flash and left its network down stops the run before the next order starts.
- Installs are tracked per item: two lanes of the same integration (e.g. two Z2M bridges) no longer clear each other's "installing" state.
- Diagnostics also redact the SMTP server and location name.

## 0.2.0b2 – Order per integration, diagnostics, fixes

**New**
- **Integrations – *name* order** (1–10, default 1) on Other Updates. Strict: every integration in a lower order is finished (installed, failed, timed out, too new, excluded or off) before the next order starts, across nights if need be. Lanes still run in parallel within an order. Shown in the preview.
- **All watchdogs hold off while coordinator firmware installs** (SMLIGHT, ZBT-1 / ZBT-2, Yellow).
- **Download diagnostics** on the integration: run state, history, preview, integrations (mode / age / order / lane), release-age clocks, watchdogs, UPS, email status, Repairs. Passwords, SMTP login and email addresses are redacted.

**Fixes**
- A run didn't resume after a restart (the 10-minute startup delay and the maintenance reboot's 15-minute retry ran from a background thread – the log showed *async_create_task from a thread other than the event loop*).
- Stop / failed health check / UPS: every lane now **finishes the item it's on** before stopping instead of being cut off mid-install.
- No problem email for runs postponed by the UPS (that's *Email – UPS on battery during a run*).
- Removing old entities only happens for platforms that loaded fine, so a platform error can't delete customised entities.
- Removed the deprecated "connected via" link between the devices.

## 0.2.0b1 – OS / Other Updates, integration control, lanes, email

**Devices**
- *Updates* is split into **OS Updates** (Core, OS) and **Other Updates** (add-ons, HACS, integrations), each with its own schedule, Auto update switch, Run now / Stop, status + history, next run and pending + preview. They never run at the same time (same night: OS first).
- Shared run settings (health check, health wait, resume attempts), notifications and email settings are on the main device.

**Other Updates**
- **One dropdown per integration** with update entities: Off / Night window / Any time (default Night window), plus **one release age per integration**. New integrations are added automatically.
- **Phase 1** add-ons and HACS one at a time with nothing else running, then one reboot; **phase 2** device firmware in **lanes** – one per Zigbee2MQTT bridge, ZHA coordinator and Z-Wave JS controller, plus one for everything else – one item at a time per lane, lanes in parallel.
- **Any time – Keep going for** (default 5 days): *Any time* items continue around the clock after stop-by.

**Release age and catch-up**
- Release age counted **per version** within an integration (devices on the same version share the clock).
- **Catch-up** (default 2× age, 0 = never) installs an item that has waited that long even if the newest version is too new.

**Reliability**
- **Refresh before calling it failed**: if an install finishes but the entity still shows an update, it's refreshed and re-checked for up to 5 minutes.
- **Watchdogs** hold off only for Core / OS / add-on / HACS installs and OTAs **on their own network** (limited to the item timeout); other networks' watchdogs keep working.
- Planned restarts (Core, OS, phase-1 reboot) don't count towards *Maximum resume attempts*.

**Alerts**
- **Email** (built-in SMTP: to, server, port, STARTTLS/SSL, login, from, location name) and/or any **notify service**. **Email – Send test** button. Settings: *Problems*, *Run summary* (Off / Problems only / Every run), *Watchdog host reboot*, *UPS on battery during a run*. *Alerts are not being sent* Repair.

**Upgrade from 0.1.x**
- Settings, history and switches move automatically (see README → Moving from 0.1.x). Entity IDs of update entities change; old entities and the *Updates* device are removed.

## 0.1.0b6 – UPS picker, health checkpoints, HACS fix

- **UPS moved to the gear** (Configure → UPS): the normal entity picker (type to search, any entity) plus an optional *Counts as on battery when the state is* list. The dropdown on the main device is removed (its entity is cleaned up).
- **Fix:** *On UPS battery* now follows whichever entity is picked straight away – before, it only noticed a newly picked entity after a reload. Attributes show the entity, its current state and the rule in use.
- **Fix:** an install that timed out but is still running on the device (e.g. a Zigbee OTA) is never started again on top of itself. If it finishes later it's recorded as installed.
- **Health check before starting:** an already-unhealthy box isn't touched; the run is postponed to the retry night with a Repair.
- **Health check after the final reboot:** the run ends as *Finished* or *Finished – needs attention* (Repair + history).
- **Fix:** HACS update entities are recognised when HACS shows as `marketplace` (newer installs) as well as `hacs`. Before, they were treated as firmware – and this integration's own update entity (`update.ha_auto_maintenance`) wasn't recognised, so a run could have updated it.

## 0.1.0b5 – UPS detection fix

- *UPS – Battery entity* now finds NUT (Status data / Status) and APC UPS Daemon status sensors by the integration they come from, so a UPS device named anything (e.g. "Server-Equipment") shows up.
- No longer lists this integration's own *On UPS battery* sensor or unrelated "AC mains" sensors.

## 0.1.0b4 – watchdog visibility

Includes everything in 0.1.0b3 (b3 was not released on its own).

- **Watchdogs summary sensor** on the main device (`sensor.ha_auto_maintenance_watchdogs`): All OK / the one that isn't / N down, with every watchdog's status as attributes.
- **Live watchdog notification**: one per watchdog, updated in place – down, restarting (restart N of max), cooling down, back online (auto-removed after 10 min), gave up.
- **Main status sensor** shows "Watchdog: *name* down" (or "Watchdogs: N down") while any watchdog isn't OK.
- **Notifications – Watchdogs** switch on the main device turns the live notification off.
- Gear menu labels are built into the code, so the menu never shows a blank line when the browser still has an older version's text.

## 0.1.0b3 – safety and visibility

**Fixes (from review)**
- Nothing is ever started while another install is running. If it's still running after the timeout, the run ends as unfinished and continues on the retry night (before, the run carried on).
- The final reboot checks again that nothing is installing (and not on UPS battery) right before rebooting; otherwise it waits for the retry night.
- The exclude list is read before every item, so changes during a run apply straight away.
- Find watchdogs: unsure add-on matches start unticked and are marked "⚠ check the add-on".

**New**
- UPS: *UPS – Battery entity* (dropdown on the main device) and `binary_sensor.ha_auto_maintenance_on_battery`. On battery, update runs, the maintenance reboot and watchdog host reboots wait.
- Health checks after each update and after Core/OS restarts (watchdog entities + *Configure → Health check entities*). If anything stays down, the run stops without rebooting and raises a Repair. Settings: *Health – Check after each update*, *Health – Wait time*.
- *Apps – Firmware minimum release age* (separate from add-ons/HACS).
- *Apps – Back up add-ons first* (each add-on's own backup).
- *Watchdogs – Host reboot at most every* on the Utilities device – one cooldown shared by all watchdogs, replacing each watchdog's own setting.
- Preview: the pending updates sensor counts what will install; its `preview` attribute shows the plan for every pending update.
- History: last 12 runs in the update status sensor's `history` attribute.

**Removed**
- *Apps – Wait for running installs* (waiting is now always on) and each watchdog's *Reboot host at most every* (now shared). Their entities are cleaned up automatically.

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
- **Core**: in-place progress notifications, logbook entries for every action, the `ha_auto_maintenance.progress` action for your own scripts, a Repair when older update automations are still on, and a check that this integration's own update gets installed.
- Repairs for: Core update failure, items failing 3 months in a row, watchdog limit reached, integration update waiting, host reboot not available.
- Icon included (`brand/`, shows from HA 2026.3).
