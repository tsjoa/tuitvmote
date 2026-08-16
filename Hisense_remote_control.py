#!/usr/bin/env python3
"""
A terminal-based Textual remote control for Hisense Smart TVs (MQTT-based),
with automatic Proxmox Wake-on-LAN integration when powering on.
"""

import json
import os
import socket
import ssl
import subprocess
import time
import paho.mqtt.client as mqtt
from textual import work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.widgets import Button, Footer, Header, Label

# Hisense & Proxmox details
BROKER_ADDRESS = "192.168.20.108"
BROKER_PORT = 36669
USERNAME = "hisenseservice"
PASSWORD = "multimqttservice"
HISENSE_MAC = "7C:B3:7B:67:9A:36"
PROXMOX_HOST = "192.168.20.204"

# MQTT Topics
SEND_KEY_TOPIC = "/remoteapp/tv/remote_service/HomeAssistant/actions/sendkey"
LAUNCH_APP_TOPIC = "/remoteapp/tv/ui_service/HomeAssistant/actions/launchapp"

# Button mappings
APP_BUTTONS = {
    "netflix": {"url": "netflix", "name": "Netflix"},
    "youtube": {"url": "youtube", "name": "YouTube"},
    "primevideo": {"url": "amazon", "name": "Prime Video"},
}

KEY_ALIASES = {
    "back": "KEY_RETURNS",
    "tshift": "KEY_TSSHIFT",
    "input": "KEY_INPUT",
    "settings": "KEY_MENU",
    "epg": "KEY_EPG",
    "livetv": "KEY_LIVETV",
    "info": "KEY_INFO",
    "channellist": "KEY_CHANNELLIST",
    "fastforward": "KEY_FORWARDS",
    "teletext": "KEY_TXT",
    "language": "KEY_LANGUAGE",
}


def wake_hisense_tv() -> bool:
    """
    Wakes up the Hisense TV when off using:
    1. Proxmox SSH command (/root/scripts/wake_my_hisense.sh)
    2. Direct local Wake-on-LAN magic packet (MAC: 7C:B3:7B:67:9A:36)
    """
    success = False

    # 1. Send direct Wake-on-LAN magic packet locally
    try:
        mac_clean = HISENSE_MAC.replace(":", "").replace("-", "")
        mac_bytes = bytes.fromhex(mac_clean)
        magic_packet = b"\xff" * 6 + mac_bytes * 16
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            sock.sendto(magic_packet, ("255.255.255.255", 9))
            sock.sendto(magic_packet, ("192.168.20.255", 9))
            sock.sendto(magic_packet, (BROKER_ADDRESS, 9))
        success = True
    except Exception as e:
        print(f"Direct WoL error: {e}")

    # 2. Trigger wake_up_hisense_via_proxmox via SSH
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
    cmd.extend([f"root@{PROXMOX_HOST}", "/root/scripts/wake_my_hisense.sh"])

    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=5)
        if res.returncode == 0:
            print("[+] Triggered wake_my_hisense.sh via Proxmox successfully")
            success = True
    except Exception as e:
        print(f"[-] Proxmox SSH wake error: {e}")

    return success


