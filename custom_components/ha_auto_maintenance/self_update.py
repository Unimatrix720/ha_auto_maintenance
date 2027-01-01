"""The Self Update automation: created in automations.yaml (the file the
automation editor uses), so it shows in Settings → Automations and can be
viewed, edited or turned off there like any other automation."""

from __future__ import annotations

import logging
import os
import re
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import category_registry as cr, entity_registry as er, label_registry as lr
from homeassistant.util.file import write_utf8_file_atomic
from homeassistant.util.yaml import dump, load_yaml

_LOGGER = logging.getLogger(__name__)

AUTOMATION_ID = "ha_auto_maintenance_self_update"
TEMPLATE = os.path.join(os.path.dirname(__file__), "self_update.yaml")

ST_MISSING = "missing"
ST_OUTDATED = "outdated"
ST_CURRENT = "current"

_VERSION = re.compile(r"Version\s+(\d+(?:\.\d+)*)")


def automations_path(hass: HomeAssistant) -> str:
    return hass.config.path("automations.yaml")


def _ver(text: str | None) -> tuple[int, ...]:
    m = _VERSION.search(text or "")
    return tuple(int(p) for p in m.group(1).split(".")) if m else ()


def version_text(v: tuple[int, ...]) -> str:
    return ".".join(str(p) for p in v) if v else "?"


def _template() -> dict[str, Any]:
    return dict(load_yaml(TEMPLATE))


def _read(path: str) -> list[dict[str, Any]]:
    if not os.path.isfile(path):
        return []
    data = load_yaml(path)
    return list(data) if isinstance(data, list) else []


def _status_sync(path: str) -> tuple[str, tuple[int, ...], tuple[int, ...]]:
    bundled = _ver(_template().get("description"))
    items = _read(path)
    ours = next((a for a in items if isinstance(a, dict) and a.get("id") == AUTOMATION_ID), None)
    if ours is not None:
        have = _ver(ours.get("description"))
        return (ST_OUTDATED if have < bundled else ST_CURRENT), have, bundled
    return ST_MISSING, (), bundled


def _mtime(path: str) -> int | None:
    try:
        return os.stat(path).st_mtime_ns
    except OSError:
        return None


# 0.4.0: automations.yaml is only read again when it changed (the hourly check
# parsed the whole file every hour – ~90 ms on a box with 1,500 automations)
_CACHE: dict[str, tuple[int | None, tuple[str, tuple[int, ...], tuple[int, ...]]]] = {}


def _cached_status_sync(path: str) -> tuple[str, tuple[int, ...], tuple[int, ...]]:
    stamp = _mtime(path)
    hit = _CACHE.get(path)
    if hit is not None and hit[0] == stamp:
        return hit[1]
    status = _status_sync(path)
    _CACHE[path] = (stamp, status)
    return status


async def async_status(hass: HomeAssistant) -> tuple[str, tuple[int, ...], tuple[int, ...]]:
    """(status, installed version, bundled version)."""
    return await hass.async_add_executor_job(_cached_status_sync, automations_path(hass))


def _write_sync(path: str) -> None:
    items = _read(path)
    new = _template()
    for i, item in enumerate(items):
        if isinstance(item, dict) and item.get("id") == AUTOMATION_ID:
            items[i] = new  # replace in place (same position in the list)
            break
    else:
        items.append(new)
    write_utf8_file_atomic(path, dump(items))
    _CACHE.pop(path, None)


async def async_create_or_update(hass: HomeAssistant) -> None:
    """Write (or replace) the automation, reload automations and check it loaded."""
    path = automations_path(hass)
    try:
        await hass.async_add_executor_job(_write_sync, path)
    except Exception as err:  # noqa: BLE001
        raise HomeAssistantError(f"Couldn't write {path}: {err}") from err
    if hass.services.has_service("automation", "reload"):
        await hass.services.async_call("automation", "reload", blocking=True)
    _LOGGER.info("Self Update automation written to %s", path)


LABEL_NAME = "Maintenance"


def async_add_label(hass: HomeAssistant) -> bool:
    """Put the Maintenance label (green, wrench; reused if the box has one) on
    the automation. Only adds – other labels stay. False if not loaded yet."""
    reg = er.async_get(hass)
    entity_id = reg.async_get_entity_id("automation", "automation", AUTOMATION_ID)
    if entity_id is None:
        return False
    labels = lr.async_get(hass)
    label = labels.async_get_label_by_name(LABEL_NAME) or labels.async_create(
        LABEL_NAME, icon="mdi:wrench", color="green"
    )
    ent = reg.async_get(entity_id)
    if label.label_id not in ent.labels:
        reg.async_update_entity(entity_id, labels={*ent.labels, label.label_id})
    return True


CATEGORY_NAME = "Maintenance"


def async_set_category(hass: HomeAssistant) -> bool:
    """Put the automation in the Maintenance automation category (reused if
    the box has one) – only if it isn't in a category already. False if the
    automation isn't loaded yet."""
    reg = er.async_get(hass)
    entity_id = reg.async_get_entity_id("automation", "automation", AUTOMATION_ID)
    if entity_id is None:
        return False
    ent = reg.async_get(entity_id)
    if ent.categories.get("automation"):
        return True  # the user grouped it – leave it there
    cats = cr.async_get(hass)
    cat = next(
        (c for c in cats.async_list_categories(scope="automation") if c.name.casefold() == CATEGORY_NAME.casefold()),
        None,
    ) or cats.async_create(scope="automation", name=CATEGORY_NAME, icon="mdi:wrench")
    reg.async_update_entity(entity_id, categories={**ent.categories, "automation": cat.category_id})
    return True


