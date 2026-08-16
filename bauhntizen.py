#!/usr/bin/env python3
"""
Bauhn Tizen TV Controller (ATV75UHDT-0725 & compatible Samsung Tizen Smart TVs)
"""

import argparse
import concurrent.futures
import json
import os
import socket
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional
from samsungtvws import SamsungTVWS
from samsungtvws.exceptions import ConnectionFailure, UnauthorizedError
from epg import AustralianEPG, format_epg_table
import urllib3
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

DEFAULT_TV_IP = "192.168.20.219"
DEFAULT_TV_MAC = "04:E4:B6:BB:4C:E6"
DEFAULT_TOKEN_FILE = str(Path(__file__).parent / "tv_token.json")


# Common Australian Freeview DVB-T Channel Presets
AU_CHANNELS = {
    # ABC
    "abc": "2",
    "abc hd": "20",
    "abc tv": "21",
    "abc kids": "22",
    "abc plus": "22",
    "abc me": "23",
    "abc news": "24",
    # SBS
    "sbs": "3",
    "sbs hd": "30",
    "sbs viceland": "31",
    "viceland": "31",
    "sbs world movies": "32",
    "world movies": "32",
    "sbs food": "33",
    "food": "33",
    "nitv": "34",
    "sbs worldwatch": "35",
    # Seven Network
    "7": "7",
    "seven": "7",
    "channel 7": "7",
    "7hd": "70",
    "7two": "72",
    "7mate": "74",
    "7bravo": "75",
    "7flix": "76",
    "tvsn": "77",
    "racing.com": "78",
    # Nine Network
    "9": "9",
    "nine": "9",
    "channel 9": "9",
    "9hd": "90",
    "9gem": "92",
    "gem": "92",
    "9go": "93",
    "go": "93",
    "9life": "94",
    "life": "94",
    "9rush": "96",
    "rush": "96",
    # Network 10
    "1": "1",
    "10": "10",
    "ten": "10",
    "channel 10": "10",
    "10 hd": "15",
    "10 comedy": "11",
    "10 peach": "11",
    "peach": "11",
    "10 drama": "12",
    "10 bold": "12",
    "bold": "12",
    "nickelodeon": "13",
    "shake": "13",
}

