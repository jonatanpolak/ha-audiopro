"""Config flow for AudioPro speakers."""

from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.const import CONF_HOST, CONF_NAME, CONF_SCAN_INTERVAL
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.device_registry import format_mac
from homeassistant.helpers.service_info.zeroconf import ZeroconfServiceInfo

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
    MAX_SCAN_INTERVAL,
    MIN_SCAN_INTERVAL,
)

_LOGGER = logging.getLogger(__name__)


async def _validate_speaker(
    hass: HomeAssistant,
    host: str,
    http_port: int,
    upnp_port: int,
    uart_port: int,
) -> dict[str, str]:
    session = async_get_clientsession(hass)
    client = AudioProClient(
        host=host,
        session=session,
        http_port=http_port,
        upnp_port=upnp_port,
        uart_port=uart_port,
    )
    state = await client.async_fetch_full_state(include_presets=False)
    info = state.device_info
    unique = (
        format_mac(info.mac)
        if info.mac
        else (info.uuid or host)
    )
    return {
        "unique_id": unique,
        "title": info.device_name or info.project or f"AudioPro {host}",
        "model": info.project,
    }


class AudioProConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle config flow for AudioPro speakers."""

    VERSION = 1

    def __init__(self) -> None:
        self._discovered_host: str | None = None
        self._discovered_name: str | None = None

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlowWithReload:
        """Return options flow."""
        return AudioProOptionsFlow()

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle manual setup step."""
        errors: dict[str, str] = {}

        if user_input is not None:
            host = user_input[CONF_HOST].strip()
            http_port = int(user_input.get(CONF_HTTP_PORT, DEFAULT_HTTP_PORT))
            upnp_port = int(user_input.get(CONF_UPNP_PORT, DEFAULT_UPNP_PORT))
            uart_port = int(user_input.get(CONF_UART_PORT, DEFAULT_UART_PORT))
            try:
                info = await _validate_speaker(
                    self.hass, host, http_port, upnp_port, uart_port
                )
            except AudioProClientError:
                errors["base"] = "cannot_connect"
            except ValueError:
                errors["base"] = "invalid_input"
            except Exception:
                _LOGGER.exception("Unexpected error connecting to AudioPro speaker")
                errors["base"] = "unknown"
            else:
                await self.async_set_unique_id(info["unique_id"])
                self._abort_if_unique_id_configured(updates={CONF_HOST: host})
                title = user_input.get(CONF_NAME, "").strip() or info["title"]
                return self.async_create_entry(
                    title=title,
                    data={
                        CONF_NAME: title,
                        CONF_HOST: host,
                        CONF_HTTP_PORT: http_port,
                        CONF_UPNP_PORT: upnp_port,
                        CONF_UART_PORT: uart_port,
                    },
                )

        schema = vol.Schema(
            {
                vol.Required(CONF_HOST): str,
                vol.Optional(CONF_NAME, default=""): str,
                vol.Optional(CONF_HTTP_PORT, default=DEFAULT_HTTP_PORT): int,
                vol.Optional(CONF_UPNP_PORT, default=DEFAULT_UPNP_PORT): int,
                vol.Optional(CONF_UART_PORT, default=DEFAULT_UART_PORT): int,
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)

    async def async_step_zeroconf(
        self, discovery_info: ZeroconfServiceInfo
    ) -> ConfigFlowResult:
        """Handle LinkPlay mDNS discovery."""
        host = discovery_info.host
        try:
            info = await _validate_speaker(
                self.hass,
                host,
                DEFAULT_HTTP_PORT,
                DEFAULT_UPNP_PORT,
                DEFAULT_UART_PORT,
            )
        except Exception:
            return self.async_abort(reason="cannot_connect")

        await self.async_set_unique_id(info["unique_id"])
        self._abort_if_unique_id_configured(updates={CONF_HOST: host})
        self._discovered_host = host
        self._discovered_name = info["title"]
        self.context["title_placeholders"] = {"name": info["title"]}
        return await self.async_step_zeroconf_confirm()

    async def async_step_zeroconf_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Confirm zeroconf discovered speaker."""
        assert self._discovered_host is not None
        if user_input is not None:
            title = self._discovered_name or f"AudioPro {self._discovered_host}"
            return self.async_create_entry(
                title=title,
                data={
                    CONF_NAME: title,
                    CONF_HOST: self._discovered_host,
                    CONF_HTTP_PORT: DEFAULT_HTTP_PORT,
                    CONF_UPNP_PORT: DEFAULT_UPNP_PORT,
                    CONF_UART_PORT: DEFAULT_UART_PORT,
                },
            )

        return self.async_show_form(
            step_id="zeroconf_confirm",
            description_placeholders={
                "name": self._discovered_name or self._discovered_host,
                "host": self._discovered_host,
            },
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Allow reconfiguring host or ports."""
        reconfigure_entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}

        if user_input is not None:
            host = user_input[CONF_HOST].strip()
            http_port = int(user_input.get(CONF_HTTP_PORT, DEFAULT_HTTP_PORT))
            upnp_port = int(user_input.get(CONF_UPNP_PORT, DEFAULT_UPNP_PORT))
            uart_port = int(user_input.get(CONF_UART_PORT, DEFAULT_UART_PORT))
            try:
                info = await _validate_speaker(
                    self.hass, host, http_port, upnp_port, uart_port
                )
            except AudioProClientError:
                errors["base"] = "cannot_connect"
            except Exception:
                errors["base"] = "unknown"
            else:
                await self.async_set_unique_id(info["unique_id"])
                self._abort_if_unique_id_mismatch()
                return self.async_update_reload_and_abort(
                    reconfigure_entry,
                    data_updates={
                        CONF_HOST: host,
                        CONF_HTTP_PORT: http_port,
                        CONF_UPNP_PORT: upnp_port,
                        CONF_UART_PORT: uart_port,
                    },
                )

        schema = vol.Schema(
            {
                vol.Required(
                    CONF_HOST, default=reconfigure_entry.data.get(CONF_HOST, "")
                ): str,
                vol.Optional(
                    CONF_HTTP_PORT,
                    default=reconfigure_entry.data.get(CONF_HTTP_PORT, DEFAULT_HTTP_PORT),
                ): int,
                vol.Optional(
                    CONF_UPNP_PORT,
                    default=reconfigure_entry.data.get(CONF_UPNP_PORT, DEFAULT_UPNP_PORT),
                ): int,
                vol.Optional(
                    CONF_UART_PORT,
                    default=reconfigure_entry.data.get(CONF_UART_PORT, DEFAULT_UART_PORT),
                ): int,
            }
        )
        return self.async_show_form(
            step_id="reconfigure", data_schema=schema, errors=errors
        )


class AudioProOptionsFlow(OptionsFlowWithReload):
    """Handle AudioPro options flow."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Manage polling interval and ports."""
        if user_input is not None:
            return self.async_create_entry(data=user_input)

        options = self.config_entry.options
        data = self.config_entry.data
        schema = vol.Schema(
            {
                vol.Required(
                    CONF_SCAN_INTERVAL,
                    default=options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL),
                ): vol.All(
                    vol.Coerce(int),
                    vol.Range(min=MIN_SCAN_INTERVAL, max=MAX_SCAN_INTERVAL),
                ),
                vol.Required(
                    CONF_UPNP_PORT,
                    default=options.get(
                        CONF_UPNP_PORT, data.get(CONF_UPNP_PORT, DEFAULT_UPNP_PORT)
                    ),
                ): int,
                vol.Required(
                    CONF_UART_PORT,
                    default=options.get(
                        CONF_UART_PORT, data.get(CONF_UART_PORT, DEFAULT_UART_PORT)
                    ),
                ): int,
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)
