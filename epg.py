"""
Australian Freeview Electronic Program Guide (EPG) Fetcher.
Supports live DVB-T broadcast EPG from local Hisense TV tuner (192.168.20.108)
with fallback to online Freeview Perth / Western Australia EPG feeds.
"""

import datetime
import gzip
import json
import time
import urllib.request
import zoneinfo
import threading
from typing import Any, Dict, List, Optional, Tuple

try:
    import paho.mqtt.client as mqtt
    HAS_MQTT = True
except ImportError:
    HAS_MQTT = False

HISENSE_IP = "192.168.20.108"
HISENSE_PORT = 36669
HISENSE_USER = "hisenseservice"
HISENSE_PASS = "multimqttservice"
HISENSE_CLIENT = "HomeAssistant"

# Mapping of region names / aliases to IANA timezones and API region endpoints
REGION_CONFIG = {
    "perth": {"api_region": "Perth", "timezone": "Australia/Perth", "display": "Western Australia (Perth / AWST)"},
    "wa": {"api_region": "Perth", "timezone": "Australia/Perth", "display": "Western Australia (Perth / AWST)"},
    "western australia": {"api_region": "Perth", "timezone": "Australia/Perth", "display": "Western Australia (Perth / AWST)"},
    "melbourne": {"api_region": "Melbourne", "timezone": "Australia/Melbourne", "display": "Victoria (Melbourne / AEST)"},
    "vic": {"api_region": "Melbourne", "timezone": "Australia/Melbourne", "display": "Victoria (Melbourne / AEST)"},
    "victoria": {"api_region": "Melbourne", "timezone": "Australia/Melbourne", "display": "Victoria (Melbourne / AEST)"},
    "sydney": {"api_region": "Sydney", "timezone": "Australia/Sydney", "display": "New South Wales (Sydney / AEST)"},
    "nsw": {"api_region": "Sydney", "timezone": "Australia/Sydney", "display": "New South Wales (Sydney / AEST)"},
    "brisbane": {"api_region": "Brisbane", "timezone": "Australia/Brisbane", "display": "Queensland (Brisbane / AEST)"},
    "qld": {"api_region": "Brisbane", "timezone": "Australia/Brisbane", "display": "Queensland (Brisbane / AEST)"},
    "adelaide": {"api_region": "Adelaide", "timezone": "Australia/Adelaide", "display": "South Australia (Adelaide / ACST)"},
    "sa": {"api_region": "Adelaide", "timezone": "Australia/Adelaide", "display": "South Australia (Adelaide / ACST)"},
    "darwin": {"api_region": "Darwin", "timezone": "Australia/Darwin", "display": "Northern Territory (Darwin / ACST)"},
    "nt": {"api_region": "Darwin", "timezone": "Australia/Darwin", "display": "Northern Territory (Darwin / ACST)"},
    "hobart": {"api_region": "Hobart", "timezone": "Australia/Hobart", "display": "Tasmania (Hobart / AEST)"},
    "tas": {"api_region": "Hobart", "timezone": "Australia/Hobart", "display": "Tasmania (Hobart / AEST)"},
    "canberra": {"api_region": "Canberra", "timezone": "Australia/Sydney", "display": "ACT (Canberra / AEST)"},
    "act": {"api_region": "Canberra", "timezone": "Australia/Sydney", "display": "ACT (Canberra / AEST)"},
}

DEFAULT_REGION = "Perth"


def resolve_region(region_input: str) -> Tuple[str, zoneinfo.ZoneInfo, str]:
    """Resolves user region input to (api_region_path, ZoneInfo, display_name)."""
    key = str(region_input).strip().lower()
    conf = REGION_CONFIG.get(key, REGION_CONFIG[DEFAULT_REGION.lower()])
    tz = zoneinfo.ZoneInfo(conf["timezone"])
    return conf["api_region"], tz, conf["display"]