class BauhnTizenTV:
    def __init__(
        self,
        host: str = DEFAULT_TV_IP,
        mac: str = DEFAULT_TV_MAC,
        token_file: str = DEFAULT_TOKEN_FILE,
        port: int = 8002,
        timeout: float = 45.0,
        name: str = "BauhnRemote",
    ):
        self.host = host
        self.mac = mac
        self.port = port
        self.timeout = timeout
        self.token_file = token_file
        self.name = name
        self._tv: Optional[SamsungTVWS] = None

    @property
    def tv(self) -> SamsungTVWS:
        if self._tv is None:
            self._tv = SamsungTVWS(
                host=self.host,
                port=self.port,
                token_file=self.token_file,
                timeout=self.timeout,
                key_press_delay=0.05,
                name=self.name,
            )
        return self._tv

    def _reconnect(self):
        """Forces clean teardown of stale socket and re-opens fresh connection."""
        try:
            if self._tv:
                self._tv.close()
        except Exception:
            pass
        self._tv = None
        try:
            self.tv.open()
        except Exception:
            pass

    def connect(self, timeout: Optional[float] = None) -> bool:
        """
        Connects / pairs to the TV.
        If connecting for the first time, a prompt will appear on the TV screen.
        """
        if timeout is not None:
            self.timeout = timeout

        # Re-initialize client with desired timeout
        self._tv = SamsungTVWS(
            host=self.host,
            port=self.port,
            token_file=self.token_file,
            timeout=self.timeout,
            key_press_delay=0.05,
            name=self.name,
        )
        has_token = os.path.exists(self.token_file) and os.path.getsize(self.token_file) > 0
        if not has_token:
            print(f"[*] No token found in {self.token_file}.")
            print(f"[*] Connecting to TV at {self.host}:{self.port}...")
            print("[!] PLEASE LOOK AT YOUR TV SCREEN AND CLICK 'ALLOW' ON THE REMOTE!")
        else:
            print(f"[*] Connecting to TV at {self.host}:{self.port} with saved token...")

        try:
            self.tv.open()
            print(f"[+] Successfully connected to TV! (Token: {self.tv.token})")
            return True
        except UnauthorizedError:
            print("[-] Access was denied by the TV.")
            return False
        except Exception as e:
            print(f"[-] Connection failed: {e}")
            return False

    def get_device_info(self) -> Dict[str, Any]:
        """Fetch TV status and specs using REST API without requiring token."""
        try:
            rest_client = SamsungTVWS(host=self.host, port=8001, timeout=3)
            return rest_client.rest_device_info()
        except Exception as e:
            # Fallback to port 8002
            try:
                return self.tv.rest_device_info()
            except Exception:
                return {"error": str(e)}

    def is_on(self) -> bool:
        """Check if TV is responding to REST API / is turned on."""
        info = self.get_device_info()
        return info.get("device", {}).get("PowerState") == "on"

    def send_key(self, key: str, times: int = 1, delay: float = 0.35):
        """Send a key code (e.g. KEY_1, KEY_VOLUP, KEY_HOME) with auto-reconnection."""
        if not key.startswith("KEY_"):
            key = f"KEY_{key.upper()}"
        for i in range(times):
            try:
                self.tv.send_key(key)
            except Exception as err:
                # Broken socket or connection lost: teardown and retry once
                try:
                    self._reconnect()
                    self.tv.send_key(key)
                except Exception as retry_err:
                    raise retry_err
            if i < times - 1 and delay > 0:
                time.sleep(delay)

    def close_app(self, app_id: str) -> bool:
        """Close a specific app via REST API."""
        try:
            return bool(self.tv.rest_app_close(app_id))
        except Exception:
            return False

    def get_active_app(self) -> Optional[Dict[str, str]]:
        """
        Concurrently checks all installed streaming apps to detect if any app
        is currently visible in the foreground. Returns {'id': ..., 'name': ...} or None.
        """
        known_apps = [
            ("YouTube", "111299001912"),
            ("TizenTube", "xvvl3S1bvH.TizenBrewStandalone"),
            ("Netflix", "3201907018807"),
            ("Prime Video", "3201910019365"),
            ("Disney+", "3201901017640"),
            ("BINGE", "3202010022098"),
            ("7plus", "3201803015934"),
            ("Tubi", "3201504001965"),
            ("Spotify", "3201606009684"),
        ]
        def check_single(app_info):
            name, aid = app_info
            try:
                st = self.tv.rest_app_status(aid)
                if st.get("visible") is True:
                    return {"id": aid, "name": name}
            except Exception:
                pass
            return None

        try:
            with concurrent.futures.ThreadPoolExecutor(max_workers=8) as executor:
                results = executor.map(check_single, known_apps)
                for res in results:
                    if res:
                        return res
        except Exception:
            pass
        return None

    def is_app_active(self) -> bool:
        """Returns True if any streaming app is visible in foreground."""
        return self.get_active_app() is not None

    def live_tv(self, channel: Optional[str] = None):
        """
        Switches from any active app/screen to Live TV broadcast
        by triggering the Source menu and confirming Live TV.
        """
        print("[*] Switching input to Live TV...")
        try:
            self.send_key("KEY_SOURCE")
            time.sleep(1.0)
            self.send_key("KEY_ENTER")
        except Exception:
            pass

        if channel:
            # Allow ~8.5s for the TV tuner subsystem to completely initialize out of streaming apps
            print("[*] Waiting 8.5s for broadcast tuner to settle...")
            time.sleep(8.5)
            self.set_channel(channel, send_enter=True, force_tuner_check=False)

    def set_channel(self, channel_number: str, delay: float = 0.25, send_enter: bool = True, force_tuner_check: bool = True):
        """Tunes to a channel number (e.g. '10', '7', '70') and immediately commits with KEY_ENTER."""
        if force_tuner_check:
            active = self.get_active_app()
            if active:
                print(f"[*] Detected active app: {active['name']}. Switching to Live TV first...")
                self.live_tv(channel=channel_number)
                return

        self.last_channel = str(channel_number)
        print(f"[*] Tuning to channel {channel_number}...")
        for digit in str(channel_number):
            if digit.isdigit():
                self.send_key(f"KEY_{digit}")
                time.sleep(delay)
        if send_enter:
            self.send_key("KEY_ENTER")
    def tune_to(self, name_or_number: str) -> bool:
        """Tunes by channel number or name (e.g. '10', 'ABC', 'SBS Viceland', '9HD')."""
        target = str(name_or_number).strip().lower()
        if target.isdigit():
            self.set_channel(target)
            return True
        if target in AU_CHANNELS:
            ch_num = AU_CHANNELS[target]
            print(f"[*] Matched preset '{name_or_number}' -> Channel {ch_num}")
            self.set_channel(ch_num)
            return True
        print(f"[-] Unknown channel preset: '{name_or_number}'. Use a channel number or check 'channels' list.")
        return False

    @staticmethod
    def get_preset_channels() -> Dict[str, str]:
        return AU_CHANNELS


    def get_epg_now(self, region: str = "Perth") -> List[Dict[str, Any]]:
        """Fetch what's currently airing across Australian Freeview channels."""
        epg = AustralianEPG(region=region)
        return epg.get_now_and_next()

    def get_epg_schedule(self, channel: str, region: str = "Perth", limit: int = 10) -> List[Dict[str, Any]]:
        """Fetch upcoming program schedule for a specific channel."""
        epg = AustralianEPG(region=region)
        return epg.get_channel_schedule(channel, limit=limit)
    # Channel Controls
    def channel_up(self):
        self.tv.send_key("KEY_CHUP")

    def channel_down(self):
        self.tv.send_key("KEY_CHDOWN")

    def channel_list(self):
        self.tv.send_key("KEY_CH_LIST")

    # Volume & Audio
    def volume_up(self, steps: int = 1):
        self.send_key("KEY_VOLUP", times=steps, delay=0.15)

    def volume_down(self, steps: int = 1):
        self.send_key("KEY_VOLDOWN", times=steps, delay=0.15)

    def mute(self):
        self.tv.send_key("KEY_MUTE")

    # Power Controls
    def power(self):
        """Toggle power."""
        self.tv.send_key("KEY_POWER")

    def wake_on_lan(self) -> bool:
        """Wake the TV from standby via local Magic Packet and Proxmox trigger."""
        success = False
        # 1. Direct local Wake-on-LAN broadcast
        try:
            mac_clean = self.mac.replace(":", "").replace("-", "")
            mac_bytes = bytes.fromhex(mac_clean)
            magic_packet = b"\xff" * 6 + mac_bytes * 16
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
                sock.sendto(magic_packet, ("255.255.255.255", 9))
                sock.sendto(magic_packet, ("192.168.20.255", 9))
                sock.sendto(magic_packet, (self.host, 9))
            print(f"[+] Sent local Wake-on-LAN magic packet to {self.mac}")
            success = True
        except Exception as e:
            print(f"[-] Local WoL error: {e}")

        # 2. Trigger Proxmox wake_my_tizen.sh script via SSH
        import subprocess
        ssh_keys = [
            "/config/ssh_key",
            os.path.expanduser("~/.ssh/ha_key"),
            os.path.expanduser("~/.ssh/id_rsa_sys_admin"),
            os.path.expanduser("~/.ssh/id_rsa"),
        ]
        key_path = next((k for k in ssh_keys if os.path.exists(k)), None)
        cmd = [
            "ssh",
            "-o", "StrictHostKeyChecking=no",
            "-o", "UserKnownHostsFile=/dev/null",
            "-o", "ConnectTimeout=3",
        ]
        if key_path:
            cmd.extend(["-i", key_path])
        cmd.extend(["root@192.168.20.204", "/root/scripts/wake_my_tizen.sh"])

        try:
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=5)
            if res.returncode == 0:
                print("[+] Triggered /root/scripts/wake_my_tizen.sh via Proxmox successfully")
                success = True
        except Exception as e:
            print(f"[-] Proxmox SSH wake error: {e}")

        return success
    def home(self):
        self.tv.send_key("KEY_HOME")

    def menu(self):
        self.tv.send_key("KEY_MENU")

    def source(self):
        self.tv.send_key("KEY_SOURCE")

    def guide(self):
        self.tv.send_key("KEY_GUIDE")

    def info(self):
        self.tv.send_key("KEY_INFO")

    # Media Playback
    def play(self):
        self.tv.send_key("KEY_PLAY")

    def pause(self):
        self.tv.send_key("KEY_PAUSE")

    def stop(self):
        self.tv.send_key("KEY_STOP")

    # Apps
    def get_apps(self) -> List[Dict[str, Any]]:
        """List installed apps."""
        try:
            return self.tv.app_list() or []
        except Exception as e:
            print(f"[-] Error fetching apps: {e}")
            return []

    def run_app(self, app_id: str):
        """Launch an app by ID."""
        print(f"[*] Launching app {app_id}...")
        try:
            self.tv.rest_app_run(app_id)
        except Exception:
            self.tv.run_app(app_id)


