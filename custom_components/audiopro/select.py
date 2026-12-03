"""Select platform for AudioPro speakers."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from homeassistant.components.select import SelectEntity, SelectEntityDescription
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import AudioProConfigEntry
from .client import AudioProClientError
from .coordinator import AudioProDataUpdateCoordinator
from .entity import AudioProEntity
from .parsers import AudioProState


@dataclass(frozen=True, kw_only=True)
class AudioProSelectEntityDescription(SelectEntityDescription):
    """Describe an AudioPro select entity."""

    value_fn: Callable[[AudioProState], str | None]
    select_fn: Callable[[AudioProDataUpdateCoordinator, str], Awaitable[None]]


async def _select_channel(coord: AudioProDataUpdateCoordinator, option: str) -> None:
    await coord.client.async_set_channel_mode(option)


async def _select_eq(coord: AudioProDataUpdateCoordinator, option: str) -> None:
    await coord.client.async_set_eq_preset(option)


SELECT_DESCRIPTIONS: tuple[AudioProSelectEntityDescription, ...] = (
    AudioProSelectEntityDescription(
        key="channel_mode",
        translation_key="channel_mode",
        options=["stereo", "left", "right"],
        entity_category=EntityCategory.CONFIG,
        value_fn=lambda state: state.channel_mode,
        select_fn=_select_channel,
    ),
    AudioProSelectEntityDescription(
        key="eq_preset",
        translation_key="eq_preset",
        options=["flat", "classic", "pop", "jazz", "vocal", "custom"],
        entity_category=EntityCategory.CONFIG,
        value_fn=lambda state: state.eq_preset,
        select_fn=_select_eq,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: AudioProConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up AudioPro select entities."""
    coordinator = entry.runtime_data.coordinator
    async_add_entities(
        AudioProSelectEntity(coordinator, desc) for desc in SELECT_DESCRIPTIONS
    )


class AudioProSelectEntity(AudioProEntity, SelectEntity):
    """Select entity for AudioPro channel mode and EQ preset."""

    entity_description: AudioProSelectEntityDescription

    def __init__(
        self,
        coordinator: AudioProDataUpdateCoordinator,
        description: AudioProSelectEntityDescription,
    ) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def current_option(self) -> str | None:
        """Return active option."""
        val = self.entity_description.value_fn(self.speaker_state)
        return val if val in self.options else None

    async def async_select_option(self, option: str) -> None:
        """Apply selected option."""
        try:
            await self.entity_description.select_fn(self.coordinator, option)
        except AudioProClientError as err:
            raise HomeAssistantError(str(err)) from err
        await self.coordinator.async_request_refresh()
