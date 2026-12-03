"""Tests for AudioPro MCU TCP 8899 codec and HTTP/UPnP parsers."""

from __future__ import annotations

from pathlib import Path
import sys
import types
import unittest


def _install_ha_stub() -> None:
    pkg_root = Path(__file__).resolve().parents[1] / "custom_components"
    if "custom_components" not in sys.modules:
        cc = types.ModuleType("custom_components")
        cc.__path__ = [str(pkg_root)]
        sys.modules["custom_components"] = cc
    if "custom_components.audiopro" not in sys.modules:
        ap = types.ModuleType("custom_components.audiopro")
        ap.__path__ = [str(pkg_root / "audiopro")]
        sys.modules["custom_components.audiopro"] = ap


_install_ha_stub()

from custom_components.audiopro.mcu_protocol import (  # noqa: E402
    MAGIC_HEADER,
    build_bass_command,
    build_treble_command,
    decode_frames,
    encode_frame,
    parse_eq_frames,
    parse_two_char_signed_digit,
)
from custom_components.audiopro.parsers import (  # noqa: E402
    decode_hex_utf8,
    detect_active_source,
    matching_mcu_eq_preset,
    normalize_playback_status,
    parse_didl_lite,
    parse_player_status,
    parse_status_ex,
    parse_time_to_seconds,
    parse_upnp_get_info_ex,
    parse_upnp_key_mapping,
    supported_inputs_from_plm,
)


class TestMcuProtocol(unittest.TestCase):
    """Test LinkPlay TCP 8899 frame encoding/decoding and MCU EQ commands."""

    def test_encode_decode_roundtrip(self) -> None:
        cmd = build_bass_command(-3)
        self.assertEqual(cmd, "MCU+PAS+B-3&")
        self.assertEqual(len(cmd), 12)

        treble_cmd = build_treble_command(99)
        self.assertEqual(treble_cmd, "MCU+PAS+T05&")

        blob = encode_frame(cmd) + encode_frame(treble_cmd)
        self.assertTrue(blob.startswith(MAGIC_HEADER))
        decoded = decode_frames(blob)
        self.assertEqual(decoded, ["MCU+PAS+B-3&", "MCU+PAS+T05&"])

    def test_checksum_mismatch_skips_corrupted_frame(self) -> None:
        good = bytearray(encode_frame("MCU+PAS+B02&"))
        corrupted = bytearray(encode_frame("MCU+PAS+T01&"))
        corrupted[-2] ^= 0xFF
        decoded = decode_frames(bytes(good + corrupted))
        self.assertEqual(decoded, ["MCU+PAS+B02&"])

    def test_parse_eq_frames(self) -> None:
        frames = [
            "MCU+PAS+B03&",
            "MCU+PAS+T-1&\r\n",
            "MCU+PAS+V01&",
            "MCU+PAS+M00&",
            "MCU+PAS+S+2&",
            "MCU+PAS+W00&",
        ]
        eq = parse_eq_frames(frames)
        self.assertIsNotNone(eq)
        assert eq is not None
        self.assertEqual(eq.bass, 3)
        self.assertEqual(eq.treble, -1)
        self.assertEqual(eq.virtual_surround, 1)
        self.assertFalse(eq.midnight_mode)
        self.assertEqual(eq.sub_level, 2)
        self.assertEqual(eq.raw_w, 0)
        self.assertTrue(eq.is_complete)
        self.assertEqual(parse_two_char_signed_digit("00"), 0)
        self.assertIsNone(parse_two_char_signed_digit("xx"))


