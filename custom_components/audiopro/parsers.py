"""HTTP JSON, UPnP SOAP XML, and DIDL-Lite parsers for AudioPro / LinkPlay speakers."""

from __future__ import annotations

from dataclasses import dataclass, field
import json
from typing import Any
from urllib.parse import urlparse
import xml.etree.ElementTree as ET

from .const import (
    CHANNEL_MODE_FROM_CODE,
    EQ_MCU_TONE_TARGETS,
    EQ_PRESET_FROM_CODE,
)
from .mcu_protocol import AudioProMCUEQState

_PLACEHOLDERS = frozenset({"unknown", "un_known", "none", "null"})
DEFAULT_A26_INPUTS: tuple[str, ...] = ("wifi", "line_in", "bluetooth", "optical", "hdmi_arc")


@dataclass(slots=True)
class AudioProHardwarePreset:
    """Hardware preset button metadata from UPnP PlayQueue:1#GetKeyMapping."""

    number: int
    name: str | None = None
    source: str | None = None
    artwork_url: str | None = None


@dataclass(slots=True)
class AudioProDeviceInfo:
    """Normalized device identity and network metadata from getStatusEx."""

    uuid: str = ""
    upnp_uuid: str = ""
    device_name: str = "AudioPro"
    group_name: str = ""
    project: str = "AudioPro"
    firmware: str = ""
    hardware: str = ""
    release_date: str = ""
    mac: str = ""
    sta_mac: str = ""
    ip: str = ""
    ssid_decoded: str = ""
    wifi_channel: int = 0
    rssi: int = 0
    plm_support_hex: str = "0x416"
    preset_key_count: int = 5
    internet_online: bool = False
    mcu_ver: str = ""
    uart_pass_port: int = 8899
    power_status: str = "normal"


@dataclass(slots=True)
class AudioProState:
    """Complete aggregated state for an AudioPro / LinkPlay speaker."""

    device_info: AudioProDeviceInfo = field(default_factory=AudioProDeviceInfo)
    playback_status: str = "idle"
    active_source: str = "wifi"
    raw_mode_code: int = 0
    raw_play_medium: str = ""
    supported_inputs: list[str] = field(default_factory=lambda: list(DEFAULT_A26_INPUTS))

    volume: int = 0
    is_muted: bool = False
    channel_mode: str = "stereo"
    loop_mode: int = 0
    eq_preset: str = "flat"
    matched_eq_preset: str | None = "flat"
    eq_backend: str = "unknown"
    eq_enabled: bool = False
    treble: int = 0
    bass: int = 0
    mcu_eq: AudioProMCUEQState | None = None

    title: str | None = None
    artist: str | None = None
    album: str | None = None
    album_art_url: str | None = None
    track_uri: str | None = None
    track_source: str | None = None
    position_seconds: int = 0
    duration_seconds: int = 0

    shutdown_remaining_seconds: int = 0
    hardware_presets: list[AudioProHardwarePreset] = field(default_factory=list)
    slave_ips: list[str] = field(default_factory=list)
    slave_count: int = 0
    group_role: int = 0
    spotify_active: bool = False


@dataclass(slots=True)
class LinkPlayPlayerStatusDTO:
    """Decoded JSON from getPlayerStatus."""

    mode: int = 0
    loop: int = 0
    eq: int = 0
    channel: int = 0
    status: str = ""
    cur_pos_ms: int = 0
    tot_len_ms: int = 0
    title: str | None = None
    artist: str | None = None
    album: str | None = None
    volume: int = 0
    mute: bool = False


@dataclass(slots=True)
class UPnPInfoExDTO:
    """Decoded XML from AVTransport:1#GetInfoEx."""

    transport_state: str = ""
    transport_status: str = ""
    track_duration_seconds: int = 0
    rel_time_seconds: int = 0
    track_metadata_xml: str = ""
    track_uri: str | None = None
    current_volume: int | None = None
    current_channel: int | None = None
    loop_mode: int | None = None
    slave_count: int = 0
    play_medium: str = ""
    track_source: str | None = None
    spotify_active: bool = False


