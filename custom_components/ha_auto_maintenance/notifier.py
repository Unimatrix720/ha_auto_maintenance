"""Email (built-in SMTP) and notify-service alerts.

Sent from the client's box straight to the SMTP server configured in the gear
– nothing about any particular server is in this code.
"""

from __future__ import annotations

from email.message import EmailMessage
import logging
import smtplib
import ssl
from typing import TYPE_CHECKING

from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir

from .const import (
    CONF_APP_ENABLED,
    CONF_EMAIL_ENABLED,
    CONF_EMAIL_FROM,
    CONF_EMAIL_TO,
    CONF_LOCATION_NAME,
    CONF_NOTIFY_SERVICE,
    CONF_SMTP_HOST,
    CONF_SMTP_PASSWORD,
    CONF_SMTP_PORT,
    CONF_SMTP_SECURITY,
    CONF_SMTP_USER,
    DOMAIN,
    ISSUE_EMAIL_FAILED,
    NAME,
    SMTP_SSL,
    SMTP_STARTTLS,
)

if TYPE_CHECKING:
    from .manager import Manager

_LOGGER = logging.getLogger(__name__)
SMTP_TIMEOUT = 20


def recipients(value) -> list[str]:
    if isinstance(value, list):
        items = value
    else:
        items = str(value or "").replace(";", ",").split(",")
    return [i.strip() for i in items if i and i.strip()]


APP_MAX = 240  # characters in an app notification


def short_text(body: str, lines: int = 3) -> str:
    """A short version of an email for an app notification: its first few
    lines with something in them."""
    picked = []
    for line in str(body).splitlines():
        line = line.strip(" -–")
        if line and not line.startswith(("Where to look", "HA Auto Maintenance")):
            picked.append(line)
        if len(picked) >= lines:
            break
    text = " · ".join(picked)
    return text if len(text) <= APP_MAX else text[: APP_MAX - 1].rstrip() + "…"


class Notifier:
    """Sends alerts by email and/or a notify service."""

    def __init__(self, hass: HomeAssistant, manager: Manager) -> None:
        self.hass = hass
        self.mgr = manager
        self.last_error: str | None = None
        self.sent = 0

    @property
    def options(self) -> dict:
        return self.mgr.options

    @property
    def email_configured(self) -> bool:
        return bool(self.options.get(CONF_SMTP_HOST) and recipients(self.options.get(CONF_EMAIL_TO)))

    @property
    def notify_configured(self) -> bool:
        return bool(self.options.get(CONF_NOTIFY_SERVICE))

    @property
    def email_active(self) -> bool:
        """Send emails is on and email is set up."""
        return bool(self.options.get(CONF_EMAIL_ENABLED)) and self.email_configured

    @property
    def app_active(self) -> bool:
        """Send app notifications is on and a notify service is set."""
        return bool(self.options.get(CONF_APP_ENABLED)) and self.notify_configured

    @property
    def configured(self) -> bool:
        """Anything will actually be sent (a main switch on and set up)."""
        return self.email_active or self.app_active

    @property
    def set_up(self) -> bool:
        """Email or a notify service is set up (switches aside) – for the test."""
        return self.email_configured or self.notify_configured

    def location(self) -> str:
        return self.options.get(CONF_LOCATION_NAME) or self.hass.config.location_name or "Home Assistant"

    def send(self, subject: str, body: str, **kw) -> None:
        """Fire and forget (errors -> log + Repair)."""
        if not self.configured:
            return
        self.hass.async_create_task(self.async_send(subject, body, **kw))

    async def async_send(
        self, subject: str, body: str, footer: bool = True, *,
        short: str | None = None, kind: str = "alert", url: str | None = None, test: bool = False,
    ) -> bool:
        """Send now on the channels that are on (a test: every channel that's
        set up). The app gets a short version. True if every channel worked."""
        full_subject = f"[{self.location()}] {subject}"
        text = f"{body}\n\n– {NAME} on {self.location()}" if footer else body
        email = self.email_configured if test else self.email_active
        app = self.notify_configured if test else self.app_active
        errors: list[str] = []
        if email:
            try:
                await self.hass.async_add_executor_job(self._smtp_send, full_subject, text)
            except Exception as err:  # noqa: BLE001
                errors.append(f"email: {err}")
        if app:
            try:
                await self._notify(full_subject, short or short_text(body), kind, url)
            except Exception as err:  # noqa: BLE001
                errors.append(f"notify: {err}")
        if errors:
            self.last_error = "; ".join(errors)
            _LOGGER.warning("Alert not sent: %s", self.last_error)
            ir.async_create_issue(
                self.hass, DOMAIN, ISSUE_EMAIL_FAILED, is_fixable=False, severity=ir.IssueSeverity.WARNING,
                translation_key=ISSUE_EMAIL_FAILED, translation_placeholders={"error": self.last_error[:300]},
            )
            return False
        self.last_error = None
        self.sent += 1
        ir.async_delete_issue(self.hass, DOMAIN, ISSUE_EMAIL_FAILED)
        return True

    def _smtp_send(self, subject: str, text: str) -> None:
        o = self.options
        host = o[CONF_SMTP_HOST]
        port = int(o.get(CONF_SMTP_PORT) or 587)
        security = o.get(CONF_SMTP_SECURITY) or SMTP_STARTTLS
        sender = o.get(CONF_EMAIL_FROM) or o.get(CONF_SMTP_USER) or f"ha-auto-maintenance@{host}"
        msg = EmailMessage()
        msg["Subject"] = subject
        msg["From"] = sender
        msg["To"] = ", ".join(recipients(o.get(CONF_EMAIL_TO)))
        msg.set_content(text)
        context = ssl.create_default_context()
        if security == SMTP_SSL:
            server = smtplib.SMTP_SSL(host, port, timeout=SMTP_TIMEOUT, context=context)
        else:
            server = smtplib.SMTP(host, port, timeout=SMTP_TIMEOUT)
        try:
            server.ehlo()
            if security == SMTP_STARTTLS:
                server.starttls(context=context)
                server.ehlo()
            if o.get(CONF_SMTP_USER):
                server.login(o[CONF_SMTP_USER], o.get(CONF_SMTP_PASSWORD) or "")
            server.send_message(msg)
        finally:
            try:
                server.quit()
            except Exception:  # noqa: BLE001
                pass

    async def _notify(self, subject: str, text: str, kind: str = "alert", url: str | None = None) -> None:
        target = str(self.options[CONF_NOTIFY_SERVICE]).strip()
        if target.startswith("notify.") and self.hass.states.get(target) is not None:
            # notify entity (new style): title and text only
            await self.hass.services.async_call(
                "notify", "send_message", {"entity_id": target, "title": subject, "message": text}, blocking=True
            )
            return
        service = target.removeprefix("notify.")
        data: dict = {"title": subject, "message": text}
        if service.startswith("mobile_app_"):
            # companion app: replace the previous alert of this kind, open the right page on tap
            extra: dict = {"tag": f"ha_auto_maintenance_{kind}", "group": "ha_auto_maintenance"}
            if url:
                extra.update(url=url, clickAction=url)
            data["data"] = extra
        await self.hass.services.async_call("notify", service, data, blocking=True)

    def notify_targets(self) -> list[str]:
        """notify.* services and notify entities on this box."""
        out = [f"notify.{s}" for s in self.hass.services.async_services_for_domain("notify") if s not in ("send_message", "persistent_notification")]
        out += [s.entity_id for s in self.hass.states.async_all("notify")]
        return sorted(set(out))
