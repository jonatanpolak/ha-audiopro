"""Async HTTP, UPnP SOAP, and TCP 8899 client for AudioPro / LinkPlay speakers."""

from __future__ import annotations

import asyncio
from contextlib import suppress
import logging
import time
from typing import Any
from urllib.parse import quote
import xml.sax.saxutils as xml_sax

import aiohttp

from .const import (
    CHANNEL_MODE_TO_CODE,
    DEFAULT_HTTP_PORT,
    DEFAULT_TIMEOUT,
    DEFAULT_UART_PORT,
    DEFAULT_UPNP_PORT,
    EQ_MCU_TONE_TARGETS,
    EQ_PRESET_TO_CODE,
    INPUT_SOURCE_SWITCH_CMDS,
)
from .mcu_protocol import (
    QUERY_EQ_COMMAND,
    AudioProMCUEQState,
    build_bass_command,
    build_treble_command,
    clamp_tone,
    decode_frames,
    encode_frame,
    parse_eq_frames,
)
from .parsers import (
    AudioProHardwarePreset,
    AudioProState,
    channel_mode_from_int,
    detect_active_source,
    eq_preset_from_int,
    matching_mcu_eq_preset,
    normalize_playback_status,
    parse_didl_lite,
    parse_eq_stat,
    parse_player_status,
    parse_slave_list,
    parse_status_ex,
    parse_upnp_get_info_ex,
    parse_upnp_key_mapping,
    supported_inputs_from_plm,
)

_LOGGER = logging.getLogger(__name__)


class AudioProClientError(Exception):
    """Base error for AudioPro communication."""