@dataclass(slots=True)
class DIDLMetadata:
    """Decoded DIDL-Lite track metadata."""

    title: str | None = None
    artist: str | None = None
    album: str | None = None
    album_art_url: str | None = None


def _flex_str(raw: Any) -> str | None:
    if isinstance(raw, str):
        return raw
    if isinstance(raw, (int, float)):
        return str(raw)
    return None


def _flex_int(raw: Any) -> int | None:
    if isinstance(raw, bool):
        return int(raw)
    if isinstance(raw, int):
        return raw
    if isinstance(raw, float):
        return int(raw)
    if isinstance(raw, str):
        try:
            return int(raw.strip())
        except ValueError:
            return None
    return None


def sanitize_placeholder(raw: str | None) -> str | None:
    """Return None for empty strings and LinkPlay placeholder values."""
    if raw is None:
        return None
    trimmed = raw.strip()
    if not trimmed or trimmed.lower() in _PLACEHOLDERS:
        return None
    return trimmed


def decode_hex_utf8(raw: str | None) -> str | None:
    """Decode LinkPlay hex-encoded UTF-8 string, falling back to sanitized raw text."""
    if raw is None:
        return None
    clean = raw.strip()
    if not clean:
        return None
    if len(clean) % 2 == 0:
        try:
            decoded_bytes = bytes.fromhex(clean)
            text = decoded_bytes.decode("utf-8").strip("\x00\r\n\t ")
            return sanitize_placeholder(text)
        except ValueError:
            pass
    return sanitize_placeholder(clean)


def supported_inputs_from_plm(raw_hex: str) -> list[str]:
    """Decode LinkPlay plm_support hex bitmask into supported input source keys."""
    cleaned = raw_hex.strip().lower().removeprefix("0x")
    if not cleaned:
        return list(DEFAULT_A26_INPUTS)
    try:
        mask = int(cleaned, 16)
    except ValueError:
        return list(DEFAULT_A26_INPUTS)

    result = ["wifi"]
    if mask & 0x02:
        result.append("line_in")
    if mask & 0x04:
        result.append("bluetooth")
    if mask & 0x08:
        result.append("usb")
    if mask & 0x10:
        result.append("optical")
    if mask & 0x40:
        result.append("coaxial")
    if mask & 0x400:
        result.append("hdmi_arc")
    return result


def detect_active_source(
    player_mode: int, play_medium: str | None, spotify_active: bool
) -> str:
    """Determine active audio source key from LinkPlay mode and UPnP PlayMedium."""
    if spotify_active:
        return "spotify"

    if play_medium:
        med = play_medium.strip().upper()
        medium_map = {
            "LINE-IN": "line_in",
            "LINE_IN": "line_in",
            "AUX": "line_in",
            "LINEIN": "line_in",
            "OPTICAL": "optical",
            "SPDIF": "optical",
            "BLUETOOTH": "bluetooth",
            "BT": "bluetooth",
            "HDMI": "hdmi_arc",
            "HDMI-ARC": "hdmi_arc",
            "HDMI_ARC": "hdmi_arc",
            "ARC": "hdmi_arc",
            "TV": "hdmi_arc",
            "COAXIAL": "coaxial",
            "COAX": "coaxial",
            "UDISK": "usb",
            "USB": "usb",
            "AIRPLAY": "airplay",
            "SPOTIFY": "spotify",
            "THIRD-DLNA": "dlna",
        }
        if med in medium_map:
            return medium_map[med]

    mode_map = {
        1: "airplay",
        2: "dlna",
        10: "wifi",
        11: "usb",
        20: "wifi",
        31: "spotify",
        40: "line_in",
        41: "bluetooth",
        43: "optical",
        45: "line_in",
        47: "coaxial",
        49: "hdmi_arc",
    }
    return mode_map.get(player_mode, "wifi")


