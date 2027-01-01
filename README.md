<p align="center"><img src="docs/images/icon.png" width="128" alt="HA Auto Maintenance icon"></p>

# HA Auto Maintenance

Hands-off monthly maintenance for Home Assistant boxes:

- **OS Updates**: Home Assistant Core (with a backup first) and Home Assistant OS, once a month.
- **Other Updates**: add-ons, Marketplace items and every integration's update entities (Zigbee2MQTT, ZHA, Z-Wave JS, Shelly, UniFi, ESPHome…), with a choice per integration of *Off*, *Night window* or *Any time*. Zigbee and Z-Wave networks update in parallel, one device at a time per coordinator.
- **Maintenance Reboot**: a monthly host reboot (or HA restart).
- **Watchdogs**: restart an add-on (e.g. Zigbee2MQTT) when the thing it serves goes down. As many as you need, e.g. one per Zigbee coordinator.
- **Email & Health**: every email setting in one place, plus an optional hourly, daily or weekly **health report** listing integrations that failed to set up and open Repairs – new, still open, and back to normal / resolved.
- **Alerts**: in-place progress notifications, logbook entries for every action, and optional **email** (your own SMTP server) and/or any **notify service**.

Everything is set up in the UI. Nothing goes in `configuration.yaml`. The integration never contacts any outside server: the Marketplace checks GitHub for new versions, and alerts go only to the mail server / notify service you configure.

> **Version:** 0.3.1. Screenshots will be added in a later release.

---