class RemoteControlApp(App):
    """A terminal-based remote control for a Hisense TV."""

    CSS_PATH = "remote.css"

    BINDINGS = [
        Binding("q", "quit", "Quit", show=True),
        Binding("p", "press_power", "Power (Wake)", show=True),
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

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.mqtt_client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
        self.mqtt_client.username_pw_set(USERNAME, PASSWORD)
        self.mqtt_client.tls_set(cert_reqs=ssl.CERT_NONE)
        self.mqtt_client.tls_insecure_set(True)
        self.mqtt_client.on_connect = self.on_connect
        self.mqtt_client.on_disconnect = self.on_disconnect
        self.is_connected = False

    def on_connect(self, client, userdata, flags, rc, properties=None):
        """Callback function for when the client connects to the MQTT broker."""
        if rc == 0:
            self.is_connected = True
            self.update_status(f"Connected to Hisense TV ({BROKER_ADDRESS})")
            self.notify("Connected to Hisense TV", title="MQTT Ready", timeout=3.0)
        else:
            self.is_connected = False
            self.update_status(f"Failed to connect (rc: {rc})")

    def on_disconnect(self, client, userdata, flags, rc, properties=None):
        """Callback function for when the client disconnects from the MQTT broker."""
        self.is_connected = False
        self.update_status("TV is Offline (Click Power to Wake)")

    def update_status(self, text: str) -> None:
        """Update status bar label safely."""
        try:
            status_widget = self.query_one("#status-bar", Label)
            status_widget.update(text)
        except Exception:
            pass

    def on_mount(self) -> None:
        """Called when the app is mounted."""
        self.connect_mqtt()

    @work(thread=True)
    def connect_mqtt(self) -> None:
        """Connect to MQTT broker in background thread."""
        self.update_status(f"Connecting to Hisense TV ({BROKER_ADDRESS})...")
        try:
            self.mqtt_client.connect(BROKER_ADDRESS, BROKER_PORT, 10)
            self.mqtt_client.loop_start()
        except Exception as e:
            self.update_status("TV is Offline / Click Power to Wake")

    def on_unmount(self) -> None:
        """Called when the app is unmounted."""
        try:
            self.mqtt_client.loop_stop()
            self.mqtt_client.disconnect()
        except Exception:
            pass

    def compose(self) -> ComposeResult:
        """Create the layout for the remote control."""
        yield Header(show_clock=True)
        with VerticalScroll(id="remote-container"):
            yield Label("HISENSE TV REMOTE", id="title-bar")
            yield Label("Connecting...", id="status-bar")

            with Vertical(id="remote-layout"):
                with Horizontal():
                    yield Button("Power", id="power")
                    yield Button("Input", id="input")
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
                    yield Button("T.shift", id="tshift")
                    yield Button("0", id="n0")
                    yield Button("Subtitle", id="subtitle")
                with Horizontal():
                    yield Button("Red", id="red")
                    yield Button("Green", id="green")
                    yield Button("Yellow", id="yellow")
                    yield Button("Blue", id="blue")
                with Horizontal():
                    yield Button("Settings", id="settings")
                    yield Button("EPG", id="epg")
                    yield Button("Teletext", id="teletext")
                    yield Button("Language", id="language")
                with Horizontal(classes="dpad-row"):
                    yield Button("Up", id="up")
                with Horizontal(classes="dpad-row"):
                    yield Button("Left", id="left")
                    yield Button("OK", id="ok")
                    yield Button("Right", id="right")
                with Horizontal(classes="dpad-row"):
                    yield Button("Down", id="down")
                with Horizontal():
                    yield Button("Back", id="back")
                    yield Button("Home", id="home")
                    yield Button("Exit", id="exit")
                with Horizontal():
                    yield Button("Volume Up", id="volumeup")
                    yield Button("Live TV", id="livetv")
                    yield Button("Channel Up", id="channelup")
                with Horizontal():
                    yield Button("Volume Down", id="volumedown")
                    yield Button("Mute", id="mute")
                    yield Button("Channel Down", id="channeldown")
                with Horizontal():
                    yield Button("Pause", id="pause")
                    yield Button("Play", id="play")
                    yield Button("Stop", id="stop")
                with Horizontal():
                    yield Button("Rewind", id="rewind")
                    yield Button("Info", id="info")
                    yield Button("Fast Forward", id="fastforward")
                with Horizontal():
                    yield Button("Channel List", id="channellist")
                    yield Button("Prime Video", id="primevideo")
                with Horizontal():
                    yield Button("Netflix", id="netflix")
                    yield Button("YouTube", id="youtube")
        yield Footer()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        """Handle button press events."""
        button_id = event.button.id
        if not button_id:
            return

        if button_id == "power":
            self.action_press_power()
            return

        if button_id in APP_BUTTONS:
            payload = APP_BUTTONS[button_id]
            self.launch_app_async(payload)
        else:
            if button_id.startswith("n") and button_id[1:].isdigit():
                key_to_send = f"KEY_{button_id[1:]}"
            else:
                key_to_send = KEY_ALIASES.get(button_id, f"KEY_{button_id.upper()}")
            self.send_key_async(key_to_send)

    @work(thread=True)
    def action_press_power(self) -> None:
        """Power / Wake button pressed: send KEY_POWER and trigger Proxmox WoL wake script."""
        self.update_status("Waking Hisense TV via Proxmox WoL...")
        self.notify("Sending Wake-on-LAN via Proxmox...", title="Powering On", timeout=3.0)

        # Trigger Proxmox wake script + local WoL
        wake_hisense_tv()

        # If connected to MQTT, also send KEY_POWER
        if self.is_connected:
            try:
                self.mqtt_client.publish(SEND_KEY_TOPIC, "KEY_POWER")
            except Exception:
                pass
        else:
            # Try to reconnect to MQTT once TV powers up
            time.sleep(2.0)
            self.connect_mqtt()

        self.update_status("Sent Wake command")

    @work(thread=True)
    def send_key_async(self, key_to_send: str) -> None:
        """Send key over MQTT in background thread."""
        self.update_status(f"Sending {key_to_send}...")
        if not self.is_connected:
            self.update_status(f"TV Offline. Press Power to Wake.")
            self.notify("TV is offline. Press Power to wake via Proxmox.", severity="warning")
            return

        try:
            self.mqtt_client.publish(SEND_KEY_TOPIC, key_to_send)
            self.update_status(f"Sent {key_to_send}")
        except Exception as e:
            self.update_status(f"Error: {e}")

    @work(thread=True)
    def launch_app_async(self, payload: dict) -> None:
        """Launch app over MQTT."""
        app_name = payload.get("name", "App")
        self.update_status(f"Launching {app_name}...")
        if not self.is_connected:
            self.notify(f"TV is offline. Press Power to wake first.", severity="warning")
            return

        try:
            self.mqtt_client.publish(LAUNCH_APP_TOPIC, json.dumps(payload))
            self.update_status(f"Launched {app_name}")
            self.notify(f"Launched {app_name}", title="App", timeout=3.0)
        except Exception as e:
            self.update_status(f"Error launching {app_name}: {e}")

    # Keyboard shortcut actions
    def action_press_home(self) -> None:
        self.send_key_async("KEY_HOME")

    def action_press_mute(self) -> None:
        self.send_key_async("KEY_MUTE")

    def action_press_vol_up(self) -> None:
        self.send_key_async("KEY_VOLUMEUP")

    def action_press_vol_down(self) -> None:
        self.send_key_async("KEY_VOLUMEDOWN")

    def action_nav_up(self) -> None:
        self.send_key_async("KEY_UP")

    def action_nav_down(self) -> None:
        self.send_key_async("KEY_DOWN")

    def action_nav_left(self) -> None:
        self.send_key_async("KEY_LEFT")

    def action_nav_right(self) -> None:
        self.send_key_async("KEY_RIGHT")

    def action_nav_ok(self) -> None:
        self.send_key_async("KEY_OK")

    def action_nav_back(self) -> None:
        self.send_key_async("KEY_RETURNS")


if __name__ == "__main__":
    app = RemoteControlApp()
    app.run()