def normalize_playback_status(
    linkplay_status: str | None, transport_state: str | None
) -> str:
    """Normalize HTTP status and UPnP TransportState into HA playback status."""
    if linkplay_status:
        low = linkplay_status.strip().lower()
        if low in {"play", "playing"}:
            return "playing"
        if low in {"pause", "paused"}:
            return "paused"
        if low in {"stop", "stopped"}:
            return "stopped"
        if low in {"load", "loading", "buffering"}:
            return "buffering"

    if transport_state:
        up = transport_state.strip().upper()
        if up == "PLAYING":
            return "playing"
        if up == "PAUSED_PLAYBACK":
            return "paused"
        if up == "STOPPED":
            return "stopped"
        if up == "TRANSITIONING":
            return "buffering"
        if up == "NO_MEDIA_PRESENT":
            return "idle"

    return "idle"


def matching_mcu_eq_preset(bass: int, treble: int) -> str | None:
    """Return matching EQ preset name for (bass, treble) pair, or None if custom."""
    for preset, (target_bass, target_treble) in EQ_MCU_TONE_TARGETS.items():
        if target_bass == bass and target_treble == treble:
            return preset
    return None


def parse_time_to_seconds(raw: str) -> int:
    """Parse 'HH:MM:SS' or 'MM:SS' duration string to seconds."""
    clean = raw.strip()
    if not clean or clean.upper() == "NOT_IMPLEMENTED":
        return 0
    parts: list[int] = []
    for segment in clean.split(":"):
        try:
            parts.append(int(segment))
        except ValueError:
            return 0
    if len(parts) == 3:
        return max(0, parts[0] * 3600 + parts[1] * 60 + parts[2])
    if len(parts) == 2:
        return max(0, parts[0] * 60 + parts[1])
    if len(parts) == 1:
        return max(0, parts[0])
    return 0


