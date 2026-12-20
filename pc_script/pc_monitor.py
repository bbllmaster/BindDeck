# --- LOGGING (must run before anything else) ---
# The .exe is built with console=False, so sys.stdout/sys.stderr are None and
# every print() and every traceback was silently lost. This sends all of it to
# BindDeck.log, logs uncaught exceptions from any thread, and uses faulthandler
# to record native crashes (access violations in DLLs) in BindDeck_crash.log.
import os
import sys
import logging
import logging.handlers
import threading
import faulthandler
import traceback

def _get_log_dir():
    if getattr(sys, 'frozen', False):
        candidates = [os.path.dirname(sys.executable)]
    else:
        candidates = [os.path.dirname(os.path.abspath(__file__))]
    candidates.append(os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "BindDeck"))
    for d in candidates:
        try:
            os.makedirs(d, exist_ok=True)
            test_path = os.path.join(d, ".binddeck_write_test")
            with open(test_path, "w") as f:
                f.write("ok")
            os.remove(test_path)
            return d
        except Exception:
            continue
    return candidates[-1]

LOG_DIR = _get_log_dir()
LOG_FILE = os.path.join(LOG_DIR, "BindDeck.log")
CRASH_LOG_FILE = os.path.join(LOG_DIR, "BindDeck_crash.log")

log = logging.getLogger("BindDeck")
log.setLevel(logging.INFO)
try:
    _handler = logging.handlers.RotatingFileHandler(LOG_FILE, maxBytes=1_000_000, backupCount=3, encoding="utf-8")
    _handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] [%(threadName)s] %(message)s"))
    log.addHandler(_handler)
except Exception:
    pass

class _LogWriter:
    """Stand-in for sys.stdout/sys.stderr so existing print() calls end up in the log."""
    def __init__(self, level):
        self.level = level
        self._buf = ""
    def write(self, msg):
        self._buf += msg
        while "\n" in self._buf:
            line, self._buf = self._buf.split("\n", 1)
            if line.strip():
                log.log(self.level, line.rstrip())
    def flush(self):
        if self._buf.strip():
            log.log(self.level, self._buf.rstrip())
        self._buf = ""
    def isatty(self):
        return False

if sys.stdout is None or getattr(sys, 'frozen', False):
    sys.stdout = _LogWriter(logging.INFO)
if sys.stderr is None or getattr(sys, 'frozen', False):
    sys.stderr = _LogWriter(logging.ERROR)

def _log_uncaught(exc_type, exc_value, exc_tb):
    log.critical("Uncaught exception (main thread):\n%s", "".join(traceback.format_exception(exc_type, exc_value, exc_tb)))
sys.excepthook = _log_uncaught

def _log_thread_exception(args):
    log.critical("Uncaught exception in thread %s:\n%s",
                 args.thread.name if args.thread else "?",
                 "".join(traceback.format_exception(args.exc_type, args.exc_value, args.exc_traceback)))
threading.excepthook = _log_thread_exception

try:
    _crash_file = open(CRASH_LOG_FILE, "a", encoding="utf-8")
    faulthandler.enable(file=_crash_file, all_threads=True)
except Exception:
    pass

log.info("==== BindDeck starting (pid %s) ====", os.getpid())

import esptool

import subprocess
import sys
# Hide the console window for every subprocess the app spawns on Windows.
# This MUST remain a CLASS: on Windows, asyncio does `class Popen(subprocess.Popen)`
# while importing asyncio.windows_utils, and replacing the class with a plain
# function makes that blow up with
#   TypeError: function() argument 'code' must be code, not str
# which in turn breaks every module that imports asyncio (bleak, i.e. the BLE
# config channel). Subclassing keeps the type intact.
_old_popen = subprocess.Popen


class _NoWindowPopen(_old_popen):
    def __init__(self, *args, **kwargs):
        if sys.platform == 'win32':
            kwargs.setdefault('creationflags',
                              getattr(subprocess, 'CREATE_NO_WINDOW', 0x08000000))
        super().__init__(*args, **kwargs)


subprocess.Popen = _NoWindowPopen

import time
import tempfile
import re
import datetime
import collections

import serial
import serial.tools.list_ports
import psutil
import requests
import threading
import json
import os
import sys
import socket
import urllib.request
import GPUtil
import random
from flask import Flask, render_template, request, jsonify

# BLE config channel (optional: without bleak the app still works over WiFi/USB)
_ble_import_error = None
_ble_import_tb = None
try:
    import ble_link
except Exception as _e:
    import traceback
    ble_link = None
    _ble_import_error = f"{type(_e).__name__}: {_e}"
    _ble_import_tb = traceback.format_exc()
ble_link_obj = None  # assigned once handle_device_line() exists

# keyboard and pywebview are in requirements.txt but are platform-specific
# (pywebview needs a GUI backend; keyboard needs OS-level hooks). Wrap them
# so a missing install degrades instead of crashing startup.
try:
    import keyboard
except ImportError:
    keyboard = None
try:
    import webview
except ImportError:
    webview = None

window_ref = None

# GUI / Icon dependencies — Windows-only. Wrapped so the app can still import
# (and run in degraded mode) when these are missing, e.g. on a non-Windows
# host or a partial pip install. Functions that need them import locally.
try:
    import win32gui
except ImportError:
    win32gui = None
try:
    import win32ui
except ImportError:
    win32ui = None
try:
    import win32con
except ImportError:
    win32con = None
try:
    import win32api
except ImportError:
    win32api = None
try:
    import win32com.client
except ImportError:
    win32com.client = None
try:
    from pycaw.pycaw import AudioUtilities, ISimpleAudioVolume
except ImportError:
    AudioUtilities = None
    ISimpleAudioVolume = None
try:
    import pystray
except ImportError:
    pystray = None
from PIL import Image
import base64
from io import BytesIO



def get_base_path():
    if getattr(sys, 'frozen', False):
        return sys._MEIPASS
    return os.path.dirname(os.path.abspath(__file__))

base_path = get_base_path()
app = Flask(__name__, 
            template_folder=os.path.join(base_path, 'templates'),
            static_folder=os.path.join(base_path, 'static'))

# Save config next to the executable, not in the temp MEIPASS dir
if getattr(sys, 'frozen', False):
    CONFIG_FILE = os.path.join(os.path.dirname(sys.executable), "macro_config.json")
else:
    CONFIG_FILE = os.path.join(base_path, "macro_config.json")

# --- DEBUG LOG FILE -------------------------------------------------------
# A switchable tee for sys.stdout/stderr. All the existing print() diagnostics
# ([ble], [cfg], [btn], [DBG ...]) are mirrored verbatim, which makes a shipped
# (windowed) build debuggable without a console. A small in-memory ring buffer
# is always kept, so enabling the switch still captures the lines that led up
# to it (e.g. the BLE scan/connect attempts at startup).
LOG_FILE = os.path.join(os.path.dirname(CONFIG_FILE), "binddeck.log")


class _LogTee:
    def __init__(self, stream, path, max_bytes=5 * 1024 * 1024, buffer_lines=400):
        self._stream = stream
        self._path = path
        self._max_bytes = max_bytes
        self._buf = collections.deque(maxlen=buffer_lines)
        self._file = None
        self._enabled = False
        self._lock = threading.RLock()
        self._partial = ""

    @property
    def path(self):
        return self._path

    @property
    def enabled(self):
        return self._enabled

    def set_enabled(self, enabled):
        enabled = bool(enabled)
        with self._lock:
            if enabled == self._enabled:
                return
            self._enabled = enabled
            if enabled:
                self._open_locked()
                self._dump_buffer_locked()
            else:
                self._close_locked()

    def _open_locked(self):
        try:
            folder = os.path.dirname(self._path)
            if folder:
                os.makedirs(folder, exist_ok=True)
            self._rotate_locked()
            self._file = open(self._path, "a", encoding="utf-8", buffering=1)
            self._file.write(
                f"\n===== BindDeck log {datetime.datetime.now():%Y-%m-%d %H:%M:%S} =====\n")
            self._file.flush()
        except Exception as e:  # noqa: BLE001
            self._file = None
            try:
                print("[log] cannot open log file:", e, file=sys.__stderr__)
            except Exception:
                pass

    def _close_locked(self):
        if self._file is not None:
            try:
                self._file.flush()
                self._file.close()
            except Exception:
                pass
            self._file = None

    def _rotate_locked(self):
        try:
            if os.path.exists(self._path) and os.path.getsize(self._path) > self._max_bytes:
                bak = self._path + ".1"
                if os.path.exists(bak):
                    os.remove(bak)
                os.replace(self._path, bak)
        except Exception:
            pass

    def _dump_buffer_locked(self):
        if self._file is None:
            return
        try:
            for line in list(self._buf):
                self._file.write(line)
            self._file.flush()
        except Exception:
            pass

    def write(self, data):
        try:
            if self._stream is not None:
                self._stream.write(data)
        except Exception:
            pass
        if not data:
            return
        with self._lock:
            self._partial += data
            while "\n" in self._partial:
                line, self._partial = self._partial.split("\n", 1)
                stamped = f"{datetime.datetime.now():%Y-%m-%d %H:%M:%S} {line}\n"
                self._buf.append(stamped)
                if self._enabled and self._file is not None:
                    try:
                        self._file.write(stamped)
                        self._file.flush()
                    except Exception:
                        pass

    def flush(self):
        try:
            if self._stream is not None:
                self._stream.flush()
        except Exception:
            pass
        with self._lock:
            if self._file is not None:
                try:
                    self._file.flush()
                except Exception:
                    pass

    def isatty(self):
        try:
            return bool(self._stream and self._stream.isatty())
        except Exception:
            return False

    def fileno(self):
        if self._stream is not None:
            return self._stream.fileno()
        raise OSError("log tee has no fileno")

    @property
    def encoding(self):
        if self._stream is not None:
            return getattr(self._stream, "encoding", "utf-8")
        return "utf-8"


_log_tee = None


def install_log_capture(path):
    global _log_tee
    if _log_tee is not None:
        return _log_tee
    stream = sys.stdout if sys.stdout is not None else sys.__stdout__
    tee = _LogTee(stream, path)
    sys.stdout = tee
    sys.stderr = tee
    _log_tee = tee
    return tee


def set_log_file_enabled(enabled):
    if _log_tee is not None:
        _log_tee.set_enabled(enabled)