## Contents
1. [Requirements](#requirements)
2. [Installation](#installation)
3. [First setup](#first-setup)
4. [Devices](#devices)
   - [Dashboard](#dashboard)
5. [Settings](#settings)
6. [How updates run](#how-updates-run)
7. [Release age and catch-up](#release-age-and-catch-up)
8. [Health checks](#health-checks)
9. [Email and notify alerts](#email-and-notify-alerts)
10. [Watchdogs](#watchdogs)
11. [Email & Health](#email--health)
12. [Entities](#entities)
13. [Actions](#actions)
14. [Repairs](#repairs)
15. [Recommended setup](#recommended-setup)
16. [Keeping this integration updated](#keeping-this-integration-updated)
17. [Troubleshooting](#troubleshooting)
18. [Upgrading to 0.4.0](#upgrading-to-040)

---

## Requirements

| | |
|---|---|
| Home Assistant | 2026.11 or newer (the release that brought the Marketplace) |
| Install type | Home Assistant OS recommended. Supervised works. On Container/Core installs, add-on updates, watchdogs and host reboots are not available (HA restarts are used instead). |
| Marketplace | Needed to install the integration and to update Marketplace items |
| Upgrading | From **0.3.6** only – see [Upgrading to 0.4.0](#upgrading-to-040) |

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
| Other Updates | 26th, 3:00–7:00am (follows OS Updates + 2 h); order 1 for add-ons and most integrations, 2 for ESPHome, 3 for Marketplace, 4 for Zigbee2MQTT / ZHA / Z-Wave JS / Matter (those on *Any time*, the rest *Night window*) |
| Maintenance Reboot | 13th at 2:00am, host reboot |
| Watchdogs | None yet – **Configure → Find watchdogs** or **Add watchdog** |
| Email | Off until you fill in **Configure → Email** |

---

## Devices

| Device | What's on it |
|---|---|
| **Auto Maintenance** | Overall status, *Updating*, *On UPS battery*, *Watchdogs* summary, *Run all now* (OS Updates, then Other Updates) and *Run all now – ignore release ages*; shared settings for runs and notifications |
| **Auto Maintenance OS Updates** | Auto update switch, Run now / Stop, status (+ history), next run, pending (+ preview), schedule and Core / OS settings |
| **Auto Maintenance Other Updates** | The same controls and sensors, schedule, add-on / Marketplace settings and **one dropdown + one age + one order per integration** |
| **Auto Maintenance Utilities** | Monthly reboot, watchdog host-reboot cooldown |
| **Auto Maintenance Watchdog *name*** | One per watchdog |
| **Auto Maintenance Email & Health** | Always – email settings, the health report, *Email – Send test* and *Health – Send report now* |

Entity IDs follow the device and the entity name – `auto_maintenance_<device>_<name>`, e.g. `number.auto_maintenance_email_health_alert_after` – so they're easy to filter. Renaming a watchdog moves its IDs. (Before 0.3.6 they were `ha_auto_maintenance_…` – see [Entity IDs](#entity-ids-from-036); 0.4.0 leaves any ID still named like that alone.)

### Dashboard

**Auto Maintenance** (wrench-clock icon) is in the sidebar for admins. It's built from what this box has, so new integrations and watchdogs show up by themselves – nothing to paste or regenerate.

- **Overview:** status, area pages, actions, *Settings at a glance* and *Updates Coming* (every pending update in run order and what the next run will do with it) and *Problems & Repairs* (everything the health report is tracking, when it was last emailed and the watchdog looking after it).
- **Other Updates:** schedule and *Now* on the left; on the right a table of add-ons, Marketplace and every integration (sorted by order, then name) and a picker – pick one to change its mode, order and release age.
- **Watchdogs:** a table of every watchdog and the same kind of picker.
- **Email & Health:** every setting, *Right Now* and *Next Emails* – the next report and weekly reminder and exactly what each would carry.
- **OS Updates, Reboot, System:** every setting, with short help text.

New releases default to a 1-day release age (new installs; existing installs keep theirs) so the heads-up email the day before lists what actually installs. Turn the dashboard off with *Dashboard – Show in sidebar*. To try changes, **Download this dashboard as YAML** on the System page (or **Dashboard YAML** in the gear, for another URL) gives a one-hour download link to a copy built from this box's entities – paste it into the Raw configuration editor of a dashboard with the URL *auto-maintenance-test* (or the URL you enter). The two pickers (*Dashboard – Edit*) only choose what the dashboard shows.

---

## Settings

Settings live on the device they belong to, under **Configuration**. They save the moment you change them and apply straight away – no restart, and a run in progress isn't interrupted. Because they're normal entities, they can also be changed from a dashboard or an automation.

### HA Auto Maintenance (main)

| Setting | Default | What it does |
|---|---|---|
| Dashboard – Show in sidebar | On | The [Auto Maintenance dashboard](#dashboard) (admins only) |
| Runs – Health check after each update | On | See [Health checks](#health-checks) |
| Runs – Health wait time | 5 min | How long health entities get to come back |
| Runs – Maximum resume attempts | 3 | How often a run may continue after an *unplanned* restart (planned Core / OS / add-on and Marketplace reboots don't count) |
| Notifications – Progress | On | In-place progress notification during runs |
| Notifications – Keep summary | On | Keep the summary notification after a run |
| Notifications – Watchdogs | On | Live watchdog notification |

### OS Updates

| Setting | Default | What it does |
|---|---|---|
| Schedule – Day of month | 26 | 1–28 so it exists every month |
| Schedule – Start time / Stop-by time | 01:00 / 03:00 | Nothing new starts after stop-by |
| Schedule – Retry nights | 1 | Following nights that continue an unfinished run |
| Core – Update / Core – Back up first / OS – Update | On / On / On | |
| Release age – Minimum | 1 day | See [Release age](#release-age-and-catch-up) |
| Release age – Catch-up (× age) | 2 | 0 = never |
| **Schedule – Reset this month's run** (button) | | Forgets this month's run so the schedule fires again at the Day / Start time set now – e.g. after changing the time for a test. A start time that has already passed today isn't caught up; it waits for the next start. Does nothing while a run is going (press Stop first). History is kept. |

The Supervisor is never touched – it updates itself.

### Other Updates

| Setting | Default | What it does |
|---|---|---|
| Schedule – Day / Start / Stop-by / Retry nights | 26 / 03:00 / 07:00 / 1 | Night window |
| **Schedule – Follow OS Updates** | On | Changing OS Updates' day or start time moves Other Updates to OS start + *Hours after OS Updates*; stop-by moves too, keeping the same window length. Past midnight it moves to the next day – but never past the 28th (on the 28th it stays put and the logbook says so). Changing Other Updates' own day or start time turns this off. Every move is in the logbook |
| **Schedule – Hours after OS Updates** | 2 h | 0–12 |
| Add-ons – Update / Back up first / Minimum release age | On / On / 1 day | |
| **Add-ons – Order** | 1 | Stage 1–10 for all add-ons (see *How updates run*) |
| Marketplace – Update / Minimum release age | On / 1 day | Marketplace items. This integration itself is always skipped |
| **Marketplace – Order** | 3 | Stage 1–10 for all Marketplace items |
| **Integrations – *name* mode** (one per integration) | *Any time* for Zigbee2MQTT (MQTT), ZHA, Z-Wave JS and Matter; *Night window* for the rest | **Off** never updated · **Night window** only between start and stop-by (and retry nights) · **Any time** keeps going around the clock after stop-by |
| **Integrations – *name* age** (one per integration) | 1 day | Minimum release age for that integration |
| **Integrations – *name* order** (one per integration) | 4 for MQTT, ZHA, Z-Wave JS and Matter; 2 for ESPHome; 1 for the rest | Stage 1–10. **Every integration in a lower order is finished before a higher order starts** (see below) |
| Run – Any time keeps going for | 7 days | How long *Any time* items keep going after the start; the rest waits for next month |
| Release age – Catch-up (× age) | 2 | 0 = never |
| **Schedule – Reset this month's run** (button) | | Same as on OS Updates |
| Run – Timeout per item / Run – Pause between items | 30 min / 30 s | |
| Run – Reboot after add-ons / Marketplace | On | One host reboot after the last stage with add-ons / Marketplace items, before that stage's device firmware |

Integrations are found automatically from the update entities on the box. A new one gets its dropdown, age 0 and order (defaults above) within the hour. To keep one device out, disable its update entity or add it to the **Exclude list**.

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

**OS: the new version only runs after a reboot.** The Supervisor may just *stage* it (`version_pending` in `ha os info`) without rebooting. The run waits 3 minutes for the Supervisor to reboot; if it doesn't, the run reboots the host itself – with the same checks as every reboot: never on UPS battery (it waits, until stop-by), never on top of another install (it waits up to *Run – Timeout per item*), and never after **Stop**. If it can't reboot, the OS is recorded as **staged** (*starts at the next reboot*) and the next run checks it again. After the reboot the **running** OS version is checked: only then is the OS recorded as installed. If the box came back on the old version (HAOS fell back), it's recorded as failed and isn't tried again that month.

### Other Updates
**Stages by order number.** Add-ons, Marketplace items and every integration have an order (1–10; defaults above). Order 1 runs first; order 2 only starts when **everything in order 1 is finished** – installed, failed, timed out, too new, excluded or off all count as finished. If the night ends, a stage carries on the next night (retry night / any-time days) and later stages wait for it.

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
- *Any time* items keep going around the clock for up to *Run – Any time keeps going for* days.
- No reboot after firmware – devices restart themselves.
- SMLIGHT / ZBT-1 coordinator firmware is a normal integration in the "everything else" lane. Give coordinators a lower order than MQTT / ZHA so no OTA is running while a coordinator flashes. While coordinator firmware installs, **all watchdogs hold off**.

### Rules for every item
- **Never started on top of another install** – including the item itself, if an earlier attempt timed out but is still running on the device. If it's still busy after the timeout, the run ends as unfinished and continues next time. An item that timed out but finishes later is recorded as installed.
- **Failed only after 5 idle minutes** – after the install is sent, an item fails only if it's **neither installing nor done for 5 minutes in a row** (the entity is refreshed every 30 s meanwhile – SMLIGHT reports the new version slowly, Zigbee / Z-Wave OTAs show "installing" a little after they start). Once it's installing, it gets up to *Run – Timeout per item*.
- **Checked again right before every install** – Stop, a halted run, UPS on battery, the exclude list, the integration's setting and the night window – because waiting for a busy device can take up to the item timeout.
- A health check runs after every item, **including failed and timed-out ones** (a coordinator that failed to flash can leave its network down – the run stops instead of going on to the next order).
- The add-on / Marketplace reboot checks Stop and the UPS again right before rebooting.
- **Waiting is explained** – if an item waits more than a minute for another install, the logbook says *waiting for X to finish before starting Y* and the status shows it.

**Progress** – one notification per device, one line per lane; a finished lane shows *✓ done – 3 installed, 1 failed*.

**Preview** – `sensor.auto_maintenance_os_updates_pending_updates` / `…_other_updates_pending_updates` count what the next run will install; the `preview` attribute shows every pending update with its plan, lane and order. Both follow the update entities live (e.g. MQTT devices that load late after a reboot).
**History** – `sensor.auto_maintenance_os_updates_status` / `…_other_updates_status` keep the last 12 runs in `history`.
**Run now** ignores the schedule and stop-by; everything else applies. **Stop** (and a failed health check or UPS on battery) lets **every lane finish the item it's on**, then stops – nothing is cut off mid-install.

---

## Release age and catch-up

- **Per version, per integration** – the first time a version is seen waiting on any device of an integration, that date is stored. Every device waiting on the same version shares it, so a device added later doesn't restart the clock. (Core, OS, add-ons and Marketplace items: per entity.) Survives restarts.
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

1. **Configure → Email**: *Send to* (one or more addresses, separated by semicolons or commas), SMTP server, port, security, username, password (blank keeps the saved one), from, **location name** (subject prefix, defaults to this HA's name). Gmail / Microsoft 365 work with an app password.
2. Optional: **Configure → Notify service** – e.g. `notify.pushover`, a notify entity, a mobile app.
3. **Email & Health → Send test email**.

Subjects look like `[Smith Residence] Other Updates: Stopped: health check failed after Kitchen…`.

| Sent when | Setting |
|---|---|
| A run ended with a problem (failed / timed-out item, stopped, postponed, health check, too many interruptions) | Email – Problems, or Email – Run summary not Off |
| Every run | Email – Run summary = Every run |
| A watchdog gave up | Email – Problems |
| A watchdog rebooted the host (sent before the reboot) | Email – Watchdog host reboot |
| A run was postponed because of the UPS | Email – UPS on battery during a run |
| The day before a scheduled run, at *Email – Heads-up time* – what it would install, grouped by *Will install* / *Waiting – too new* / *Excluded* / *Skipped*. One email covers OS and Other Updates on the same day. Not sent if nothing would install | Email – Heads-up day before |

If sending fails, the *alerts are not being sent* Repair appears. If the integration itself fails to load it can't send anything – the self-update automation's load check covers that with an on-box notification.

---

## Watchdogs

Two kinds – **Add watchdog** asks which:

- **Add-on watchdog** – watches one entity and restarts one add-on when that entity stays down (e.g. a Zigbee2MQTT bridge).
- **Integration watchdog** – reloads one integration when its entities go unavailable but the integration still shows as loaded (see [below](#integration-watchdogs)).

### Adding (add-on watchdogs)
- **Configure → Find watchdogs** lists every Zigbee2MQTT bridge connection sensor (paired with the most likely Z2M add-on – unsure matches start unticked with ⚠) and enabled add-on *running* sensors for Mosquitto / Z-Wave JS / Zigbee / Matter. A sensor with **no add-on found** can't be created there (you get a message naming it) – use **Add watchdog** and pick the add-on.
- **Add watchdog** on the integration page: name, entity, *down* states, add-on, timings.
- Timings are on the watchdog's device page; **Reconfigure** changes name / entity / down states / add-on.

### Rules
- Only restarts its own add-on; nothing in the first 10 minutes after HA starts.
- **Holds off** while Core / OS / an add-on / a Marketplace item is installing (they restart what's being watched), while **coordinator firmware** is installing (SMLIGHT, ZBT-1 / ZBT-2, Yellow – all watchdogs, since HA can't tell which bridge a coordinator serves), and while an **OTA is running on its own network** (same Z2M bridge, ZHA or Z-Wave entry). Watchdogs for other networks keep working. If "in progress" sticks longer than *Run – Timeout per item*, the OTA is treated as dead and the watchdog acts.
- Host reboot only if *Restart – Reboot host if they keep failing* is on, after the restart limit, once per *Watchdogs – Host reboot at most every* across all watchdogs, never while installing or on UPS battery.

### Seeing what's happening
- **Watchdogs** sensor on the main device; **Status** shows *Watchdog: name down*.
- Live notification per watchdog (down → restarting → back online / gave up).
- The watchdog's device: status, last restart, restarts today; and the Logbook.

### Integration watchdogs

For integrations – often cloud ones like LG ThinQ – that lose their connection without noticing: the integration still shows as loaded, so Home Assistant never retries it, but its entities are all unavailable. The watchdog reloads it.

**Add watchdog → Reload an integration…**

| Field | Default | |
|---|---|---|
| Integration to reload | – | Type to search. Only integrations are listed – no groups, templates or other helpers – as *Title (Integration name)* |
| Counts as down when | All watched entities are unavailable | *All* is recommended: one appliance switched off (and offline) doesn't count. *Any* reloads when one watched entity is unavailable |
| Only watch these entities | empty = all of the integration's entities | A second step, listing only the chosen integration's entities. When watching all, its configuration entities (settings like a scan interval, which keep a value while the integration is disconnected) are skipped |

Timings (watchdog device page):

| Setting | Default | |
|---|---|---|
| Reload – Down for | 30 min | Cloud services blip; counted from startup too, so "still unavailable 30 min after a restart" reloads |
| Reload – Wait after a reload | 15 min | Time to sign in / reconnect before trying again |
| Reload – Maximum | 3 | Then it stops, raises a Repair and emails a problem alert; it starts again when the entities come back |
| Reload – Maximum within | 6 h | The period the maximum counts over |
| Reload – Only while the internet is up | On | Doesn't reload while the internet check is **off** (see below) |

**Internet check** – the box's internet check is the first **Ping (ICMP)** binary sensor on it, or whatever you pick in **gear → Internet check** (e.g. your router's WAN sensor). If a watchdog has the check on and there's nothing to check with, a Repair **Set up an internet check** appears – **Fix** sets up Home Assistant's Ping integration for an IP address (default `1.1.1.1`). Until then, and whenever the check is unavailable, the watchdog reloads as normal – a missing check never blocks a reload.

It **holds off** while anything is installing, and leaves alone an integration that isn't loaded (*retrying*, *failed*) – Home Assistant is already retrying that, and the Email & Health health report covers it. Integration watchdogs never reboot the host and aren't part of the update run's health checks. The device shows status, *Last reload* and *Reloads today*.

---

## Email & Health

One device for everything email. The email server, login and recipients stay in **gear → Email** (or a notify service in **gear → Notify service**).

**Controls**
- **Send emails** (off on new installs) and **Send app notifications** (off on new installs) – the main switches. Off: nothing goes out on that channel. On with nothing set up: a Repair (*Set up email* – Fix opens the email form; *Set up app notifications* – Fix picks the notify service).
- **Send test email** – always sends on every channel that's set up, main switches aside, so you can check the setup first.
- **Send report now** – the health report straight away, on the channels that are on: everything open right now, including what's newer than *Health – Alert after*, marked as new.

**App notifications** are a short version of each email: the subject as the title and a two- or three-line summary (e.g. *New: SwitchBot Bluetooth (2). New repairs: Z-Wave*). With a companion-app notify service (`notify.mobile_app_…`), tapping opens the right page (Settings → Repairs for health and watchdog alerts, the integration page for runs and the heads-up), and each kind replaces the previous one instead of piling up.

### Email settings – emails about this box

These choose what's sent – by email and as app notifications.

| Setting | Default | What it does |
|---|---|---|
| Email – Heads-up day before | On | The day before a scheduled run, email what it would install (see [Email](#email-and-notify-alerts)) |
| Email – Heads-up time | 07:30 | When the heads-up email goes out |
| Email – Problems | On | Email when something goes wrong |
| Email – Run summary | Problems only | Off / Problems only / Every run |
| Email – UPS on battery during a run | Off | Email when a run is postponed because of the UPS |
| Email – Watchdog host reboot | On | Email when a watchdog reboots the host |

### Health report

**Health – Watch integrations** watches the state of every integration entry; **Health – Watch repairs** watches everything in **Settings → Repairs** (any integration, regardless of *Pick list*; ignored Repairs are skipped). Both on by default – the report goes out while **Send emails** / **Send app notifications** is on.

**What counts as a problem:** an entry that *failed to set up, retrying*, *failed to set up*, hit a *migration error* or *failed to unload* – or an open Repair – for at least **Health – Alert after**. Entries you disabled are ignored, and nothing is judged in the first 15 minutes after Home Assistant starts. Shorter blips never appear in scheduled reports.

**Back to normal has to stick, too.** Something only counts as back to normal (or a Repair as resolved) once it has stayed working for *Health – Alert after*. An integration that keeps retrying – working for a minute, failing again – is **one** problem: it keeps its first start time, is reported as new once, and is listed again only with reminders. When it's really fixed, *Back to normal* shows one line for it, e.g. *working again since 05:54 – kept failing: down 17 times since Sun Dec 27*.

| Setting | Default | What it does |
|---|---|---|
| Health – Watch integrations | On | Report integrations that failed to set up |
| Health – Watch repairs | On | Report open Repairs |
| Health – Watch mode | All integrations | *All integrations* or *Pick list* (integrations only – Repairs are always all) |
| Health – Alert after | 60 min | How long a problem must last before a scheduled report lists it – and how long something must keep working before it's back to normal |
| Health – Report schedule | Daily | *Hourly* (on the hour), *Daily* or *Weekly* |
| Health – Report time | 07:00 | Used with *Daily* and *Weekly*, and for weekly reminders |
| Health – Report weekly day | Monday | Used with *Weekly* |
| Health – Back to normal | On | Recoveries and resolved Repairs are listed in the next report |
| Health – Reminders | Every report | *Off*, *Every report* (what's still failing / open is listed again) or *Weekly* |
| Health – Reminders day | Monday | Used with *Weekly* reminders, at *Health – Report time* |

**How schedule and reminders combine** – always one email per slot:

| Health – Report schedule | Health – Reminders | You get |
|---|---|---|
| Daily | Weekly (Monday) | New problems each morning; Monday's email also lists everything still failing |
| Hourly | Weekly (Monday) | New problems every hour, plus a reminder email on Monday at *Health – Report time* |
| Weekly (Monday) | Weekly (Monday) | One email on Mondays with everything |
| Weekly (Monday) | Weekly (Thursday) | Mondays: new problems and back to normal. Thursdays: only what's still failing – never new problems early |
| Weekly | Every report | The reminders come with each weekly email |

**Pick list:** every integration on the box gets **Health – *name*** (watch it) and **Health – *name* back to normal**, both **on** by default – turn off the ones you don't want. A new integration gets its switches (on) within the hour.

### The report

One email per schedule slot, only when there's something to say: **New problems**, **Still failing**, **Back to normal**, **New repairs**, **Repairs still open** and **Repairs resolved**, grouped by integration:

```
Subject: [Smith Residence] Health report: 1 new problem, 1 back to normal, 1 new repair

Health report – Smith Residence
Daily report – Sun Dec 6, 2026 at 07:00

NEW PROBLEMS (1)

SwitchBot Bluetooth – 2 of 13 entries
  - Front Door Lock
    Failed to set up, retrying – since 01:14 (5 h 46 min)
    Error: Device not found (AA:BB:CC:DD:EE:01)
  - Garage Curtain
    Failed to set up, retrying – since 01:14 (5 h 46 min)

BACK TO NORMAL (1)

UniFi Protect – 1 of 1 entry
  - Protect NVR
    Working again at 01:59 – was down 45 min (01:14–01:59)

NEW REPAIRS (1)

Z-Wave
  - Node 12 is dead
    Error – since 02:10 (4 h 50 min)

Where to look: Settings → Devices & services, and Settings → Repairs.
```

*Hourly* with *Health – Reminders* = *Every report* means an email every hour while something stays broken – use *Weekly* reminders to avoid that.

## Entities

| Entity | Notes |
|---|---|
| `sensor.auto_maintenance_status` | OK / Watchdog: … down / Updating / Attention needed / Integration update available. Attributes: version, integration update entity, Repairs, email status, modules |
| `binary_sensor.auto_maintenance_updating` | On while anything installs or a run is active |
| `binary_sensor.auto_maintenance_on_ups_battery` | From the UPS picked in the gear |
| `sensor.auto_maintenance_watchdogs` | All OK / name: status / N down |
| `button.auto_maintenance_run_all_now` / `…_run_all_now_ignore_release_ages` | OS Updates, then Other Updates (following / ignoring release ages) |
| `switch.auto_maintenance_os_updates_auto_update` / `…_other_updates_auto_update` | Pause / resume each schedule |
| `sensor.auto_maintenance_os_updates_status` / `…_other_updates_status` | Idle / Installing / Waiting… / Finished / Stopped / Unfinished. Attributes: `now` (per lane), last run, `history` |
| `sensor.auto_maintenance_os_updates_next_run` / `…_other_updates_next_run` | Next start; attribute `note` explains it |
| `sensor.auto_maintenance_os_updates_pending_updates` / `…_other_updates_pending_updates` | Will install; attribute `preview` |
| `button.auto_maintenance_os_updates_run_now` / `…_other_updates_run_now`, `…_os_updates_stop` / `…_other_updates_stop` | |
| `button.auto_maintenance_os_updates_schedule_reset_this_month_s_run` / `…_other_updates_…` | Schedule – Reset this month's run |
| `select.auto_maintenance_other_updates_integrations_<domain>_mode` | Off / Night window / Any time |
| `number.auto_maintenance_other_updates_integrations_<domain>_minimum_release_age` | Days |
| `number.auto_maintenance_other_updates_integrations_<domain>_order` | 1–10 |
| `number.auto_maintenance_other_updates_add_ons_order` / `…_marketplace_order` | 1–10 |
| `switch.auto_maintenance_other_updates_marketplace_update`, `number.…_marketplace_minimum_release_age` | Marketplace update on/off, age |
| `switch.auto_maintenance_utilities_reboot_monthly`, `sensor.auto_maintenance_utilities_reboot_next` / `…_reboot_last`, `button.auto_maintenance_utilities_reboot_now` | Utilities |
| `switch.auto_maintenance_watchdog_<name>_watching` + its sensors and timings | Per watchdog |
| `sensor.auto_maintenance_email_health_problems` | Health problems (entries failing past *Health – Alert after*). Attributes: `problems`, `waiting`, `repairs_count`, `repairs`, `back_to_normal_next_report`, `last_report` |
| `button.auto_maintenance_email_health_send_report_now` / `button.auto_maintenance_email_health_send_test` | Send report now / Send test email |
| `switch.auto_maintenance_email_health_<domain>` / `…_back_to_normal` | Pick list switches |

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
| Home Assistant Core update failed | Core (or its backup) failed | After Core updates |
| *Item* keeps failing to update | 3 months in a row | After it installs |
| Watchdog *name* gave up | Restart limit reached | When the entity recovers |
| HA Auto Maintenance update not installed | A new version waited 3+ days in the Marketplace | After it's installed |
| Automatic backups aren't set up | Home Assistant's automatic backups are off / never set up (read only – nothing is changed; updates still run) | Within an hour of setting them up (link in the Repair) |
| Host reboot not available | Host reboot asked for on a non-HAOS box | Change the type |
| Update run health check failed | Before starting / after an update / after a restart | After the next check passes |
| Maintenance reboot is close to update night | Within 24 h of an update window | When moved |
| Alerts are not being sent | Email / notify failed | After the next alert is sent |
| Install HA Auto Maintenance 0.3.6 first | 0.4.0 on a box that never ran 0.3.6 (it doesn't load) | When it loads |

---

## Recommended setup

After adding the integration:

1. **Email** (gear → Email): an account for alerts with an **app password** (Gmail / Microsoft 365), and a **Location name** – it starts every subject, so you can tell boxes apart. Press **Send test email** on the Email & Health device.
2. **Watchdogs** (gear → Find watchdogs): tick each Zigbee2MQTT bridge with its add-on. Add Mosquitto / Z-Wave JS if you use them.
3. **UPS** (gear → UPS), if Home Assistant knows about your UPS.
4. **Automatic backups**: set them up in Settings → System → Backups (otherwise a Repair reminds you).
5. **Other Updates → Integrations**: check each integration's dropdown and order; disable or exclude anything that must not update.
6. **Schedule**: check the day and times on OS Updates, Other Updates and Utilities.
7. After the first run: check the summary (notification / email) and the status history. If anything looks off, **Download diagnostics**.

## Keeping this integration updated

Update HA Auto Maintenance from **Settings → Marketplace** like anything else, then restart Home Assistant. It never updates itself during a run.

**Self Update automation** – the integration can create an automation that does this for you: **gear → Self Update automation**, or **Fix** on the *Keep HA Auto Maintenance up to date* Repair. It's a normal automation (**HA Auto Maintenance – Self Update** in Settings → Automations, with a green **Maintenance** label, in the **Maintenance** category) you can view, edit or turn off. Nightly at 12:15am, if the Marketplace shows a new release, it takes a partial backup, installs it and restarts Home Assistant – only when something was installed, and never while updates are installing or on UPS battery. After every start it checks the integration loaded. Its version is the first thing in its description; when a release carries a newer one, a Repair offers to replace it (your edits to it are replaced). It's written to `automations.yaml`, the file the automation editor uses.

If you'd rather write your own, use `update.ha_auto_maintenance` (or the entity in the `integration_update_entity` attribute of `sensor.auto_maintenance_status`), and only install while `binary_sensor.auto_maintenance_updating` is **off** – it stays on while a run is going, including *Any time* firmware. If a new version waits more than 3 days, a Repair says so.

## Troubleshooting

- **Diagnostics**: *Settings → Devices & services → HA Auto Maintenance → ⋮ → Download diagnostics* gives one file with run state and history, preview, every integration's mode / age / order / lane, release-age clocks, watchdogs, UPS and email status, and open Repairs. Passwords, the SMTP login and server, email addresses and the location name are removed. Attach it when reporting a problem.
- **Logbook**: filter by *HA Auto Maintenance*.
- **Last run / lanes**: attributes of `sensor.auto_maintenance_other_updates_status` (`now`, `last_run_items`, `history`).
- **Debug logs**:
  ```yaml
  logger:
    logs:
      custom_components.ha_auto_maintenance: debug
  ```
- **A run seems stuck**: press **Stop** on that device. "Updating" is always worked out live.
- **No emails**: check the *alerts are not being sent* Repair and the `last_email_error` attribute of the status sensor; use **Send test email**.

## Upgrading to 0.4.0

0.4.0 no longer carries the code that moved settings and entity IDs from older versions, so it only loads on a box that ran **0.3.6**. Going from 0.3.6 to 0.4.0 changes nothing you set up.

A box that skipped 0.3.6 doesn't load and shows the Repair *Install HA Auto Maintenance 0.3.6 first*. In **Settings → Marketplace** open **HA Auto Maintenance** → **⋮** → **Redownload**, pick **0.3.6**, restart Home Assistant, let it start once, then update to 0.4.0 again.

Before updating a box:
1. Check it's on 0.3.6 (Settings → Devices & services → HA Auto Maintenance).
2. If the old `plotav_*` update / utility automations are still there, delete them. 0.4.0 no longer warns about them, and it no longer looks for the old PlotAV Self Update.
3. Dashboards, automations and scripts of your own that still use `ha_auto_maintenance_…` entity IDs need the new ones ([Entity IDs](#entity-ids-from-036)).
4. **Download diagnostics**: `rename_check` should list only IDs you renamed on purpose.

## Changelog

See [CHANGELOG.md](CHANGELOG.md).

## Entity IDs from 0.3.6

Every ID moved once in 0.3.6 (IDs you had renamed yourself stayed). `<integration>` is the integration's domain, `<name>` the watchdog's name.

| Before 0.3.6 | From 0.3.6 |
|:--|:--|
| `binary_sensor.ha_auto_maintenance_on_battery` | `binary_sensor.auto_maintenance_on_ups_battery` |
| `binary_sensor.ha_auto_maintenance_updating` | `binary_sensor.auto_maintenance_updating` |
| `button.ha_auto_maintenance_email_send_test` | `button.auto_maintenance_email_health_send_test` |
| `button.ha_auto_maintenance_health_send_report_now` | `button.auto_maintenance_email_health_send_report_now` |
| `button.ha_auto_maintenance_os_reset_run` | `button.auto_maintenance_os_updates_schedule_reset_this_month_s_run` |
| `button.ha_auto_maintenance_os_run_now` | `button.auto_maintenance_os_updates_run_now` |
| `button.ha_auto_maintenance_os_stop` | `button.auto_maintenance_os_updates_stop` |
| `button.ha_auto_maintenance_other_reset_run` | `button.auto_maintenance_other_updates_schedule_reset_this_month_s_run` |
| `button.ha_auto_maintenance_other_run_now` | `button.auto_maintenance_other_updates_run_now` |
| `button.ha_auto_maintenance_other_stop` | `button.auto_maintenance_other_updates_stop` |
| `button.ha_auto_maintenance_reboot_now` | `button.auto_maintenance_utilities_reboot_now` |
| `number.ha_auto_maintenance_health_alert_after` | `number.auto_maintenance_email_health_alert_after` |
| `number.ha_auto_maintenance_os_day` | `number.auto_maintenance_os_updates_schedule_day_of_month` |
| `number.ha_auto_maintenance_os_release_age` | `number.auto_maintenance_os_updates_release_age_minimum` |
| `number.ha_auto_maintenance_os_release_age_catchup` | `number.auto_maintenance_os_updates_release_age_catch_up_x_age` |
| `number.ha_auto_maintenance_os_retry_nights` | `number.auto_maintenance_os_updates_schedule_retry_nights` |
| `number.ha_auto_maintenance_other_addon_age` | `number.auto_maintenance_other_updates_add_ons_minimum_release_age` |
| `number.ha_auto_maintenance_other_addon_order` | `number.auto_maintenance_other_updates_add_ons_order` |
| `number.ha_auto_maintenance_other_day` | `number.auto_maintenance_other_updates_schedule_day_of_month` |
| `number.ha_auto_maintenance_other_follow_hours` | `number.auto_maintenance_other_updates_schedule_hours_after_os_updates` |
| `number.ha_auto_maintenance_other_integration_<integration>_age` | `number.auto_maintenance_other_updates_integrations_<integration>_minimum_release_age` |
| `number.ha_auto_maintenance_other_integration_<integration>_order` | `number.auto_maintenance_other_updates_integrations_<integration>_order` |
| `number.ha_auto_maintenance_other_marketplace_age` | `number.auto_maintenance_other_updates_marketplace_minimum_release_age` |
| `number.ha_auto_maintenance_other_marketplace_order` | `number.auto_maintenance_other_updates_marketplace_order` |
| `number.ha_auto_maintenance_other_release_age_catchup` | `number.auto_maintenance_other_updates_release_age_catch_up_x_age` |
| `number.ha_auto_maintenance_other_retry_nights` | `number.auto_maintenance_other_updates_schedule_retry_nights` |
| `number.ha_auto_maintenance_other_run_anytime_days` | `number.auto_maintenance_other_updates_run_any_time_keeps_going_for` |
| `number.ha_auto_maintenance_other_run_pause` | `number.auto_maintenance_other_updates_run_pause_between_items` |
| `number.ha_auto_maintenance_other_run_timeout` | `number.auto_maintenance_other_updates_run_timeout_per_item` |
| `number.ha_auto_maintenance_reboot_day` | `number.auto_maintenance_utilities_reboot_day_of_month` |
| `number.ha_auto_maintenance_reboot_skip_days` | `number.auto_maintenance_utilities_reboot_skip_if_rebooted_within` |
| `number.ha_auto_maintenance_runs_health_wait` | `number.auto_maintenance_runs_health_wait_time` |
| `number.ha_auto_maintenance_runs_max_resumes` | `number.auto_maintenance_runs_maximum_resume_attempts` |
| `number.ha_auto_maintenance_watchdog_host_reboot_hours` | `number.auto_maintenance_utilities_watchdogs_host_reboot_at_most_every` |
| `number.ha_auto_maintenance_watchdog_<name>_reload_max_within` | `number.auto_maintenance_watchdog_<name>_reload_maximum_within` |
| `number.ha_auto_maintenance_watchdog_<name>_restart_cooldown` | `number.auto_maintenance_watchdog_<name>_reload_wait_after_a_reload` |
| `number.ha_auto_maintenance_watchdog_<name>_restart_cooldown` | `number.auto_maintenance_watchdog_<name>_restart_cooldown` |
| `number.ha_auto_maintenance_watchdog_<name>_restart_down_for` | `number.auto_maintenance_watchdog_<name>_reload_down_for` |
| `number.ha_auto_maintenance_watchdog_<name>_restart_down_for` | `number.auto_maintenance_watchdog_<name>_restart_down_for` |
| `number.ha_auto_maintenance_watchdog_<name>_restart_max_per_hour` | `number.auto_maintenance_watchdog_<name>_reload_maximum` |
| `number.ha_auto_maintenance_watchdog_<name>_restart_max_per_hour` | `number.auto_maintenance_watchdog_<name>_restart_maximum_per_hour` |
| `select.ha_auto_maintenance_email_run_summary` | `select.auto_maintenance_email_health_run_summary` |
| `select.ha_auto_maintenance_health_reminders` | `select.auto_maintenance_email_health_reminders` |
| `select.ha_auto_maintenance_health_reminders_day` | `select.auto_maintenance_email_health_reminders_day` |
| `select.ha_auto_maintenance_health_report_schedule` | `select.auto_maintenance_email_health_report_schedule` |
| `select.ha_auto_maintenance_health_report_weekly_day` | `select.auto_maintenance_email_health_report_weekly_day` |
| `select.ha_auto_maintenance_health_watch_mode` | `select.auto_maintenance_email_health_watch_mode` |
| `select.ha_auto_maintenance_other_dashboard_edit` | `select.auto_maintenance_other_updates_dashboard_edit` |
| `select.ha_auto_maintenance_other_integration_<integration>_mode` | `select.auto_maintenance_other_updates_integrations_<integration>_mode` |
| `select.ha_auto_maintenance_reboot_type` | `select.auto_maintenance_utilities_reboot_type` |
| `select.ha_auto_maintenance_watchdog_dashboard_edit` | `select.auto_maintenance_utilities_watchdogs_dashboard_edit` |
| `sensor.ha_auto_maintenance_health_problems` | `sensor.auto_maintenance_email_health_problems` |
| `sensor.ha_auto_maintenance_os_next_run` | `sensor.auto_maintenance_os_updates_next_run` |
| `sensor.ha_auto_maintenance_os_pending` | `sensor.auto_maintenance_os_updates_pending_updates` |
| `sensor.ha_auto_maintenance_os_status` | `sensor.auto_maintenance_os_updates_status` |
| `sensor.ha_auto_maintenance_other_next_run` | `sensor.auto_maintenance_other_updates_next_run` |
| `sensor.ha_auto_maintenance_other_pending` | `sensor.auto_maintenance_other_updates_pending_updates` |
| `sensor.ha_auto_maintenance_other_status` | `sensor.auto_maintenance_other_updates_status` |
| `sensor.ha_auto_maintenance_reboot_last` | `sensor.auto_maintenance_utilities_reboot_last` |
| `sensor.ha_auto_maintenance_reboot_next` | `sensor.auto_maintenance_utilities_reboot_next` |
| `sensor.ha_auto_maintenance_status` | `sensor.auto_maintenance_status` |
| `sensor.ha_auto_maintenance_watchdog_<name>_last_reload` | `sensor.auto_maintenance_watchdog_<name>_last_reload` |
| `sensor.ha_auto_maintenance_watchdog_<name>_reloads_today` | `sensor.auto_maintenance_watchdog_<name>_reloads_today` |
| `sensor.ha_auto_maintenance_watchdog_<name>_last_restart` | `sensor.auto_maintenance_watchdog_<name>_last_restart` |
| `sensor.ha_auto_maintenance_watchdog_<name>_restarts_today` | `sensor.auto_maintenance_watchdog_<name>_restarts_today` |
| `sensor.ha_auto_maintenance_watchdog_<name>_status` | `sensor.auto_maintenance_watchdog_<name>_status` |
| `sensor.ha_auto_maintenance_watchdogs` | `sensor.auto_maintenance_watchdogs` |
| `switch.ha_auto_maintenance_app_notifications_enabled` | `switch.auto_maintenance_email_health_send_app_notifications` |
| `switch.ha_auto_maintenance_dashboard` | `switch.auto_maintenance_dashboard_show_in_sidebar` |
| `switch.ha_auto_maintenance_email_enabled` | `switch.auto_maintenance_email_health_send_emails` |
| `switch.ha_auto_maintenance_email_heads_up` | `switch.auto_maintenance_email_health_heads_up_day_before` |
| `switch.ha_auto_maintenance_email_problems` | `switch.auto_maintenance_email_health_problems` |
| `switch.ha_auto_maintenance_email_ups_on_battery` | `switch.auto_maintenance_email_health_ups_on_battery_during_a_run` |
| `switch.ha_auto_maintenance_email_watchdog_host_reboot` | `switch.auto_maintenance_email_health_watchdog_host_reboot` |
| `switch.ha_auto_maintenance_health_<integration>` | `switch.auto_maintenance_email_health_<integration>` |
| `switch.ha_auto_maintenance_health_<integration>_back_to_normal` | `switch.auto_maintenance_email_health_<integration>_back_to_normal` |
| `switch.ha_auto_maintenance_health_watch_integrations` | `switch.auto_maintenance_email_health_watch_integrations` |
| `switch.ha_auto_maintenance_health_watch_repairs` | `switch.auto_maintenance_email_health_watch_repairs` |
| `switch.ha_auto_maintenance_notifications_keep_summary` | `switch.auto_maintenance_notifications_keep_summary` |
| `switch.ha_auto_maintenance_notifications_progress` | `switch.auto_maintenance_notifications_progress` |
| `switch.ha_auto_maintenance_notifications_watchdogs` | `switch.auto_maintenance_notifications_watchdogs` |
| `switch.ha_auto_maintenance_os_auto_update` | `switch.auto_maintenance_os_updates_auto_update` |
| `switch.ha_auto_maintenance_os_core_backup` | `switch.auto_maintenance_os_updates_core_back_up_first` |
| `switch.ha_auto_maintenance_os_core_update` | `switch.auto_maintenance_os_updates_core_update` |
| `switch.ha_auto_maintenance_os_os_update` | `switch.auto_maintenance_os_updates_os_update` |
| `switch.ha_auto_maintenance_other_addon_backup` | `switch.auto_maintenance_other_updates_add_ons_back_up_first` |
| `switch.ha_auto_maintenance_other_addons_update` | `switch.auto_maintenance_other_updates_add_ons_update` |
| `switch.ha_auto_maintenance_other_auto_update` | `switch.auto_maintenance_other_updates_auto_update` |
| `switch.ha_auto_maintenance_other_follow_os` | `switch.auto_maintenance_other_updates_schedule_follow_os_updates` |
| `switch.ha_auto_maintenance_other_marketplace_update` | `switch.auto_maintenance_other_updates_marketplace_update` |
| `switch.ha_auto_maintenance_other_run_reboot` | `switch.auto_maintenance_other_updates_run_reboot_after_add_ons_marketplace` |
| `switch.ha_auto_maintenance_reboot_monthly` | `switch.auto_maintenance_utilities_reboot_monthly` |
| `switch.ha_auto_maintenance_runs_health_check` | `switch.auto_maintenance_runs_health_check_after_each_update` |
| `switch.ha_auto_maintenance_watchdog_<name>_reload_internet_check` | `switch.auto_maintenance_watchdog_<name>_reload_only_while_the_internet_is_up` |
| `switch.ha_auto_maintenance_watchdog_<name>` | `switch.auto_maintenance_watchdog_<name>_watching` |
| `switch.ha_auto_maintenance_watchdog_<name>_restart_reboot_host` | `switch.auto_maintenance_watchdog_<name>_restart_reboot_host_if_they_keep_failing` |
| `time.ha_auto_maintenance_email_heads_up_time` | `time.auto_maintenance_email_health_heads_up_time` |
| `time.ha_auto_maintenance_health_report_time` | `time.auto_maintenance_email_health_report_time` |
| `time.ha_auto_maintenance_os_start` | `time.auto_maintenance_os_updates_schedule_start_time` |
| `time.ha_auto_maintenance_os_stop` | `time.auto_maintenance_os_updates_schedule_stop_by_time` |
| `time.ha_auto_maintenance_other_start` | `time.auto_maintenance_other_updates_schedule_start_time` |
| `time.ha_auto_maintenance_other_stop` | `time.auto_maintenance_other_updates_schedule_stop_by_time` |
| `time.ha_auto_maintenance_reboot_time` | `time.auto_maintenance_utilities_reboot_time` |
