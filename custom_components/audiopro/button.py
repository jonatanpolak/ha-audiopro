"""Button platform for AudioPro speakers."""

from __future__ import annotations

from typing import Any

from homeassistant.components.button import ButtonDeviceClass, ButtonEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import AudioProConfigEntry
from .client import AudioProClientError
from .coordinator import AudioProDataUpdateCoordinator
from .entity import AudioProEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: AudioProConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up AudioPro button entities."""
    coordinator = entry.runtime_data.coordinator
    preset_count = max(1, coordinator.data.device_info.preset_key_count)
    entities: list[ButtonEntity] = [
        AudioProPresetButton(coordinator, idx) for idx in range(1, preset_count + 1)
    ]
    entities.extend(
        [
            AudioProCancelSleepTimerButton(coordinator),
            AudioProTimeSyncButton(coordinator),
            AudioProRebootButton(coordinator),
        ]
    )
    async_add_entities(entities)


class AudioProPresetButton(AudioProEntity, ButtonEntity):
    """Hardware preset trigger button (1..N)."""

    _attr_translation_key = "hardware_preset"

    def __init__(
        self, coordinator: AudioProDataUpdateCoordinator, preset_number: int
    ) -> None:
        super().__init__(coordinator, f"preset_{preset_number}")
        self._preset_number = preset_number
        self._attr_translation_placeholders = {"number": str(preset_number)}

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Expose preset name, source, and artwork from UPnP GetKeyMapping."""
        for item in self.speaker_state.hardware_presets:
            if item.number == self._preset_number:
                return {
                    "preset_number": item.number,
                    "preset_name": item.name,
                    "preset_source": item.source,
                    "artwork_url": item.artwork_url,
                }
        return {"preset_number": self._preset_number}

    async def async_press(self) -> None:
        """Trigger hardware preset playback."""
        try:
            await self.coordinator.client.async_trigger_preset(self._preset_number)
        except AudioProClientError as err:
            raise HomeAssistantError(str(err)) from err
        await self.coordinator.async_request_refresh()


class AudioProCancelSleepTimerButton(AudioProEntity, ButtonEntity):
    """Cancel active sleep timer."""

    _attr_translation_key = "cancel_sleep_timer"

    def __init__(self, coordinator: AudioProDataUpdateCoordinator) -> None:
        super().__init__(coordinator, "cancel_sleep_timer")

    async def async_press(self) -> None:
        """Disable sleep timer."""
        try:
            await self.coordinator.client.async_set_sleep_timer(-1)
        except AudioProClientError as err:
            raise HomeAssistantError(str(err)) from err
        await self.coordinator.async_request_refresh()


class AudioProTimeSyncButton(AudioProEntity, ButtonEntity):
    """Synchronize speaker clock."""

    _attr_translation_key = "timesync"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator: AudioProDataUpdateCoordinator) -> None:
        super().__init__(coordinator, "timesync")

    async def async_press(self) -> None:
        """Trigger clock sync."""
        try:
            await self.coordinator.client.async_timesync()
        except AudioProClientError as err:
            raise HomeAssistantError(str(err)) from err


class AudioProRebootButton(AudioProEntity, ButtonEntity):
    """Reboot the AudioPro speaker."""

    _attr_translation_key = "reboot"
    _attr_device_class = ButtonDeviceClass.RESTART
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator: AudioProDataUpdateCoordinator) -> None:
        super().__init__(coordinator, "reboot")

    async def async_press(self) -> None:
        """Send reboot command."""
        await self.coordinator.client.async_reboot()