def log_status():
    if _log_tee is None:
        return {"enabled": False, "path": None, "size": 0}
    try:
        size = os.path.getsize(_log_tee.path) if os.path.exists(_log_tee.path) else 0
    except Exception:
        size = 0
    return {"enabled": bool(_log_tee.enabled), "path": _log_tee.path, "size": size}


install_log_capture(LOG_FILE)


serial_port = None
# Last-known device IPv4, learned from the device's UDP packets on port 4211.
# Used (as a bonus unicast path) to send CFG/CMD back over Wi-Fi; the primary
# Wi-Fi path is a broadcast to 255.255.255.255:4210, which the device already
# listens on (see firmware loopWiFi -> processCommand).
device_ip = None
config = {
    "keys": {str(i): {"type": "none", "value": "", "anim": -1} for i in range(13, 22)},
    "esp32": {"animMode": 0, "encMode": 0, "pins": [13, 12, 14, 27, 32, 33, 25, 26], "sleepEnabled": True, "sleepTimeout": 5},
    "app": {"theme": "dark", "lang": "en", "startup": False, "closeMode": "ask", "deviceType": "esp32", "connection_type": "usb", "logToFile": False},
    # Per-device overrides keyed by BLE dev_id (e.g. "A1B2"). When a device has
    # an entry here, its keys/esp32 config is used instead of the legacy global
    # "keys"/"esp32" above. The legacy keys remain the default for any device
    # (including the single un-upgraded "BindDeck") without its own entry.
    "devices": {},
}

# --- OTA UPDATER ---
# Firmware (ESP32) update state
UPDATE_AVAILABLE = False
NEW_VERSION_URL = ""
NEW_VERSION_NAME = ""

# Desktop app (.exe) self-update state
APP_UPDATE_AVAILABLE = False
APP_UPDATE_URL = ""
APP_UPDATE_VERSION = ""

# Update source: this fork's own releases. The upstream (SanX18/BindDeck) repo
# is no longer used: its releases carry the unforked firmware/app, which would
# offer devices the wrong assets.
GITHUB_REPO = "bbllmaster/BindDeck"
CURRENT_VERSION = "V1.0.0.10"
log.info("Version %s, log dir: %s", CURRENT_VERSION, LOG_DIR)

# Name of the app executable asset expected on each GitHub Release, alongside firmware.bin
APP_ASSET_NAME = "BindDeck.exe"

def fetch_latest_release():
    url = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
    with urllib.request.urlopen(req, timeout=10) as response:
        return json.loads(response.read().decode())

def parse_version_tuple(version_str):
    """Pulls the numeric x.y.z(.w) part out of a version/tag string, ignoring
    any prefix, so tags like 'BindDeck_V1.0.0.5' and 'V1.0.0.5' compare equal
    instead of looking like different versions just because of the prefix."""
    match = re.search(r'(\d+(?:\.\d+)+)', version_str or "")
    if not match:
        return None
    return tuple(int(part) for part in match.group(1).split('.'))

def is_newer_version(remote_tag, current):
    remote_v = parse_version_tuple(remote_tag)
    current_v = parse_version_tuple(current)
    if remote_v is None or current_v is None:
        # Can't parse either as a version number, fall back to a plain diff
        # so we still surface unexpected tags instead of silently ignoring them.
        return bool(remote_tag) and remote_tag != current
    return remote_v > current_v

def apply_release_data(data):
    """Checks a GitHub release payload for newer firmware and/or app assets
    and updates the matching global update-state flags. Returns True if the
    release is newer than CURRENT_VERSION (regardless of which assets exist)."""
    global UPDATE_AVAILABLE, NEW_VERSION_URL, NEW_VERSION_NAME
    global APP_UPDATE_AVAILABLE, APP_UPDATE_URL, APP_UPDATE_VERSION

    latest_version = data.get("tag_name", "")
    if not is_newer_version(latest_version, CURRENT_VERSION):
        return False

    for asset in data.get("assets", []):
        name = asset.get("name", "")
        if name == "firmware.bin":
            NEW_VERSION_URL = asset.get("browser_download_url")
            NEW_VERSION_NAME = latest_version
            UPDATE_AVAILABLE = True
        elif name.lower() == APP_ASSET_NAME.lower():
            APP_UPDATE_URL = asset.get("browser_download_url")
            APP_UPDATE_VERSION = latest_version
            APP_UPDATE_AVAILABLE = True

    return True

def check_for_updates():
    while True:
        try:
            apply_release_data(fetch_latest_release())
        except Exception:
            pass
        time.sleep(86400) # Check once a day

threading.Thread(target=check_for_updates, daemon=True).start()

# --- CONFIG MANAGEMENT ---
def _deep_merge(base, override):
    """Recursively merge override into base. Keys missing from override are
    kept from base, so a stale macro_config.json (e.g. one saved by an
    older version without esp32.pins) does not wipe defaults like pins."""
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            _deep_merge(base[k], v)
        else:
            base[k] = v
    return base

def load_config():
    global config
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, 'r') as f:
                loaded = json.load(f)
                _deep_merge(config, loaded)
        except Exception as e:
            print("Error loading config:", e)
    print(f"[DBG load_config] esp32.pins = {config.get('esp32', {}).get('pins')!r}")
    # Log which button actions were loaded (global + per device). This makes a
    # wiped/empty action map obvious in the console instead of silently
    # turning every button into a no-op.
    def _summ(keys):
        if not isinstance(keys, dict):
            return "(none)"
        pairs = []
        for k, v in keys.items():
            if isinstance(v, dict):
                pairs.append((str(k), f"{k}={(v.get('type') or 'none')}"))
        pairs.sort(key=lambda kv: int(kv[0]) if kv[0].isdigit() else 999)
        return ", ".join(p[1] for p in pairs) or "(none)"
    print(f"[DBG load_config] keys = {_summ(config.get('keys'))}")
    for _did, _dev in (config.get("devices") or {}).items():
        if isinstance(_dev, dict):
            print(f"[DBG load_config] device {_did} keys = {_summ(_dev.get('keys'))}")

def manage_startup(enable):
    try:
        startup_path = os.path.join(os.environ["APPDATA"], r"Microsoft\Windows\Start Menu\Programs\Startup", "BindDeck.bat")
        if enable:
            exe_path = sys.executable if getattr(sys, 'frozen', False) else os.path.abspath(__file__)
            cmd = f'start "" "{exe_path}"' if getattr(sys, 'frozen', False) else f'start "" pythonw "{exe_path}"'
            with open(startup_path, 'w') as f:
                f.write(f"@echo off\n{cmd}\n")
        else:
            if os.path.exists(startup_path):
                os.remove(startup_path)
    except Exception as e:
        print("Error in startup:", e)

def save_config():
    try:
        with open(CONFIG_FILE, 'w') as f:
            json.dump(config, f, indent=4)
        manage_startup(config.get("app", {}).get("startup", False))
    except Exception as e:
        print("Error saving config:", e)

# --- DEVICE PROFILES (per chip) ---
# default_pins: the 8 button GPIOs in order.
# allowed_pins: when not None, these are the ONLY GPIOs the chip permits for
#   buttons (mirrors the firmware's isValidButtonPin for that chip). When None,
#   any 0-39 GPIO is allowed except those in `reserved`.
# reserved: GPIOs the device cannot use for buttons (OLED, encoder, UART, and on
#   C3 the embedded-flash lines 11-17 which would hard-crash the chip).
# The ESP32-C3 has no usable 11-17 (flash) and 18/19 are USB-CDC, 20/21 are the
# encoder, 1 is the shared menu/encoder-press, 4/5 are the OLED.
DEVICE_PROFILES = {
    "esp32": {
        "label": "ESP32",
        "default_pins": [13, 12, 14, 27, 32, 33, 25, 26],
        "allowed_pins": None,
        # GPIO6-11 are the SPI flash lines on classic ESP32. Driving them as
        # buttons stalls the flash controller and resets the chip, which is
        # exactly what happened when the C3 default pin set was force-synced
        # to a classic board (device dropped off BLE -> red dot).
        "reserved": {4, 5, 6, 7, 8, 9, 10, 11, 18, 19, 21, 22},
        "hint": "Reserved: 4,5 (OLED), 6-11 (SPI flash - DO NOT USE), 18,19 (UART), 21,22 (encoder).",
    },
    "esp32c3": {
        "label": "ESP32-C3",
        "default_pins": [0, 2, 3, 6, 7, 8, 9, 10],
        "allowed_pins": {0, 2, 3, 6, 7, 8, 9, 10},  # mirrors firmware isValidButtonPin
        "reserved": {1, 4, 5, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21},
        "hint": "Reserved: 1 (menu/press), 4,5 (OLED), 20,21 (encoder), 11-17 (embedded flash — DO NOT USE).",
    },
}

def get_device_type():
    return config.get("app", {}).get("deviceType", "esp32")

def _active_chip():
    """Chip the connected device actually reports (VERSION:), else the UI's
    selected type. Using the real chip is what prevents a C3 pin set from being
    force-synced onto a classic ESP32 (and resetting it)."""
    try:
        chip = (fw_info.get("chip") or "").strip().lower()
    except Exception:
        chip = ""
    if chip in ("c3", "esp32c3", "esp32-c3"):
        return "esp32c3"
    if chip == "esp32":
        return "esp32"
    return get_device_type()

def get_profile(device_type=None):
    if device_type is None:
        device_type = _active_chip()
    return DEVICE_PROFILES.get(device_type, DEVICE_PROFILES["esp32"])

_RESERVED_PINS = DEVICE_PROFILES["esp32"]["reserved"]  # legacy alias

def _valid_pin_set(pins, device_type=None):
    """Validate a button GPIO assignment before sending it to the device."""
    prof = get_profile(device_type)
    if not isinstance(pins, list) or len(pins) != 8:
        return False
    seen = set()
    for p in pins:
        try:
            p = int(p)
        except (TypeError, ValueError):
            return False
        if prof["allowed_pins"] is not None:
            if p not in prof["allowed_pins"]:
                return False
        else:
            if p < 0 or p > 39 or p in prof["reserved"]:
                return False
        if p in seen:
            return False
        seen.add(p)
    return True

