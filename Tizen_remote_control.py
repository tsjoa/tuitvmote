#!/usr/bin/env python3
"""
Textual TUI Remote Control for Bauhn / Samsung Tizen Smart TVs.
With Live Freeview EPG.
"""

import os
import time
from pathlib import Path
from typing import Optional
from textual import work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Button, DataTable, Footer, Header, Input, Label, Static

from bauhntizen import DEFAULT_TV_IP, DEFAULT_TV_MAC, BauhnTizenTV
from epg import AustralianEPG
from yt_cast import YouTubeTizenTubeCaster
# Tizen key mappings matching button IDs
KEY_MAPPINGS = {
    # Power & Input
    "power": "KEY_POWER",
    "input": "KEY_SOURCE",
    # Functions
    "tshift": "KEY_TOOLS",
    "subtitle": "KEY_SUB_TITLE",
    "red": "KEY_RED",
    "green": "KEY_GREEN",
    "yellow": "KEY_YELLOW",
    "blue": "KEY_BLUE",
    "settings": "KEY_MENU",
    "epg": "KEY_GUIDE",
    "teletext": "KEY_TTX_MIX",
    "language": "KEY_AUDIO",
    # Navigation D-Pad
    "up": "KEY_UP",
    "down": "KEY_DOWN",
    "left": "KEY_LEFT",
    "right": "KEY_RIGHT",
    "ok": "KEY_ENTER",
    "back": "KEY_RETURN",
    "home": "KEY_HOME",
    "exit": "KEY_CANCEL",
    # Volume & Channel
    "volumeup": "KEY_VOLUP",
    "volumedown": "KEY_VOLDOWN",
    "mute": "KEY_MUTE",
    "livetv": "KEY_ANTENA",
    "channelup": "KEY_CHUP",
    "channeldown": "KEY_CHDOWN",
    "channellist": "KEY_CH_LIST",
    # Playback controls
    "play": "KEY_PLAY",
    "pause": "KEY_PAUSE",
    "stop": "KEY_STOP",
    "rewind": "KEY_REWIND",
    "fastforward": "KEY_FF",
    "info": "KEY_INFO",
}

# Verified app IDs on Bauhn Tizen TV
APP_BUTTONS = {
    "tizentube": {"id": "xvvl3S1bvH.TizenBrewStandalone", "name": "TizenTube"},
    "netflix": {"id": "3201907018807", "name": "Netflix"},
    "youtube": {"id": "111299001912", "name": "YouTube"},
    "primevideo": {"id": "3201910019365", "name": "Prime Video"},
    "disneyplus": {"id": "3201901017640", "name": "Disney+"},
    "binge": {"id": "3202010022098", "name": "BINGE"},
    "sevenplus": {"id": "3201803015934", "name": "7plus"},
    "tubi": {"id": "3201504001965", "name": "Tubi"},
    "spotify": {"id": "3201606009684", "name": "Spotify"},
}


class EPGModal(ModalScreen[Optional[str]]):
    """Interactive Electronic Program Guide (EPG) modal screen."""

    BINDINGS = [
        Binding("escape", "dismiss_modal", "Close Guide", show=True),
    ]
    def compose(self) -> ComposeResult:
        with Vertical(id="epg-dialog"):
            yield Label("LIVE FREEVIEW TV GUIDE — WA (PERTH / AWST)", id="epg-title")
            yield DataTable(id="epg-table", cursor_type="row")
            with Horizontal(id="epg-actions"):
                yield Button("Close (Esc)", id="close-epg", variant="error")
                yield Button("Tune to Selected Channel (Enter)", id="tune-epg", variant="primary")
    def on_mount(self) -> None:
        table = self.query_one("#epg-table", DataTable)
        table.add_columns("CH", "Channel", "Currently Airing (Now)", "Coming Up Next")
        self.load_epg_data()

    @work(thread=True)
    def load_epg_data(self) -> None:
        epg = AustralianEPG()
        data = epg.get_now_and_next()
        table = self.query_one("#epg-table", DataTable)
        for item in data:
            ch = item["channel"]
            name = item["name"]
            now = item.get("now")
            nxt = item.get("next")
            now_str = f"{now['start_time']}-{now['end_time']} {now['title']}" if now else "No info"
            nxt_str = f"{nxt['start_time']}-{nxt['end_time']} {nxt['title']}" if nxt else "No info"
            table.add_row(ch, name, now_str, nxt_str, key=ch)

    def action_dismiss_modal(self) -> None:
        self.dismiss(None)

    def action_tune_selected(self) -> None:
        table = self.query_one("#epg-table", DataTable)
        if table.cursor_row is not None and table.row_count > 0:
            row_key, _ = table.coordinate_to_cell_key(table.cursor_coordinate)
            ch = str(row_key.value)
            self.dismiss(ch)
        else:
            self.dismiss(None)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "close-epg":
            self.action_dismiss_modal()
        elif event.button.id == "tune-epg":
            self.action_tune_selected()

    def on_data_table_row_selected(self, event: DataTable.RowSelected) -> None:
        ch = str(event.row_key.value)
        self.dismiss(ch)


