"""Sensor platform for AudioPro speakers."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
    EntityCategory,
    UnitOfTime,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import AudioProConfigEntry
from .const import INPUT_SOURCE_LABELS
from .coordinator import AudioProDataUpdateCoordinator
from .entity import AudioProEntity
from .parsers import AudioProState


@dataclass(frozen=True, kw_only=True)
class AudioProSensorEntityDescription(SensorEntityDescription):
    """Describe an AudioPro sensor entity."""

    value_fn: Callable[[AudioProState], Any]
    exists_fn: Callable[[AudioProState], bool] = lambda _state: True


SENSOR_DESCRIPTIONS: tuple[AudioProSensorEntityDescription, ...] = (
    AudioProSensorEntityDescription(
        key="active_source",
        translation_key="active_source",
        device_class=SensorDeviceClass.ENUM,
        options=list(INPUT_SOURCE_LABELS.keys()),
        value_fn=lambda state: state.active_source,
    ),
    AudioProSensorEntityDescription(
        key="sleep_timer_remaining",
        translation_key="sleep_timer_remaining",
        device_class=SensorDeviceClass.DURATION,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTime.SECONDS,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda state: state.shutdown_remaining_seconds,
    ),
    AudioProSensorEntityDescription(
        key="eq_backend",
        translation_key="eq_backend",
        device_class=SensorDeviceClass.ENUM,
        options=["mcu_passthrough", "http_linkplay", "unknown"],
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda state: state.eq_backend,
    ),
    AudioProSensorEntityDescription(
        key="mcu_virtual_surround",
        translation_key="mcu_virtual_surround",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda state: state.mcu_eq.virtual_surround if state.mcu_eq else None,
        exists_fn=lambda state: state.mcu_eq is not None and state.mcu_eq.virtual_surround is not None,
    ),
    AudioProSensorEntityDescription(
        key="mcu_sub_level",
        translation_key="mcu_sub_level",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda state: state.mcu_eq.sub_level if state.mcu_eq else None,
        exists_fn=lambda state: state.mcu_eq is not None and state.mcu_eq.sub_level is not None,
    ),
    AudioProSensorEntityDescription(
        key="wifi_rssi",
        translation_key="wifi_rssi",
        device_class=SensorDeviceClass.SIGNAL_STRENGTH,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda state: state.device_info.rssi,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: AudioProConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up AudioPro sensor entities."""
    coordinator = entry.runtime_data.coordinator
    state = coordinator.data
    async_add_entities(
        AudioProSensorEntity(coordinator, desc)
        for desc in SENSOR_DESCRIPTIONS
        if desc.exists_fn(state)
    )


class AudioProSensorEntity(AudioProEntity, SensorEntity):
    """Sensor entity for AudioPro status and diagnostics."""

    entity_description: AudioProSensorEntityDescription

    def __init__(
        self,
        coordinator: AudioProDataUpdateCoordinator,
        description: AudioProSensorEntityDescription,
    ) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> Any:
        """Return sensor value."""
        return self.entity_description.value_fn(self.speaker_state)
