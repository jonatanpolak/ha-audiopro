"""Base entity for AudioPro speakers."""

from __future__ import annotations

from homeassistant.const import CONF_NAME
from homeassistant.helpers.device_registry import CONNECTION_NETWORK_MAC, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import AudioProDataUpdateCoordinator
from .parsers import AudioProState


class AudioProEntity(CoordinatorEntity[AudioProDataUpdateCoordinator]):
    """Common base entity for AudioPro speaker platforms."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: AudioProDataUpdateCoordinator, key: str) -> None:
        super().__init__(coordinator)
        info = coordinator.data.device_info
        identifier = coordinator.config_entry.unique_id or info.uuid or coordinator.client.host
        name = (
            coordinator.config_entry.data.get(CONF_NAME)
            or info.device_name
            or coordinator.config_entry.title
        )
        connections = (
            {(CONNECTION_NETWORK_MAC, info.mac)}
            if info.mac
            else set()
        )
        self._attr_unique_id = f"{identifier}-{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, identifier)},
            connections=connections,
            name=name,
            manufacturer="Audio Pro",
            model=info.project or "AudioPro Speaker",
            sw_version=info.firmware or None,
            hw_version=info.hardware or None,
        )

    @property
    def speaker_state(self) -> AudioProState:
        """Return latest speaker state."""
        return self.coordinator.data
