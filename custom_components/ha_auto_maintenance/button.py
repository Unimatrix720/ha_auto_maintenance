"""Buttons."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import HamConfigEntry
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity import EntityCategory

from .const import DOMAIN, UPD_OS
from .entity import DEV_CORE, DEV_IHN, DEV_OS, DEV_OTHER, DEV_UTILITIES, HamEntity
from .manager import Manager
from .updates import Updater


async def async_setup_entry(
    hass: HomeAssistant, entry: HamConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    mgr = entry.runtime_data
    entities: list[ButtonEntity] = [TestEmailButton(mgr)]
    for upd in mgr.active_updaters:
        entities += [RunButton(mgr, upd), StopButton(mgr, upd), ResetRunButton(mgr, upd)]
    if mgr.reboot_module:
        entities.append(RebootNowButton(mgr))
    entities.append(IhnReportButton(mgr))
    entities.append(DashboardYamlButton(mgr))
    async_add_entities(entities)
    mgr_ = entry.runtime_data
    mgr_.platforms_ok.add("button")

class _Button(HamEntity, ButtonEntity):
    _domain = "button"


class RunButton(_Button):
    _attr_icon = "mdi:play"

    def __init__(self, mgr: Manager, upd: Updater) -> None:
        dev = DEV_OS if upd.kind == UPD_OS else DEV_OTHER
        super().__init__(mgr, dev, f"{upd.kind}_run_now", "Run now", f"{upd.kind}_run_now")
        self.upd = upd

    async def async_press(self) -> None:
        if not self.upd.start(kind="manual"):
            self.mgr.tracker.log(f"{self.upd.title}: Run now pressed, but a run is already going")


class StopButton(_Button):
    _attr_icon = "mdi:stop"

    def __init__(self, mgr: Manager, upd: Updater) -> None:
        dev = DEV_OS if upd.kind == UPD_OS else DEV_OTHER
        super().__init__(mgr, dev, f"{upd.kind}_stop", "Stop", f"{upd.kind}_stop")
        self.upd = upd

    async def async_press(self) -> None:
        self.upd.request_stop()


class ResetRunButton(_Button):
    """Schedule – Reset this month's run: lets the schedule fire again at the
    day / start time that's set now (for testing a new time)."""

    _attr_icon = "mdi:calendar-refresh"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, mgr: Manager, upd: Updater) -> None:
        dev = DEV_OS if upd.kind == UPD_OS else DEV_OTHER
        super().__init__(mgr, dev, f"{upd.kind}_reset_run", "Schedule – Reset this month's run", f"{upd.kind}_reset_run")
        self.upd = upd

    async def async_press(self) -> None:
        self.upd.reset_month()


class IhnReportButton(_Button):
    """Integration Health Notifications: send the report now (always sends,
    even with nothing to report)."""

    _attr_icon = "mdi:email-fast-outline"

    def __init__(self, mgr: Manager) -> None:
        super().__init__(mgr, DEV_IHN, "ihn_send_report", "Send report now", "health_send_report_now")

    async def async_press(self) -> None:
        if not self.mgr.notifier.configured:
            raise HomeAssistantError(
                "Send emails and Send app notifications are off, or not set up (Email & Health → Controls)."
            )
        await self.mgr.ihn.async_report("Manual", manual=True)


class TestEmailButton(_Button):
    _attr_icon = "mdi:email-check-outline"

    def __init__(self, mgr: Manager) -> None:
        # next to Send report now (Controls), on the Email & Health device
        super().__init__(mgr, DEV_IHN, "send_test_email", "Send test email", "email_send_test")

    async def async_press(self) -> None:
        if not self.mgr.notifier.set_up:
            raise HomeAssistantError("Set up email (Configure → Email) or a notify service (Configure → Notify service) first.")
        # a test always goes out on every channel that's set up, main switches aside
        ok = await self.mgr.notifier.async_send(
            "Test email", "This is a test from HA Auto Maintenance. If you can read this, alerts will reach you.",
            short="Test from HA Auto Maintenance – app notifications work.", kind="test", test=True,
        )
        if not ok:
            raise HomeAssistantError(f"Not sent: {self.mgr.notifier.last_error}")
        self.mgr.async_notify_entities()


class RebootNowButton(_Button):
    _attr_icon = "mdi:restart"

    def __init__(self, mgr: Manager) -> None:
        super().__init__(mgr, DEV_UTILITIES, "reboot_now", "Reboot – Now", "reboot_now")

    async def async_press(self) -> None:
        await self.mgr.reboot.async_attempt(scheduled=False)


class DashboardYamlButton(_Button):
    """Dashboard – Get YAML: a notification with a one-hour download link."""

    _attr_icon = "mdi:file-download-outline"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, mgr: Manager) -> None:
        super().__init__(mgr, DEV_CORE, "dashboard_yaml", "Dashboard – Get YAML", "dashboard_get_yaml")

    async def async_press(self) -> None:
        from homeassistant.components import persistent_notification

        from .dashboard import EXPORT_URL, export_link

        link = export_link(self.mgr, EXPORT_URL)
        persistent_notification.async_create(
            self.hass,
            f"[Download the dashboard YAML]({link}) – works for one hour.\n\n"
            f"Paste it into the Raw configuration editor of a dashboard with the URL **{EXPORT_URL}**. "
            "For another URL use the gear: Configure → Dashboard YAML.",
            title="Auto Maintenance dashboard YAML",
            notification_id=f"{DOMAIN}_dashboard_yaml",
        )
