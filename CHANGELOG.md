# Changelog

## 0.4.0b1

A fresh start: the upgrade code for older versions is gone. **0.4.0 only loads on a box that ran 0.3.6** – see README → *Upgrading to 0.4.0*.

**Breaking**
- A box that skipped 0.3.6 doesn't load and gets the Repair *Install HA Auto Maintenance 0.3.6 first* (Marketplace → HA Auto Maintenance → ⋮ → Redownload → 0.3.6).
- The *Old PlotAV automations are on* Repair and the move from *PlotAV Update Self Update* are gone – delete the old `plotav_*` automations by hand.
- An older Self Update automation is no longer rewritten by itself; the *Self Update automation is out of date* Repair offers it (as for every newer version).
- Only `marketplace` update entities count as Marketplace items (the old `hacs` name went with Home Assistant 2026.11, the minimum version).
- Entity IDs still named `ha_auto_maintenance_…` are treated as your own names and left alone.
- Devices show the manufacturer *HA Auto Maintenance* instead of *Plot AV*.

**Faster**
- The hourly Self Update check only reads `automations.yaml` again when the file changed.
- That check runs as a background task, so a restart during it no longer logs a shutdown warning.

**Removed**
- Moving settings and stored state from 0.1.x–0.3.5, the kept-old-defaults steps for boxes set up before 0.3.5, the 0.3.0 Reminders switch conversion, the watchdog *required entity* setting (0.3.6 moved it to the internet check) and the status sensor's `old_yaml_automations_on` attribute.

## 0.3.6

Full release of 0.3.6b1–b2 (below), no further changes. 0.4.0 will only load boxes that ran 0.3.6.

## 0.3.6b2

Adds to 0.3.6b1:

