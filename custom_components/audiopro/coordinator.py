"""DataUpdateCoordinator for AudioPro speakers."""

from __future__ import annotations

from datetime import timedelta
import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .client import AudioProClient, AudioProClientError
from .const import DEFAULT_SCAN_INTERVAL, DOMAIN
from .parsers import AudioProState

_LOGGER = logging.getLogger(__name__)


class AudioProDataUpdateCoordinator(DataUpdateCoordinator[AudioProState]):
    """Coordinate HTTP, UPnP, and TCP 8899 polling for an AudioPro speaker."""

    config_entry: ConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        config_entry: ConfigEntry,
        client: AudioProClient,
        scan_interval: int = DEFAULT_SCAN_INTERVAL,
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=config_entry,
            name=f"{DOMAIN}_{client.host}",
            update_interval=timedelta(seconds=scan_interval),
        )
        self.client = client
        self._poll_count = 0

    async def _async_update_data(self) -> AudioProState:
        """Fetch latest state; refresh hardware preset metadata periodically."""
        include_presets = self._poll_count % 12 == 0
        self._poll_count += 1
        existing_presets = self.data.hardware_presets if self.data else None
        try:
            return await self.client.async_fetch_full_state(
                include_presets=include_presets,
                existing_presets=existing_presets,
            )
        except AudioProClientError as err:
            raise UpdateFailed(f"Error updating AudioPro at {self.client.host}: {err}") from err