class AudioProClient:
    """Async client combining LinkPlay HTTP API, UPnP SOAP, and TCP 8899 MCU DSP."""

    def __init__(
        self,
        host: str,
        session: aiohttp.ClientSession,
        *,
        http_port: int = DEFAULT_HTTP_PORT,
        upnp_port: int = DEFAULT_UPNP_PORT,
        uart_port: int = DEFAULT_UART_PORT,
        timeout: float = DEFAULT_TIMEOUT,
    ) -> None:
        self.host = host.strip()
        self._session = session
        self.http_port = int(http_port)
        self.upnp_port = int(upnp_port)
        self.uart_port = int(uart_port)
        self.timeout = float(timeout)
        self._tcp_lock = asyncio.Lock()
        self._detected_eq_backend: str = "unknown"

        if not self.host:
            raise ValueError("Host IP cannot be empty")

    # MARK: - LinkPlay HTTP API (port 80)

    def _http_url(self, command: str) -> str:
        encoded = quote(command, safe="-._~:")
        return f"http://{self.host}:{self.http_port}/httpapi.asp?command={encoded}"

    async def async_http_command(self, command: str) -> bytes:
        """Execute GET /httpapi.asp?command=... and return raw body bytes."""
        url = self._http_url(command)
        req_timeout = aiohttp.ClientTimeout(total=self.timeout)
        try:
            async with self._session.get(url, timeout=req_timeout) as resp:
                data = await resp.read()
                if not 200 <= resp.status < 300:
                    text = data.decode("utf-8", errors="replace")
                    raise AudioProClientError(f"HTTP {resp.status} for {command}: {text}")
                return data
        except (aiohttp.ClientError, TimeoutError) as err:
            raise AudioProClientError(
                f"Connection error to {self.host}:{self.http_port}: {err}"
            ) from err

    async def async_http_control(self, command: str) -> str:
        """Execute control HTTP command and validate speaker reply."""
        data = await self.async_http_command(command)
        text = data.decode("utf-8", errors="replace").strip()
        lower = text.lower()
        if lower in {"unknown command", "failed"} or lower.startswith("error"):
            raise AudioProClientError(f"Command {command} rejected ({text})")
        return text

    # MARK: - UPnP / DLNA SOAP (port 59152)

    async def async_send_soap(
        self,
        control_path: str,
        service_type: str,
        action: str,
        body_inner_xml: str,
    ) -> bytes:
        """Send UPnP SOAP action to speaker."""
        url = f"http://{self.host}:{self.upnp_port}{control_path}"
        envelope = (
            '<?xml version="1.0" encoding="utf-8"?>'
            '<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" '
            's:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/">'
            "<s:Body>"
            f'<u:{action} xmlns:u="{service_type}">'
            f"{body_inner_xml}"
            f"</u:{action}>"
            "</s:Body>"
            "</s:Envelope>"
        )
        headers = {
            "Content-Type": 'text/xml; charset="utf-8"',
            "SOAPACTION": f'"{service_type}#{action}"',
        }
        req_timeout = aiohttp.ClientTimeout(total=self.timeout)
        try:
            async with self._session.post(
                url, data=envelope.encode("utf-8"), headers=headers, timeout=req_timeout
            ) as resp:
                data = await resp.read()
                if not 200 <= resp.status < 300:
                    text = data.decode("utf-8", errors="replace")
                    raise AudioProClientError(
                        f"UPnP HTTP {resp.status} for {action}: {text}"
                    )
                return data
        except (aiohttp.ClientError, TimeoutError) as err:
            raise AudioProClientError(
                f"UPnP error to {self.host}:{self.upnp_port}: {err}"
            ) from err

    # MARK: - LinkPlay TCP 8899 UART Passthrough

    async def _tcp_send_and_close(self, payload: str) -> None:
        try:
            _, writer = await asyncio.wait_for(
                asyncio.open_connection(self.host, self.uart_port),
                timeout=self.timeout,
            )
        except (OSError, TimeoutError) as err:
            raise AudioProClientError(
                f"TCP {self.uart_port} connect error: {err}"
            ) from err

        try:
            writer.write(encode_frame(payload))
            await asyncio.wait_for(writer.drain(), timeout=self.timeout)
        except (OSError, TimeoutError) as err:
            raise AudioProClientError(
                f"TCP {self.uart_port} write error: {err}"
            ) from err
        finally:
            with suppress(OSError, RuntimeError):
                writer.close()
                await asyncio.wait_for(writer.wait_closed(), timeout=0.4)

    async def _tcp_query_eq_frames(self) -> list[str]:
        try:
            reader, writer = await asyncio.wait_for(
                asyncio.open_connection(self.host, self.uart_port),
                timeout=self.timeout,
            )
        except (OSError, TimeoutError) as err:
            raise AudioProClientError(
                f"TCP {self.uart_port} connect error: {err}"
            ) from err

        try:
            writer.write(encode_frame(QUERY_EQ_COMMAND))
            await asyncio.wait_for(writer.drain(), timeout=self.timeout)

            buffer = bytearray()
            deadline = time.monotonic() + 0.9
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                wait_s = min(remaining, 0.35 if not buffer else 0.12)
                try:
                    chunk = await asyncio.wait_for(reader.read(4096), timeout=wait_s)
                except TimeoutError:
                    break
                if not chunk:
                    break
                buffer.extend(chunk)
                frames = decode_frames(bytes(buffer))
                parsed = parse_eq_frames(frames)
                if parsed is not None and parsed.is_complete:
                    return frames
            return decode_frames(bytes(buffer))
        except (OSError, TimeoutError) as err:
            raise AudioProClientError(
                f"TCP {self.uart_port} read error: {err}"
            ) from err
        finally:
            with suppress(OSError, RuntimeError):
                writer.close()
                await asyncio.wait_for(writer.wait_closed(), timeout=0.4)

    async def _perform_tcp8899_exchange(
        self,
        commands: list[tuple[str, float]],
        *,
        query_readback: bool,
    ) -> list[str]:
        if self.uart_port <= 0:
            return []
        async with self._tcp_lock:
            for payload, post_delay in commands:
                await self._tcp_send_and_close(payload)
                if post_delay > 0:
                    await asyncio.sleep(post_delay)
            if not query_readback:
                return []
            return await self._tcp_query_eq_frames()

    async def async_fetch_mcu_eq(self) -> AudioProMCUEQState | None:
        """Query AudioPro MCU DSP EQ state over TCP 8899."""
        if self.uart_port <= 0:
            return None
        try:
            frames = await self._perform_tcp8899_exchange([], query_readback=True)
            return parse_eq_frames(frames)
        except AudioProClientError:
            return None

    async def _should_use_mcu_eq(self) -> bool:
        if self.uart_port <= 0:
            return False
        if self._detected_eq_backend == "mcu_passthrough":
            return True
        if self._detected_eq_backend == "http_linkplay":
            return False
        probed = await self.async_fetch_mcu_eq()
        if probed is not None and probed.has_tone_values:
            self._detected_eq_backend = "mcu_passthrough"
            return True
        self._detected_eq_backend = "http_linkplay"
        return False

    # MARK: - Full State Read

    async def _safe_optional_http(self, command: str) -> bytes | None:
        try:
            return await self.async_http_command(command)
        except AudioProClientError:
            return None

    async def _safe_optional_soap(
        self,
        control_path: str,
        service_type: str,
        action: str,
        body_inner_xml: str,
    ) -> bytes | None:
        try:
            return await self.async_send_soap(
                control_path, service_type, action, body_inner_xml
            )
        except AudioProClientError:
            return None

    async def async_fetch_full_state(
        self,
        *,
        include_presets: bool = False,
        existing_presets: list[AudioProHardwarePreset] | None = None,
    ) -> AudioProState:
        """Fetch consolidated HTTP, UPnP, and MCU DSP state from the speaker."""
        (
            status_ex_data,
            player_data,
            eq_stat_data,
            eq_preset_data,
            mcu_eq,
            shutdown_data,
            power_data,
            slave_data,
            upnp_info_data,
        ) = await asyncio.gather(
            self.async_http_command("getStatusEx"),
            self.async_http_command("getPlayerStatus"),
            self._safe_optional_http("EQGetStat"),
            self._safe_optional_http("getEqualizer"),
            self.async_fetch_mcu_eq(),
            self._safe_optional_http("getShutdown"),
            self._safe_optional_http("getPowerStatus"),
            self._safe_optional_http("getSlaveList"),
            self._safe_optional_soap(
                "/upnp/control/rendertransport1",
                "urn:schemas-upnp-org:service:AVTransport:1",
                "GetInfoEx",
                "<InstanceID>0</InstanceID>",
            ),
        )

        state = AudioProState()
        info = parse_status_ex(status_ex_data)
        if info is not None:
            if not info.ip:
                info.ip = self.host
            if power_data:
                pwr = power_data.decode("utf-8", errors="replace").strip()
                if pwr:
                    info.power_status = pwr
            state.device_info = info
            state.supported_inputs = supported_inputs_from_plm(info.plm_support_hex)
        else:
            state.device_info.ip = self.host

        player_dto = parse_player_status(player_data)
        upnp_dto = parse_upnp_get_info_ex(upnp_info_data) if upnp_info_data else None

        if player_dto is not None:
            state.raw_mode_code = player_dto.mode
            state.volume = player_dto.volume
            state.is_muted = player_dto.mute
            state.channel_mode = channel_mode_from_int(player_dto.channel)
            state.loop_mode = player_dto.loop
            state.eq_preset = eq_preset_from_int(player_dto.eq)
            state.title = player_dto.title
            state.artist = player_dto.artist
            state.album = player_dto.album
            if player_dto.cur_pos_ms > 0:
                state.position_seconds = player_dto.cur_pos_ms // 1000
            if player_dto.tot_len_ms > 0:
                state.duration_seconds = player_dto.tot_len_ms // 1000

        if upnp_dto is not None:
            state.raw_play_medium = upnp_dto.play_medium
            state.slave_count = upnp_dto.slave_count
            state.spotify_active = upnp_dto.spotify_active
            state.track_uri = upnp_dto.track_uri
            state.track_source = upnp_dto.track_source
            if player_dto is None and upnp_dto.current_volume is not None:
                state.volume = max(0, min(100, upnp_dto.current_volume))
            if upnp_dto.current_channel is not None:
                state.channel_mode = channel_mode_from_int(upnp_dto.current_channel)
            if upnp_dto.loop_mode is not None:
                state.loop_mode = upnp_dto.loop_mode
            if upnp_dto.rel_time_seconds > 0:
                state.position_seconds = upnp_dto.rel_time_seconds
            if upnp_dto.track_duration_seconds > 0:
                state.duration_seconds = upnp_dto.track_duration_seconds
            if didl := parse_didl_lite(upnp_dto.track_metadata_xml):
                if didl.title:
                    state.title = didl.title
                if didl.artist:
                    state.artist = didl.artist
                if didl.album:
                    state.album = didl.album
                state.album_art_url = didl.album_art_url

        if slave_data:
            state.slave_ips = parse_slave_list(slave_data)
            if state.slave_ips:
                state.slave_count = max(state.slave_count, len(state.slave_ips))

        state.playback_status = normalize_playback_status(
            player_dto.status if player_dto else None,
            upnp_dto.transport_state if upnp_dto else None,
        )
        state.active_source = detect_active_source(
            state.raw_mode_code,
            state.raw_play_medium,
            state.spotify_active,
        )

        if mcu_eq is not None and mcu_eq.has_tone_values:
            self._detected_eq_backend = "mcu_passthrough"
            state.eq_backend = "mcu_passthrough"
            state.eq_enabled = True
            state.mcu_eq = mcu_eq
            state.bass = mcu_eq.bass if mcu_eq.bass is not None else 0
            state.treble = mcu_eq.treble if mcu_eq.treble is not None else 0
            matched = matching_mcu_eq_preset(state.bass, state.treble)
            state.matched_eq_preset = matched
            state.eq_preset = matched or "custom"
        else:
            self._detected_eq_backend = "http_linkplay"
            state.eq_backend = "http_linkplay"
            if eq_stat_data and (eq := parse_eq_stat(eq_stat_data)):
                state.eq_enabled, state.treble, state.bass = eq
            if eq_preset_data:
                try:
                    eq_idx = int(eq_preset_data.decode("utf-8", errors="replace").strip())
                    state.eq_preset = eq_preset_from_int(eq_idx)
                except ValueError:
                    pass
            state.matched_eq_preset = state.eq_preset

        if shutdown_data:
            try:
                secs = int(shutdown_data.decode("utf-8", errors="replace").strip())
                state.shutdown_remaining_seconds = max(0, secs)
            except ValueError:
                pass

        preset_count = max(1, state.device_info.preset_key_count)
        if include_presets:
            key_data = await self._safe_optional_soap(
                "/upnp/control/PlayQueue1",
                "urn:schemas-wiimu-com:service:PlayQueue:1",
                "GetKeyMapping",
                "",
            )
            if key_data:
                state.hardware_presets = parse_upnp_key_mapping(
                    key_data, max_presets=preset_count
                )
            else:
                state.hardware_presets = [
                    AudioProHardwarePreset(number=i) for i in range(1, preset_count + 1)
                ]
        elif existing_presets:
            state.hardware_presets = existing_presets
        else:
            state.hardware_presets = [
                AudioProHardwarePreset(number=i) for i in range(1, preset_count + 1)
            ]

        return state

    # MARK: - Controls

    async def async_play(self) -> None:
        await self.async_http_control("setPlayerCmd:play")

    async def async_pause(self) -> None:
        await self.async_http_control("setPlayerCmd:pause")

    async def async_stop(self) -> None:
        await self.async_http_control("setPlayerCmd:stop")

    async def async_next_track(self) -> None:
        await self.async_http_control("setPlayerCmd:next")

    async def async_previous_track(self) -> None:
        await self.async_http_control("setPlayerCmd:prev")

    async def async_seek(self, seconds: int) -> None:
        await self.async_http_control(f"setPlayerCmd:seek:{max(0, int(seconds))}")

    async def async_set_volume(self, level: int) -> None:
        await self.async_http_control(f"setPlayerCmd:vol:{max(0, min(100, int(level)))}")

    async def async_set_mute(self, muted: bool) -> None:
        await self.async_http_control(f"setPlayerCmd:mute:{1 if muted else 0}")

    async def async_switch_input(self, source_key: str) -> None:
        cmds = INPUT_SOURCE_SWITCH_CMDS.get(source_key)
        if not cmds:
            raise AudioProClientError(f"Source {source_key} is not selectable")
        last_err: AudioProClientError | None = None
        for cmd in cmds:
            try:
                await self.async_http_control(f"setPlayerCmd:switchmode:{cmd}")
                return
            except AudioProClientError as err:
                last_err = err
        if last_err is not None:
            raise last_err

    async def async_set_loop_mode(self, loop_code: int) -> None:
        await self.async_http_control(f"setPlayerCmd:loopmode:{int(loop_code)}")

    async def async_set_channel_mode(self, channel_mode: str) -> None:
        code = CHANNEL_MODE_TO_CODE.get(channel_mode)
        if code is None:
            raise AudioProClientError(f"Unsupported channel mode: {channel_mode}")
        try:
            await self.async_send_soap(
                "/upnp/control/rendercontrol1",
                "urn:schemas-upnp-org:service:RenderingControl:1",
                "SetChannel",
                (
                    "<InstanceID>0</InstanceID>"
                    "<Channel>Master</Channel>"
                    f"<DesiredChannel>{code}</DesiredChannel>"
                ),
            )
        except AudioProClientError:
            await self.async_http_control(f"setPlayerCmd:channel:{code}")

    async def async_set_eq_preset(self, preset: str) -> AudioProMCUEQState | None:
        if await self._should_use_mcu_eq():
            if preset == "custom":
                return await self.async_fetch_mcu_eq()
            target = EQ_MCU_TONE_TARGETS.get(preset)
            if target is None:
                raise AudioProClientError(f"Unsupported EQ preset: {preset}")
            target_bass, target_treble = target
            frames = await self._perform_tcp8899_exchange(
                [
                    (build_bass_command(target_bass), 0.09),
                    (build_treble_command(target_treble), 0.12),
                ],
                query_readback=True,
            )
            verified = parse_eq_frames(frames)
            if (
                verified is None
                or verified.bass != target_bass
                or verified.treble != target_treble
            ):
                raise AudioProClientError(
                    f"Speaker did not confirm EQ preset {preset} ({target_bass}/{target_treble})"
                )
            return verified

        code = EQ_PRESET_TO_CODE.get(preset)
        if code is None:
            raise AudioProClientError(f"Unsupported HTTP EQ preset: {preset}")
        await self.async_http_control(f"setPlayerCmd:equalizer:{code}")
        return None

    async def async_set_bass(self, bass: int) -> AudioProMCUEQState | None:
        if await self._should_use_mcu_eq():
            clamped = clamp_tone(bass)
            frames = await self._perform_tcp8899_exchange(
                [(build_bass_command(clamped), 0.12)],
                query_readback=True,
            )
            verified = parse_eq_frames(frames)
            if verified is None or verified.bass != clamped:
                raise AudioProClientError(
                    f"Speaker did not confirm bass level {clamped}"
                )
            return verified

        clamped = max(-10, min(10, int(bass)))
        await self.async_http_control(f"setEqualizer:bass:{clamped}")
        return None

    async def async_set_treble(self, treble: int) -> AudioProMCUEQState | None:
        if await self._should_use_mcu_eq():
            clamped = clamp_tone(treble)
            frames = await self._perform_tcp8899_exchange(
                [(build_treble_command(clamped), 0.12)],
                query_readback=True,
            )
            verified = parse_eq_frames(frames)
            if verified is None or verified.treble != clamped:
                raise AudioProClientError(
                    f"Speaker did not confirm treble level {clamped}"
                )
            return verified

        clamped = max(-10, min(10, int(treble)))
        await self.async_http_control(f"setEqualizer:treble:{clamped}")
        return None

    async def async_trigger_preset(self, preset_number: int) -> None:
        clamped = max(1, min(10, int(preset_number)))
        await self.async_http_control(f"MCUKeyShortClick:{clamped}")

    async def async_set_sleep_timer(self, seconds: int) -> None:
        val = -1 if seconds <= 0 else int(seconds)
        await self.async_http_control(f"setShutdown:{val}")

    async def async_play_url(self, media_url: str) -> None:
        clean = media_url.strip()
        if not clean:
            raise AudioProClientError("Media URL cannot be empty")
        await self.async_http_control(f"setPlayerCmd:play:{clean}")

    async def async_set_device_name(self, name: str) -> None:
        clean = name.strip()
        if not clean:
            raise AudioProClientError("Device name cannot be empty")
        escaped = xml_sax.escape(clean)
        await self.async_send_soap(
            "/upnp/control/rendercontrol1",
            "urn:schemas-upnp-org:service:RenderingControl:1",
            "SetDeviceName",
            f"<Name>{escaped}</Name>",
        )

    async def async_timesync(self) -> None:
        await self.async_http_command("timeSync")

    async def async_reboot(self) -> None:
        with suppress(AudioProClientError):
            await self.async_http_command("reboot")

    async def async_join_group(self, master_ip: str) -> None:
        await self.async_http_control(f"ConnectMasterAp:JoinGroupMaster:eth{master_ip.strip()}:wifi0.0.0.0")

    async def async_ungroup(self) -> None:
        await self.async_http_control("multiroom:Ungroup")