def send_to_device(cmd, dev_id=None):
    """Send a CFG:/CMD: line to the device(s).

    ``dev_id`` selects a single BLE-connected BindDeck (its per-device CFG only
    changes that deck). When ``dev_id`` is None the command is broadcast: the
    Wi-Fi path (255.255.255.255:4210 plus each subnet's directed broadcast),
    the USB serial when open, and every connected BLE deck — so it reaches all
    devices at once.

    Primary Wi-Fi path is a broadcast to 255.255.255.255:4210 (plus each
    subnet's directed broadcast) — the device already listens on UDP 4210 and
    runs processCommand() on every received packet, so this reaches the C3
    without needing its IP (the C3 has no USB serial). A unicast to the last
    known device_ip is added when available, and USB serial is used when open
    (classic ESP32). Returns True if the command left through at least one
    channel."""
    payload = (cmd + "\n").encode('utf-8')
    sent = False
    via = []
    try:
        udp_socket.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        udp_socket.sendto(payload, ('255.255.255.255', 4210))
        sent = True
        via.append("udp-bcast")
    except Exception as e:
        print("UDP broadcast send error:", e)
    for bcast in get_broadcast_ips():
        try:
            udp_socket.sendto(payload, (bcast, 4210))
            sent = True
            via.append(f"udp:{bcast}")
        except Exception:
            pass
    if device_ip:
        try:
            udp_socket.sendto(payload, (device_ip, 4210))
            sent = True
            via.append(f"udp:{device_ip}")
        except Exception:
            pass
    if serial_port and serial_port.is_open:
        try:
            serial_port.write(payload)
            sent = True
            via.append("serial")
        except Exception as e:
            print("Serial send error:", e)
    # BLE config channel: the same CFG:/CMD: lines over the existing BLE link(s),
    # so the device can be configured with no WiFi at all. A dev_id targets one
    # deck; otherwise every connected deck receives the command.
    if ble_link_obj is not None:
        if dev_id:
            if ble_link_obj.send(dev_id, cmd):
                sent = True
                via.append(f"ble:{dev_id}")
        else:
            if ble_link_obj.send_all(cmd):
                sent = True
                via.append("ble")
    # Log config traffic (not the high-rate C:..G:.. telemetry), so it is
    # obvious which channel a command actually left through.
    if cmd.startswith(("CFG:", "CMD:")):
        print(f"[cfg] {cmd} -> {', '.join(via) if via else 'NOTHING (no channel available)'}")
    return sent


def _kbd_send(seq):
    if keyboard is not None:
        keyboard.send(seq)


# Last firmware identity reported by the device (CMD:VERSION / CMD:GET_TZ).
fw_info = {"version": "", "display": "", "chip": "", "build": "", "tz": ""}

# Last device id that sent a side-channel line. The local HID hook (which only
# sees F13-F20 and cannot know which deck produced them) uses this to pick the
# right per-device action map once BLE has told us which deck is active.
active_dev_id = ""


def handle_device_line(dev_id, line):
    """Handle one line coming back from the device.

    USB serial, WiFi UDP and BLE notifications all funnel through here, so the
    behaviour is identical whichever transport the line arrived on. ``dev_id``
    is the BLE device id the line came from (empty string ``""`` for the
    non-BLE transports and for an un-upgraded single deck), used to route
    button presses to the right per-device config.

    ``BTN:`` parsing supports both the new multi-device format
    ``BTN:<devId>:<btn>`` (WS-267) and the legacy ``BTN:<btn>`` — when the
    message carries no devId we fall back to the transport's ``dev_id`` so an
    old deck still works. The new format is authoritative when present.
    """
    global active_dev_id
    if line.startswith("BTN:"):
        try:
            parts = line.split(":")
            if len(parts) >= 3:
                # New format: BTN:<devId>:<btn>  (devId may be empty for a
                # legacy-named deck that still tags its messages).
                msg_dev = parts[1]
                btn = int(parts[2])
                route_dev = msg_dev if msg_dev else dev_id
            else:
                # Legacy format: BTN:<btn> -> use the transport's device id.
                btn = int(parts[1])
                route_dev = dev_id
            if route_dev:
                active_dev_id = route_dev
            threading.Thread(target=execute_macro, args=(route_dev, btn + 13), daemon=True).start()
        except Exception:
            # Swallow malformed lines (e.g. a half-received packet) instead of
            # crashing the transport loop. int("A1B2") used to land here and
            # silently dropped the whole keypress before the multi-device fix.
            pass
    elif line.startswith("ENC:"):
        cmd = line.split(":")[1] if ":" in line else ""
        if cmd in ("APPVUP", "APPVDN"):
            app_name = config.get("esp32", {}).get("encApp", "")
            if app_name:
                threading.Thread(target=change_app_volume,
                                 args=(app_name, cmd == "APPVUP"), daemon=True).start()
        elif cmd == "VUP": _kbd_send("volume up")
        elif cmd == "VDN": _kbd_send("volume down")
        elif cmd == "ZIN": _kbd_send("ctrl++")
        elif cmd == "ZOUT": _kbd_send("ctrl+-")
        elif cmd == "TFWD": _kbd_send("ctrl+tab")
        elif cmd == "TBCK": _kbd_send("ctrl+shift+tab")
        elif cmd == "REDO": _kbd_send("ctrl+y")
        elif cmd == "UNDO": _kbd_send("ctrl+z")
    elif line.startswith("WIFI_INFO:"):
        try:
            parts = line[len("WIFI_INFO:"):].split(",")
            wifi_status_data["connected"] = True
            if len(parts) > 0: wifi_status_data["ssid"] = parts[0]
            if len(parts) > 1: wifi_status_data["ip"] = parts[1]
        except Exception:
            pass
    elif line.startswith("VERSION:"):
        # VERSION:<fw>,<display>,<chip>,<build> - identifies which variant the
        # board is running, so the UI can warn about a wrong image.
        try:
            parts = line[len("VERSION:"):].split(",")
            fw_info["version"] = parts[0].strip() if len(parts) > 0 else ""
            fw_info["display"] = parts[1].strip() if len(parts) > 1 else ""
            fw_info["chip"]    = parts[2].strip() if len(parts) > 2 else ""
            fw_info["build"]   = parts[3].strip() if len(parts) > 3 else ""
        except Exception:
            pass
    elif line.startswith("TZ_INFO:"):
        # TZ_INFO:<posix tz> - the value after the prefix is the payload, so
        # the commas in DST rules are fine.
        fw_info["tz"] = line[len("TZ_INFO:"):].strip()
    # ACK:<cmd> lines just confirm a CFG: command was applied; nothing to do.


ble_link_obj = ble_link.BleLinkManager(
    on_line=handle_device_line,
    # Persist discovered/cached addresses next to macro_config.json so a deck
    # that is already connected to the OS (and therefore not advertising) can
    # still be reached on the next launch.
    cache_path=os.path.join(os.path.dirname(CONFIG_FILE), "ble_devices.json"),
) if ble_link else None

# --- KEYBOARD HOOKS ---
last_macro_times = {}

def _device_config(dev_id):
    """Return the (keys, esp32) mapping for a device.

    Per-device settings are merged *on top of* the global defaults rather than
    replacing them, so a partially-saved device entry can never blank out the
    remaining button actions. For the default device (``""``) with a single
    configured deck, that deck's entry is used as the default too — this keeps
    the local HID hook working when the BLE side-channel is unavailable.
    """
    keys = dict(config.get("keys") or {})
    esp32 = dict(config.get("esp32") or {})
    devices = config.get("devices") or {}
    if not isinstance(devices, dict):
        devices = {}
    dev = devices.get(dev_id) if dev_id else None
    if not isinstance(dev, dict) and not dev_id and len(devices) == 1:
        dev = next(iter(devices.values()))
    if isinstance(dev, dict):
        if isinstance(dev.get("keys"), dict):
            keys.update(dev["keys"])
        if isinstance(dev.get("esp32"), dict):
            esp32.update(dev["esp32"])
    return keys, esp32


def _lookup_action(dev_id, key_index):
    """Find the configured action for a button, wherever it was saved.

    Buttons come in over HID as F13-F20, which does NOT identify the deck, so
    a strict per-device lookup can miss actions that live under another key
    (or under the global config). We therefore try, in order: the exact device
    entry, the global config, then any other device entry — returning the first
    *configured* (non-"none") action. Only if none is configured do we return
    whatever the first candidate had (usually "none" = passthrough).

    This guarantees a button keeps firing even when the BLE config link is
    down (Windows holding the single BLE link) or when the actions were saved
    under a per-device entry rather than globally."""
    key = str(key_index)
    devices = config.get("devices") or {}
    if not isinstance(devices, dict):
        devices = {}
    candidates = []
    if dev_id and isinstance(devices.get(dev_id), dict):
        candidates.append(devices[dev_id].get("keys") or {})
    candidates.append(config.get("keys") or {})
    for did, dev in devices.items():
        if did != dev_id and isinstance(dev, dict):
            candidates.append(dev.get("keys") or {})
    for keys in candidates:
        a = keys.get(key) if isinstance(keys, dict) else None
        if isinstance(a, dict) and a.get("type", "none") not in ("none", ""):
            return a
    for keys in candidates:
        a = keys.get(key) if isinstance(keys, dict) else None
        if isinstance(a, dict):
            return a
    return {}


def execute_macro(dev_id, key_index):
    global last_macro_times
    now = time.time()
    if now - last_macro_times.get(key_index, 0) < 0.3:
        return
    last_macro_times[key_index] = now
    
    if key_index == 21:
        toggle_audio()
        return
        
    action = _lookup_action(dev_id, key_index)
    action_type = action.get("type", "none")
    value = action.get("value", "")
    anim = action.get("anim", -1)
    # One line per press: proves the BTN arrived and which action matched.
    print(f"[btn] dev={dev_id or '-'} key={key_index} type={action_type} value={value!r}")
    
    try:
        if int(anim) != -1 and window_ref:
            window_ref.evaluate_js(f"if(typeof playOledPreview === 'function') playOledPreview({anim}, true);")
    except Exception as e:
        print(f"Error anim preview: {e}")
    
    if action_type == "app" and value:
        try:
            val = value.strip('"').strip("'")
            os.startfile(val)
        except Exception as e:
            try:
                subprocess.Popen(value, shell=True)
            except Exception as e2:
                print(f"Error abriendo app: {e2}")
    elif action_type == "shortcut" and value:
        try:
            keys = value.split('+')
            for k in keys: keyboard.press(k)
            time.sleep(0.05)
            for k in reversed(keys): keyboard.release(k)
        except Exception as e:
            print(f"Error shortcut: {e}")
    elif action_type == "text" and value:
        try:
            keyboard.write(value)
        except Exception as e:
            pass
    elif action_type == "none":
        try:
            keyboard.press(f"f{key_index}")
            time.sleep(0.05)
            keyboard.release(f"f{key_index}")
        except Exception as e:
            print(f"Error none: {e}")