# Mapping of standard Freeview channel numbers / names to regional MJH EPG IDs
CHANNEL_EPG_MAP = {
    # ABC
    "2": {"name": "ABC TV", "id_patterns": ["abc-wa", "abc-vic", "abc-syd", "abc-qld", "abc-sa", "abc-tv"]},
    "20": {"name": "ABC HD", "id_patterns": ["abc-wa", "abc-vic", "abc-syd", "abc-qld", "abc-sa", "abc-tv"]},
    "21": {"name": "ABC TV", "id_patterns": ["abc-wa", "abc-vic", "abc-syd", "abc-qld", "abc-sa", "abc-tv"]},
    "22": {"name": "ABC Kids", "id_patterns": ["abc-kids", "abc-tv-plus"]},
    "23": {"name": "ABC Entertains", "id_patterns": ["abc-me"]},
    "24": {"name": "ABC NEWS", "id_patterns": ["abc-news"]},
    # SBS
    "3": {"name": "SBS", "id_patterns": ["sbs-sbst", "sbs-1"]},
    "30": {"name": "SBS HD", "id_patterns": ["sbs-sbst", "sbs-1"]},
    "31": {"name": "SBS VICELAND", "id_patterns": ["sbs-2", "sbs-viceland"]},
    "32": {"name": "SBS World Movies", "id_patterns": ["sbs-4", "sbs-world-movies"]},
    "33": {"name": "SBS Food", "id_patterns": ["sbs-3", "sbs-food"]},
    "34": {"name": "NITV", "id_patterns": ["sbs-5", "nitv"]},
    "35": {"name": "SBS WorldWatch", "id_patterns": ["sbs-6", "worldwatch"]},
    # Seven Network
    "7": {"name": "Channel 7", "id_patterns": ["seven-per", "seven-mel", "seven-syd", "seven-"]},
    "70": {"name": "7HD", "id_patterns": ["seven-per", "seven-mel", "seven-syd", "7hd"]},
    "72": {"name": "7two", "id_patterns": ["7two-per", "7two-mel", "7two-"]},
    "74": {"name": "7mate", "id_patterns": ["7mate-per", "7mate-mel", "7mate-"]},
    "75": {"name": "7Bravo", "id_patterns": ["7bravo-fast", "7bravo-"]},
    "76": {"name": "7flix", "id_patterns": ["7flix-per", "7flix-mel", "7flix-"]},
    # Nine Network
    "9": {"name": "Channel 9", "id_patterns": ["channel-9-wa", "channel-9-vic", "channel-9-syd", "nine-"]},
    "90": {"name": "9HD", "id_patterns": ["channel-9-wa", "channel-9-vic", "channel-9-syd", "nine-"]},
    "92": {"name": "9Gem", "id_patterns": ["9gem-"]},
    "93": {"name": "9Go!", "id_patterns": ["9go-"]},
    "94": {"name": "9Life", "id_patterns": ["9life-"]},
    "96": {"name": "9Rush", "id_patterns": ["9rush-"]},
    # Network 10
    "1": {"name": "10 HD", "id_patterns": ["10-wa", "10-vic", "10-syd", "10-qld", "10-sa", "10-nat"]},
    "10": {"name": "Channel 10", "id_patterns": ["10-wa", "10-vic", "10-syd", "10-qld", "10-sa", "10-nat", "mjh-10-vic"]},
    "11": {"name": "10 Comedy", "id_patterns": ["10peach-wa", "10peach-vic", "peach"]},
    "12": {"name": "10 Drama", "id_patterns": ["10bold-wa", "10bold-vic", "bold"]},
    "13": {"name": "Nickelodeon", "id_patterns": ["10shake-wa", "10shake-vic", "shake", "nickelodeon"]},
    "15": {"name": "10 HD", "id_patterns": ["10-wa", "10-vic", "10-syd", "10-qld", "10-sa", "10-nat"]},
}


