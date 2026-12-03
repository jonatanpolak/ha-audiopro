"""Media player platform for AudioPro speakers."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from homeassistant.components import media_source
from homeassistant.components.media_player import (
    BrowseMedia,
    MediaPlayerDeviceClass,
    MediaPlayerEntity,
    MediaPlayerEntityFeature,
    MediaPlayerState,
    MediaType,
    RepeatMode,
    async_process_play_media_url,
)
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util.dt import utcnow

from . import AudioProConfigEntry
from .client import AudioProClientError
from .const import (
    DOMAIN,
    INPUT_SOURCE_FROM_LABEL,
    INPUT_SOURCE_LABELS,
    SOUND_MODE_FROM_LABEL,
    SOUND_MODE_LABELS,
)
from .coordinator import AudioProDataUpdateCoordinator
from .entity import AudioProEntity

_LOOP_FROM_REPEAT: dict[RepeatMode, dict[bool, int]] = {
    RepeatMode.ALL: {False: 0, True: 2},
    RepeatMode.ONE: {False: 1, True: 1},
    RepeatMode.OFF: {False: 4, True: 3},
}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: AudioProConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up AudioPro media player entity."""
    async_add_entities([AudioProMediaPlayer(entry.runtime_data.coordinator)])


class AudioProMediaPlayer(AudioProEntity, MediaPlayerEntity):
    """Media player entity for AudioPro / LinkPlay speakers."""

    _attr_translation_key = "speaker"
    _attr_name = None
    _attr_device_class = MediaPlayerDeviceClass.SPEAKER
    _attr_media_content_type = MediaType.MUSIC
    _attr_supported_features = (
        MediaPlayerEntityFeature.PLAY
        | MediaPlayerEntityFeature.PAUSE
        | MediaPlayerEntityFeature.STOP
        | MediaPlayerEntityFeature.PREVIOUS_TRACK
        | MediaPlayerEntityFeature.NEXT_TRACK
        | MediaPlayerEntityFeature.SEEK
        | MediaPlayerEntityFeature.VOLUME_SET
        | MediaPlayerEntityFeature.VOLUME_MUTE
        | MediaPlayerEntityFeature.VOLUME_STEP
        | MediaPlayerEntityFeature.SELECT_SOURCE
        | MediaPlayerEntityFeature.SELECT_SOUND_MODE
        | MediaPlayerEntityFeature.PLAY_MEDIA
        | MediaPlayerEntityFeature.BROWSE_MEDIA
        | MediaPlayerEntityFeature.MEDIA_ANNOUNCE
        | MediaPlayerEntityFeature.REPEAT_SET
        | MediaPlayerEntityFeature.SHUFFLE_SET
        | MediaPlayerEntityFeature.GROUPING
    )

    def __init__(self, coordinator: AudioProDataUpdateCoordinator) -> None:
        super().__init__(coordinator, "media_player")
        self._last_position: int | None = None
        self._last_position_at: datetime | None = None

    def _handle_coordinator_update(self) -> None:
        state = self.speaker_state
        if state.playback_status == "playing":
            self._last_position = state.position_seconds
            self._last_position_at = utcnow()
        else:
            self._last_position = state.position_seconds
            self._last_position_at = None
        super()._handle_coordinator_update()

    @property
    def state(self) -> MediaPlayerState:
        """Return playback state."""
        mapping = {
            "playing": MediaPlayerState.PLAYING,
            "paused": MediaPlayerState.PAUSED,
            "stopped": MediaPlayerState.IDLE,
            "buffering": MediaPlayerState.BUFFERING,
            "idle": MediaPlayerState.IDLE,
        }
        return mapping.get(self.speaker_state.playback_status, MediaPlayerState.IDLE)

    @property
    def volume_level(self) -> float:
        """Volume level (0.0..1.0)."""
        return max(0.0, min(1.0, self.speaker_state.volume / 100.0))

    @property
    def is_volume_muted(self) -> bool:
        """Return True when muted."""
        return self.speaker_state.is_muted

    @property
    def source(self) -> str:
        """Return current active source label."""
        key = self.speaker_state.active_source
        return INPUT_SOURCE_LABELS.get(key, key)

    @property
    def source_list(self) -> list[str]:
        """Return selectable source labels."""
        labels = [
            INPUT_SOURCE_LABELS[key]
            for key in self.speaker_state.supported_inputs
            if key in INPUT_SOURCE_LABELS
        ]
        if self.source not in labels:
            labels.append(self.source)
        return labels

    @property
    def sound_mode(self) -> str | None:
        """Return current EQ preset label."""
        preset = self.speaker_state.eq_preset
        return SOUND_MODE_LABELS.get(preset, "Custom" if preset == "custom" else preset)

    @property
    def sound_mode_list(self) -> list[str]:
        """Return selectable EQ preset labels."""
        return list(SOUND_MODE_LABELS.values())

    @property
    def repeat(self) -> RepeatMode:
        """Return repeat mode derived from LinkPlay loop register."""
        loop = self.speaker_state.loop_mode
        if loop in (0, 2):
            return RepeatMode.ALL
        if loop == 1:
            return RepeatMode.ONE
        return RepeatMode.OFF

    @property
    def shuffle(self) -> bool:
        """Return True if shuffle is active."""
        return self.speaker_state.loop_mode in (2, 3)

    @property
    def media_title(self) -> str | None:
        """Return current track title or active source fallback."""
        return self.speaker_state.title or f"Input: {self.source}"

    @property
    def media_artist(self) -> str | None:
        """Return current artist."""
        return self.speaker_state.artist

    @property
    def media_album_name(self) -> str | None:
        """Return current album."""
        return self.speaker_state.album

    @property
    def media_image_url(self) -> str | None:
        """Return track album art URL if valid."""
        return self.speaker_state.album_art_url

    @property
    def media_position(self) -> int | None:
        """Return current track position in seconds."""
        return self._last_position

    @property
    def media_position_updated_at(self) -> datetime | None:
        """Return timestamp of media position update."""
        return self._last_position_at

    @property
    def media_duration(self) -> int | None:
        """Return track duration in seconds when known."""
        dur = self.speaker_state.duration_seconds
        return dur if dur > 0 else None

    @property
    def group_members(self) -> list[str] | None:
        """Return entity_ids of grouped AudioPro speakers if multiroom is active."""
        state = self.speaker_state
        if not state.slave_ips and state.slave_count == 0:
            return None
        members: list[str] = [self.entity_id]
        registry_entries = self.hass.config_entries.async_loaded_entries(DOMAIN)
        for entry in registry_entries:
            if not hasattr(entry, "runtime_data"):
                continue
            coord: AudioProDataUpdateCoordinator = entry.runtime_data.coordinator
            if coord.client.host in state.slave_ips:
                for ent in self.hass.states.async_entity_ids("media_player"):
                    st = self.hass.states.get(ent)
                    if st and coord.data.device_info.device_name and st.name == coord.data.device_info.device_name:
                        if ent not in members:
                            members.append(ent)
        return members

    async def _exec(self, coro: Any) -> None:
        try:
            await coro
        except AudioProClientError as err:
            raise HomeAssistantError(str(err)) from err
        await self.coordinator.async_request_refresh()

    async def async_media_play(self) -> None:
        """Resume playback."""
        await self._exec(self.coordinator.client.async_play())

    async def async_media_pause(self) -> None:
        """Pause playback."""
        await self._exec(self.coordinator.client.async_pause())

    async def async_media_stop(self) -> None:
        """Stop playback."""
        await self._exec(self.coordinator.client.async_stop())

    async def async_media_next_track(self) -> None:
        """Skip to next track."""
        await self._exec(self.coordinator.client.async_next_track())

    async def async_media_previous_track(self) -> None:
        """Return to previous track."""
        await self._exec(self.coordinator.client.async_previous_track())

    async def async_media_seek(self, position: float) -> None:
        """Seek to position in seconds."""
        await self._exec(self.coordinator.client.async_seek(int(position)))

    async def async_set_volume_level(self, volume: float) -> None:
        """Set speaker volume level (0.0..1.0)."""
        await self._exec(self.coordinator.client.async_set_volume(int(round(volume * 100))))

    async def async_mute_volume(self, mute: bool) -> None:
        """Mute or unmute speaker."""
        await self._exec(self.coordinator.client.async_set_mute(mute))

    async def async_select_source(self, source: str) -> None:
        """Switch physical or network input source."""
        source_key = INPUT_SOURCE_FROM_LABEL.get(source, source)
        await self._exec(self.coordinator.client.async_switch_input(source_key))

    async def async_select_sound_mode(self, sound_mode: str) -> None:
        """Select EQ preset."""
        preset_key = SOUND_MODE_FROM_LABEL.get(sound_mode, sound_mode.lower())
        await self._exec(self.coordinator.client.async_set_eq_preset(preset_key))

    async def async_set_repeat(self, repeat: RepeatMode) -> None:
        """Set repeat mode."""
        loop_code = _LOOP_FROM_REPEAT[repeat][self.shuffle]
        await self._exec(self.coordinator.client.async_set_loop_mode(loop_code))

    async def async_set_shuffle(self, shuffle: bool) -> None:
        """Set shuffle mode."""
        loop_code = _LOOP_FROM_REPEAT[self.repeat][shuffle]
        await self._exec(self.coordinator.client.async_set_loop_mode(loop_code))

    async def async_play_media(
        self, media_type: MediaType | str, media_id: str, **kwargs: Any
    ) -> None:
        """Play media URL or Home Assistant media_source (TTS, Radio Browser, local)."""
        if media_source.is_media_source_id(media_id):
            resolved = await media_source.async_resolve_media(
                self.hass, media_id, self.entity_id
            )
            media_id = resolved.url
        url = async_process_play_media_url(self.hass, media_id)
        await self._exec(self.coordinator.client.async_play_url(url))

    async def async_browse_media(
        self,
        media_content_type: MediaType | str | None = None,
        media_content_id: str | None = None,
    ) -> BrowseMedia:
        """Browse Home Assistant media sources."""
        return await media_source.async_browse_media(
            self.hass,
            media_content_id,
            content_filter=lambda item: item.media_content_type.startswith("audio/"),
        )

    async def async_join_players(self, group_members: list[str]) -> None:
        """Join other AudioPro speakers to this speaker as LinkPlay master."""
        master_ip = self.coordinator.client.host
        entries = self.hass.config_entries.async_loaded_entries(DOMAIN)
        for member_entity_id in group_members:
            if member_entity_id == self.entity_id:
                continue
            member_state = self.hass.states.get(member_entity_id)
            if member_state is None:
                continue
            for entry in entries:
                if not hasattr(entry, "runtime_data"):
                    continue
                coord: AudioProDataUpdateCoordinator = entry.runtime_data.coordinator
                if coord.client.host == master_ip:
                    continue
                if coord.data.device_info.device_name == member_state.name:
                    await coord.client.async_join_group(master_ip)
                    await coord.async_request_refresh()
        await self.coordinator.async_request_refresh()

    async def async_unjoin_player(self) -> None:
        """Remove this speaker from its multiroom group."""
        await self._exec(self.coordinator.client.async_ungroup())