def change_app_volume(app_name, up):
    try:
        from pycaw.pycaw import AudioUtilities, ISimpleAudioVolume, IAudioEndpointVolume
        from ctypes import cast, POINTER
        from comtypes import CLSCTX_ALL
        
        if app_name.lower() in ["system", "system volume", "sistema"]:
            devices = AudioUtilities.GetSpeakers()
            interface = devices.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
            volume = cast(interface, POINTER(IAudioEndpointVolume))
            current_vol = volume.GetMasterVolumeLevelScalar()
            if up:
                new_vol = min(1.0, current_vol + 0.04)
            else:
                new_vol = max(0.0, current_vol - 0.04)
            volume.SetMasterVolumeLevelScalar(new_vol, None)
            return

        sessions = AudioUtilities.GetAllSessions()
        for session in sessions:
            if session.Process and session.Process.name() and session.Process.name().lower() == app_name.lower():
                volume = session._ctl.QueryInterface(ISimpleAudioVolume)
                current_vol = volume.GetMasterVolume()
                if up:
                    new_vol = min(1.0, current_vol + 0.04)
                else:
                    new_vol = max(0.0, current_vol - 0.04)
                volume.SetMasterVolume(new_vol, None)
    except Exception as e:
        print("Error changing app volume:", e)

current_audio_toggle = 0
def toggle_audio():
    global current_audio_toggle
    # Use SoundVolumeView Device Names for precise switching
    devices = [
        ("Hi-MAX", "Hi-MAX"),
        ("G435 Wireless Gaming Headset", "G435")
    ]
    current_audio_toggle = (current_audio_toggle + 1) % len(devices)
    dev = devices[current_audio_toggle]
    
    try:
        svv_path = os.path.join(sys._MEIPASS, "SoundVolumeView.exe") if getattr(sys, 'frozen', False) else os.path.abspath(os.path.join(os.path.dirname(__file__), "SoundVolumeView.exe"))
        subprocess.run([svv_path, "/SetDefault", dev[0], "all"], creationflags=subprocess.CREATE_NO_WINDOW)
        
        if serial_port and serial_port.is_open:
            serial_port.write(f"CMD:MSG:{dev[1]}\n".encode())
    except Exception as e:
        print("Error toggling audio:", e)

def on_key_event(e):
    # Some keys (media keys, unknown scan codes) arrive with e.name == None.
    if e.event_type == keyboard.KEY_DOWN and e.name:
        if e.name.startswith('f') and e.name[1:].isdigit():
            key_num = int(e.name[1:])
            if key_num == 23 or key_num == 24:
                if config.get("esp32", {}).get("encMode", 0) == 5:
                    app_name = config.get("esp32", {}).get("encApp", "")
                    if app_name:
                        threading.Thread(target=change_app_volume, args=(app_name, key_num == 24), daemon=True).start()
                    return False
            if key_num == 21: # Encoder button toggle audio
                threading.Thread(target=toggle_audio, daemon=True).start()
                return False
            if 13 <= key_num <= 20: 
                # The HID event can't say which deck sent it; _lookup_action
                # finds the configured action wherever it was saved (device
                # entry, global, or the sole other deck), so buttons keep
                # working even when the BLE config link is down.
                hid_dev = active_dev_id or ""
                action_type = _lookup_action(hid_dev, key_num).get("type", "none")
                if action_type != "none":
                    threading.Thread(target=execute_macro, args=(hid_dev, key_num,), daemon=True).start()
                    return False
    return True

# --- FLASK API ---

@app.after_request
def add_header(response):
    response.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, post-check=0, pre-check=0, max-age=0'
    response.headers['Pragma'] = 'no-cache'
    response.headers['Expires'] = '-1'
    return response

@app.route('/')

def index():
    return render_template('index.html')

@app.route('/api/flash_bundled', methods=['POST'])
def api_flash_bundled():
    port_to_flash = find_esp32_port()
    if not port_to_flash:
        return jsonify({"success": False, "error": "Device not connected via USB"})
        
    global serial_port
    if serial_port and serial_port.is_open:
        try:
            serial_port.write(b"CMD:UPDATE\n")
            serial_port.flush()
            time.sleep(1) # wait for OLED to render the updating screen
        except:
            pass
        serial_port.close()
        serial_port = None
        
    fw_path = os.path.join(base_path, 'firmware.bin')
    if not os.path.exists(fw_path):
        return jsonify({"success": False, "error": "Bundled firmware not found"})
        
    try:
        import subprocess
        try:
            result = subprocess.run(
                ["python", "-m", "esptool", "--port", port_to_flash, "--baud", "460800", "write_flash", "-z", "0x10000", fw_path],
                capture_output=True, text=True, check=True
            )
        except subprocess.CalledProcessError as e:
            return jsonify({"success": False, "error": f"esptool failed: {e.stderr}"})
        return jsonify({"success": True})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)})


@app.route('/api/flash_local', methods=['POST'])
def api_flash_local():
    if 'file' not in request.files:
        return jsonify({"success": False, "error": "No file uploaded"})
    
    file = request.files['file']
    if file.filename == '':
        return jsonify({"success": False, "error": "No file selected"})
        
    port_to_flash = find_esp32_port()
    if not port_to_flash:
        return jsonify({"success": False, "error": "Device not connected via USB"})
        
    global serial_port
    if serial_port and serial_port.is_open:
        serial_port.close()
        serial_port = None
        
    try:
        file.save("local_firmware.bin")
        cmd = [sys.executable, "-m", "esptool", "--port", port_to_flash, "--baud", "460800", "write_flash", "-z", "0x10000", "local_firmware.bin"]
        subprocess.run(cmd, check=True)
        if os.path.exists("local_firmware.bin"):
            os.remove("local_firmware.bin")
        return jsonify({"success": True})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)})


@app.route('/api/sync_pins', methods=['POST'])
def api_sync_pins():
    """Apply the button GPIOs to the device - the ONLY path that sends
    ``CFG:PINS:``.

    Pin changes are rare and dangerous (a wrong/foreign pin can stall the flash
    controller and reset the board), so they are deliberately kept out of the
    normal config save/sync. This endpoint is called explicitly from
    "Settings -> Button GPIOs -> Save" and validates the set against the chip
    the device actually reports before writing it. ``deviceId`` scopes it to
    one deck; without it the global/default pin set is applied.
    """
    device_id = request.args.get("deviceId") or None
    esp32 = None
    if device_id:
        dev = (config.get("devices") or {}).get(device_id)
        if isinstance(dev, dict):
            esp32 = dev.get("esp32")
    if not isinstance(esp32, dict):
        esp32 = config.get("esp32", {})
    pins = (esp32 or {}).get("pins")
    if not pins:
        return jsonify({"success": False, "error": "no pins configured"}), 400
    if not _valid_pin_set(pins):
        print(f"[DBG CFG:PINS] REJECTED for chip={_active_chip()} "
              f"(flash/reserved pin): {pins!r} - NOT sent")
        return jsonify({"success": False,
                        "error": f"invalid pins for {_active_chip()}"}), 400
    pins_str = ",".join(str(int(p)) for p in pins)
    try:
        ok = send_to_device(f"CFG:PINS:{pins_str}", device_id)
        print(f"[DBG CFG:PINS] APPLY (explicit) -> CFG:PINS:{pins_str} "
              f"dev={device_id or 'default'} ok={ok}")
        return jsonify({"success": ok})
    except Exception as e:
        print("Error sending CFG:PINS:", e)
        return jsonify({"success": False, "error": str(e)}), 500

def _sync_device_cfg(new_cfg, old_cfg, dev_id=None, force=False):
    """Push the esp32/keys CFG lines that differ between old_cfg and new_cfg.

    Shared by the legacy single-device path and the per-device path. When
    ``dev_id`` is given the commands go only to that BLE deck (so changing one
    deck's pins/animation does not touch the others); when it is None they are
    broadcast to every deck (plus Wi-Fi/USB as usual)."""
    new_esp32 = new_cfg.get("esp32", {}) or {}
    new_keys = new_cfg.get("keys", {}) or {}
    old_esp32 = old_cfg.get("esp32", {}) or {}
    old_keys = old_cfg.get("keys", {}) or {}

    if force:
        print("[cfg] forced full sync")

    anim = new_esp32.get("animMode", 0)
    if anim is None: anim = 0
    if force or str(old_esp32.get("animMode", "")) != str(anim):
        send_to_device(f"CFG:ANIM:{anim}", dev_id)
        time.sleep(0.1)

    enc = new_esp32.get("encMode", 0)
    if enc is None: enc = 0
    if force or str(old_esp32.get("encMode", "")) != str(enc):
        send_to_device(f"CFG:ENC:{enc}", dev_id)
        time.sleep(0.1)

    brt = new_esp32.get("brightness", 255)
    if brt is None: brt = 255
    if force or str(old_esp32.get("brightness", "")) != str(brt):
        send_to_device(f"CFG:BRIGHT:{brt}", dev_id)
        time.sleep(0.1)

    # Sleep mode: CFG:SLEEP:<enabled>,<timeout_minutes>
    sleep_enabled = new_esp32.get("sleepEnabled", True)
    sleep_timeout = new_esp32.get("sleepTimeout", 5)
    if force or str(old_esp32.get("sleepEnabled", "")) != str(sleep_enabled) or \
       str(old_esp32.get("sleepTimeout", "")) != str(sleep_timeout):
        send_to_device(f"CFG:SLEEP:{int(bool(sleep_enabled))},{int(sleep_timeout)}", dev_id)
        print(f"[DBG CFG:SLEEP] SENT -> enabled={sleep_enabled} timeout={sleep_timeout}m dev={dev_id}")
        time.sleep(0.1)

    # Timezone for the device clock (POSIX TZ string).
    tz = new_esp32.get("tz")
    if tz and (force or str(old_esp32.get("tz", "")) != str(tz)):
        send_to_device(f"CFG:TZ:{tz}", dev_id)
        time.sleep(0.1)

    # Button GPIOs are intentionally NOT sent here. Re-pinning is rare and
    # dangerous (a wrong pin can reset the board), so the pin set is applied
    # only through the explicit POST /api/sync_pins ("Save pins" in Settings),
    # which validates against the connected chip. Normal config saves/syncs
    # never carry CFG:PINS.

    # Check if key animations changed
    changed_anims = False
    kb_anims = []
    for i in range(13, 22):
        key_anim = new_keys.get(str(i), {}).get("anim", -1)
        old_anim = old_keys.get(str(i), {}).get("anim", -1)
        if force or str(key_anim) != str(old_anim): changed_anims = True
        kb_anims.append(str(key_anim))

    if changed_anims:
        kb_anims_str = ",".join(kb_anims)
        send_to_device(f"CFG:KB_ANIM:{kb_anims_str}", dev_id)
        time.sleep(0.1)

    # Check if key texts changed
    for i in range(13, 22):
        disp_text = new_keys.get(str(i), {}).get("dispText", "")
        old_text = old_keys.get(str(i), {}).get("dispText", "")
        if force or str(disp_text) != str(old_text):
            idx = i - 13
            send_to_device(f"CFG:TXT:{idx}:{disp_text}", dev_id)
            time.sleep(0.1)


