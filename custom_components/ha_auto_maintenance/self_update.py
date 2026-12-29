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
# made by the Plot AV installer before 0.3.3 – if present, don't add a second one
LEGACY_IDS = ("plotav_update_self_update",)
TEMPLATE = os.path.join(os.path.dirname(__file__), "self_update.yaml")

ST_MISSING = "missing"
ST_LEGACY = "legacy"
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
    if any(isinstance(a, dict) and a.get("id") in LEGACY_IDS for a in items):
        return ST_LEGACY, (), bundled
    return ST_MISSING, (), bundled


async def async_status(hass: HomeAssistant) -> tuple[str, tuple[int, ...], tuple[int, ...]]:
    """(status, installed version, bundled version)."""
    status = await hass.async_add_executor_job(_status_sync, automations_path(hass))
    if status[0] == ST_MISSING:
        # the old one may live outside automations.yaml (e.g. a package)
        for st in hass.states.async_all("automation"):
            if st.attributes.get("id") in LEGACY_IDS:
                return ST_LEGACY, (), status[2]
    return status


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


async def async_turn_off_legacy(hass: HomeAssistant) -> list[str]:
    """0.3.6: once ours exists, turn off the PlotAV installer's Self Update
    (left in place, so it can be deleted by hand)."""
    off = [st.entity_id for st in hass.states.async_all("automation")
           if st.attributes.get("id") in LEGACY_IDS and st.state == "on"]
    if off:
        await hass.services.async_call("automation", "turn_off", {"entity_id": off}, blocking=True)
    return off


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


def loaded(hass: HomeAssistant) -> bool:
    return any(st.attributes.get("id") == AUTOMATION_ID for st in hass.states.async_all("automation"))
