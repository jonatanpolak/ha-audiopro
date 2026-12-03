# AudioPro Speakers for Home Assistant

[![Validate](https://github.com/jonatanpolak/ha-audiopro/actions/workflows/validate.yaml/badge.svg)](https://github.com/jonatanpolak/ha-audiopro/actions/workflows/validate.yaml)

Zero-dependency Home Assistant custom integration for **Audio Pro / LinkPlay** speakers (such as `AudioPro A26`, `A28`, `A10`, `A15`, `C10`) built for Home Assistant `2026.1+`, combining:
- **LinkPlay HTTP API** (`http://<host>:80/httpapi.asp`)
- **UPnP / DLNA SOAP** (`http://<host>:59152/upnp/control/*`) for DIDL-Lite track metadata, album art, PlayMedium source detection, channel mode, and hardware preset mapping
- **Hardware MCU DSP/EQ over TCP `8899`** (`MCU+PAS+GET:EQ&`, `MCU+PAS+Bxx&`, `MCU+PAS+Txx&`) with verified readback — giving real `Bass` (`-5..+5`), `Treble` (`-5..+5`), EQ presets, and diagnostic registers (`Virtual Surround`, `Subwoofer Level`, `Midnight Mode`) on speakers where LinkPlay HTTP `EQGetStat` returns zeroes.

## Features

- **`media_player`**: Playback (`play`, `pause`, `stop`, `next`, `prev`, `seek`), volume, mute, volume step, dynamic input switching (`Wi-Fi`, `AUX / Line-In`, `Bluetooth`, `Optical`, `HDMI ARC`, `Coaxial`, `USB` from `plm_support`), EQ sound modes, repeat/shuffle, Home Assistant `media_source` playback/TTS/Radio Browser, and LinkPlay multiroom grouping (`media_player.join` / `unjoin`).
- **`number`**: Hardware **Bass** (`-5..+5`), **Treble** (`-5..+5`), and **Sleep timer** (`0–360 min`).
- **`select`**: **Channel mode** (`Stereo`, `Left`, `Right`) and **EQ preset** (`Flat`, `Classic`, `Pop`, `Jazz`, `Vocal`, `Custom`).
- **`button`**: Dynamic **Preset 1..N** triggers (with UPnP preset metadata attributes), **Cancel sleep timer**, **Sync clock**, and **Reboot**.
- **`sensor` / `binary_sensor`**: Active input, sleep timer remaining seconds, detected EQ backend, MCU diagnostic registers, and Wi-Fi RSSI.
- **Discovery & UI**: Zeroconf (`_linkplay._tcp.local.`), Reconfigure flow, Options flow, English & Polish translations, and redacted Diagnostics.

## Installation

### Home Assistant Marketplace / HACS (Custom Repository)

1. Open **Settings -> Marketplace** (or **HACS -> Integrations**).
2. Add custom repository `https://github.com/jonatanpolak/ha-audiopro` with category **Integration**.
3. Install **AudioPro Speakers (LinkPlay + MCU DSP)** and restart Home Assistant.
4. Go to **Settings -> Devices & Services -> Add Integration -> AudioPro** (or accept the discovered `_linkplay._tcp` card).

## Service Examples

```yaml
action: audiopro.play_preset
data:
  preset: 1
```

```yaml
action: audiopro.set_sleep_timer
data:
  minutes: 45
```