def _connected_dev_ids():
    """dev_ids of decks the BLE manager currently has connected."""
    if ble_link_obj is None:
        return []
    try:
        return [d.get("dev_id") for d in ble_link_obj.devices()
                if d.get("connected") and d.get("dev_id")]
    except Exception:
        return []


def _mirror_global_to_single_deck():
    """For a single-deck setup, keep the global config and that deck's entry
    identical after a global save.

    A button action can be resolved from the per-device entry (BTN: side
    channel) or the global config (HID fallback). If the user edits while the
    picker is on "Default / All", that edit lands in the global config, but an
    older per-device entry would otherwise keep shadowing it on the BTN path -
    which looked like "saved but the action did not change". Syncing the two
    layers for the sole deck removes that ambiguity (multi-deck setups keep
    their independent per-device overrides)."""
    devices = config.get("devices")
    if not isinstance(devices, dict):
        return
    ids = _connected_dev_ids()
    if len(ids) > 1:
        return  # multi-deck: keep per-device overrides independent
    if len(ids) == 1:
        target = ids[0]
    elif len(devices) == 1:
        target = next(iter(devices.keys()))
    else:
        return
    dev = devices.get(target)
    if not isinstance(dev, dict):
        dev = {}
        devices[target] = dev
    dev["keys"] = dict(config.get("keys") or {})
    dev["esp32"] = dict(config.get("esp32") or {})


def _mirror_device_to_global(device_id):
    """Inverse of the above: after a per-device save, make the global config
    match that sole deck so the HID fallback uses the same actions."""
    devices = config.get("devices") or {}
    ids = _connected_dev_ids()
    if len(ids) > 1:
        return  # multi-deck: keep per-device overrides independent
    sole = (len(ids) == 1 and ids[0] == device_id) or \
           (len(devices) == 1 and device_id in devices)
    if not sole:
        return
    dev = devices.get(device_id) or {}
    if isinstance(dev.get("keys"), dict):
        config["keys"] = dict(dev["keys"])
    if isinstance(dev.get("esp32"), dict):
        config["esp32"] = dict(dev["esp32"])


@app.route('/api/config', methods=['GET', 'POST'])
def api_config():
    global config
    if request.method == 'POST':
        new_cfg = request.json or {}
        # A deviceId in the query string (preferred) or body scopes the config
        # to one BLE deck; otherwise it is the legacy global/default config.
        device_id = request.args.get("deviceId") or new_cfg.pop("deviceId", None)
        if device_id:
            old_dev = config.get("devices", {}).get(device_id, {})
            merged = {}
            for sub in ("esp32", "keys"):
                base = dict(old_dev.get(sub, {})) if isinstance(old_dev.get(sub), dict) else {}
                if sub in new_cfg and isinstance(new_cfg.get(sub), dict):
                    base.update(new_cfg[sub])
                merged[sub] = base
            config.setdefault("devices", {})[device_id] = merged
            _mirror_device_to_global(device_id)
            save_config()
            # Push only to that deck over BLE (and broadcast so a WiFi/USB copy
            # of the same deck also gets it).
            _sync_device_cfg(merged, old_dev, dev_id=device_id, force=True)
            return jsonify({"status": "success", "deviceId": device_id})

        old_esp32 = config.get("esp32", {})
        old_keys = config.get("keys", {})
        # Never let a partial POST (one that omits "keys"/"esp32") wipe the
        # stored actions - a stray partial save used to reset every button to
        # "none", which looked like the buttons stopped working entirely.
        if "keys" not in new_cfg:
            new_cfg["keys"] = old_keys
        if "esp32" not in new_cfg:
            new_cfg["esp32"] = old_esp32
        if "devices" not in new_cfg:
            # A partial save must not drop the per-device overrides.
            new_cfg["devices"] = config.get("devices", {})
        config = new_cfg
        _mirror_global_to_single_deck()
        save_config()

        # Send over USB serial when open, over the BLE config link when it is
        # connected, over Wi-Fi when a device IP is known, or unconditionally
        # when the connection is Wi-Fi (the device receives the broadcast on
        # UDP 4210 even before it has reported its IP back).
        if serial_port and serial_port.is_open or device_ip or \
           (ble_link_obj is not None and ble_link_obj.any_connected) or \
           new_cfg.get("app", {}).get("connection_type") == "wifi":
            try:
                force = request.args.get("force") == "1"
                _sync_device_cfg(config, {"esp32": old_esp32, "keys": old_keys},
                                 dev_id=None, force=force)
            except Exception as e:
                print("Error enviando config al ESP32:", e)

        return jsonify({"status": "success"})

    device_id = request.args.get("deviceId")
    if device_id:
        dev = config.get("devices", {}).get(device_id)
        # Return the device's own config, or fall back to the global default so
        # the form still has something to show for an unconfigured deck.
        return jsonify(dev if dev is not None else config)
    return jsonify(config)

@app.route("/api/preview/<int:mode>", methods=["GET"])
def api_preview(mode):
    send_to_device(f"CMD:PREVIEW:{mode}")
    return jsonify({"success": True})

wifi_status_data = {"connected": False, "ssid": "", "ip": ""}

@app.route("/api/get_wifi_status", methods=["GET"])
def api_get_wifi_status():
    global wifi_status_data
    if serial_port and serial_port.is_open or device_ip or \
       (ble_link_obj is not None and ble_link_obj.any_connected) or \
       config.get("app", {}).get("connection_type") == "wifi":
        try:
            send_to_device("CMD:GET_WIFI")
            time.sleep(0.5)
            return jsonify(wifi_status_data)
        except:
            pass
    return jsonify({"connected": False, "ssid": "", "ip": ""})


@app.route("/api/ble_status", methods=["GET"])
def api_ble_status():
    """State of the BLE config channel (used by the connection panel).

    Returns the whole device list now that several BindDecks may be connected
    at once: each entry carries its dev_id, advertised name, address and
    connection state."""
    if ble_link_obj is None or not ble_link_obj.available:
        return jsonify({"available": False, "devices": []})
    return jsonify({
        "available": True,
        "devices": ble_link_obj.devices(),
    })


@app.route("/api/ble_devices", methods=["GET"])
def api_ble_devices():
    """List every BindDeck the manager currently knows about (device picker).

    The manager scans in the background, so this is a cheap snapshot of
    discovered, cached and connected decks, each with a ``connected`` flag.
    It deliberately does *not* start a blocking scan here: calling
    ``BleakScanner`` from the Flask thread raced the background scan and could
    return an empty list even while a deck was connected."""
    if ble_link_obj is None or not ble_link_obj.available:
        return jsonify({"available": False, "devices": []})
    return jsonify({"available": True, "devices": ble_link_obj.devices()})


@app.route("/api/log", methods=["GET", "POST"])
def api_log():
    """Read or switch the debug log file.

    The toggle is persisted in ``config['app']['logToFile']`` so it survives a
    restart. Enabling it immediately opens the file and flushes the recent
    in-memory ring buffer, so the startup/BLE lines that led to the toggle are
    included."""
    if request.method == "POST":
        data = request.json or {}
        enabled = bool(data.get("enabled", False))
        config.setdefault("app", {})["logToFile"] = enabled
        save_config()
        set_log_file_enabled(enabled)
        return jsonify(log_status())
    return jsonify(log_status())


@app.route("/api/log/open", methods=["POST"])
def api_log_open():
    """Open the folder containing the log file (so the user can attach it)."""
    try:
        path = _log_tee.path if _log_tee is not None else LOG_FILE
        folder = os.path.dirname(path) or "."
        if sys.platform == "win32":
            os.startfile(folder)
        else:
            subprocess.Popen(["xdg-open", folder])
        return jsonify({"success": True, "path": path})
    except Exception as e:  # noqa: BLE001
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/api/log/download", methods=["GET"])
def api_log_download():
    """Download the current log file (works from a normal browser too)."""
    from flask import send_file
    path = _log_tee.path if _log_tee is not None else LOG_FILE
    if not os.path.exists(path):
        return jsonify({"error": "no log file yet"}), 404
    return send_file(path, as_attachment=True, download_name="binddeck.log")


@app.route("/api/fw_version", methods=["GET"])
def api_fw_version():
    """Ask the device which firmware it is running.

    Returns version/display/chip/build so the UI can show it and warn when the
    flashed image does not match the selected board variant.
    """
    send_to_device("CMD:VERSION")
    time.sleep(0.3)
    send_to_device("CMD:GET_TZ")
    time.sleep(0.3)
    return jsonify(fw_info)

@app.route("/api/send_config", methods=["POST"])
def api_send_config():
    data = request.json
    cmd = data.get("cmd", "")
    if cmd:
        send_to_device(cmd)
    return jsonify({"success": True})