class TestParsers(unittest.TestCase):
    """Test LinkPlay HTTP JSON and UPnP SOAP XML parsers."""

    def test_decode_hex_utf8_and_placeholders(self) -> None:
        self.assertIsNone(decode_hex_utf8("556E6B6E6F776E"))  # "Unknown"
        self.assertEqual(decode_hex_utf8("5465737420536F6E67"), "Test Song")
        self.assertEqual(decode_hex_utf8("4D794E6574776F726B"), "MyNetwork")

    def test_supported_inputs_from_plm(self) -> None:
        self.assertEqual(
            supported_inputs_from_plm("0x416"),
            ["wifi", "line_in", "bluetooth", "optical", "hdmi_arc"],
        )

    def test_parse_status_ex_and_player_status(self) -> None:
        status_json = (
            b'{"uuid":"FF001122","DeviceName":"Living Room Speaker",'
            b'"project":"AudioPro_A26","firmware":"4.2.338246","hardware":"A28",'
            b'"MAC":"02:00:00:00:00:01","apcli0":"192.0.2.20",'
            b'"essid":"5465737457694669","WifiChannel":"11","RSSI":"-49",'
            b'"plm_support":"0x416","preset_key":"5","uart_pass_port":"8899"}'
        )
        info = parse_status_ex(status_json)
        self.assertIsNotNone(info)
        assert info is not None
        self.assertEqual(info.device_name, "Living Room Speaker")
        self.assertEqual(info.ssid_decoded, "TestWiFi")
        self.assertEqual(info.preset_key_count, 5)
        self.assertEqual(info.uart_pass_port, 8899)

        player_json = (
            b'{"mode":"49","loop":"4","eq":"0","ch":"0","status":"play",'
            b'"curpos":"125000","totlen":"300000","Title":"547261636B","vol":"55","mute":"0"}'
        )
        player = parse_player_status(player_json)
        self.assertIsNotNone(player)
        assert player is not None
        self.assertEqual(player.title, "Track")
        self.assertEqual(player.volume, 55)
        self.assertFalse(player.mute)
        self.assertEqual(detect_active_source(player.mode, None, False), "hdmi_arc")
        self.assertEqual(normalize_playback_status(player.status, None), "playing")

    def test_parse_upnp_info_didl_and_presets(self) -> None:
        soap = (
            b'<?xml version="1.0"?>'
            b'<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/">'
            b"<s:Body><u:GetInfoExResponse xmlns:u=\"urn:schemas-upnp-org:service:AVTransport:1\">"
            b"<CurrentTransportState>PLAYING</CurrentTransportState>"
            b"<TrackDuration>00:04:10</TrackDuration>"
            b"<RelTime>00:01:05</RelTime>"
            b"<PlayMedium>OPTICAL</PlayMedium>"
            b"<SpotifyActive>0</SpotifyActive>"
            b'<SlaveList>{"slaves":1}</SlaveList>'
            b"<TrackMetaData>&lt;DIDL-Lite xmlns:dc=&quot;http://purl.org/dc/elements/1.1/&quot; xmlns:upnp=&quot;urn:schemas-upnp-org:metadata-1-0/upnp/&quot;&gt;&lt;item&gt;&lt;dc:title&gt;Hello&lt;/dc:title&gt;"
            b"&lt;upnp:artist&gt;Artist&lt;/upnp:artist&gt;"
            b"&lt;upnp:albumArtURI&gt;http://192.0.2.20/art.jpg&lt;/upnp:albumArtURI&gt;"
            b"&lt;/item&gt;&lt;/DIDL-Lite&gt;</TrackMetaData>"
            b"</u:GetInfoExResponse></s:Body></s:Envelope>"
        )
        dto = parse_upnp_get_info_ex(soap)
        self.assertIsNotNone(dto)
        assert dto is not None
        self.assertEqual(dto.track_duration_seconds, 250)
        self.assertEqual(dto.rel_time_seconds, 65)
        self.assertEqual(dto.slave_count, 1)
        self.assertEqual(detect_active_source(0, dto.play_medium, dto.spotify_active), "optical")

        didl = parse_didl_lite(dto.track_metadata_xml)
        self.assertIsNotNone(didl)
        assert didl is not None
        self.assertEqual(didl.title, "Hello")
        self.assertEqual(didl.artist, "Artist")
        self.assertEqual(didl.album_art_url, "http://192.0.2.20/art.jpg")

        key_soap = (
            b'<?xml version="1.0"?>'
            b'<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/">'
            b"<s:Body><u:GetKeyMappingResponse xmlns:u=\"urn:schemas-wiimu-com:service:PlayQueue:1\">"
            b"<QueueContext>&lt;KeyList&gt;&lt;Key1&gt;&lt;Name&gt;Radio 357&lt;/Name&gt;"
            b"&lt;Source&gt;TuneIn&lt;/Source&gt;&lt;/Key1&gt;&lt;/KeyList&gt;</QueueContext>"
            b"</u:GetKeyMappingResponse></s:Body></s:Envelope>"
        )
        presets = parse_upnp_key_mapping(key_soap, max_presets=5)
        self.assertEqual(len(presets), 5)
        self.assertEqual(presets[0].name, "Radio 357")
        self.assertEqual(presets[0].source, "TuneIn")
        self.assertEqual(parse_time_to_seconds("NOT_IMPLEMENTED"), 0)
        self.assertEqual(matching_mcu_eq_preset(3, 2), "pop")
        self.assertIsNone(matching_mcu_eq_preset(4, -2))
