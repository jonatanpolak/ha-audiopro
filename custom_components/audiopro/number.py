"""Number platform for AudioPro speakers (hardware MCU DSP bass/treble & sleep timer)."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from homeassistant.components.number import (
    NumberDeviceClass,
    NumberEntity,
    NumberEntityDescription,
    NumberMode,
)
from homeassistant.const import EntityCategory, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import AudioProConfigEntry
from .client import AudioProClientError
from .coordinator import AudioProDataUpdateCoordinator
from .entity import AudioProEntity
from .parsers import AudioProState


@dataclass(frozen=True, kw_only=True)
class AudioProNumberEntityDescription(NumberEntityDescription):
    """Describe an AudioPro number entity."""

    value_fn: Callable[[AudioProState], float]
    set_fn: Callable[[AudioProDataUpdateCoordinator, float], Awaitable[None]]


async def _set_bass(coord: AudioProDataUpdateCoordinator, value: float) -> None:
    await coord.client.async_set_bass(int(round(value)))


async def _set_treble(coord: AudioProDataUpdateCoordinator, value: float) -> None:
    await coord.client.async_set_treble(int(round(value)))


async def _set_sleep_timer(coord: AudioProDataUpdateCoordinator, value: float) -> None:
    mins = int(round(value))
    await coord.client.async_set_sleep_timer(-1 if mins <= 0 else mins * 60)


NUMBER_DESCRIPTIONS: tuple[AudioProNumberEntityDescription, ...] = (
    AudioProNumberEntityDescription(
        key="bass",
        translation_key="bass",
        native_min_value=-5,
        native_max_value=5,
        native_step=1,
        mode=NumberMode.SLIDER,
        entity_category=EntityCategory.CONFIG,
        value_fn=lambda state: float(state.bass),
        set_fn=_set_bass,
    ),
    AudioProNumberEntityDescription(
        key="treble",
        translation_key="treble",
        native_min_value=-5,
        native_max_value=5,
        native_step=1,
        mode=NumberMode.SLIDER,
        entity_category=EntityCategory.CONFIG,
        value_fn=lambda state: float(state.treble),
        set_fn=_set_treble,
    ),
    AudioProNumberEntityDescription(
        key="sleep_timer",
        translation_key="sleep_timer",
        device_class=NumberDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.MINUTES,
        native_min_value=0,
        native_max_value=360,
        native_step=5,
        mode=NumberMode.BOX,
        value_fn=lambda state: float((state.shutdown_remaining_seconds + 59) // 60)
        if state.shutdown_remaining_seconds > 0
        else 0.0,
        set_fn=_set_sleep_timer,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: AudioProConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up AudioPro number entities."""
    coordinator = entry.runtime_data.coordinator
    async_add_entities(
        AudioProNumberEntity(coordinator, desc) for desc in NUMBER_DESCRIPTIONS
    )


class AudioProNumberEntity(AudioProEntity, NumberEntity):
    """Numeric control entity for AudioPro tone/sleep timer."""

    entity_description: AudioProNumberEntityDescription

    def __init__(
        self,
        coordinator: AudioProDataUpdateCoordinator,
        description: AudioProNumberEntityDescription,
    ) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> float:
        """Return current numeric value."""
        return self.entity_description.value_fn(self.speaker_state)

    async def async_set_native_value(self, value: float) -> None:
        """Apply new numeric value."""
        try:
            await self.entity_description.set_fn(self.coordinator, value)
        except AudioProClientError as err:
            raise HomeAssistantError(str(err)) from err
        await self.coordinator.async_request_refresh()
