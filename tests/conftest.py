"""Fixtures."""
import pytest

pytest_plugins = "pytest_homeassistant_custom_component"


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Enable custom integrations."""
    yield

from datetime import timedelta
from types import MappingProxyType

import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
)

from homeassistant.config_entries import ConfigSubentry
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

from custom_components.ha_auto_maintenance import updates as upd_mod
from custom_components.ha_auto_maintenance.const import DEFAULT_OPTIONS, DOMAIN, WD_DEFAULTS

SUP = "custom_components.ha_auto_maintenance.supervisor"

INSTALL = 1
BACKUP = 8


def _opts(**kw):
    o = dict(DEFAULT_OPTIONS)
    # tests install straight away: release age 0 and Any time 5 days (the new-install defaults are 1 and 7)
    o.update({"other_pause": 0, "os_age": 0, "other_addon_age": 0, "other_marketplace_age": 0,
              "other_int_age_default": 0, "other_anytime_days": 5})
    o.update(kw)
    return o


def _wd_sub(name="Shop", entity="binary_sensor.z2m_shop_bridge_connection_state", addon="z2m_shop", **kw):
    data = {**WD_DEFAULTS, "name": name, "entity_id": entity, "addon": addon, **kw}
    return ConfigSubentry(data=MappingProxyType(data), subentry_type="watchdog", title=name, unique_id=None)


async def _setup(hass: HomeAssistant, options=None, subentries=None) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="HA Auto Maintenance",
        data={},
        options=options or _opts(),
        minor_version=2,
        subentries_data=[s.as_dict() for s in (subentries or [])],
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def _add_update(hass, entity_id, platform, unique_id, installed="1.0", latest="1.1", features=INSTALL, name=None):
    reg = er.async_get(hass)
    reg.async_get_or_create(
        "update", platform, unique_id, suggested_object_id=entity_id.split(".", 1)[1]
    )
    hass.states.async_set(
        entity_id,
        "on",
        {
            "installed_version": installed,
            "latest_version": latest,
            "supported_features": features,
            "in_progress": False,
            "friendly_name": name or entity_id,
        },
    )


@pytest.fixture
def install_calls(hass: HomeAssistant):
    """Fake update.install: marks the entity up to date."""
    calls: list[dict] = []

    async def _install(call: ServiceCall) -> None:
        calls.append(dict(call.data))
        eid = call.data["entity_id"]
        if isinstance(eid, list):
            eid = eid[0]
        st = hass.states.get(eid)
        attrs = dict(st.attributes)
        if "fail" in eid:
            raise RuntimeError("boom")
        attrs["installed_version"] = attrs["latest_version"]
        hass.states.async_set(eid, "off", attrs)

    hass.services.async_register("update", "install", _install)
    return calls


class _Clock:
    """utcnow() that jumps forward a minute on every call."""

    def __init__(self) -> None:
        self.now = dt_util.utcnow()

    def __call__(self):
        self.now += timedelta(minutes=1)
        return self.now


@pytest.fixture(autouse=True)
def fast(monkeypatch):
    monkeypatch.setattr(upd_mod, "POLL", 0)
    monkeypatch.setattr(upd_mod, "REFRESH_WAIT", 0)
    monkeypatch.setattr(upd_mod, "REFRESH_POLL", 0)


async def _set_ups(hass, entry, entity_id, states=None):
    """Pick the UPS through the gear (Configure → UPS)."""
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"next_step_id": "ups"})
    data = {"ups_entity": entity_id} if entity_id else {}  # cleared field = key not sent
    if states is not None:
        data["ups_states"] = states
    result = await hass.config_entries.options.async_configure(result["flow_id"], data)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()


async def _add_device_update(hass, entity_id, platform, unique_id, *, entry=None, device_ident=None,
                             via=None, device_name=None, installed="1.0", latest="1.1", features=INSTALL, name=None):
    """Update entity on a device (for lanes): platform's config entry + device chain."""
    from homeassistant.helpers import device_registry as dr

    if entry is None:
        entry = MockConfigEntry(domain=platform, title=f"{platform} entry")
        entry.add_to_hass(hass)
    dev_id = None
    if device_ident:
        dev = dr.async_get(hass).async_get_or_create(
            config_entry_id=entry.entry_id,
            identifiers={(platform, device_ident)},
            name=device_name or device_ident,
            via_device=(platform, via) if via else None,
        )
        dev_id = dev.id
    er.async_get(hass).async_get_or_create(
        "update", platform, unique_id, suggested_object_id=entity_id.split(".", 1)[1],
        config_entry=entry, device_id=dev_id,
    )
    hass.states.async_set(
        entity_id, "on",
        {"installed_version": installed, "latest_version": latest, "supported_features": features,
         "in_progress": False, "friendly_name": name or entity_id},
    )
    return entry