def parse_status_ex(raw_bytes: bytes) -> AudioProDeviceInfo | None:
    """Parse JSON response from httpapi.asp?command=getStatusEx."""
    try:
        data = json.loads(raw_bytes.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None
    if not isinstance(data, dict):
        return None

    info = AudioProDeviceInfo()
    info.uuid = _flex_str(data.get("uuid")) or ""
    info.upnp_uuid = _flex_str(data.get("upnp_uuid")) or ""
    info.device_name = (
        _flex_str(data.get("DeviceName"))
        or _flex_str(data.get("GroupName"))
        or "AudioPro"
    )
    info.group_name = _flex_str(data.get("GroupName")) or info.device_name
    info.project = _flex_str(data.get("project")) or "AudioPro"
    info.firmware = _flex_str(data.get("firmware")) or ""
    info.hardware = _flex_str(data.get("hardware")) or ""
    info.release_date = _flex_str(data.get("Release")) or ""
    info.mac = _flex_str(data.get("MAC")) or ""
    info.sta_mac = _flex_str(data.get("STA_MAC")) or ""
    info.ip = _flex_str(data.get("apcli0")) or _flex_str(data.get("eth2")) or ""

    if essid_raw := _flex_str(data.get("essid")):
        info.ssid_decoded = decode_hex_utf8(essid_raw) or essid_raw
    info.wifi_channel = _flex_int(data.get("WifiChannel")) or 0
    info.rssi = _flex_int(data.get("RSSI")) or 0
    info.plm_support_hex = _flex_str(data.get("plm_support")) or "0x416"
    info.preset_key_count = max(1, _flex_int(data.get("preset_key")) or 5)
    info.internet_online = (_flex_int(data.get("internet")) or 0) != 0
    info.mcu_ver = _flex_str(data.get("mcu_ver")) or ""
    if (port := _flex_int(data.get("uart_pass_port"))) is not None and 0 < port <= 65535:
        info.uart_pass_port = port
    return info


def parse_player_status(raw_bytes: bytes) -> LinkPlayPlayerStatusDTO | None:
    """Parse JSON response from httpapi.asp?command=getPlayerStatus."""
    try:
        data = json.loads(raw_bytes.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None
    if not isinstance(data, dict):
        return None

    dto = LinkPlayPlayerStatusDTO()
    dto.mode = _flex_int(data.get("mode")) or 0
    dto.loop = _flex_int(data.get("loop")) or 0
    dto.eq = _flex_int(data.get("eq")) or 0
    dto.channel = _flex_int(data.get("ch")) or 0
    dto.status = _flex_str(data.get("status")) or ""
    dto.cur_pos_ms = _flex_int(data.get("curpos")) or 0
    dto.tot_len_ms = _flex_int(data.get("totlen")) or 0
    dto.title = decode_hex_utf8(_flex_str(data.get("Title")))
    dto.artist = decode_hex_utf8(_flex_str(data.get("Artist")))
    dto.album = decode_hex_utf8(_flex_str(data.get("Album")))
    dto.volume = max(0, min(100, _flex_int(data.get("vol")) or 0))
    dto.mute = (_flex_int(data.get("mute")) or 0) != 0
    return dto


def parse_eq_stat(raw_bytes: bytes) -> tuple[bool, int, int] | None:
    """Parse JSON response from httpapi.asp?command=EQGetStat."""
    try:
        data = json.loads(raw_bytes.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None
    if not isinstance(data, dict):
        return None
    if any(k in data for k in ("EQEnable", "Treble", "Bass")):
        enabled = (_flex_int(data.get("EQEnable")) or 0) != 0
        treble = _flex_int(data.get("Treble")) or 0
        bass = _flex_int(data.get("Bass")) or 0
        return enabled, treble, bass
    if (stat := _flex_str(data.get("EQStat"))) is not None:
        return stat.lower() in {"on", "1"}, 0, 0
    return None


def parse_slave_list(raw_bytes: bytes) -> list[str]:
    """Parse IP addresses from httpapi.asp?command=getSlaveList."""
    try:
        data = json.loads(raw_bytes.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return []
    if not isinstance(data, dict):
        return []
    slaves = data.get("slave_list")
    if not isinstance(slaves, list):
        return []
    ips: list[str] = []
    for item in slaves:
        if isinstance(item, dict) and (ip := _flex_str(item.get("ip"))):
            ips.append(ip.strip())
    return ips


def _collect_xml_elements(xml_bytes: bytes) -> dict[str, str]:
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError:
        return {}

    fields: dict[str, str] = {}
    for elem in root.iter():
        tag = elem.tag
        if "}" in tag:
            tag = tag.split("}", 1)[1]
        text = (elem.text or "").strip()
        if tag not in fields or text:
            fields[tag] = text
        if ":" in tag:
            local = tag.split(":", 1)[1]
            if local not in fields or text:
                fields[local] = text
    return fields


def parse_upnp_get_info_ex(xml_bytes: bytes) -> UPnPInfoExDTO | None:
    """Parse SOAP response from AVTransport:1#GetInfoEx."""
    fields = _collect_xml_elements(xml_bytes)
    if not fields:
        return None

    dto = UPnPInfoExDTO()
    dto.transport_state = fields.get("CurrentTransportState", "")
    dto.transport_status = fields.get("CurrentTransportStatus", "")
    dto.track_duration_seconds = parse_time_to_seconds(fields.get("TrackDuration", ""))
    dto.rel_time_seconds = parse_time_to_seconds(fields.get("RelTime", ""))
    dto.track_metadata_xml = fields.get("TrackMetaData", "")
    dto.track_uri = sanitize_placeholder(fields.get("TrackURI"))
    dto.current_volume = _flex_int(fields.get("CurrentVolume"))
    dto.current_channel = _flex_int(fields.get("CurrentChannel"))
    dto.loop_mode = _flex_int(fields.get("LoopMode"))
    dto.play_medium = fields.get("PlayMedium", "").strip()
    dto.track_source = sanitize_placeholder(fields.get("TrackSource"))
    if (spot := _flex_int(fields.get("SpotifyActive"))) is not None:
        dto.spotify_active = spot != 0

    if slave_json := fields.get("SlaveList"):
        try:
            slave_obj = json.loads(slave_json)
            if isinstance(slave_obj, dict):
                dto.slave_count = _flex_int(slave_obj.get("slaves")) or 0
        except json.JSONDecodeError:
            pass
    return dto


def parse_didl_lite(xml_string: str) -> DIDLMetadata | None:
    """Parse DIDL-Lite XML embedded in UPnP TrackMetaData."""
    trimmed = xml_string.strip()
    if not trimmed or "<" not in trimmed:
        return None
    fields = _collect_xml_elements(trimmed.encode("utf-8"))
    if not fields:
        return None

    title = sanitize_placeholder(fields.get("title"))
    artist = sanitize_placeholder(fields.get("artist") or fields.get("creator"))
    album = sanitize_placeholder(fields.get("album"))
    art_raw = sanitize_placeholder(fields.get("albumArtURI"))
    art_url: str | None = None
    if art_raw:
        parsed = urlparse(art_raw)
        if parsed.scheme.lower() in {"http", "https"} and parsed.netloc:
            art_url = art_raw

    if not any((title, artist, album, art_url)):
        return None
    return DIDLMetadata(title=title, artist=artist, album=album, album_art_url=art_url)


def parse_upnp_key_mapping(
    xml_bytes: bytes, max_presets: int = 5
) -> list[AudioProHardwarePreset]:
    """Parse PlayQueue:1#GetKeyMapping response into numbered hardware presets."""
    count = max(1, max_presets)
    outer = _collect_xml_elements(xml_bytes)
    context_xml = outer.get("QueueContext") or outer.get("Result") or ""
    by_index: dict[int, AudioProHardwarePreset] = {}

    if context_xml.strip().startswith("<"):
        try:
            root = ET.fromstring(context_xml)
            for idx_fallback, elem in enumerate(root.iter(), start=1):
                tag = elem.tag.split("}", 1)[-1]
                if not tag.lower().startswith("key"):
                    continue
                suffix = tag[3:]
                num = _flex_int(suffix) if suffix else None
                children = {
                    child.tag.split("}", 1)[-1]: (child.text or "").strip()
                    for child in elem
                }
                if num is None:
                    num = (
                        _flex_int(children.get("KeyIndex"))
                        or _flex_int(children.get("Index"))
                        or idx_fallback
                    )
                if 1 <= num <= count:
                    name = sanitize_placeholder(
                        children.get("Name")
                        or children.get("Title")
                        or children.get("name")
                    )
                    source = sanitize_placeholder(
                        children.get("Source")
                        or children.get("source")
                        or children.get("Type")
                    )
                    art = sanitize_placeholder(
                        children.get("PicUrl")
                        or children.get("Url")
                        or children.get("albumArtURI")
                    )
                    by_index[num] = AudioProHardwarePreset(
                        number=num,
                        name=name,
                        source=source,
                        artwork_url=art,
                    )
        except ET.ParseError:
            pass

    return [by_index.get(idx, AudioProHardwarePreset(number=idx)) for idx in range(1, count + 1)]


def channel_mode_from_int(val: int | None) -> str:
    """Convert numeric channel mode to HA option string."""
    if val is None:
        return "stereo"
    return CHANNEL_MODE_FROM_CODE.get(val, "stereo")


def eq_preset_from_int(val: int | None) -> str:
    """Convert numeric HTTP EQ code to preset string."""
    if val is None:
        return "flat"
    return EQ_PRESET_FROM_CODE.get(val, "flat")