class YouTubeCastModal(ModalScreen[Optional[str]]):
    """Modal dialog to paste and cast a YouTube URL directly to TizenTube."""

    BINDINGS = [
        Binding("escape", "dismiss_modal", "Cancel", show=True),
    ]

    def compose(self) -> ComposeResult:
        with Vertical(id="yt-dialog"):
            yield Label("CAST YOUTUBE URL TO TIZENTUBE", id="yt-title")
            yield Input(placeholder="Paste YouTube URL or Video ID (e.g. https://youtu.be/...)", id="yt-url-input")
            with Horizontal(id="yt-actions"):
                yield Button("Cancel (Esc)", id="yt-cancel", variant="error")
                yield Button("Cast Video (Enter)", id="yt-play", variant="primary")

    def action_dismiss_modal(self) -> None:
        self.dismiss(None)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "yt-cancel":
            self.dismiss(None)
        elif event.button.id == "yt-play":
            val = self.query_one("#yt-url-input", Input).value.strip()
            self.dismiss(val if val else None)

    def on_input_submitted(self, event: Input.Submitted) -> None:
        val = event.value.strip()
        self.dismiss(val if val else None)

class RemoteControlApp(App):
    """Terminal-based TUI remote control for Bauhn / Samsung Tizen TV."""

    CSS_PATH = "remote.css"

    BINDINGS = [
        Binding("q", "quit", "Quit", show=True),
        Binding("g", "open_epg", "EPG Guide", show=True),
        Binding("t", "live_tv", "Live TV", show=True),
        Binding("p", "press_power", "Power", show=True),
        Binding("y", "open_yt_cast", "Cast YT", show=True),
        Binding("h", "press_home", "Home", show=True),
        Binding("m", "press_mute", "Mute", show=True),
        Binding("+", "press_vol_up", "Vol+", show=False),
        Binding("=", "press_vol_up", "Vol+", show=False),
        Binding("-", "press_vol_down", "Vol-", show=False),
        Binding("up", "nav_up", "Up", show=False),
        Binding("down", "nav_down", "Down", show=False),
        Binding("left", "nav_left", "Left", show=False),
        Binding("right", "nav_right", "Right", show=False),
        Binding("enter", "nav_ok", "OK", show=False),
        Binding("backspace", "nav_back", "Back", show=False),
        Binding("escape", "nav_back", "Back", show=False),
    ]
    def __init__(self, tv_ip: str = DEFAULT_TV_IP, tv_mac: str = DEFAULT_TV_MAC, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.tv_controller = BauhnTizenTV(host=tv_ip, mac=tv_mac)
        self.connected = False

    def on_mount(self) -> None:
        """Called when the application mounts."""
        self.check_and_connect()

    @work(thread=True)
    def check_and_connect(self) -> None:
        """Background initialization and connection."""
        token_path = Path(self.tv_controller.token_file)
        has_token = token_path.exists() and token_path.stat().st_size > 0

        self.update_status(f"Connecting to {self.tv_controller.host}...")
        if not has_token:
            self.notify(
                "First-time pairing: Please look at TV screen and click 'Allow' on the TV remote!",
                title="Pairing TV",
                severity="warning",
                timeout=15.0,
            )

        success = self.tv_controller.connect(timeout=20.0)
        self.connected = success
        if success:
            self.update_status(f"Connected to TV ({self.tv_controller.host})")
            self.notify("Connected to Tizen TV", title="Ready", timeout=3.0)
        else:
            self.update_status("Offline / Click Pair to connect")

    def update_status(self, text: str) -> None:
        """Update status bar label safely."""
        try:
            status_widget = self.query_one("#status-bar", Label)
            status_widget.update(text)
        except Exception:
            pass

    def compose(self) -> ComposeResult:
        """Create the layout for the remote control."""
        yield Header(show_clock=True)
        with VerticalScroll(id="remote-container"):
            yield Label("BAUHN TIZEN REMOTE", id="title-bar")
            yield Label("Initializing...", id="status-bar")

            with Vertical(id="remote-layout"):
                # Row 1: Power, Source, EPG Guide, Cast YT
                with Horizontal():
                    yield Button("Power", id="power")
                    yield Button("Input", id="input")
                    yield Button("TV Guide", id="guide_modal")
                    yield Button("Cast YT", id="cast_modal")
                # Row 2-4: Number Pad
                with Horizontal(classes="numpad"):
                    yield Button("1", id="n1")
                    yield Button("2", id="n2")
                    yield Button("3", id="n3")
                with Horizontal(classes="numpad"):
                    yield Button("4", id="n4")
                    yield Button("5", id="n5")
                    yield Button("6", id="n6")
                with Horizontal(classes="numpad"):
                    yield Button("7", id="n7")
                    yield Button("8", id="n8")
                    yield Button("9", id="n9")
                with Horizontal(classes="numpad"):
                    yield Button("T.Shift", id="tshift")
                    yield Button("0", id="n0")
                    yield Button("Subtitle", id="subtitle")

                # Row 5: Color buttons
                with Horizontal():
                    yield Button("Red", id="red")
                    yield Button("Green", id="green")
                    yield Button("Yellow", id="yellow")
                    yield Button("Blue", id="blue")

                # Row 6: Settings, EPG, Teletext, Audio Language
                with Horizontal():
                    yield Button("Settings", id="settings")
                    yield Button("EPG", id="epg")
                    yield Button("Teletext", id="teletext")
                    yield Button("Language", id="language")

                # Row 7-9: Navigation D-Pad
                with Horizontal(classes="dpad-row"):
                    yield Button("Up", id="up")
                with Horizontal(classes="dpad-row"):
                    yield Button("Left", id="left")
                    yield Button("OK", id="ok")
                    yield Button("Right", id="right")
                with Horizontal(classes="dpad-row"):
                    yield Button("Down", id="down")

                # Row 10: Back, Home, Exit
                with Horizontal():
                    yield Button("Back", id="back")
                    yield Button("Home", id="home")
                    yield Button("Exit", id="exit")

                # Row 11-12: Volume and Channels
                with Horizontal():
                    yield Button("Vol +", id="volumeup")
                    yield Button("Live TV", id="livetv")
                    yield Button("CH +", id="channelup")
                with Horizontal():
                    yield Button("Vol -", id="volumedown")
                    yield Button("Mute", id="mute")
                    yield Button("CH -", id="channeldown")

                # Row 13-14: Playback controls
                with Horizontal():
                    yield Button("Rewind", id="rewind")
                    yield Button("Play", id="play")
                    yield Button("Pause", id="pause")
                    yield Button("Stop", id="stop")
                    yield Button("F.Fwd", id="fastforward")
                with Horizontal():
                    yield Button("CH List", id="channellist")
                    yield Button("Info", id="info")

                # Row 15-16: Streaming Apps
                with Horizontal():
                    yield Button("TizenTube", id="tizentube")
                    yield Button("Netflix", id="netflix")
                    yield Button("YouTube", id="youtube")
                with Horizontal():
                    yield Button("Prime Video", id="primevideo")
                    yield Button("Disney+", id="disneyplus")
                    yield Button("BINGE", id="binge")
                with Horizontal():
                    yield Button("7plus", id="sevenplus")
                    yield Button("Tubi", id="tubi")
                    yield Button("Spotify", id="spotify")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        """Handle button press events."""
        button_id = event.button.id
        if not button_id:
            return

        if button_id == "power":
            self.action_press_power()
            return

        if button_id == "guide_modal":
            self.action_open_epg()
            return

        if button_id == "cast_modal":
            self.action_open_yt_cast()
            return

        if button_id == "livetv":
            self.action_live_tv()
            return

        if button_id in APP_BUTTONS:
            app_info = APP_BUTTONS[button_id]
            self.launch_app_async(app_info["id"], app_info["name"])
            return

        if button_id.startswith("n") and button_id[1:].isdigit():
            digit = button_id[1:]
            self.send_key_async(f"KEY_{digit}")
        else:
            key_name = KEY_MAPPINGS.get(button_id, f"KEY_{button_id.upper()}")
            self.send_key_async(key_name)

    def action_open_epg(self) -> None:
        """Open the interactive EPG modal."""
        def handle_epg_result(channel: Optional[str]) -> None:
            if channel:
                self.send_tune_async(channel)

        self.push_screen(EPGModal(), handle_epg_result)


    def action_open_yt_cast(self) -> None:
        """Open the YouTube URL casting modal."""
        def handle_yt_result(url_or_id: Optional[str]) -> None:
            if url_or_id:
                self.cast_yt_async(url_or_id)

        self.push_screen(YouTubeCastModal(), handle_yt_result)

    @work(thread=True)
    def cast_yt_async(self, url_or_id: str) -> None:
        """Cast a YouTube URL to TizenTube in background worker."""
        caster = YouTubeTizenTubeCaster(
            tv_host=self.tv_controller.host,
            tv_mac=self.tv_controller.mac,
        )
        if not caster.is_paired():
            self.notify(
                "TizenTube is not paired yet!\nOpen TizenTube -> Settings -> 'Link with TV code', then run:\npython yt_cast.py pair <12-digit-code>",
                title="Pairing Required",
                severity="warning",
                timeout=10.0,
            )
            return

        self.update_status(f"Casting video to TizenTube...")
        self.notify(f"Sending video to TizenTube...", title="YouTube Cast", timeout=4.0)
        import asyncio
        success = asyncio.run(caster.play(url_or_id))
        if success:
            self.update_status("Video playing on TizenTube!")
            self.notify("Video playing on TizenTube", title="Playing", timeout=3.0)
        else:
            self.update_status("Error casting video")
    @work(thread=True)
    def send_tune_async(self, channel_number: str) -> None:
        """Tune to a channel in background thread with auto-app exit detection."""
        active = self.tv_controller.get_active_app()
        if active:
            self.update_status(f"Switching from {active['name']} to Live TV (CH {channel_number})...")
            self.notify(f"Switching from {active['name']} to Channel {channel_number} (initializing tuner ~8s)...", title="Live TV", timeout=9.0)
        else:
            self.update_status(f"Tuning to channel {channel_number}...")
            self.notify(f"Tuned to Channel {channel_number}", title="TV Tuned", timeout=3.0)
        try:
            self.tv_controller.set_channel(channel_number)
            self.update_status(f"Tuned to channel {channel_number}")
        except Exception as e:
            self.update_status(f"Error tuning: {e}")
            self.notify(f"Failed to tune: {e}", severity="error")
    @work(thread=True)
    def send_key_async(self, key_name: str) -> None:
        """Send key to TV without blocking Textual UI event loop."""
        self.update_status(f"Sending {key_name}...")
        try:
            self.tv_controller.send_key(key_name)
            self.update_status(f"Sent {key_name}")
        except Exception as e:
            self.update_status(f"Error: {e}")
            self.notify(f"Failed to send {key_name}: {e}", severity="error")

    @work(thread=True)
    def launch_app_async(self, app_id: str, app_name: str) -> None:
        """Launch app on TV without blocking UI."""
        self.update_status(f"Launching {app_name}...")
        try:
            res = self.tv_controller.tv.rest_app_run(app_id)
            self.update_status(f"Launched {app_name}")
            self.notify(f"Launched {app_name}", title="App", timeout=3.0)
        except Exception as e:
            try:
                self.tv_controller.run_app(app_id)
                self.update_status(f"Launched {app_name}")
            except Exception as ex:
                self.update_status(f"Error launching {app_name}: {ex}")
                self.notify(f"Could not launch {app_name}: {ex}", severity="error")

    # Keyboard shortcut actions
    @work(thread=True)
    def action_press_power(self) -> None:
        """Power / Wake button pressed: send KEY_POWER and trigger Wake-on-LAN."""
        self.update_status("Sending Power & Wake-on-LAN...")
        self.notify("Sending Power & Wake-on-LAN...", title="Power", timeout=3.0)
        self.tv_controller.wake_on_lan()
        try:
            self.tv_controller.send_key("KEY_POWER")
            self.update_status("Sent KEY_POWER")
        except Exception as e:
            self.update_status("TV is in standby / waking via WoL...")
            time.sleep(2.0)
            self.check_and_connect()
    def action_press_home(self) -> None:
        self.send_key_async("KEY_HOME")
    def action_press_mute(self) -> None:
        self.send_key_async("KEY_MUTE")

    @work(thread=True)
    def action_live_tv(self) -> None:
        """Switch back to Live TV broadcast."""
        self.update_status("Switching to Live TV...")
        try:
            self.tv_controller.live_tv()
            self.update_status("Switched to Live TV")
            self.notify("Switched to Live TV", title="Live TV", timeout=3.0)
        except Exception as e:
            self.update_status(f"Error: {e}")
            self.notify(f"Could not switch to Live TV: {e}", severity="error")
    def action_press_vol_up(self) -> None:
        self.send_key_async("KEY_VOLUP")

    def action_press_vol_down(self) -> None:
        self.send_key_async("KEY_VOLDOWN")

    def action_nav_up(self) -> None:
        self.send_key_async("KEY_UP")

    def action_nav_down(self) -> None:
        self.send_key_async("KEY_DOWN")

    def action_nav_left(self) -> None:
        self.send_key_async("KEY_LEFT")

    def action_nav_right(self) -> None:
        self.send_key_async("KEY_RIGHT")

    def action_nav_ok(self) -> None:
        self.send_key_async("KEY_ENTER")

    def action_nav_back(self) -> None:
        self.send_key_async("KEY_RETURN")


if __name__ == "__main__":
    app = RemoteControlApp()
    app.run()
