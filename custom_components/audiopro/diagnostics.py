"""Diagnostics support for AudioPro speakers."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant

from . import AudioProConfigEntry

TO_REDACT = {
    CONF_HOST,
    "ip",
    "mac",
    "sta_mac",
    "ssid_decoded",
    "uuid",
    "upnp_uuid",
    "slave_ips",
}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: AudioProConfigEntry
) -> dict[str, Any]:
    """Return diagnostics with network and hardware identifiers redacted."""
    return {
        "entry": async_redact_data(entry.data, TO_REDACT),
        "options": dict(entry.options),
        "state": async_redact_data(asdict(entry.runtime_data.coordinator.data), TO_REDACT),
    }
