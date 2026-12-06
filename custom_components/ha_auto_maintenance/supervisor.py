"""Thin, failure-tolerant wrapper around the Supervisor (hassio) integration.

Everything here returns a safe default when the box is not running the
Supervisor (Container / Core installs) or the hassio integration has not
loaded yet.
"""

from __future__ import annotations

from datetime import datetime, timezone
import logging
from typing import Any

from homeassistant.core import HomeAssistant

_LOGGER = logging.getLogger(__name__)


def is_supervised(hass: HomeAssistant) -> bool:
    """Return True when Home Assistant runs under the Supervisor."""
    try:
        from homeassistant.helpers.hassio import is_hassio

        return bool(is_hassio(hass))
    except Exception:  # noqa: BLE001
        return False


def is_haos(hass: HomeAssistant) -> bool:
    """Return True when the host is Home Assistant OS."""
    if not is_supervised(hass):
        return False
    try:
        from homeassistant.components.hassio import get_os_info

        info = get_os_info(hass)
    except Exception:  # noqa: BLE001
        return True  # supervised but info not loaded yet - assume HAOS
    if info is None:
        return True
    return bool(info.get("board") or info.get("version"))


def os_version(hass: HomeAssistant) -> str | None:
    """The Home Assistant OS version that is running right now."""
    if not is_supervised(hass):
        return None
    try:
        from homeassistant.components.hassio import get_os_info

        info = get_os_info(hass) or {}
    except Exception:  # noqa: BLE001
        return None
    version = info.get("version")
    return str(version) if version else None


def addons(hass: HomeAssistant) -> dict[str, str]:
    """Return installed add-ons as {slug: name}."""
    result: dict[str, str] = {}
    if not is_supervised(hass):
        return result
    try:
        from homeassistant.components.hassio import (
            get_addons_info,
            get_supervisor_info,
        )

        sup = get_supervisor_info(hass) or {}
        for addon in sup.get("addons", []) or []:
            slug = addon.get("slug")
            if slug:
                result[slug] = addon.get("name") or slug
        for slug, info in (get_addons_info(hass) or {}).items():
            if slug not in result:
                result[slug] = (info or {}).get("name") or slug
    except Exception as err:  # noqa: BLE001
        _LOGGER.debug("Could not read add-on list: %s", err)
    return result


def host_boot_time(hass: HomeAssistant) -> datetime | None:
    """Return when the host last booted, if the Supervisor reports it."""
    if not is_supervised(hass):
        return None
    try:
        from homeassistant.components.hassio import get_host_info

        info: dict[str, Any] = get_host_info(hass) or {}
    except Exception:  # noqa: BLE001
        return None
    stamp = info.get("boot_timestamp")
    if not stamp:
        return None
    try:
        stamp = float(stamp)
        if stamp > 1e14:  # microseconds
            stamp /= 1_000_000
        elif stamp > 1e11:  # milliseconds
            stamp /= 1_000
        return datetime.fromtimestamp(stamp, tz=timezone.utc)
    except (TypeError, ValueError, OSError):
        return None


async def restart_addon(hass: HomeAssistant, slug: str) -> None:
    """Restart an add-on."""
    await hass.services.async_call(
        "hassio", "addon_restart", {"addon": slug}, blocking=True
    )


async def reboot_host(hass: HomeAssistant) -> None:
    """Reboot the host (HAOS / Supervised)."""
    await hass.services.async_call("hassio", "host_reboot", {}, blocking=False)


async def restart_ha(hass: HomeAssistant) -> None:
    """Restart Home Assistant Core."""
    await hass.services.async_call("homeassistant", "restart", {}, blocking=False)