- **Running Now** on the dashboard's overview, next to Actions and always the same height as Status / Areas / Actions: a run in progress (status, when it started, done / failed / to go, what each lane is doing), a maintenance reboot under way and watchdogs that are acting (down, restarting, reloading, cooling down, gave up). Nothing running: each update's status and last run.
- **Run all now** (Auto Maintenance device, and *Run all* on the dashboard's Actions): OS Updates now, then Other Updates straight after – a real run-through without waiting for the schedule. Other Updates waits for OS Updates, including any reboot it needs. Release ages, Off and excluded items still apply.
- **Run all now – ignore release ages**: the same run-through, but installs everything waiting, even releases younger than their minimum release age. Integrations set to Off and excluded items are still left alone. On the dashboard it's *Run all – ignore ages*, next to *Run all*; each has its own confirmation. *Send test email* moved off the overview to make room (still on the Email page).
- The `run_updates` action has a new **Release ages** option: *follow* (default) or *ignore*.

## 0.3.6b1

The last clean-up before 0.4.0 (0.4.0 only loads boxes that ran 0.3.6).

**Breaking – entity IDs and device names**
- **Every entity ID follows its device and name** now, like Home Assistant's own: `auto_maintenance_<device>_<name>`, e.g. `number.auto_maintenance_email_health_alert_after`, `switch.auto_maintenance_watchdog_lg_watching`. Existing IDs move once on the first start (history and settings stay); IDs you renamed yourself are left alone. Full list: README → *Entity IDs*.
- **Device names are shorter**: Auto Maintenance, Auto Maintenance OS Updates / Other Updates / Utilities / Email & Health, Auto Maintenance Watchdog <name>.
- **Renaming a watchdog moves its entity IDs too.** Watchdog names must be unique.
- Names tidied: *Integrations – ESPHome – Minimum release age / Order / Mode*, *Health – ESPHome – Back to normal*, *Health – Send report now*, *Email – Send test*, *Health – Problems*, the watchdog on/off switch is *Watching*.
- Update custom dashboards, automations and scripts that use the old IDs. The built-in dashboard and the Self Update automation follow by themselves (Self Update 1.1 is written automatically).

**Fixes**
- Integration watchdogs' *Reload – Down for* was renamed to `…_reload_restart_down_for` on every start.
- A health email that failed to send still marked its problems as emailed (lost with Reminders off) and dropped the back-to-normal lines – now kept for the next one.
- The health sensor's dashboard data could pass Home Assistant's 16 KB history limit; the big dashboard attributes (and the pending lists) are no longer recorded in history.
- *Keeps failing* Repairs now clear when the item no longer needs updating (updated by hand, removed, excluded or Off), not only when a later run installs it.
- Next Emails: a weekly reminder before a weekly report no longer shows unreported items; "no email" when email and app notifications are both off.
- Health report time in the hour skipped when clocks go forward goes out an hour later; the repeated hour when clocks go back sends once.
- Dashboard: no log warnings when an entity is disabled; `|` in a name no longer breaks tables; repairs without a severity show "warning"; settings changes no longer reload open dashboards; a Repair if Home Assistant won't take the dashboard (the integration keeps running).

**Clean-up**
- Boxes still using *PlotAV Update Self Update* get a Repair: Fix creates the integration's Self Update and turns the PlotAV one off.
- Settings, stored state, unique IDs and the Email & Health device no longer use the old internal short name; leftovers of deleted watchdogs, old version memory, unused watchdog settings (escalate_hours; required_entity moves to the internet check) and stale Repairs are removed; deleted entities can't come back under old IDs.
- Diagnostics has a *rename check*: any entity whose ID isn't the default.
- Help text updated (setup screen, gear, email, reboot type, watchdog forms).

## 0.3.5

Full release of 0.3.5b1–b5 (below), no further changes.

## 0.3.5b5

Adds to 0.3.5b4:

- **Problems & Repairs** table on the dashboard's overview (full width, under Updates Coming): every integration problem and repair the health report is tracking – item, integration, problem or repair, state, since, how many times it went down, when it was last emailed, status (New / Emailed / Waiting / Recovering) and the watchdog looking after that integration with its last reload or restart.
- Each problem and repair now records when it was last in an email (the *Health problems* sensor's `table` attribute has the rows).

## 0.3.5b4

Adds to 0.3.5b3:

- **Dashboard layout** (from the test-box version): every title is inside its card with a line under it and the page's help text, every action is a tile that asks to confirm, side-by-side area tiles, a two-wide Watchdogs table, and *Right Now* / *Next Emails* on Email & Health.
- **Next Emails** (Email & Health): the next scheduled report and the next weekly reminder – when, and exactly what each would carry right now (new problems, back to normal, still failing, new / open / resolved repairs). Worked out by the same code that sends them; also on the *Health problems* sensor as `next_report` and `next_reminder`. Repairs now show whether they've been emailed (`reported`).
- **Updates Coming** (was *What's next*): add-ons and Marketplace now show their order, and the list is in run order – Core / OS first, then by order, then by name. The *Pending updates* sensors' preview carries the same order.
- **Download this dashboard as YAML** is a link on the System page (a new one-hour link each time the page opens). The *Dashboard – Get YAML* button and its notification are gone. The gear's Dashboard YAML link downloads the file too.
- *Report weekly day* only shows with a Weekly report schedule, *Reminders day* only with Weekly reminders (dashboard).
- Test: a reported health problem is still the same, already-emailed problem after Home Assistant restarts.

## 0.3.5b3

Adds to 0.3.5b2:

- **Dashboard YAML export** – a copy of the dashboard to paste into another dashboard's Raw configuration editor, built from this box's own entity IDs. Gear → Configure → **Dashboard YAML** (asks for the dashboard URL, default *auto-maintenance-test*), or the **Dashboard – Get YAML** button (main device and the dashboard's System page), which puts the link in a notification. The download link works for one hour.
- **Fix – the toggle at the top of the dashboard's Edit cards** (next to the watchdog or integration name) turned every switch in that card on or off together. It's gone.
- **Fix – integration watchdogs' *Reloads today*** showed "restarts"; it now says "reloads".

## 0.3.5b2

Adds to 0.3.5b1:

- **Auto Maintenance dashboard** in the sidebar (wrench-clock icon), admins only. Built by the integration from what the box has, so new integrations, watchdogs and renamed entity IDs show up by themselves. Pages: overview (status, areas, actions, *Settings at a glance* and *What's next* tables), OS Updates, Other Updates, Reboot, Watchdogs, Email & Health and System, each with short help text. Turn it off with **Dashboard – Show in sidebar** (main device, on by default).
- **Other Updates page:** one table of add-ons, Marketplace and every integration, sorted by order then name (Order, Mode, Release age), with a picker above it – pick one to change its settings.
- **Watchdogs page:** a table of every watchdog (type, watching, status, last reload / restart, today) with the same picker.
- **New pickers:** *Other Updates – Dashboard – Edit* and *Utilities – Watchdogs – Dashboard – Edit*. They only choose what the dashboard shows.
- **New-install defaults:** minimum release age **1 day** for OS, add-ons, Marketplace and integrations, so the heads-up email the day before matches what installs; **Any time keeps going for 7 days**. Existing installs keep theirs (0 days and 5 days).
- **Fix – boxes first set up on 0.1.x** kept `…_update_health_check` and `…_update_health_wait`; they move to `…_runs_health_check` and `…_runs_health_wait` like everyone else's (only if you never renamed them).

## 0.3.5b1

- **Fix – an integration that keeps retrying sent a health email every day.** It was "back to normal" for a minute between retries, so each new failure was reported as a new problem. Now something is only back to normal once it has stayed working for *Health – Alert after*; failing again before then is the same problem (first start time kept, reported as new once, then only with reminders). Repairs that are cleared and raised again work the same way.
- **Back to normal: one line per entry** – e.g. *working again since 05:54 – kept failing: down 17 times since Sun Dec 27* – instead of one line per recovery.
- **Fix – "15 of 9 entries"** in the report: the count is now distinct entries.
- **Health – Alert after defaults to 60 min** on new installs (existing installs keep theirs).

## 0.3.4

Full release of 0.3.4b3 (no code changes) – includes everything in 0.3.4b1 to 0.3.4b3 below.

## 0.3.4b3

Adds to 0.3.4b2:

- **Fix – Repairs' Fix button.** Home Assistant opens a Repair's fix with the Repair's own details, and the fixes read that as a submitted form: *Set up an internet check* failed with "500 Internal Server Error", *Keep HA Auto Maintenance up to date* created the automation without showing its screen, and *Set up email* could save an empty email form. Each now shows its form first and acts only when you submit it. (The first two were also in 0.3.3.)

## 0.3.4b2

Adds to 0.3.4b1:

- **Main switches – Send emails and Send app notifications** (Controls on the Email & Health device). Off: nothing goes out on that channel. On with nothing set up: a Repair – *Set up email* (Fix opens the email form) or *Set up app notifications* (Fix picks the notify service). Off on new installs; on upgrade each is turned on where it's already set up, so alerts keep flowing.
- **Health – Watch integrations** and **Health – Watch repairs** are **on by default** on new installs (existing installs keep theirs).
- **Send test email** always goes out on every channel that's set up, main switches aside. **Send report now** follows the main switches.
- **Short app notifications** – the subject plus a two- or three-line summary instead of the whole email. With the companion app, tapping opens the right page (Repairs for health / watchdog alerts, the integration page for runs and the heads-up) and each kind replaces the previous one.
- The *Email – …* settings choose what's sent on both channels (the gear's Email and Notify service pages say so).

## 0.3.4b1

**Email & Health device** – the *Integration Health Notifications* device becomes **HA Auto Maintenance – Email & Health** and is always there. Every email setting moved to it from the main device; the email server, login and recipients stay in gear → Email.
- **Send test email** sits next to **Send report now** (Controls).
- The health report settings are named **Health – …**; **Email – …** is only for emails about this box.
- The gear's *Integration Health Notifications* module is gone: it's the **Health – Watch integrations** switch now (off by default; a box that had the module on keeps it on). **Health – Watch repairs** is also off by default (on where the module was on).
- Turning either watch on with no email or notify service set up raises a Repair **Set up email for health notifications** – **Fix** opens the email form.
- **Send report now** lists everything open right now, including what's newer than *Health – Alert after* (marked as new; scheduled reports still wait for *Alert after*).
- The report is now titled **Health report** (subject `Health report: …`).
- **Email – Heads-up time** defaults to **07:30** on new installs (existing installs keep theirs).

**Entity IDs renamed** on upgrade (only IDs still on the old default; ones you changed stay):

| Old | New |
|---|---|
| `select.ha_auto_maintenance_ihn_watch_mode` | `select.ha_auto_maintenance_health_watch_mode` |
| `number.ha_auto_maintenance_ihn_watch_alert_after` | `number.ha_auto_maintenance_health_alert_after` |
| `switch.ha_auto_maintenance_ihn_watch_repairs` | `switch.ha_auto_maintenance_health_watch_repairs` |
| `select.ha_auto_maintenance_ihn_email_schedule` | `select.ha_auto_maintenance_health_report_schedule` |
| `time.ha_auto_maintenance_ihn_email_time` | `time.ha_auto_maintenance_health_report_time` |
| `select.ha_auto_maintenance_ihn_email_weekly_day` | `select.ha_auto_maintenance_health_report_weekly_day` |
| `switch.ha_auto_maintenance_ihn_email_back_to_normal` | `switch.ha_auto_maintenance_health_back_to_normal` |
| `select.ha_auto_maintenance_ihn_reminders` | `select.ha_auto_maintenance_health_reminders` |
| `select.ha_auto_maintenance_ihn_reminders_day` | `select.ha_auto_maintenance_health_reminders_day` |
| `button.ha_auto_maintenance_ihn_send_report` | `button.ha_auto_maintenance_health_send_report_now` |
| `sensor.ha_auto_maintenance_ihn_problems` | `sensor.ha_auto_maintenance_health_problems` |
| `switch.ha_auto_maintenance_ihn_<domain>` (+ `_back_to_normal`) | `switch.ha_auto_maintenance_health_<domain>` (+ `_back_to_normal`) |
| *(new)* | `switch.ha_auto_maintenance_health_watch_integrations` |

The `email_*` IDs don't change.

## 0.3.3

Full release of 0.3.3b6 (no code changes) – includes everything in 0.3.3b1 to 0.3.3b6 below.

## 0.3.3b6

Adds to 0.3.3b5:

- **Integration Health Notifications report Repairs** – new **Watch – Repairs** switch (default on, also on existing installs). Everything in Settings → Repairs is reported, from any integration and regardless of *Pick list*; ignored Repairs are skipped and the same *Alert after* delay applies. The email gets *New repairs*, *Repairs still open* (follows *Reminders*) and *Repairs resolved* (follows *Email – Back to normal*). The *Integration problems* sensor has `repairs_count` / `repairs`, and *Send report now* includes them.

## 0.3.3b5

Adds to 0.3.3b4:

- **Fix – integration watchdog stayed OK while the integration was down.** When watching all of an integration's entities, configuration entities are now skipped: settings such as a scan interval keep their value on the box whether or not the integration is connected, so one of them alone kept the watchdog at OK. Entities picked by hand are watched as picked.
- **Entities to watch is now a second step** that lists only the chosen integration's entities (the same in Reconfigure).

## 0.3.3b4

Adds to 0.3.3b3:

- **New default orders** (new installs and newly found integrations): add-ons, SMLIGHT and most integrations **1**, ESPHome **2**, Marketplace **3**, Zigbee2MQTT (MQTT) / ZHA / Z-Wave JS / Matter **4** (still *Any time*). Existing installs keep the orders they have – change them on the Other Updates device page.
- **Self Update automation is grouped in a Maintenance category** (wrench icon) in Settings → Automations instead of *Ungrouped*, when it's created or replaced. An existing *Maintenance* automation category is reused; if you've put the automation in another category, it stays there. If it was created on 0.3.3b2 / b3, it's moved once after upgrading – take it out and it stays out.

## 0.3.3b3

Adds to 0.3.3b2:

- **Integration watchdog – Integration to reload** is now a box you can type in to search, and lists only integrations (no groups, templates or other helpers, and no system or hardware entries), as *Title (Integration name)*. Typing something that isn't in the list asks you to pick one.
- **Self Update automation gets a green Maintenance label** (wrench icon) when it's created or replaced. An existing *Maintenance* label is reused as it is; other labels on the automation are kept. If the automation was created on 0.3.3b2, the label is added once after upgrading – remove it and it stays removed.

## 0.3.3b2

Adds to 0.3.3b1:

**Internet check for integration watchdogs**
- New **Reload – Only while the internet is up** switch on each integration watchdog (default on) – replaces 0.3.3b1's per-watchdog *Only reload while this is on* field (a 0.3.3b1 watchdog that picked an entity keeps using it).
- The check is found automatically: the first **Ping (ICMP)** binary sensor on the box, or the entity picked in **gear → Internet check**.
- If a watchdog wants the check and there's nothing to check with, a Repair **Set up an internet check** appears; **Fix** sets up the Ping integration for an IP address (default 1.1.1.1). A missing or unavailable check never blocks a reload.

**Self Update automation**
- The integration can create **HA Auto Maintenance – Self Update** in Settings → Automations (a normal automation you can view and edit): **gear → Self Update automation**, or **Fix** on the new *Keep HA Auto Maintenance up to date* Repair (shown when there's no self-update automation; it doesn't change the status sensor).
- Nightly at 12:15am it installs a new release (partial backup first, restart only when installed, never while updating or on UPS battery) and checks the integration loaded after every start.
- Version 1.0. When a release carries a newer version, a Repair offers to replace it.
- If the PlotAV Self Update automation is on the box, the Repair stays away (the gear option still creates the new one – then delete the old one).

**Fix (0.3.3b1 only)** – an integration watchdog that was waiting (internet down / Home Assistant retrying) stopped checking after a setting on its device page changed. It now starts counting again.

## 0.3.3b1

**Integration watchdogs** – *Add watchdog* now asks what the watchdog should do:
- **Restart an add-on when an entity goes down** – the watchdogs you have today (unchanged).
- **Reload an integration when its entities go unavailable** – new. For integrations (often cloud, e.g. LG ThinQ) that still show as loaded while all their entities are unavailable, so Home Assistant never retries them.
  - Pick the integration; *Counts as down when* **all** watched entities are unavailable (default) or **any**; optionally only some of its entities.
  - Optional *Only reload while this is on* – e.g. a Ping (ICMP) sensor, so nothing reloads while the internet is down (an unavailable sensor doesn't block).
  - Defaults: down 30 min (also from startup), 15 min after a reload, at most 3 reloads in 6 h – then a Repair and a problem email; it starts again when the entities come back.
  - Holds off while updates install; leaves alone integrations Home Assistant is already retrying; never reboots the host; not part of the update health checks.

## 0.3.2

Full release of 0.3.2b2 (no code changes) – includes everything in 0.3.2b1 and 0.3.2b2 below.

## 0.3.2b2

Adds to 0.3.2b1:

**Heads-up email the day before** – new **Email – Heads-up day before** (default on) and **Email – Heads-up time** (default 07:00) on the main device. The day before a scheduled run it emails what would install, grouped by plan; OS and Other Updates on the same day share one email. Nothing to install → no email (logbook only). On for existing installs too; it only sends where email or a notify service is set up.

**Email – Send to** – the help text now says addresses can be separated by semicolons or commas (both always worked).

## 0.3.2b1

**Fix – Zigbee / Z-Wave OTAs marked "failed"** ("Install finished but the update is still pending"). An OTA can take a moment to show *installing* and then runs for many minutes. An item now fails only if it's neither installing nor done for 5 minutes in a row; once it's installing it gets up to *Run – Timeout per item*.

**Other Updates follows OS Updates**
- New **Schedule – Follow OS Updates** (switch) and **Schedule – Hours after OS Updates** (default 2 h) on the Other Updates device.
- Changing OS Updates' day or start time moves Other Updates' day and start to OS start + hours; stop-by keeps the window length. Past midnight → next day, but never past the 28th (it stays put and the logbook says why).
- Changing Other Updates' own day or start time turns following off. Every change is in the logbook.

**New defaults** (new installs and newly found integrations only):
- Zigbee2MQTT (MQTT), ZHA, Z-Wave JS and Matter: *Any time*, order 3.
- Marketplace order 2; add-ons and every other integration order 1.
- OS Updates *Release age – Minimum* 0 days (was 3).
- OS Updates 01:00–03:00; Other Updates 03:00–07:00, following OS Updates.

**Existing installs keep their current settings** – nothing changes on upgrade, and *Follow OS Updates* starts off. Turn it on, or change the integration modes / orders, on the device pages if you want the new behaviour.

## 0.3.1

Full release of 0.3.1b1 (no code changes).


**Integration Health Notifications**
- **Email – Schedule** can now be **Weekly**, with **Email – Weekly day** (default Monday). *Daily email time* is now **Email – Time** (used for Daily and Weekly).
- **Reminders – Frequency** replaces the Reminders switch: **Off / Every report / Weekly**, with **Reminders – Day** (default Monday). Weekly reminders go out that day at *Email – Time*. Always one email per slot; a reminder-only email lists only what's still failing, so a weekly schedule never sends new problems early. Reminders on → *Every report*, off → *Off*.

**Entity names and IDs** – names now start with their topic, so related settings group together on each device page, and entity IDs follow. On upgrade, IDs still on the old default are renamed; IDs you changed yourself are left alone. **Update dashboards, automations and scripts that use the old IDs** (all start with `ha_auto_maintenance_`):

| Old ID | New ID | New name |
|---|---|---|
| `select.…_email_summary` | `select.…_email_run_summary` | Email – Run summary |
| `button.…_send_test_email` | `button.…_email_send_test` | Email – Send test |
| `switch.…_email_ups` | `switch.…_email_ups_on_battery` | Email – UPS on battery during a run |
| `switch.…_email_wd_reboot` | `switch.…_email_watchdog_host_reboot` | Email – Watchdog host reboot |
| `switch.…_keep_summary` | `switch.…_notifications_keep_summary` | Notifications – Keep summary |
| `switch.…_notify_progress` | `switch.…_notifications_progress` | Notifications – Progress |
| `switch.…_notify_watchdogs` | `switch.…_notifications_watchdogs` | Notifications – Watchdogs |
| `switch.…_health_check` | `switch.…_runs_health_check` | Runs – Health check after each update |
| `number.…_health_wait` | `number.…_runs_health_wait` | Runs – Health wait time |
| `number.…_max_resumes` | `number.…_runs_max_resumes` | Runs – Maximum resume attempts |
| `switch.…_os_core` | `switch.…_os_core_update` | Core – Update |
| `switch.…_os_core_backup` | (same) | Core – Back up first |
| `switch.…_os_os` | `switch.…_os_os_update` | OS – Update |
| `number.…_os_age` | `number.…_os_release_age` | Release age – Minimum |
| `number.…_os_catchup` / `…_other_catchup` | `number.…_os_release_age_catchup` / `…_other_release_age_catchup` | Release age – Catch-up (× age) |
| `switch.…_other_addons` | `switch.…_other_addons_update` | Add-ons – Update |
| `switch.…_other_marketplace` | `switch.…_other_marketplace_update` | Marketplace – Update |
| `select.…_other_integration_<domain>` | `select.…_other_integration_<domain>_mode` | Integrations – *name* mode |
| `number.…_other_timeout` | `number.…_other_run_timeout` | Run – Timeout per item |
| `number.…_other_pause` | `number.…_other_run_pause` | Run – Pause between items |
| `number.…_other_anytime_days` | `number.…_other_run_anytime_days` | Run – Any time keeps going for |
| `switch.…_other_reboot` | `switch.…_other_run_reboot` | Run – Reboot after add-ons / Marketplace |
| `switch.…_maintenance_reboot` | `switch.…_reboot_monthly` | Reboot – Monthly |
| `sensor.…_next_reboot` | `sensor.…_reboot_next` | Reboot – Next |
| `sensor.…_last_reboot` | `sensor.…_reboot_last` | Reboot – Last |
| `button.…_reboot_now` | (same) | Reboot – Now |
| `select.…_ihn_watch` | `select.…_ihn_watch_mode` | Watch – Mode |
| `number.…_ihn_alert_after` | `number.…_ihn_watch_alert_after` | Watch – Alert after |
| `select.…_ihn_email_schedule` | (same) | Email – Schedule |
| `time.…_ihn_daily_time` | `time.…_ihn_email_time` | Email – Time |
| `switch.…_ihn_back_to_normal` | `switch.…_ihn_email_back_to_normal` | Email – Back to normal |
| `switch.…_ihn_reminders` | `select.…_ihn_reminders` (now a dropdown) | Reminders – Frequency |
| `number.…_watchdog_<name>_down_for` / `_cooldown` / `_max_per_hour` | `…_restart_down_for` / `…_restart_cooldown` / `…_restart_max_per_hour` | Restart – Down for / Cooldown / Maximum per hour |
| `switch.…_watchdog_<name>_escalate` | `switch.…_watchdog_<name>_restart_reboot_host` | Restart – Reboot host if they keep failing |

Unchanged: the controls and sensors (Auto update, Run now, Stop, Status, Next run, Pending updates, Updating, On UPS battery, Integration problems, Send report now) and the `binary_sensor.…_updating`, `binary_sensor.…_on_battery` and `sensor.…_status` IDs used by self-update automations.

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
