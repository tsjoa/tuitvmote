"""
YouTube / TizenTube Video Casting Module via YouTube Lounge Protocol.
Allows sending any YouTube URL or Video ID directly to TizenTube on your TV.
"""

import argparse
import asyncio
import json
import os
import re
import sys
from pathlib import Path
from typing import Optional

from pyytlounge import YtLoungeApi

TOKEN_FILE = str(Path(__file__).parent / "yt_lounge_token.json")
TIZENTUBE_APP_ID = "xvvl3S1bvH.TizenBrewStandalone"


def extract_video_id(url_or_id: str) -> str:
    """Extract 11-character YouTube video ID from various URL formats."""
    text = str(url_or_id).strip()
    if re.match(r"^[a-zA-Z0-9_-]{11}$", text):
        return text

    patterns = [
        r"(?:v=|\/v\/|youtu\.be\/|\/embed\/|\/shorts\/|\/watch\?v=|\&v=)([a-zA-Z0-9_-]{11})",
        r"(?:[?&]v=)([a-zA-Z0-9_-]{11})",
    ]
    for p in patterns:
        m = re.search(p, text)
        if m:
            return m.group(1)

    return text


class YouTubeTizenTubeCaster:
    """Handles pairing and video casting to TizenTube on Samsung / Bauhn Smart TVs."""

    def __init__(self, token_file: str = TOKEN_FILE, tv_host: str = None, tv_mac: str = None):
        self.token_file = token_file
        self._tv_host = tv_host
        self._tv_mac = tv_mac

    def _ensure_tizentube_running(self):
        """Launch TizenTube on the TV if it isn't already the foreground app."""
        try:
            from bauhntizen import BauhnTizenTV, DEFAULT_TV_IP, DEFAULT_TV_MAC
            host = self._tv_host or DEFAULT_TV_IP
            mac = self._tv_mac or DEFAULT_TV_MAC
            tv = BauhnTizenTV(host=host, mac=mac)
            active = tv.get_active_app()
            if active and active.get("id") == TIZENTUBE_APP_ID:
                print("[*] TizenTube is already running.")
                return 0  # no extra wait needed
            print("[*] Launching TizenTube on TV...")
            try:
                tv.tv.rest_app_run(TIZENTUBE_APP_ID)
            except Exception:
                tv.run_app(TIZENTUBE_APP_ID)
            return 5  # seconds to wait for app startup
        except Exception as e:
            print(f"[!] Could not auto-launch TizenTube: {e}")
            return 2  # still wait a bit in case it was already starting

    def is_paired(self) -> bool:
        if not os.path.exists(self.token_file) or os.path.getsize(self.token_file) == 0:
            return False
        try:
            with open(self.token_file) as f:
                data = json.load(f)
                return bool(data.get("screenId") and (data.get("loungeIdToken") or data.get("lounge_id_token")))
        except Exception:
            return False

    def _save_auth(self, api: YtLoungeApi):
        """Persist refreshed auth state to disk."""
        try:
            auth_dict = api.auth.serialize()
            auth_dict["screen_name"] = api.screen_name or "YouTube on TV"
            with open(self.token_file, "w") as f:
                json.dump(auth_dict, f, indent=2)
        except Exception:
            pass

    async def pair(self, pairing_code: str) -> bool:
        """
        Pair with TizenTube using the 12-digit code displayed on your TV
        (TizenTube -> Settings -> Link with TV code).
        """
        clean_code = re.sub(r"[^0-9]", "", str(pairing_code))
        if len(clean_code) != 12:
            print(f"[-] Invalid pairing code '{pairing_code}'. Expected 12 digits (e.g. 123 456 789 012).")
            return False

        print(f"[*] Pairing with YouTube Lounge API using code: {clean_code}...")
        async with YtLoungeApi(device_name="BauhnRemote") as api:
            try:
                success = await api.pair(clean_code)
                if success and api.paired():
                    auth_dict = api.auth.serialize()
                    auth_dict["screen_name"] = api.screen_name or "YouTube on TV"
                    with open(self.token_file, "w") as f:
                        json.dump(auth_dict, f, indent=2)
                    print(f"[+] Successfully paired with '{api.screen_name}'!")
                    print(f"[+] Saved credentials to {self.token_file}")
                    return True
                else:
                    print("[-] Pairing failed. Please check the code on your TV screen.")
                    return False
            except Exception as e:
                print(f"[-] Error during pairing: {e}")
                return False

    async def play(self, url_or_id: str) -> bool:
        """Play a YouTube video URL or ID on TizenTube."""
        video_id = extract_video_id(url_or_id)
        if not video_id:
            print(f"[-] Could not extract video ID from '{url_or_id}'.")
            return False

        if not self.is_paired():
            print("[-] TizenTube is not yet paired with a TV code.")
            print("Please open TizenTube on your TV -> Settings -> 'Link with TV code', then run:")
            print("  python yt_cast.py pair <12-digit-code>")
            return False

        with open(self.token_file) as f:
            auth_data = json.load(f)

        # Normalize keys for AuthState deserialization
        if "version" not in auth_data:
            auth_data["version"] = 0
        if "loungeIdToken" not in auth_data and "lounge_id_token" in auth_data:
            auth_data["loungeIdToken"] = auth_data["lounge_id_token"]
        if "screenId" not in auth_data and "screen_id" in auth_data:
            auth_data["screenId"] = auth_data["screen_id"]
        if "refreshToken" not in auth_data:
            auth_data["refreshToken"] = None
        if "expiry" not in auth_data:
            auth_data["expiry"] = None

        screen_name = auth_data.get("screen_name", "YouTube on TV")
        print(f"[*] Connecting to '{screen_name}'...")
        async with YtLoungeApi(device_name="BauhnRemote") as api:
            api.auth.deserialize(auth_data)
            api._screen_name = screen_name

            try:
                # Ensure TizenTube is the foreground app before connecting
                launch_wait = self._ensure_tizentube_running()
                if launch_wait > 0:
                    print(f"[*] Waiting {launch_wait}s for TizenTube to start...")
                    await asyncio.sleep(launch_wait)

                # Always refresh the lounge token before connecting —
                # tokens expire quickly and stale ones silently fail
                try:
                    await api.refresh_auth()
                    self._save_auth(api)
                except Exception:
                    pass  # proceed with existing token

                connected = await api.connect()
                if not connected:
                    print("[-] Failed to connect to TV. Make sure TizenTube is running on the TV.")
                    print("    You may need to re-pair: python yt_cast.py pair <code>")
                    return False

                print(f"[*] Playing YouTube video: https://youtu.be/{video_id} (ID: {video_id})...")
                res = await api.play_video(video_id)
                await asyncio.sleep(0.5)
                print(f"[+] Successfully sent video to TizenTube!")
                return True
            except Exception as e:
                print(f"[-] Error casting video: {e}")
                return False


def main():
    parser = argparse.ArgumentParser(description="Cast YouTube videos directly to TizenTube on TV")
    subparsers = parser.add_subparsers(dest="command", help="Command")

    pair_p = subparsers.add_parser("pair", help="Pair with TV code from TizenTube")
    pair_p.add_argument("code", help="12-digit code from TizenTube -> Settings -> Link with TV code")

    play_p = subparsers.add_parser("play", help="Play a YouTube URL or video ID")
    play_p.add_argument("url", help="YouTube URL or Video ID (e.g. https://youtu.be/dQw4w9WgXcQ)")

    args = parser.parse_args()
    caster = YouTubeTizenTubeCaster()

    if args.command == "pair":
        asyncio.run(caster.pair(args.code))
        return

    if args.command == "play":
        asyncio.run(caster.play(args.url))
        return

    if len(sys.argv) == 2 and not sys.argv[1].startswith("-"):
        asyncio.run(caster.play(sys.argv[1]))
        return

    parser.print_help()


if __name__ == "__main__":
    main()