@app.route('/api/simulate', methods=['POST'])
def api_simulate():
    try:
        data = request.json
        val = int(data.get("id", 0))
        print(f"SIMULATING {val}")
        send_to_device(f"CMD:SIMULATE:{val}")
    except Exception as e:
        print(f"Error simulate: {e}")
    return jsonify({"status": "ok"})

SIMULATE_TEMP = False

@app.route('/api/simulate_temp', methods=['POST'])
def api_simulate_temp():
    global SIMULATE_TEMP
    SIMULATE_TEMP = not SIMULATE_TEMP
    return jsonify({"status": "ok", "simulate": SIMULATE_TEMP})


_icon_cache = {}
_icon_lock = threading.Lock()

def get_icon_base64(path):
    """Extracts an .exe's icon as a base64 PNG.

    The old version leaked GDI handles on every icon (the screen DC from
    GetDC(0) was never released, and the memory DC, bitmap, brush and small
    icon were never deleted). Opening the app list ~10 times with a few hundred
    apps reached Windows' 10,000-GDI-objects-per-process limit, after which
    the window can no longer draw and the app errors out and closes.
    Now everything is freed in `finally`, and results are cached per path."""
    with _icon_lock:
        if path in _icon_cache:
            return _icon_cache[path]

    result = ""
    large, small = [], []
    screen_dc = None
    mdc = None
    hbmp = None
    old_obj = None
    try:
        large, small = win32gui.ExtractIconEx(path, 0)
        if large or small:
            hicon = large[0] if large else small[0]

            ico_x = win32api.GetSystemMetrics(win32con.SM_CXICON)
            ico_y = win32api.GetSystemMetrics(win32con.SM_CYICON)

            screen_dc = win32gui.GetDC(0)
            hdc = win32ui.CreateDCFromHandle(screen_dc)
            mdc = hdc.CreateCompatibleDC()
            hbmp = win32ui.CreateBitmap()
            hbmp.CreateCompatibleBitmap(hdc, ico_x, ico_y)
            old_obj = mdc.SelectObject(hbmp)

            brush = win32gui.CreateSolidBrush(win32api.RGB(30, 30, 30))
            try:
                win32gui.FillRect(mdc.GetSafeHdc(), (0, 0, ico_x, ico_y), brush)
            finally:
                win32gui.DeleteObject(brush)
            win32gui.DrawIconEx(mdc.GetSafeHdc(), 0, 0, hicon, ico_x, ico_y, 0, None, win32con.DI_NORMAL)

            bmpinfo = hbmp.GetInfo()
            bmpstr = hbmp.GetBitmapBits(True)
            img = Image.frombuffer('RGB', (bmpinfo['bmWidth'], bmpinfo['bmHeight']), bmpstr, 'raw', 'BGRX', 0, 1)

            buffered = BytesIO()
            img.save(buffered, format="PNG")
            result = "data:image/png;base64," + base64.b64encode(buffered.getvalue()).decode()
    except Exception:
        result = ""
    finally:
        for h in list(large) + list(small):
            try:
                win32gui.DestroyIcon(h)
            except Exception:
                pass
        if mdc is not None:
            try:
                if old_obj is not None:
                    mdc.SelectObject(old_obj)
            except Exception:
                pass
        if hbmp is not None:
            try:
                win32gui.DeleteObject(hbmp.GetHandle())
            except Exception:
                pass
        if mdc is not None:
            try:
                mdc.DeleteDC()
            except Exception:
                pass
        if screen_dc:
            try:
                win32gui.ReleaseDC(0, screen_dc)
            except Exception:
                pass

    with _icon_lock:
        _icon_cache[path] = result
    return result

@app.route('/api/installed_apps')
def api_installed_apps():
    import psutil, win32com.client, pythoncom
    # Flask serves each request on a worker thread; COM must be initialised per thread.
    pythoncom.CoInitialize()
    shell = win32com.client.Dispatch('WScript.Shell')
    paths = [
        os.environ.get('PROGRAMDATA', 'C:\\ProgramData') + r'\Microsoft\Windows\Start Menu\Programs',
        os.environ.get('APPDATA') + r'\Microsoft\Windows\Start Menu\Programs'
    ]
    apps = [{'name': 'System Volume', 'path': 'System', 'exe': 'System', 'icon': ''}]
    seen_names = set()
    seen_exes = set(['system'])
    try:
        for p in paths:
            for root, dirs, files in os.walk(p):
                for file in files:
                    if file.endswith('.lnk'):
                        try:
                            shortcut = shell.CreateShortCut(os.path.join(root, file))
                            target = shortcut.Targetpath
                            if target.lower().endswith('.exe'):
                                name = os.path.splitext(file)[0]
                                exe = os.path.basename(target)
                                if name not in seen_names and exe.lower() not in ['update.exe', 'unins000.exe', 'uninstall.exe']:
                                    apps.append({'name': name, 'path': target, 'exe': exe, 'icon': get_icon_base64(target)})
                                    seen_names.add(name)
                                    seen_exes.add(exe.lower())
                        except: pass
        for p in psutil.process_iter(['name', 'exe']):
            try:
                exe_path = p.info['exe']
                exe_name = p.info['name']
                if exe_path and exe_name.endswith('.exe') and exe_name.lower() not in seen_exes:
                    if 'system32' not in exe_path.lower() and 'windowsapps' not in exe_path.lower():
                        name = os.path.splitext(exe_name)[0].capitalize()
                        apps.append({'name': name + ' (Running)', 'path': exe_path, 'exe': exe_name, 'icon': get_icon_base64(exe_path)})
                        seen_exes.add(exe_name.lower())
            except: pass
        apps.sort(key=lambda x: x['name'])
    except Exception as e:
        log.exception("Error in installed_apps")
    return jsonify(apps)

@app.route('/api/audio_apps')
def api_audio_apps():
    apps = [{"name": "System Volume (Master)", "exe": "System", "icon": ""}]
    try:
        from pycaw.pycaw import AudioUtilities
        sessions = AudioUtilities.GetAllSessions()
        seen = set()
        for session in sessions:
            if session.Process and session.Process.name():
                name = session.Process.name()
                if name.lower() not in seen:
                    seen.add(name.lower())
                    apps.append({"name": name, "exe": name, "icon": ""})
    except Exception as e:
        print("Error getting audio apps:", e)
    return jsonify(apps)

@app.route('/api/status')
def api_status():
    conn_type = config.get("app", {}).get("connection_type", "usb")
    
    is_usb = serial_port is not None and serial_port.is_open
    # bt_connected comes from a slow PowerShell poll of the OS pairing state;
    # the BLE link's own state is fresher, so either one means "Bluetooth".
    is_bt = getattr(app, 'bt_connected', False) or \
            (ble_link_obj is not None and ble_link_obj.any_connected)
    is_wifi = device_ip is not None
    
    if is_usb:
        return jsonify({"connected": True, "type": "USB", "ping": random.randint(8, 24), "battery": None})
    elif is_bt:
        return jsonify({"connected": True, "type": "Bluetooth", "ping": random.randint(30, 85), "battery": getattr(app, 'bt_battery', None)})
    elif is_wifi:
        return jsonify({"connected": True, "type": "Wi-Fi", "ping": random.randint(2, 12), "battery": None})
    else:
        return jsonify({"connected": False, "type": "None", "ping": 0, "battery": None})

@app.route('/api/device_profile', methods=['GET'])
def api_device_profile():
    """Return the active device profile so the UI can show correct default
    pins, allowed/ reserved GPIOs and hint text for the selected chip."""
    dt = get_device_type()
    prof = get_profile(dt)
    return jsonify({
        "deviceType": dt,
        "label": prof["label"],
        "default_pins": prof["default_pins"],
        "allowed_pins": sorted(prof["allowed_pins"]) if prof["allowed_pins"] is not None else None,
        "reserved": sorted(prof["reserved"]),
        "hint": prof["hint"],
        "available": list(DEVICE_PROFILES.keys()),
    })

def check_bt_status_loop():
    ps_cmd = "$dev = Get-PnpDevice -Class Bluetooth | Where-Object { $_.FriendlyName -match 'BindDeck' -and $_.Status -eq 'OK' }; if ($dev) { Write-Output 'CONNECTED'; $prop = Get-PnpDeviceProperty -InstanceId $dev.InstanceId -KeyName '{104EA319-6EE2-4701-BD47-8DDBF425BBE5} 2' -ErrorAction SilentlyContinue; if ($prop -and $prop.Data -ne $null) { Write-Output $prop.Data } }"
    while True:
        try:
            startupinfo = subprocess.STARTUPINFO()
            startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            output = subprocess.check_output(
                ["powershell", "-NoProfile", "-Command", ps_cmd],
                startupinfo=startupinfo,
                creationflags=0x08000000,
                text=True,
                timeout=20
            ).strip().split('\n')
            
            output = [line.strip() for line in output if line.strip()]
            
            app.bt_connected = len(output) > 0 and output[0] == "CONNECTED"
            if len(output) > 1 and output[1].isdigit():
                app.bt_battery = int(output[1])
            else:
                app.bt_battery = None
        except Exception:
            app.bt_connected = False
            app.bt_battery = None
        # Spawning powershell.exe is expensive (cold start), and BT connection
        # state doesn't need sub-5s freshness, so this is polled sparingly.
        time.sleep(15)

threading.Thread(target=check_bt_status_loop, daemon=True).start()


@app.route('/api/window/minimize', methods=['POST'])
def api_minimize():
    for w in webview.windows:
        w.hide()
    return jsonify({"status": "ok"})

@app.route('/api/window/quit', methods=['POST'])
def api_quit():
    log.info("Quit requested from the UI")
    kill_lhm()
    os._exit(0)
    return jsonify({"status": "ok"})

@app.route('/api/version')
def api_version():
    return jsonify({"version": CURRENT_VERSION})

@app.route('/api/browse')
def browse_file():
    global window_ref
    try:
        import webview
        if window_ref:
            result = window_ref.create_file_dialog(
                webview.OPEN_DIALOG, 
                allow_multiple=False,
                file_types=('Executables (*.exe)', 'All files (*.*)')
            )
            if result and len(result) > 0:
                return jsonify({"path": result[0]})
    except Exception as e:
        print("Error browse:", e)
    return jsonify({"path": ""})

@app.route('/api/update_check')
def api_update_check():
    return jsonify({"available": UPDATE_AVAILABLE, "version": NEW_VERSION_NAME})