# Module-level convenience instance for quick scripts
_default_remote = BauhnTizenTV()


def set_channel(channel_number: str):
    """Module-level helper matching original script interface."""
    _default_remote.set_channel(channel_number)


def main():
    parser = argparse.ArgumentParser(description="Control Bauhn / Samsung Tizen TV")
    parser.add_argument("--ip", default=DEFAULT_TV_IP, help="TV IP address")
    parser.add_argument("--mac", default=DEFAULT_TV_MAC, help="TV MAC address")
    subparsers = parser.add_subparsers(dest="command", help="Command to execute")

    # pair
    subparsers.add_parser("pair", help="Pair with TV and save authorization token")

    # info
    subparsers.add_parser("info", help="Show TV device information")

    # channel
    ch_p = subparsers.add_parser("channel", help="Set channel number (e.g. 10)")
    ch_p.add_argument("number", type=str, help="Channel number")

    # vol
    vol_p = subparsers.add_parser("vol", help="Volume control")
    vol_p.add_argument("action", choices=["up", "down", "mute"], help="Volume action")
    vol_p.add_argument("steps", type=int, nargs="?", default=1, help="Steps to increase/decrease")

    # channels list / tune
    subparsers.add_parser("channels", help="List predefined Freeview channel presets")
    tune_p = subparsers.add_parser("tune", help="Tune by channel name or number (e.g. ABC, SBS, 10, 9HD)")
    tune_p.add_argument("target", type=str, help="Channel name or number")

    parser.add_argument("--region", default="Perth", help="EPG region (Perth [WA], Melbourne [VIC], Sydney [NSW], Brisbane [QLD], Adelaide [SA], etc.)")

    # epg / now
    epg_p = subparsers.add_parser("epg", help="View Electronic Program Guide (Now & Next or specific channel)")
    epg_p.add_argument("channel", nargs="?", default=None, help="Channel number or name for detailed schedule")
    epg_p.add_argument("--limit", type=int, default=8, help="Number of upcoming shows to list")
    subparsers.add_parser("now", help="Shortcut to view what's currently airing across all channels")
    subparsers.add_parser("livetv", help="Switch from streaming apps back to broadcast Live TV")
    # power / wake
    subparsers.add_parser("power", help="Toggle TV power")
    subparsers.add_parser("wake", help="Wake TV using Wake-on-LAN")

    # youtube / tizentube casting
    yt_p = subparsers.add_parser("yt", help="Cast a YouTube URL or video ID directly to TizenTube on TV")
    yt_p.add_argument("url", help="YouTube video URL or ID (e.g. https://youtu.be/dQw4w9WgXcQ)")
    ytpair_p = subparsers.add_parser("yt-pair", help="Pair with TizenTube using 'Link with TV Code'")
    ytpair_p.add_argument("code", help="12-digit code from TizenTube Settings -> Link with TV code")

    # key
    key_p = subparsers.add_parser("key", help="Send arbitrary key (e.g. KEY_HOME, KEY_ENTER, KEY_RETURN)")
    key_p.add_argument("key_name", type=str, help="Key name")
    key_p.add_argument("--times", type=int, default=1, help="Number of times to send key")

    # nav
    nav_p = subparsers.add_parser("nav", help="Navigate menu (up, down, left, right, enter, back, home, menu)")
    nav_p.add_argument("direction", choices=["up", "down", "left", "right", "enter", "back", "home", "menu", "source", "guide", "info"])

    # apps
    subparsers.add_parser("apps", help="List installed apps")
    app_p = subparsers.add_parser("app", help="Launch an app")
    app_p.add_argument("app_id", type=str, help="App ID to launch")

    args = parser.parse_args()

    remote = BauhnTizenTV(host=args.ip, mac=args.mac)

    if args.command == "info" or args.command is None and len(sys.argv) == 1:
        print("[*] Querying TV information...")
        info = remote.get_device_info()
        print(json.dumps(info, indent=2))
        return

    if args.command == "pair":
        remote.connect(timeout=60.0)
        return

    if args.command == "wake":
        remote.wake_on_lan()
        return

    if args.command == "channel":
        remote.set_channel(args.number)
        return

    if args.command == "vol":
        if args.action == "up":
            remote.volume_up(args.steps)
        elif args.action == "down":
            remote.volume_down(args.steps)
        elif args.action == "mute":
            remote.mute()
        return


    if args.command == "channels":
        print("Australian Freeview Channel Presets:")
        print("------------------------------------")
        for name, num in sorted(AU_CHANNELS.items(), key=lambda x: (int(x[1]) if x[1].isdigit() else 999, x[0])):
            print(f"  {name.title():<20} -> Channel {num}")
        return

    if args.command == "tune":
        remote.tune_to(args.target)
        return

    if args.command == "now" or (args.command == "epg" and not getattr(args, "channel", None)):
        region = getattr(args, "region", "Perth")
        epg_instance = AustralianEPG(region=region)
        print(f"[*] Fetching live Freeview EPG ({epg_instance.display_name})...\n")
        epg_data = epg_instance.get_now_and_next()
        print(format_epg_table(epg_data))
        return

    if args.command == "epg" and getattr(args, "channel", None):
        region = getattr(args, "region", "Perth")
        ch = args.channel
        epg_instance = AustralianEPG(region=region)
        print(f"[*] Fetching upcoming schedule for {ch} ({epg_instance.display_name})...\n")
        schedule = epg_instance.get_channel_schedule(ch, limit=args.limit)
        if not schedule:
            print(f"[-] No schedule data found for {ch}.")
        else:
            print(f"{'Time':<18} {'Title':<45}")
            print("-" * 65)
            for s in schedule:
                marker = " [NOW]" if s["is_now"] else ""
                print(f"{s['start_time']} - {s['end_time']:<5} {s['title']}{marker}")
        return

    if args.command == "livetv":
        remote.live_tv()
        return
    if args.command == "power":
        remote.power()
        return

    if args.command == "key":
        remote.send_key(args.key_name, times=args.times)
        return

    if args.command == "nav":
        getattr(remote, args.direction)()
        return

    if args.command == "apps":
        apps = remote.get_apps()
        print(json.dumps(apps, indent=2))
        return

    if args.command == "app":
        remote.run_app(args.app_id)
        return

    if args.command == "yt":
        import asyncio
        from yt_cast import YouTubeTizenTubeCaster
        caster = YouTubeTizenTubeCaster()
        asyncio.run(caster.play(args.url))
        return

    if args.command == "yt-pair":
        import asyncio
        from yt_cast import YouTubeTizenTubeCaster
        caster = YouTubeTizenTubeCaster()
        asyncio.run(caster.pair(args.code))
        return


if __name__ == "__main__":
    if len(sys.argv) > 1:
        main()
    else:
        # Default behavior if executed without arguments:
        # Show info and guide user on pairing / tuning
        print("Bauhn Tizen TV Controller")
        print("-------------------------")
        remote = BauhnTizenTV()
        info = remote.get_device_info()
        dev = info.get("device", {})
        print(f"Device: {dev.get('name', 'Unknown')} ({dev.get('modelName', 'Unknown')})")
        print(f"OS: {dev.get('OS', 'Unknown')} | Power: {dev.get('PowerState', 'Unknown')}")
        print(f"IP: {remote.host} | MAC: {remote.mac}")
        print()
        if not os.path.exists(remote.token_file):
            print("Token file not found. To pair with your TV, run:")
            print("  python bauhntizen.py pair")
            print("(And click 'Allow' on your TV screen when prompted)")
        else:
            print("TV is paired. Example commands:")
            print("  python bauhntizen.py channel 10")
            print("  python bauhntizen.py vol up 3")
            print("  python bauhntizen.py nav home")