class HisenseDVBTEPG:
    """Queries live DVB-T broadcast EPG directly from the local Hisense TV tuner via MQTT."""

    def __init__(self, host: str = HISENSE_IP, port: int = HISENSE_PORT):
        self.host = host
        self.port = port
        self.tz = zoneinfo.ZoneInfo("Australia/Perth")

    def is_online(self, timeout: float = 0.6) -> bool:
        """Fast check if Hisense TV broker is responding before attempting MQTT handshake."""
        import socket
        try:
            with socket.create_connection((self.host, self.port), timeout=timeout):
                return True
        except OSError:
            return False

    def get_channel_schedule(self, target_channel: str, limit: int = 15) -> Optional[List[Dict[str, Any]]]:
        if not HAS_MQTT or not self.is_online():
            return None

        import ssl
        client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
        client.username_pw_set(HISENSE_USER, HISENSE_PASS)
        client.tls_set(cert_reqs=ssl.CERT_NONE)
        client.tls_insecure_set(True)
        ch_list = []
        list_para = ""
        epg_data = []
        connected_event = threading.Event()
        event_ch = threading.Event()
        event_epg = threading.Event()

        def on_connect(c, userdata, flags, rc, properties=None):
            c.subscribe(f"/remoteapp/mobile/{HISENSE_CLIENT}/platform_service/data/#")
            connected_event.set()

        def on_message(c, userdata, msg):
            nonlocal ch_list, list_para, epg_data
            try:
                topic = msg.topic
                payload = json.loads(msg.payload.decode("utf-8"))
                if "getchannellistinfo" in topic and isinstance(payload, list) and len(payload) > 0:
                    list_para = payload[0]["list_para"]
                    c.publish(f"/remoteapp/tv/platform_service/{HISENSE_CLIENT}/actions/channellist", json.dumps({"list_para": list_para, "list_name": payload[0]["list_name"]}))
                elif "channellist" in topic and isinstance(payload, dict) and "list" in payload:
                    ch_list = payload["list"]
                    event_ch.set()
                elif "channelepg" in topic and isinstance(payload, list):
                    epg_data = payload
                    event_epg.set()
            except Exception:
                pass

        client.on_connect = on_connect
        client.on_message = on_message

        try:
            client.connect(self.host, self.port, 4)
            client.loop_start()

            connected_event.wait(timeout=3.0)
            client.publish(f"/remoteapp/tv/platform_service/{HISENSE_CLIENT}/actions/getchannellistinfo", "")
            event_ch.wait(timeout=3.0)

            target = str(target_channel).strip().lower()
            matched_ch = None
            for ch in ch_list:
                num = str(ch.get("channel_num", "")).lower()
                name = ch.get("channel_name", "").lower()
                if target == num or target in name or (target == "viceland" and "viceland" in name) or (target == "sbs" and "sbs" in name):
                    matched_ch = ch
                    break

            if matched_ch and list_para:
                now_ts = int(time.time())
                req = {
                    "begintime": now_ts - 1800,
                    "duration": 86400,
                    "channel_param": matched_ch.get("channel_param"),
                    "list_para": list_para,
                }
                client.publish(f"/remoteapp/tv/platform_service/{HISENSE_CLIENT}/actions/channelepg", json.dumps(req))
                event_epg.wait(timeout=3.0)

            client.loop_stop()
            client.disconnect()

            if not epg_data:
                return None
            now_ts = int(time.time())
            schedule = []
            for e in epg_data:
                st = e.get("starttime", 0)
                et = e.get("endtime", 0)
                if et > now_ts:
                    start_dt = datetime.datetime.fromtimestamp(st, tz=self.tz)
                    end_dt = datetime.datetime.fromtimestamp(et, tz=self.tz)
                    schedule.append({
                        "title": e.get("progname", "Unknown"),
                        "start_ts": st,
                        "end_ts": et,
                        "start_time": start_dt.strftime("%a %H:%M"),
                        "end_time": end_dt.strftime("%H:%M"),
                        "is_now": st <= now_ts < et,
                    })
                    if len(schedule) >= limit:
                        break

            return schedule if schedule else None
        except Exception:
            return None


