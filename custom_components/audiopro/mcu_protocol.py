"""LinkPlay TCP 8899 UART passthrough codec for AudioPro MCU DSP/EQ registers."""

from __future__ import annotations

from dataclasses import dataclass
import struct

MAGIC_HEADER = b"\x18\x96\x18\x20"
HEADER_LENGTH = 20
SAFE_TONE_MIN = -5
SAFE_TONE_MAX = 5
QUERY_EQ_COMMAND = "MCU+PAS+GET:EQ&"


@dataclass(slots=True)
class AudioProMCUEQState:
    """Hardware DSP/EQ register values reported by AudioPro MCU over TCP 8899."""

    bass: int | None = None
    treble: int | None = None
    virtual_surround: int | None = None
    midnight_mode: bool | None = None
    sub_level: int | None = None
    raw_w: int | None = None

    @property
    def has_tone_values(self) -> bool:
        """Return True when either bass or treble tone register is populated."""
        return self.bass is not None or self.treble is not None

    @property
    def is_complete(self) -> bool:
        """Return True when all expected MCU EQ registers have been decoded."""
        return (
            self.bass is not None
            and self.treble is not None
            and self.virtual_surround is not None
            and self.midnight_mode is not None
            and self.sub_level is not None
            and self.raw_w is not None
        )


def clamp_tone(value: int) -> int:
    """Clamp bass/treble tone value to safe hardware range (-5..+5)."""
    return max(SAFE_TONE_MIN, min(SAFE_TONE_MAX, int(value)))


def format_two_char_signed_digit(value: int) -> str | None:
    """Format an integer in -9..9 as exact 2-char ASCII ('00'..'09' or '-1'..'-9')."""
    if not -9 <= value <= 9:
        return None
    if value < 0:
        return f"-{-value}"
    return f"0{value}"


def parse_two_char_signed_digit(raw: str) -> int | None:
    """Parse exact 2-char MCU signed digit ('00'..'09', '+1'..'+9', '-1'..'-9')."""
    if len(raw) != 2:
        return None
    sign_ch, digit_ch = raw[0], raw[1]
    if not ("0" <= digit_ch <= "9"):
        return None
    digit = int(digit_ch)
    if sign_ch == "-":
        return -digit
    if sign_ch in {"0", "+"}:
        return digit
    return None


def encode_frame(payload: str) -> bytes:
    """Encode ASCII/UTF-8 payload into a 20-byte-header LinkPlay TCP 8899 frame."""
    payload_bytes = payload.encode("utf-8")
    checksum = sum(payload_bytes) & 0xFFFFFFFF
    header = MAGIC_HEADER + struct.pack("<II", len(payload_bytes), checksum) + (b"\x00" * 8)
    return header + payload_bytes


def decode_frames(data: bytes) -> list[str]:
    """Decode valid checksum-verified binary frames from TCP 8899 byte stream."""
    frames: list[str] = []
    idx = 0
    total = len(data)

    while idx + HEADER_LENGTH <= total:
        if data[idx : idx + 4] != MAGIC_HEADER:
            idx += 1
            continue

        length, expected_checksum = struct.unpack_from("<II", data, idx + 4)
        payload_start = idx + HEADER_LENGTH
        payload_end = payload_start + length
        if length > 4096 or payload_end > total:
            idx += 1
            continue

        payload_slice = data[payload_start:payload_end]
        if (sum(payload_slice) & 0xFFFFFFFF) != expected_checksum:
            idx += 1
            continue

        try:
            decoded = payload_slice.decode("utf-8")
        except UnicodeDecodeError:
            idx += 1
            continue

        frames.append(decoded)
        idx = payload_end

    return frames


def build_bass_command(value: int) -> str:
    """Build 12-byte MCU bass command within -5..+5."""
    clamped = clamp_tone(value)
    formatted = format_two_char_signed_digit(clamped) or "00"
    return f"MCU+PAS+B{formatted}&"


def build_treble_command(value: int) -> str:
    """Build 12-byte MCU treble command within -5..+5."""
    clamped = clamp_tone(value)
    formatted = format_two_char_signed_digit(clamped) or "00"
    return f"MCU+PAS+T{formatted}&"


def parse_eq_frames(frames: list[str]) -> AudioProMCUEQState | None:
    """Parse decoded MCU+PAS+<key><2-char>& frames into AudioProMCUEQState."""
    state = AudioProMCUEQState()
    matched = False

    for raw in frames:
        trimmed = raw.strip("\r\n ")
        if len(trimmed) != 12 or not trimmed.startswith("MCU+PAS+") or not trimmed.endswith("&"):
            continue
        inner = trimmed[8:-1]
        if len(inner) != 3:
            continue
        key, val_raw = inner[0], inner[1:]
        val = parse_two_char_signed_digit(val_raw)
        if val is None:
            continue

        if key == "B":
            state.bass = val
            matched = True
        elif key == "T":
            state.treble = val
            matched = True
        elif key == "V":
            state.virtual_surround = val
            matched = True
        elif key == "M":
            state.midnight_mode = val != 0
            matched = True
        elif key == "S":
            state.sub_level = val
            matched = True
        elif key == "W":
            state.raw_w = val
            matched = True

    return state if matched else None
