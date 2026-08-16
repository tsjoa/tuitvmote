# Bauhn Tizen TV Controller

A Python library, CLI, and Textual-based interactive terminal remote control (TUI) for **Bauhn Tizen OS Smart TVs** (and compatible Samsung Tizen Smart TVs), featuring live Australian Freeview EPG integration with Western Australia (Perth / AWST) timezone support.

Tested with **Bauhn ATV75UHDT-0725** (Tizen OS 2.0+).

---

## Features

- **Interactive Terminal Remote (TUI)**: Full virtual remote control (`remote_control.py`) powered by Textual with mouse clicking and keyboard shortcuts.
- **Interactive Live TV Guide Modal**: Press **`g`** in the TUI remote to view what's playing on all Freeview channels and press **Enter** to instantly tune to any channel.
- **Dual-Source Australian EPG (`epg.py`)**:
  - **Live DVB-T Antenna Tuner**: Directly queries local Hisense TV tuner (`192.168.20.108:36669` via MQTT) for 100% accurate over-the-air broadcast schedules in Western Australia.
  - **Automatic Online Fallback**: Sub-second reachability check (< 0.6s) that seamlessly falls back to online Freeview Perth feeds if the Hisense TV is off or in standby.
  - **Western Australia (AWST / UTC+8) Default**: Accurate broadcast timing for WA (e.g. SBS Viceland, Seven Perth, Channel 9 Perth, Channel 10, ABC TV).
- **CLI Utility**: Command-line control for channel tuning (by number or name), volume, navigation, EPG, power, and apps.
- **Python API**: Clean, object-oriented module (`BauhnTizenTV`) for Python automations and Home Assistant scripts.
- **Direct App Launching**: Instant launch for Netflix, YouTube, Prime Video, Disney+, and Spotify using verified Tizen App IDs.
- **Wake-on-LAN**: Turn the TV on from standby mode over Wi-Fi / Ethernet.
- **Token Authentication**: Automatic pairing and token storage over secure WebSocket (`wss://:8002`).

---

## Installation & Setup