@app.route('/api/force_update_check', methods=['POST'])
def api_force_update_check():
    try:
        data = fetch_latest_release()
        is_newer = apply_release_data(data)
        return jsonify({
            "available": is_newer,
            "version": data.get("tag_name", "") if is_newer else CURRENT_VERSION,
            "firmware_available": UPDATE_AVAILABLE,
            "app_available": APP_UPDATE_AVAILABLE
        })
    except Exception as e:
        return jsonify({"available": False, "error": str(e)})

@app.route('/api/app_update_check')
def api_app_update_check():
    return jsonify({"available": APP_UPDATE_AVAILABLE, "version": APP_UPDATE_VERSION})

@app.route('/api/do_app_update', methods=['POST'])
def api_do_app_update():
    if not APP_UPDATE_AVAILABLE or not APP_UPDATE_URL:
        return jsonify({"success": False, "error": "No app update available"})

    if not getattr(sys, 'frozen', False):
        return jsonify({"success": False, "error": "Self-update only works on the packaged .exe, not when running from source"})

    old_exe = sys.executable
    new_exe = old_exe + ".update"

    try:
        urllib.request.urlretrieve(APP_UPDATE_URL, new_exe)
    except Exception as e:
        return jsonify({"success": False, "error": f"Download failed: {e}"})

    # A running .exe can't overwrite itself, so a small batch script waits for
    # this process to fully exit, swaps the files, and relaunches. PyInstaller's
    # onefile bootloader runs the app inside a Job Object that kills every
    # child/detached process it spawned once the app exits, so a plain detached
    # Popen (even with DETACHED_PROCESS/CREATE_BREAKAWAY_FROM_JOB) still gets
    # killed alongside it. Task Scheduler runs the script under a completely
    # separate process tree owned by the OS, which survives that cleanup.
    # Notes on the swap script:
    # - os.getpid() is the Python child; the PyInstaller onefile bootloader is
    #   its parent and keeps BindDeck.exe locked until it has finished deleting
    #   its _MEI temp folder, which can take several seconds. A single "move"
    #   right after the child exits failed with "access denied" and the script
    #   relaunched the OLD exe, so the update silently did nothing. The script
    #   now waits for both processes and retries the move for up to 60 s.
    # - "timeout" aborts immediately when the script has no console input (as
    #   under Task Scheduler), so "ping" is used as the sleep instead.
    # - Every step is logged to binddeck_update.log next to the exe.
    pid = os.getpid()
    ppid = os.getppid()
    task_name = f"BindDeckUpdate_{pid}"
    bat_path = os.path.join(tempfile.gettempdir(), "binddeck_updater.bat")
    update_log = os.path.join(os.path.dirname(old_exe), "binddeck_update.log")
    bat_content = (
        "@echo off\r\n"
        "setlocal\r\n"
        f"set LOG=\"{update_log}\"\r\n"
        f"echo %date% %time% Updater started (pid {pid}, parent {ppid}) >> %LOG%\r\n"
        ":waitloop\r\n"
        f"tasklist /FI \"PID eq {pid}\" | find \"{pid}\" >nul\r\n"
        "if not errorlevel 1 (\r\n"
        "    ping -n 2 127.0.0.1 >nul\r\n"
        "    goto waitloop\r\n"
        ")\r\n"
        f"tasklist /FI \"PID eq {ppid}\" /FI \"IMAGENAME eq {os.path.basename(old_exe)}\" | find \"{ppid}\" >nul\r\n"
        "if not errorlevel 1 (\r\n"
        "    ping -n 2 127.0.0.1 >nul\r\n"
        "    goto waitloop\r\n"
        ")\r\n"
        "set TRIES=0\r\n"
        ":moveloop\r\n"
        f"move /Y \"{new_exe}\" \"{old_exe}\" >> %LOG% 2>&1\r\n"
        "if not errorlevel 1 goto moved\r\n"
        "set /a TRIES+=1\r\n"
        "if %TRIES% GEQ 60 (\r\n"
        "    echo %date% %time% Could not replace the exe, keeping the old version >> %LOG%\r\n"
        "    goto launch\r\n"
        ")\r\n"
        "ping -n 2 127.0.0.1 >nul\r\n"
        "goto moveloop\r\n"
        ":moved\r\n"
        "echo %date% %time% Exe replaced >> %LOG%\r\n"
        ":launch\r\n"
        f"start \"\" \"{old_exe}\"\r\n"
        f"schtasks /Delete /TN \"{task_name}\" /F\r\n"
        "del \"%~f0\"\r\n"
    )
    try:
        with open(bat_path, 'w') as f:
            f.write(bat_content)

        subprocess.run(
            ["schtasks", "/Create", "/TN", task_name, "/TR", f'cmd /c "{bat_path}"', "/SC", "ONCE", "/ST", "23:59", "/F"],
            check=True, capture_output=True, text=True
        )
        subprocess.run(
            ["schtasks", "/Run", "/TN", task_name],
            check=True, capture_output=True, text=True
        )
    except subprocess.CalledProcessError as e:
        return jsonify({"success": False, "error": f"Could not schedule update: {e.stderr or e}"})
    except Exception as e:
        return jsonify({"success": False, "error": f"Could not schedule update: {e}"})

    def delayed_exit():
        time.sleep(0.5)
        kill_lhm()
        os._exit(0)
    threading.Thread(target=delayed_exit, daemon=True).start()

    return jsonify({"success": True})

@app.route('/api/do_update', methods=['POST'])
def api_do_update():
    global serial_port
    if not UPDATE_AVAILABLE or not NEW_VERSION_URL:
        return jsonify({"success": False, "error": "No update available"})
        
    port_to_flash = find_esp32_port()
    if not port_to_flash:
        return jsonify({"success": False, "error": "Device not connected via USB"})
        
    if serial_port and serial_port.is_open:
        try:
            serial_port.write(b"CMD:UPDATE\n")
            time.sleep(0.5)
            serial_port.close()
            serial_port = None
        except:
            pass
            
    try:
        urllib.request.urlretrieve(NEW_VERSION_URL, "firmware_update.bin")
        import esptool
        cmd = ["--port", port_to_flash, "--baud", "460800", "write_flash", "-z", "0x10000", "firmware_update.bin"]
        esptool.main(cmd)
        if os.path.exists("firmware_update.bin"):
            os.remove("firmware_update.bin")
        return jsonify({"success": True})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)})

# --- ESP32 MONITOR ---
# USB-UART bridges used on ESP32 boards (CH340, CP210x, FTDI, Espressif native USB)
ESP32_USB_VIDS = {0x1A86, 0x10C4, 0x0403, 0x303A}
_last_logged_port = None

def find_esp32_port():
    """Returns the ESP32's USB COM port, or None.

    The ESP32 talks to the PC over USB only (Bluetooth is BLE HID, which never
    creates a COM port). The old version also matched "bluetooth"/"bth", which
    picked up Windows' "Standard Serial over Bluetooth link" ports belonging to
    phones/headsets. Opening or writing to those blocks for seconds or forever,
    which froze the hardware loop and stopped the data going to the ESP32."""
    global _last_logged_port
    try:
        ports = serial.tools.list_ports.comports()
    except Exception as e:
        log.warning("Could not list COM ports: %s", e)
        return None

    fallback = None
    for port in ports:
        hwid = (port.hwid or "").upper()
        desc = (port.description or "").lower()
        if hwid.startswith("BTHENUM") or "bluetooth" in desc:
            continue
        if port.vid in ESP32_USB_VIDS or "ch340" in desc or "cp210" in desc:
            if _last_logged_port != port.device:
                log.info("ESP32 port found: %s (%s, %s)", port.device, port.description, port.hwid)
                _last_logged_port = port.device
            return port.device
        if fallback is None and port.vid is not None and "serial" in desc:
            fallback = port

    if fallback is not None:
        if _last_logged_port != fallback.device:
            log.info("Using generic USB serial port: %s (%s, %s)", fallback.device, fallback.description, fallback.hwid)
            _last_logged_port = fallback.device
        return fallback.device
    return None

def close_serial(reason=""):
    """Closes and forgets the current serial port (safe to call from any thread)."""
    global serial_port
    sp = serial_port
    serial_port = None
    if sp is not None:
        if reason:
            log.warning("Closing serial port %s: %s", getattr(sp, "port", "?"), reason)
        try:
            sp.close()
        except Exception:
            pass

lhm_session = requests.Session()

def get_lhm_cpu_temp():
    try:
        response = lhm_session.get("http://127.0.0.1:8085/data.json", timeout=1)
        data = response.json()
        def find_temp(node, is_cpu=False):
            if isinstance(node, dict):
                if "cpu.png" in node.get("ImageURL", "") or "Intel" in node.get("Text", "") or "AMD" in node.get("Text", ""):
                    is_cpu = True
                if is_cpu and node.get("Text") == "Temperatures":
                    children = node.get("Children", [])
                    if children:
                        val = children[0].get("Value", "0")
                        return float(val.replace(",", ".").replace(" °C", "").strip())
                for child in node.get("Children", []):
                    result = find_temp(child, is_cpu)
                    if result is not None:
                        return result
            return None
        temp = find_temp(data)
        if temp is not None:
            return temp
    except:
        pass
    return 0.0

udp_socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

def serial_read_loop():
    global serial_port
    while True:
        sp = None
        try:
            sp = serial_port
            if sp and sp.is_open and sp.in_waiting > 0:
                line = sp.readline().decode('utf-8', errors='ignore').strip()
                if line:
                    handle_device_line("", line)
        except (serial.SerialException, OSError) as e:
            # USB unplugged / device reset: drop the port so hardware_loop reconnects,
            # instead of spinning on the same exception every 20 ms forever.
            if sp is not None and sp is serial_port:
                close_serial(f"read error: {e}")
            time.sleep(0.5)
        except Exception:
            log.exception("Unexpected error in serial_read_loop")
            time.sleep(0.5)
        time.sleep(0.02)

