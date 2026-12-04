"""Progress notifications and logbook entries."""

from __future__ import annotations

from homeassistant.components import persistent_notification
from homeassistant.core import HomeAssistant

from .const import CONF_KEEP_SUMMARY, CONF_NOTIFY, DOMAIN, NAME

EVENT_LOGBOOK_ENTRY = "logbook_entry"


class Tracker:
    """Writes the in-place progress notification and logbook entries."""

    def __init__(self, hass: HomeAssistant, options: dict) -> None:
        self.hass = hass
        self.options = options

    @staticmethod
    def nid(key: str) -> str:
        """Notification id for a progress key."""
        return f"{DOMAIN}_{key}"

    def log(self, message: str, entity_id: str | None = None) -> None:
        """Write a logbook entry (works without importing the logbook)."""
        data = {"name": NAME, "message": message, "domain": DOMAIN}
        if entity_id:
            data["entity_id"] = entity_id
        self.hass.bus.async_fire(EVENT_LOGBOOK_ENTRY, data)

    def progress(
        self,
        key: str,
        title: str,
        message: str,
        step: int | None = None,
        total: int | None = None,
        done: bool = False,
    ) -> None:
        """Create or update a progress notification in place."""
        if not self.options.get(CONF_NOTIFY, True):
            return
        if done and not self.options.get(CONF_KEEP_SUMMARY, True):
            self.dismiss(key)
            return
        lines = []
        if step is not None and total:
            filled = round(10 * min(step, total) / total)
            lines.append(f"`{'█' * filled}{'░' * (10 - filled)}` {step}/{total}")
        lines.append(message)
        persistent_notification.async_create(
            self.hass, "\n\n".join(lines), title=title, notification_id=self.nid(key)
        )

    def dismiss(self, key: str) -> None:
        """Remove a progress notification."""
        persistent_notification.async_dismiss(self.hass, self.nid(key))