Dependencies are managed with [`uv`](https://github.com/astral-sh/uv) or standard `pip`:

```bash
# Using uv (recommended)
uv sync

# Or using pip
pip install samsungtvws textual paho-mqtt
```

### Dependencies
- **`samsungtvws`**: WebSocket and REST communication with Samsung/Tizen Smart TVs.
- **`textual`**: Terminal User Interface framework for the interactive remote.
- **`paho-mqtt`**: MQTT client for querying live broadcast EPG from local Hisense TV tuner.

---

## Initial Pairing

Tizen OS requires token authorization over secure WebSocket (port `8002`).

1. Run the pairing command:
   ```bash
   python bauhntizen.py pair
   ```
2. Look at your TV screen. A prompt will appear:
   > *"Allow 'BauhnRemote' to connect to TV?"*
3. Press **Allow** on your physical TV remote control.
4. The token will be saved to `tv_token.json`. All future commands and the TUI remote connect automatically without prompting.

---

## Interactive Terminal Remotes (TUI)

### 1. Bauhn Tizen TV Remote (`Tizen_remote_control.py`)

Launch the Tizen interactive virtual remote in your terminal:

```bash
python Tizen_remote_control.py
# or
uv run python Tizen_remote_control.py
```

### 2. Hisense TV Remote (`Hisense_remote_control.py`)

Launch the Hisense MQTT-based interactive virtual remote:

```bash
python Hisense_remote_control.py
# or
uv run python Hisense_remote_control.py
```
- **Automatic Proxmox Wake-on-LAN**: When clicking **Power** or pressing **`p`** while the Hisense TV is off, the remote automatically executes `ssh root@192.168.20.204 "/root/scripts/wake_my_hisense.sh"` (and sends local WoL magic packets) to power on the TV and reconnect to MQTT.
- **`wake_my_hisense.sh` script**: A copy is included in this repository. It executes `wakeonlan -i 192.168.20.108 7C:B3:7B:67:9A:36`.
- **Mouse & Click Support**: Click any button on the virtual remote.
- **Non-Blocking Background Workers**: Key transmissions and app launches run in background threads without freezing the UI.
- **Live Status Feedback**: Displays real-time connection status and command confirmations.
### Keyboard Shortcuts

| Key | Action |
| --- | --- |
| `↑` `↓` `←` `→` | D-Pad Navigation (Up / Down / Left / Right) |
| `Enter` | OK / Select (`KEY_ENTER`) |
| `Backspace` / `Esc` | Return / Back (`KEY_RETURN`) |
| `g` | **Open Live Freeview TV Guide (EPG)** (scroll channels & press Enter to tune) |
| `p` | Toggle Power (`KEY_POWER`) |
| `h` | Home Screen (`KEY_HOME`) |
| `m` | Mute (`KEY_MUTE`) |
| `+` / `=` | Volume Up (`KEY_VOLUP`) |
| `-` | Volume Down (`KEY_VOLDOWN`) |
| `q` | Quit Remote |
| `t` | Switch to Live TV broadcast (`KEY_TV`) |
| `y` | **Cast YouTube URL to TizenTube** (paste URL & press Enter) |

---

## Electronic Program Guide (EPG)

The controller provides full Electronic Program Guide (EPG) functionality tailored for **Western Australia (Perth / AWST)** with multi-state support.

### How EPG Fetching Works
1. **Local Hisense DVB-T Tuner (Primary)**: Queries your local Hisense TV (`192.168.20.108:36669` via MQTT) to extract the **real over-the-air antenna schedule** broadcast in Western Australia.
2. **Online Fallback**: If the Hisense TV is off, it detects this in < 0.6 seconds and immediately falls back to the online Freeview Perth feed without lag or error.

### EPG CLI Commands

```bash
# View live 'Now & Next' across all broadcast channels
python bauhntizen.py now

# Full EPG table
python bauhntizen.py epg

# View upcoming schedule for a specific channel
python bauhntizen.py epg 10
python bauhntizen.py epg 31
python bauhntizen.py epg "SBS Viceland"
python bauhntizen.py epg ABC
python bauhntizen.py epg "Channel 7"

# Specify a different state/region (default: Perth / WA)
python bauhntizen.py epg --region Melbourne
python bauhntizen.py epg --region Sydney
python bauhntizen.py epg --region Brisbane
```

**Example `now` output:**
```
[*] Fetching live Freeview EPG (Western Australia (Perth / AWST))...

CH   Channel Name     Currently Airing (Now)             Coming Up Next                  
------------------------------------------------------------------------------------------
1    10 HD            15:59-17:00 Lingo                  17:00-18:30 10 News             
2    ABC TV           16:10-17:00 Grand Designs UK       17:00-17:30 Back Roads          
3    SBS              16:30-17:30 SBS World News         17:30-18:25 Alexander The Great 
7    Channel 7        15:55-17:12 The Voice              17:12-17:27 Surveillance Oz     
9    Channel 9        16:00-17:00 Ski Rescue Down Under  17:00-17:30 9News First at Five 
10   Channel 10       15:59-17:00 Lingo                  17:00-18:30 10 News             
11   10 Comedy        16:35-17:06 Friends                17:06-17:36 Friends             
12   10 Drama         16:34-17:34 JAG                    17:34-18:34 JAG                 
13   Nickelodeon      16:44-17:10 SpongeBob SquarePants  17:10-17:39 SpongeBob Square... 
30   SBS HD           16:30-17:30 SBS World News         17:30-18:25 Alexander The Great 
31   SBS VICELAND     16:25-16:57 France 24 Internat...  16:57-17:23 PBS Washington Week 
...
```


## YouTube / TizenTube Video Casting

Cast any YouTube video URL or ID directly to **TizenTube** (ad-free & SponsorBlock) on your TV via the YouTube Lounge protocol.

### Step 1: Pair with TizenTube (One-time setup)
1. On your TV, open **TizenTube** $\rightarrow$ go to **Settings** $\rightarrow$ select **"Link with TV code"**.
2. Note the 12-digit code shown on your TV screen (e.g. `123 456 789 012`).
3. Run the pair command:
   ```bash
   python yt_cast.py pair 123456789012
   # or
   python bauhntizen.py yt-pair 123456789012
   ```
4. The lounge session token is saved to `yt_lounge_token.json`.

### Step 2: Cast Videos

```bash
# Play any YouTube URL
python yt_cast.py play https://www.youtube.com/watch?v=dQw4w9WgXcQ
python yt_cast.py play https://youtu.be/dQw4w9WgXcQ

# Or via bauhntizen CLI
python bauhntizen.py yt https://youtu.be/dQw4w9WgXcQ

# Or from the TUI Remote (Tizen_remote_control.py)
# Press 'y' (or click "Cast YT" button) -> paste URL -> press Enter!
```

### Home Assistant Integration

A standalone deployment runs entirely within Home Assistant (no external laptop dependency).

#### Architecture
```
HA UI / Automation
       │
       ▼
shell_command.cast_youtube_to_tv
       │
       ▼
/config/scripts/yt_cast.py (runs in /config/scripts/yt_cast_venv)
       │
       ├── 1. POST http://192.168.20.219:8001/api/v2/applications/xvvl3S1bvH.TizenBrewStandalone
       │      (launches TizenTube if not running)
       │
       └── 2. YouTube Lounge Protocol (pyytlounge)
              (refreshes token & sends video payload to screenId)
```

#### Files on Home Assistant (`/config/scripts/`)
| File | Purpose |
|------|---------|
| `yt_cast.py` | Standalone cast script with REST launch + Lounge API |
| `yt_lounge_token.json` | Paired session credentials (`screenId`, `loungeIdToken`) |
| `yt_cast_venv/` | Isolated Python venv containing `pyytlounge` & `aiohttp` |

> **Important (HA OS / Supervised):** The venv must be created *inside* the HA Core container environment (`/usr/local/bin/python3`) rather than the host OS (`/usr/bin/python3`), otherwise `shell_command` fails with `FileNotFoundError` due to mismatched interpreter symlinks:
> ```bash
> docker exec <ha_container_id> python3 -m venv /config/scripts/yt_cast_venv
> docker exec <ha_container_id> /config/scripts/yt_cast_venv/bin/pip install pyytlounge
> ```

#### `configuration.yaml`
```yaml
input_text:
  youtube_video_url:
    name: YouTube Video URL
    icon: mdi:youtube
    max: 255

shell_command:
  cast_youtube_to_tv: '/config/scripts/yt_cast_venv/bin/python3 /config/scripts/yt_cast.py play "{{ url }}"'
```

#### `scripts.yaml`
```yaml
cast_youtube_url_to_tizentube:
  alias: "Cast YouTube URL to TizenTube"
  icon: mdi:youtube-tv
  sequence:
    - action: shell_command.cast_youtube_to_tv
      data:
        url: "{{ states('input_text.youtube_video_url') }}"
    - action: input_text.set_value
      target:
        entity_id: input_text.youtube_video_url
      data:
        value: ""
```

#### Lovelace Dashboard Card
Add an **Entities** card to your dashboard (e.g. `default_view` / Home tab):

```yaml
type: entities
title: YouTube -> TizenTube TV
icon: mdi:youtube-tv
show_header_toggle: false
entities:
  - entity: input_text.youtube_video_url
    name: Paste YouTube URL or ID
  - type: button
    name: Cast to TV (TizenTube)
    icon: mdi:play-circle-outline
    action_name: Play on TV
    tap_action:
      action: call-service
      service: script.cast_youtube_url_to_tizentube
```

> **Note:** A full Home Assistant restart (**Settings $\rightarrow$ System $\rightarrow$ Restart**) is required after adding `input_text` and `shell_command` entities.

---

## CLI Usage Reference

`bauhntizen.py` provides a full command-line interface:

```bash
# View TV information & current power state
python bauhntizen.py info

# Channel controls
python bauhntizen.py channel 10       # Tune directly to channel number
python bauhntizen.py tune ABC         # Tune by channel name (e.g. ABC, SBS, 9HD, 10)
python bauhntizen.py tune "SBS Viceland"
python bauhntizen.py channels         # View list of predefined Australian Freeview channels
python bauhntizen.py nav guide        # Open TV Guide / EPG on screen
python bauhntizen.py livetv          # Switch from streaming apps back to broadcast Live TV

# Volume controls
python bauhntizen.py vol up 3         # Increase volume by 3 steps
python bauhntizen.py vol down 2       # Decrease volume by 2 steps
python bauhntizen.py vol mute         # Toggle mute

# Navigation
python bauhntizen.py nav home         # Go to Home screen
python bauhntizen.py nav up           # Navigate Up
python bauhntizen.py nav down         # Navigate Down
python bauhntizen.py nav left         # Navigate Left
python bauhntizen.py nav right        # Navigate Right
python bauhntizen.py nav enter        # Press OK/Enter
python bauhntizen.py nav back         # Press Back/Return
python bauhntizen.py nav menu         # Open TV Menu/Settings
python bauhntizen.py nav source       # Open Input/Source menu

# Power controls
python bauhntizen.py power            # Toggle Power
python bauhntizen.py wake             # Wake TV from standby via Wake-on-LAN

# App controls
python bauhntizen.py apps             # List installed apps
python bauhntizen.py app 111299001912 # Launch YouTube by App ID
python bauhntizen.py app 3201907018807 # Launch Netflix

# Discrete Live TV / Antenna source keys
python bauhntizen.py key KEY_ANTENA    # Direct switch to RF antenna input
python bauhntizen.py key KEY_DTV       # Direct switch to Digital TV
python bauhntizen.py key KEY_TV        # TV source toggle
python bauhntizen.py key KEY_LIVE      # Live TV broadcast overlay
python bauhntizen.py key KEY_INFO
python bauhntizen.py key KEY_CH_LIST
```

---

## Python API Usage

Import `BauhnTizenTV` in your scripts:

```python
from bauhntizen import BauhnTizenTV

# Connect to TV (defaults to 192.168.20.219 and tv_token.json)
tv = BauhnTizenTV(host="192.168.20.219", mac="04:E4:B6:BB:4C:E6")

# Check if TV is turned on
if tv.is_on():
    print("TV is ON")

# Tune channel by number or name
tv.set_channel("10")
tv.tune_to("SBS Viceland")

# Adjust volume
tv.volume_up(steps=3)
tv.mute()

# Navigation
tv.home()
tv.enter()
tv.back()

# Fetch live EPG
now_shows = tv.get_epg_now(region="Perth")
viceland_sched = tv.get_epg_schedule("31", region="Perth")

# Launch streaming app
tv.run_app("3201907018807")  # Netflix

# Custom key & Wake-on-LAN
tv.send_key("KEY_GUIDE")
tv.wake_on_lan()
```

---

## Western Australia (WA) DVB-T Channel Presets

The following logical channel numbers (LCN) match Western Australia's DVB-T antenna broadcast:

| Channel | Number | Channel | Number |
| --- | --- | --- | --- |
| **10 HD** | `1`, `15` | **SBS ONE HD** | `30` |
| **ABC TV** | `2`, `21` | **SBS VICELAND HD** | `31` |
| **SBS ONE** | `3` | **SBS World Movies** | `32` |
| **Channel 7** | `7`, `71` | **SBS Food** | `33` |
| **Channel 9** | `9` | **NITV HD** | `34` |
| **Channel 10** | `10` | **7HD** | `70` |
| **10 Comedy** | `11` | **7two** | `72` |
| **10 Drama** | `12` | **7mate** | `74` |
| **Nickelodeon** | `13` | **7Bravo** | `75` |
| **ABC HD** | `20` | **7flix** | `76` |
| **ABC Kids** | `22` | **9HD** | `90`, `91` |
| **ABC Entertains** | `23` | **9Gem** | `92`, `95` |
| **ABC NEWS** | `24` | **9Go!** | `93`, `99` |
| **9Life** | `94` | **9Rush** | `96` |

---

## Verified Tizen App IDs

| App | App ID | Version |
| **TizenTube** (TizenBrew) | `xvvl3S1bvH.TizenBrewStandalone` | 2.0.5 |
| **YouTube** | `111299001912` | 2.1.511 |
| **Netflix** | `3201907018807` | 6.1.2014 |
| **Prime Video** | `3201910019365` | 5.3.12 |
| **Disney+** | `3201901017640` | 26.4.0 |
| **BINGE** | `3202010022098` | 3.0.0 |
| **7plus** | `3201803015934` | 3.5.0 |
| **Tubi** | `3201504001965` | 2.0.29 |
| **Spotify** | `3201606009684` | 2.1.69 |
---

## Default Network Configuration

| Device | Property | Default Value | Description |
| --- | --- | --- | --- |
| **Bauhn TV** | **IP Address** | `192.168.20.219` | Local IP of the Bauhn Tizen TV |
| **Bauhn TV** | **MAC Address** | `04:E4:B6:BB:4C:E6` | Wi-Fi MAC used for Wake-on-LAN |
| **Bauhn TV** | **Port 8001** | HTTP | REST device info & status API |
| **Bauhn TV** | **Port 8002** | WSS (SSL) | Secure WebSocket API for remote control keys |
| **Bauhn TV** | **Token File** | `tv_token.json` | Stores pairing authorization token |
| **Hisense TV** | **IP Address** | `192.168.20.108` | Local IP of the Hisense TV |
| **Hisense TV** | **Port 36669** | MQTT (SSL) | Hisense MQTT broker for live DVB-T EPG |
| **Hisense TV** | **MAC Address** | `7C:B3:7B:67:9A:36` | Hisense TV MAC address used for WoL |
| **Proxmox Host** | **IP Address** | `192.168.20.204` | Proxmox server hosting `/root/scripts/wake_my_hisense.sh` |
| **Proxmox Script** | **File / Path** | `wake_my_hisense.sh` | Included script to trigger WoL for Hisense TV |
| **Proxmox Script (Tizen)** | **File / Path** | `wake_my_tizen.sh` | Deployed script on Proxmox to trigger WoL for Bauhn TV |