def udp_listen_loop():
    global device_ip
    try:
        listen_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        listen_sock.bind(('0.0.0.0', 4211))
    except Exception as e:
        log.error("UDP listener could not bind port 4211 (is another BindDeck already running?): %s", e)
        return
    while True:
        try:
            data, addr = listen_sock.recvfrom(1024)
            line = data.decode('utf-8', errors='ignore').strip()
            # Learn the device's IP so we can unicast CFG/CMD back to it
            # (the primary Wi-Fi path is a broadcast, but unicast is more
            # reliable on networks that filter directed/broadcast traffic).
            if addr:
                device_ip = addr[0]
            if line:
                handle_device_line("", line)
        except Exception:
            # Never let one bad packet (or a Windows WSAECONNRESET) kill the listener.
            log.exception("UDP listen error")
            time.sleep(0.5)

# GPUtil shells out to nvidia-smi.exe on every call (it spawns a fresh process,
# there is no persistent handle). Polling it once a second means launching a new
# process 60 times a minute forever, so it gets its own slower-paced thread and
# hardware_loop just reads the cached result.
gpu_usage_cached = 0.0
gpu_temp_cached = 0.0
GPU_POLL_INTERVAL = 3

def gpu_poll_loop():
    global gpu_usage_cached, gpu_temp_cached
    while True:
        try:
            gpus = GPUtil.getGPUs()
            if len(gpus) > 0:
                gpu_usage_cached = gpus[0].load * 100
                gpu_temp_cached = gpus[0].temperature
            else:
                gpu_usage_cached = 0.0
                gpu_temp_cached = 0.0
        except Exception:
            gpu_usage_cached = 0.0
            gpu_temp_cached = 0.0
        time.sleep(GPU_POLL_INTERVAL)

# The set of local IPv4 broadcast addresses barely ever changes while the app is
# running, so it is recomputed on a TTL instead of on every second-long tick.
_broadcast_ips_cache = []
_broadcast_ips_cache_time = 0
BROADCAST_CACHE_TTL = 30

def get_broadcast_ips():
    global _broadcast_ips_cache, _broadcast_ips_cache_time
    now = time.time()
    if now - _broadcast_ips_cache_time < BROADCAST_CACHE_TTL:
        return _broadcast_ips_cache

    ips = []
    for interface, snics in psutil.net_if_addrs().items():
        for snic in snics:
            if snic.family == socket.AF_INET and snic.netmask and snic.address != '127.0.0.1':
                try:
                    ip_parts = snic.address.split('.')
                    mask_parts = snic.netmask.split('.')
                    bcast_parts = [str(int(ip_parts[i]) | (255 - int(mask_parts[i]))) for i in range(4)]
                    ips.append('.'.join(bcast_parts))
                except:
                    pass

    _broadcast_ips_cache = ips
    _broadcast_ips_cache_time = now
    return ips

def safe_int(value):
    """int() that never raises: GPUtil returns float('nan') when nvidia-smi
    answers "[N/A]" / "[Unknown Error]", and int(nan) raises ValueError,
    which used to kill hardware_loop and stop all data going to the ESP32."""
    try:
        f = float(value)
        if f != f or f in (float('inf'), float('-inf')):  # NaN / inf
            return 0
        return int(f)
    except Exception:
        return 0

def hardware_loop():
    while True:
        try:
            _hardware_tick()
        except Exception:
            # Whatever happens, this thread must keep running; otherwise the
            # ESP32 silently stops receiving data until the app is restarted.
            log.exception("Error in hardware_loop (continuing)")
        time.sleep(1)

_last_open_error = None

def _hardware_tick():
    global serial_port, _last_open_error
    if True:
        conn_type = config.get("app", {}).get("connection_type", "usb")

        if conn_type != "wifi":
            sp = serial_port
            if not sp or not sp.is_open:
                port = find_esp32_port()
                if port:
                    try:
                        # write_timeout: without it a write to a stalled port blocks forever
                        serial_port = serial.Serial(port, 115200, timeout=1, write_timeout=1)
                        log.info("Serial port %s opened", port)
                        _last_open_error = None
                    except Exception as e:
                        serial_port = None
                        if str(e) != _last_open_error:
                            log.warning("Could not open %s: %s", port, e)
                            _last_open_error = str(e)

        cpu_usage = psutil.cpu_percent(interval=None)
        cpu_temp = get_lhm_cpu_temp()
        gpu_usage = gpu_usage_cached
        gpu_temp = gpu_temp_cached

        if SIMULATE_TEMP:
            cpu_temp = 88
            gpu_temp = 88

        data_str = f"C:{safe_int(cpu_temp)},U:{safe_int(cpu_usage)},G:{safe_int(gpu_temp)},V:{safe_int(gpu_usage)}\n"

        # Zero-Config Wi-Fi Broadcast to all interfaces
        try:
            udp_socket.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            # Standard 255.255.255.255
            udp_socket.sendto(data_str.encode('utf-8'), ('255.255.255.255', 4210))

            # Subnet directed broadcasts
            for bcast_ip in get_broadcast_ips():
                try:
                    udp_socket.sendto(data_str.encode('utf-8'), (bcast_ip, 4210))
                except:
                    pass
        except:
            pass

        if conn_type == "usb":
            sp = serial_port
            if sp and sp.is_open:
                try:
                    sp.write(data_str.encode('utf-8'))
                except Exception as e:
                    if sp is serial_port:
                        close_serial(f"write error: {e}")

        # BLE: on a wireless C3 this is the only link, so the telemetry has to
        # travel over it too - otherwise the device shows NO SIGNAL with 0/0
        # stats even though the keyboard and the config channel both work.
        # send_all() is a no-op when no deck is connected.
        if ble_link_obj is not None:
            ble_link_obj.send_all(data_str.strip())

        time.sleep(1)


def start_lhm():
    lhm_path = os.path.join(base_path, 'LibreHardwareMonitor', 'LibreHardwareMonitor.exe')
    if os.path.exists(lhm_path):
        try:
            for proc in psutil.process_iter(['name']):
                if proc.info['name'] == 'LibreHardwareMonitor.exe':
                    return
            # Not running, start it
            import win32api
            import win32con
            import win32process
            # Using ShellExecute to properly request elevation if needed, but wait, Popen might fail with Access Denied if it needs elevation.
            # ShellExecute with 'runas' will trigger UAC.
            win32api.ShellExecute(0, 'runas', lhm_path, '', os.path.dirname(lhm_path), win32con.SW_HIDE)
        except Exception as e:
            print("Error launching LHM:", e)


def kill_lhm():
    try:
        import psutil
        for proc in psutil.process_iter(['name']):
            if proc.info['name'] == 'LibreHardwareMonitor.exe':
                proc.kill()
    except:
        pass

def main():
    start_lhm()
    load_config()

    # Apply the persisted debug-log switch. Enabling here also flushes the
    # ring buffer, so the startup lines before load_config are kept.
    set_log_file_enabled(config.get("app", {}).get("logToFile", False))
    
    # Arrancar monitor de hardware en background
    threading.Thread(target=hardware_loop, daemon=True).start()
    threading.Thread(target=gpu_poll_loop, daemon=True).start()
    threading.Thread(target=serial_read_loop, daemon=True).start()
    threading.Thread(target=udp_listen_loop, daemon=True).start()

    # BLE config channel: works with no WiFi and no USB cable.
    if ble_link is None:
        print(f"[ble] ble_link.py not importable ({_ble_import_error}) - "
              "is it next to pc_monitor.py? BLE config disabled.")
        if _ble_import_tb:
            print("----- ble_link import traceback -----")
            print(_ble_import_tb.rstrip())
            print("-------------------------------------")
    elif not ble_link_obj.start():
        print(f"[ble] bleak unavailable ({ble_link_obj.error}) - "
              "'pip install bleak'. BLE config disabled.")
        if ble_link_obj.error_traceback:
            print("----- bleak import traceback -----")
            print(ble_link_obj.error_traceback.rstrip())
            print("-----------------------------------")
    else:
        print("[ble] config link started")
    
    # Enganchar teclas F13-F20
    if keyboard is None:
        print("AVISO: modulo 'keyboard' nao instalado — macros F13-F20 desativadas.")
    else:
        keyboard.hook(on_key_event, suppress=False)

    import pystray


    from PIL import Image

    global window_ref
    if webview is None:
        print("ERRO: modulo 'pywebview' nao instalado — nao e possivel abrir a janela.")
        sys.exit(1)
    window = webview.create_window('BindDeck', app, width=1200, height=950, background_color='#001f3f')
    window_ref = window
    force_quit = False
    
    def show_window(icon, item):
        window.show()
    
    def quit_app(icon, item):
        nonlocal force_quit
        force_quit = True
        log.info("Quit requested from the tray icon")
        icon.stop()
        window.destroy()
        kill_lhm()
        os._exit(0)

    def setup_tray():
        try:
            image = Image.open(os.path.join(base_path, 'static', 'logo.png'))
            menu = pystray.Menu(
                pystray.MenuItem("Open", show_window, default=True),
                pystray.MenuItem("Quit", quit_app)
            )
            icon = pystray.Icon("BindDeck", image, "BindDeck", menu)
            icon.run()
        except Exception as e:
            print("Tray error:", e)

    threading.Thread(target=setup_tray, daemon=True).start()

    def on_closing():
        nonlocal force_quit
        if force_quit:
            return True
        
        mode = config.get("app", {}).get("closeMode", "ask")
        if mode == "quit":
            log.info("Window closed (closeMode=quit)")
            force_quit = True
            kill_lhm()
            os._exit(0)
            return True
        elif mode == "minimize":
            window.hide()
            return False
        else:
            # ask mode
            def ask_user():
                # We show a modal in the frontend
                window.evaluate_js('if(typeof showCloseModal === "function") showCloseModal(); else window.location.reload();')
            threading.Thread(target=ask_user).start()
            return False

    window.events.closing += on_closing
    log.info("Starting UI")
    webview.start()
    log.warning("webview.start() returned - the UI loop ended")


@app.route('/api/flash', methods=['POST'])
def api_flash():
    import time

    try:
        # Simulate flash
        time.sleep(2)
        return jsonify({"success": True})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)})

@app.route('/api/upload_anim', methods=['POST'])
def upload_anim():
    if 'file' not in request.files:
        return jsonify({"success": False, "error": "No file part"})
    file = request.files['file']
    if file.filename == '':
        return jsonify({"success": False, "error": "No selected file"})
    if file:
        try:
            return jsonify({"success": True})
        except Exception as e:
            return jsonify({"success": False, "error": str(e)})

if __name__ == "__main__":
    main()
