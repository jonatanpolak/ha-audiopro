"""Constants for the AudioPro integration."""

from __future__ import annotations

from typing import Final

DOMAIN: Final = "audiopro"

CONF_HTTP_PORT: Final = "http_port"
CONF_UPNP_PORT: Final = "upnp_port"
CONF_UART_PORT: Final = "uart_port"

DEFAULT_HTTP_PORT: Final = 80
DEFAULT_UPNP_PORT: Final = 59152
DEFAULT_UART_PORT: Final = 8899
DEFAULT_SCAN_INTERVAL: Final = 5
DEFAULT_TIMEOUT: Final = 4.0

MIN_SCAN_INTERVAL: Final = 2
MAX_SCAN_INTERVAL: Final = 120

INPUT_SOURCE_SWITCH_CMDS: Final[dict[str, tuple[str, ...]]] = {
    "wifi": ("wifi",),
    "line_in": ("line-in", "aux"),
    "bluetooth": ("bluetooth",),
    "optical": ("optical",),
    "hdmi_arc": ("HDMI", "hdmi"),
    "coaxial": ("coaxial",),
    "usb": ("udisk",),
}

INPUT_SOURCE_LABELS: Final[dict[str, str]] = {
    "wifi": "Wi-Fi",
    "line_in": "AUX / Line-In",
    "bluetooth": "Bluetooth",
    "optical": "Optical",
    "hdmi_arc": "HDMI ARC",
    "coaxial": "Coaxial",
    "usb": "USB",
    "airplay": "AirPlay",
    "spotify": "Spotify Connect",
    "dlna": "DLNA / UPnP",
}

INPUT_SOURCE_FROM_LABEL: Final[dict[str, str]] = {
    value: key for key, value in INPUT_SOURCE_LABELS.items()
}

CHANNEL_MODE_FROM_CODE: Final[dict[int, str]] = {
    0: "stereo",
    1: "left",
    2: "right",
}
CHANNEL_MODE_TO_CODE: Final[dict[str, int]] = {
    value: key for key, value in CHANNEL_MODE_FROM_CODE.items()
}

EQ_PRESET_FROM_CODE: Final[dict[int, str]] = {
    0: "flat",
    1: "classic",
    2: "pop",
    3: "jazz",
    4: "vocal",
}
EQ_PRESET_TO_CODE: Final[dict[str, int]] = {
    value: key for key, value in EQ_PRESET_FROM_CODE.items()
}
EQ_MCU_TONE_TARGETS: Final[dict[str, tuple[int, int]]] = {
    "flat": (0, 0),
    "classic": (1, 2),
    "pop": (3, 2),
    "jazz": (2, 1),
    "vocal": (-1, 3),
}

SOUND_MODE_LABELS: Final[dict[str, str]] = {
    "flat": "Flat",
    "classic": "Classic",
    "pop": "Pop",
    "jazz": "Jazz",
    "vocal": "Vocal",
}
SOUND_MODE_FROM_LABEL: Final[dict[str, str]] = {
    value: key for key, value in SOUND_MODE_LABELS.items()
}

SERVICE_PLAY_PRESET: Final = "play_preset"
SERVICE_SET_SLEEP_TIMER: Final = "set_sleep_timer"
SERVICE_SET_DEVICE_NAME: Final = "set_device_name"
SERVICE_SEND_HTTP_COMMAND: Final = "send_http_command"
