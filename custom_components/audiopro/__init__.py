"""AudioPro Speakers integration for Home Assistant."""

from __future__ import annotations

from dataclasses import dataclass

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_SCAN_INTERVAL, Platform
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import ConfigEntryNotReady, HomeAssistantError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .client import AudioProClient, AudioProClientError
from .const import (
    CONF_HTTP_PORT,
    CONF_UART_PORT,
    CONF_UPNP_PORT,
    DEFAULT_HTTP_PORT,
    DEFAULT_SCAN_INTERVAL,
    DEFAULT_UART_PORT,
    DEFAULT_UPNP_PORT,
    DOMAIN,
    SERVICE_PLAY_PRESET,
    SERVICE_SEND_HTTP_COMMAND,
    SERVICE_SET_DEVICE_NAME,
    SERVICE_SET_SLEEP_TIMER,
)
from .coordinator import AudioProDataUpdateCoordinator

PLATFORMS: tuple[Platform, ...] = (
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.MEDIA_PLAYER,
    Platform.NUMBER,
    Platform.SELECT,
    Platform.SENSOR,
)


@dataclass(slots=True)
class AudioProRuntimeData:
    """Runtime data attached to a config entry."""

    coordinator: AudioProDataUpdateCoordinator
    client: AudioProClient


type AudioProConfigEntry = ConfigEntry[AudioProRuntimeData]


def _get_target_coordinators(
    hass: HomeAssistant, call: ServiceCall
) -> list[AudioProDataUpdateCoordinator]:
    entries = hass.config_entries.async_loaded_entries(DOMAIN)
    target_entry_id: str | None = call.data.get("entry_id")
    if target_entry_id:
        return [
            entry.runtime_data.coordinator
            for entry in entries
            if entry.entry_id == target_entry_id and hasattr(entry, "runtime_data")
        ]
    return [
        entry.runtime_data.coordinator
        for entry in entries
        if hasattr(entry, "runtime_data")
    ]


def _register_services(hass: HomeAssistant) -> None:
    if hass.services.has_service(DOMAIN, SERVICE_PLAY_PRESET):
        return

    async def handle_play_preset(call: ServiceCall) -> None:
        preset = int(call.data["preset"])
        for coord in _get_target_coordinators(hass, call):
            try:
                await coord.client.async_trigger_preset(preset)
            except AudioProClientError as err:
                raise HomeAssistantError(str(err)) from err
            await coord.async_request_refresh()

    async def handle_set_sleep_timer(call: ServiceCall) -> None:
        minutes = int(call.data["minutes"])
        seconds = -1 if minutes <= 0 else minutes * 60
        for coord in _get_target_coordinators(hass, call):
            try:
                await coord.client.async_set_sleep_timer(seconds)
            except AudioProClientError as err:
                raise HomeAssistantError(str(err)) from err
            await coord.async_request_refresh()

    async def handle_set_device_name(call: ServiceCall) -> None:
        new_name = str(call.data["name"])
        for coord in _get_target_coordinators(hass, call):
            try:
                await coord.client.async_set_device_name(new_name)
            except AudioProClientError as err:
                raise HomeAssistantError(str(err)) from err
            await coord.async_request_refresh()

    async def handle_send_http_command(call: ServiceCall) -> None:
        cmd = str(call.data["command"])
        for coord in _get_target_coordinators(hass, call):
            try:
                await coord.client.async_http_control(cmd)
            except AudioProClientError as err:
                raise HomeAssistantError(str(err)) from err
            await coord.async_request_refresh()

    hass.services.async_register(
        DOMAIN,
        SERVICE_PLAY_PRESET,
        handle_play_preset,
        schema=vol.Schema(
            {
                vol.Optional("entry_id"): cv.string,
                vol.Required("preset"): vol.All(vol.Coerce(int), vol.Range(min=1, max=10)),
            }
        ),
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_SET_SLEEP_TIMER,
        handle_set_sleep_timer,
        schema=vol.Schema(
            {
                vol.Optional("entry_id"): cv.string,
                vol.Required("minutes"): vol.All(vol.Coerce(int), vol.Range(min=0, max=360)),
            }
        ),
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_SET_DEVICE_NAME,
        handle_set_device_name,
        schema=vol.Schema(
            {
                vol.Optional("entry_id"): cv.string,
                vol.Required("name"): cv.string,
            }
        ),
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_SEND_HTTP_COMMAND,
        handle_send_http_command,
        schema=vol.Schema(
            {
                vol.Optional("entry_id"): cv.string,
                vol.Required("command"): cv.string,
            }
        ),
    )


async def async_setup_entry(hass: HomeAssistant, entry: AudioProConfigEntry) -> bool:
    """Set up AudioPro from a config entry."""
    session = async_get_clientsession(hass)
    client = AudioProClient(
        host=entry.data[CONF_HOST],
        session=session,
        http_port=entry.options.get(
            CONF_HTTP_PORT, entry.data.get(CONF_HTTP_PORT, DEFAULT_HTTP_PORT)
        ),
        upnp_port=entry.options.get(
            CONF_UPNP_PORT, entry.data.get(CONF_UPNP_PORT, DEFAULT_UPNP_PORT)
        ),
        uart_port=entry.options.get(
            CONF_UART_PORT, entry.data.get(CONF_UART_PORT, DEFAULT_UART_PORT)
        ),
    )
    scan_interval = entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
    coordinator = AudioProDataUpdateCoordinator(
        hass, entry, client, scan_interval=scan_interval
    )

    try:
        await coordinator.async_config_entry_first_refresh()
    except Exception as err:
        raise ConfigEntryNotReady(f"Cannot connect to AudioPro speaker: {err}") from err

    entry.runtime_data = AudioProRuntimeData(coordinator=coordinator, client=client)
    _register_services(hass)
    await hass.config_entries.async_forward_entry_set_ups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: AudioProConfigEntry) -> bool:
    """Unload an AudioPro config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    remaining = [
        e for e in hass.config_entries.async_loaded_entries(DOMAIN) if e.entry_id != entry.entry_id
    ]
    if not remaining:
        for service in (
            SERVICE_PLAY_PRESET,
            SERVICE_SET_SLEEP_TIMER,
            SERVICE_SET_DEVICE_NAME,
            SERVICE_SEND_HTTP_COMMAND,
        ):
            hass.services.async_remove(DOMAIN, service)
    return unload_ok