class AustralianEPG:
    """Fetches and parses live Australian Freeview EPG schedules with accurate timezone handling."""

    def __init__(self, region: str = DEFAULT_REGION, use_hisense_tuner: bool = True):
        self.api_region, self.tz, self.display_name = resolve_region(region)
        self.region = region
        self.use_hisense_tuner = use_hisense_tuner
        self.hisense_dvbt = HisenseDVBTEPG() if use_hisense_tuner else None
        self._cache: Dict[str, Any] = {}
        self._cache_time: float = 0
        self.cache_ttl = 300  # 5 minutes cache

    def fetch_raw_guide(self, force: bool = False) -> Dict[str, Any]:
        """Fetch compressed guide data from repository."""
        now = time.time()
        if not force and self._cache and (now - self._cache_time < self.cache_ttl):
            return self._cache

        url = f"https://i.mjh.nz/au/{self.api_region}/tv.json.gz"
        headers = {"User-Agent": "Mozilla/5.0 (compatible; BauhnTizenTV/1.0)"}
        req = urllib.request.Request(url, headers=headers)

        try:
            with urllib.request.urlopen(req, timeout=6) as resp:
                data = json.loads(gzip.decompress(resp.read()).decode("utf-8"))
                self._cache = data
                self._cache_time = now
                return data
        except Exception as e:
            fallback_region = "Perth" if self.api_region != "Perth" else "Sydney"
            try:
                fallback_url = f"https://i.mjh.nz/au/{fallback_region}/tv.json.gz"
                req2 = urllib.request.Request(fallback_url, headers=headers)
                with urllib.request.urlopen(req2, timeout=6) as resp2:
                    data = json.loads(gzip.decompress(resp2.read()).decode("utf-8"))
                    self._cache = data
                    self._cache_time = now
                    return data
            except Exception:
                pass
            print(f"[-] Error fetching EPG guide: {e}")
            return self._cache or {}

    def _match_channel_data(self, guide: Dict[str, Any], patterns: List[str]) -> Optional[Dict[str, Any]]:
        """Find matching channel object in raw guide data."""
        for pattern in patterns:
            for k, v in guide.items():
                if pattern in k.lower():
                    return v
        return None

    def get_now_and_next(self) -> List[Dict[str, Any]]:
        """Returns what is currently playing and coming up next across Freeview channels in target timezone."""
        guide = self.fetch_raw_guide()
        if not guide:
            return []

        now_ts = int(time.time())
        results = []

        seen_channels = set()
        for ch_num, ch_meta in CHANNEL_EPG_MAP.items():
            ch_name = ch_meta["name"]
            if (ch_num, ch_name) in seen_channels:
                continue
            seen_channels.add((ch_num, ch_name))

            ch_data = self._match_channel_data(guide, ch_meta["id_patterns"])
            if not ch_data or "programs" not in ch_data:
                continue

            programs = ch_data["programs"]
            now_prog = None
            next_prog = None

            for i, prog in enumerate(programs):
                start_ts = prog[0]
                title = prog[1]
                end_ts = programs[i + 1][0] if i + 1 < len(programs) else start_ts + 3600

                if start_ts <= now_ts < end_ts:
                    start_dt = datetime.datetime.fromtimestamp(start_ts, tz=self.tz)
                    end_dt = datetime.datetime.fromtimestamp(end_ts, tz=self.tz)
                    now_prog = {
                        "title": title,
                        "start_ts": start_ts,
                        "end_ts": end_ts,
                        "start_time": start_dt.strftime("%H:%M"),
                        "end_time": end_dt.strftime("%H:%M"),
                    }
                    if i + 1 < len(programs):
                        n_start = programs[i + 1][0]
                        n_title = programs[i + 1][1]
                        n_end = programs[i + 2][0] if i + 2 < len(programs) else n_start + 3600
                        n_start_dt = datetime.datetime.fromtimestamp(n_start, tz=self.tz)
                        n_end_dt = datetime.datetime.fromtimestamp(n_end, tz=self.tz)
                        next_prog = {
                            "title": n_title,
                            "start_ts": n_start,
                            "end_ts": n_end,
                            "start_time": n_start_dt.strftime("%H:%M"),
                            "end_time": n_end_dt.strftime("%H:%M"),
                        }
                    break

            results.append({
                "channel": ch_num,
                "name": ch_name,
                "network": ch_data.get("network", ""),
                "logo": ch_data.get("logo", ""),
                "now": now_prog,
                "next": next_prog,
            })

        # Overlay real broadcast EPG from local Hisense TV tuner for WA channels (e.g. SBS Viceland)
        if self.use_hisense_tuner and self.api_region == "Perth" and self.hisense_dvbt:
            try:
                s31 = self.hisense_dvbt.get_channel_schedule("31", limit=3)
                if s31:
                    for r in results:
                        if r["channel"] == "31":
                            now_p = s31[0]
                            nxt_p = s31[1] if len(s31) > 1 else None
                            r["now"] = {
                                "title": now_p["title"],
                                "start_ts": now_p["start_ts"],
                                "end_ts": now_p["end_ts"],
                                "start_time": now_p["start_time"].split()[-1],
                                "end_time": now_p["end_time"],
                            }
                            if nxt_p:
                                r["next"] = {
                                    "title": nxt_p["title"],
                                    "start_ts": nxt_p["start_ts"],
                                    "end_ts": nxt_p["end_ts"],
                                    "start_time": nxt_p["start_time"].split()[-1],
                                    "end_time": nxt_p["end_time"],
                                }
            except Exception:
                pass

        results.sort(key=lambda x: int(x["channel"]) if x["channel"].isdigit() else 999)
        return results

    def get_channel_schedule(self, target_channel: str, limit: int = 10) -> List[Dict[str, Any]]:
        """Get upcoming program schedule for a specific channel (checks local Hisense DVB-T tuner first, then online)."""
        # Try local Hisense TV tuner first if in WA / Perth
        if self.use_hisense_tuner and self.api_region == "Perth" and self.hisense_dvbt:
            hisense_sched = self.hisense_dvbt.get_channel_schedule(target_channel, limit=limit)
            if hisense_sched:
                return hisense_sched

        # Fallback to online regional feed
        guide = self.fetch_raw_guide()
        target = target_channel.strip().lower()

        patterns = []
        if target in CHANNEL_EPG_MAP:
            patterns = CHANNEL_EPG_MAP[target]["id_patterns"]
        else:
            for num, meta in CHANNEL_EPG_MAP.items():
                if target in meta["name"].lower() or meta["name"].lower() in target:
                    patterns = meta["id_patterns"]
                    break

        if not patterns:
            patterns = [target]

        ch_data = self._match_channel_data(guide, patterns)
        if not ch_data or "programs" not in ch_data:
            return []

        now_ts = int(time.time())
        programs = ch_data["programs"]
        schedule = []

        for i, prog in enumerate(programs):
            start_ts = prog[0]
            title = prog[1]
            end_ts = programs[i + 1][0] if i + 1 < len(programs) else start_ts + 3600

            if end_ts > now_ts:
                start_dt = datetime.datetime.fromtimestamp(start_ts, tz=self.tz)
                end_dt = datetime.datetime.fromtimestamp(end_ts, tz=self.tz)
                schedule.append({
                    "title": title,
                    "start_ts": start_ts,
                    "end_ts": end_ts,
                    "start_time": start_dt.strftime("%a %H:%M"),
                    "end_time": end_dt.strftime("%H:%M"),
                    "is_now": start_ts <= now_ts < end_ts,
                })
                if len(schedule) >= limit:
                    break

        return schedule


def format_epg_table(now_next: List[Dict[str, Any]], region_display: str = "") -> str:
    """Format Now & Next EPG list as a clean readable table."""
    lines = []
    if region_display:
        lines.append(f"Region / Timezone: {region_display}")
    lines.append(f"{'CH':<4} {'Channel Name':<16} {'Currently Airing (Now)':<34} {'Coming Up Next':<32}")
    lines.append("-" * 90)
    for item in now_next:
        ch = item["channel"]
        name = item["name"]
        now = item.get("now")
        nxt = item.get("next")

        now_str = f"{now['start_time']}-{now['end_time']} {now['title']}" if now else "No info"
        nxt_str = f"{nxt['start_time']}-{nxt['end_time']} {nxt['title']}" if nxt else "No info"

        if len(now_str) > 33:
            now_str = now_str[:30] + "..."
        if len(nxt_str) > 31:
            nxt_str = nxt_str[:28] + "..."

        lines.append(f"{ch:<4} {name:<16} {now_str:<34} {nxt_str:<32}")

    return "\n".join(lines)
