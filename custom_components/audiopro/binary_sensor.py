"""Binary sensor platform for AudioPro speakers."""

from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import AudioProConfigEntry
from .coordinator import AudioProDataUpdateCoordinator
from .entity import AudioProEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: AudioProConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up AudioPro binary sensor entities."""
    coordinator = entry.runtime_data.coordinator
    mcu = coordinator.data.mcu_eq
    if mcu is not None and mcu.midnight_mode is not None:
        async_add_entities([AudioProMidnightModeBinarySensor(coordinator)])


class AudioProMidnightModeBinarySensor(AudioProEntity, BinarySensorEntity):
    """Report MCU midnight mode status when exposed over TCP 8899."""

    _attr_translation_key = "mcu_midnight_mode"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: AudioProDataUpdateCoordinator) -> None:
        super().__init__(coordinator, "mcu_midnight_mode")

    @property
    def is_on(self) -> bool | None:
        """Return True when MCU midnight mode is active."""
        mcu = self.speaker_state.mcu_eq
        return mcu.midnight_mode if mcu else None
