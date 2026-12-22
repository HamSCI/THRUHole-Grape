#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
PSWS Grape1 monitor console
===========================
Runs on a dedicated Raspberry Pi 4B.  At boot it:

  1. finds a network (Ethernet / Wi-Fi) and connects, prompting for Wi-Fi credentials
  2. waits up to 60 s for the system clock to sync to NTP (time.gov as a fallback reference)
  3. detects the GPSDO (Leo Bodnar or TAPR MVR) and starts a thread that reports
     the GPS lock status (Leo Bodnar: polled every 30 s; MVR: its own 30 s status line)
  4. checks whether PSWSsetupForm has been run, and launches it if not
  5. sets noCATfreq in the fldigi configuration (WWV beacon frequency - 1 kHz)
  6. programs the GPSDO to the same frequency (Leo Bodnar or TAPR MVR)
  7. waits for GPS lock, then launches fldigi
  8. launches the Doppler display

and then keeps showing system status.

Run with --simulate to test the GUI on any computer (fakes network, NTP, GPSDO, fldigi).

Needs:  sudo apt install python3-tk python3-serial     (NetworkManager/nmcli is standard
        on Raspberry Pi OS).  Keep all PSWS*.py files and hamsci_logo.png in one folder.
"""

import argparse
import email.utils
import glob
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
from datetime import datetime, timezone
import tkinter as tk
from tkinter import ttk, messagebox

import PSWSsetupForm as psws_setup
from psws_common import (APP_DIR, PANEL_TOP_PX, SRAW_DIR, TITLEBAR_PX, analysis_files,
                         analysis_filename, fit_corner, gpsdo_reference_hz,
                         make_logo_label, parse_geometry, set_window_icon)

# ======================================================================
#  SETTINGS
# ======================================================================
NTP_WAIT_SECONDS = 60          # then fall back to time.gov
LB_POLL_SECONDS = 30           # Leo Bodnar: run lb-gps-linux-status this often
MVR_POLL_SECONDS = 2           # MVR: just drains its serial port; it sends a status
                               # line by itself every 30 s

SETUP_SCRIPT = APP_DIR / 'PSWSsetupForm.py'
DOPPLER_SCRIPT = APP_DIR / 'PSWSdoppler.py'

# fldigi: the first of these that exists AND runs is launched (the 4.2.13 install, then
# the 4.1.13 build).  On a development machine, set the environment variable PSWS_FLDIGI
# to the program to use instead; it is tried first.
FLDIGI_CANDIDATES = [
    '/usr/local/bin/fldigi',
    os.path.expanduser('~/fldigi/fldigi-4.1.13/src/fldigi'),
]
FLDIGI_ARGS = ['--wfall-only']
FLDIGI_PREFS = os.path.expanduser('~/.fldigi/fldigi.prefs')
PLACE_FLDIGI = True            # write main_x/main_y into fldigi.prefs (top-right of screen)

# The event log is also appended to this file (for remote support)
EVENT_LOG = os.path.expanduser('~/PSWS/Sstat/event.log')

# PSWSupdate.sh creates this file after installing a software update.  The monitor
# stops fldigi and the Doppler plot and then restarts itself with the new code.
RESTART_FLAG = os.path.expanduser('~/PSWS/Scmd/restart_monitor')

# "Lock WF cursor" checkbox: the monitor creates one of these files and the fldigi
# analysis modem removes it again (about one second later) after acting on it.
LOCK_CMD_FILE = os.path.expanduser('~/PSWS/Scmd/wf_lock')
UNLOCK_CMD_FILE = os.path.expanduser('~/PSWS/Scmd/wf_unlock')

# "Audio" checkbox: fldigi's receive-audio monitor plays the receiver audio on the
# output device chosen in fldigi (Configure / Soundcard / Devices, "Audio device shared
# by Audio Alerts and Rx Monitor"): the headphone jack, HDMI, ...  The checkbox only
# starts and stops it, with these command files.  Needs the patched fldigi 4.2.x.
AUDIO_ON_FILE = os.path.expanduser('~/PSWS/Scmd/audio_on')
AUDIO_OFF_FILE = os.path.expanduser('~/PSWS/Scmd/audio_off')
HAS_AUDIO_MONITOR = os.uname().machine == 'aarch64'     # trixie stations (fldigi 4.2.x)


# Wayland compositors only honor a requested window position when a window is mapped,
# so a window is briefly hidden and shown again whenever it is moved or resized.
REMAP_FOR_PLACEMENT = True
DOPPLER_COMMAND = [sys.executable, str(DOPPLER_SCRIPT)]

# Used by --simulate in place of fldigi
FAKE_PROGRAM = [sys.executable, '-c', 'import time; time.sleep(1e9)']

# --- Leo Bodnar mini GPS reference clock: USB HID, driven by the lbgpsdo tools ---
LB_NAME = 'Leo Bodnar Electronics mini GPS Reference Clock'
LB_STATUS_CMD = os.path.expanduser('~/lbgpsdo/lb-gps-linux-status')
LB_PROGRAM_CMD = os.path.expanduser('~/lbgpsdo/lb-gps-linux')
LB_USE_SUDO = True             # status AND programming commands run as: sudo -n <command> ...
LB_DRIVE_MA = 8
LB_STATUS_CODES = {1: 'satellites unlocked', 2: 'PLL unlocked',
                   3: 'satellites and PLL unlocked'}          # 0 = locked
# WWV beacon minus 1 kHz (Hz) -> arguments that follow "--gps"
LB_FREQ_ARGS = {
    4999000: '199960 --n31 1 --n2_ls 2950 --n2_hs 11 --n1_hs 11 --nc1_ls 118 --nc2_ls 118 --bw 15',
    9999000: '199980 --n31 1 --n2_ls 2900 --n2_hs 11 --n1_hs 11 --nc1_ls 58 --nc2_ls 58 --bw 15',
    14999000: '149990 --n31 1 --n2_ls 3800 --n2_hs 11 --n1_hs 11 --nc1_ls 38 --nc2_ls 38 --bw 15',
    19999000: '199990 --n31 1 --n2_ls 2800 --n2_hs 11 --n1_hs 11 --nc1_ls 28 --nc2_ls 28 --bw 15',
    24999000: '199992 --n31 1 --n2_ls 2750 --n2_hs 11 --n1_hs 11 --nc1_ls 22 --nc2_ls 22 --bw 15',
}

# --- TAPR MVR GPSDO: native USB serial ---
SERIAL_GPSDOS = [
    dict(kind='tapr_mvr', name='TAPR MVR GPSDO', vid=0x2E8A, pid=0x000A,
         keywords=('tapr', 'mvr')),
]
SERIAL_SETTINGS = {'tapr_mvr': dict(baudrate=115200)}   # speed is ignored on native USB
MVR_DRIVE_MA = 8
MVR_EOL = b'\r'                # what the <Enter> key sends; try b'\n' if the MVR ignores it
MVR_STATUS_STALE_SECONDS = 75  # status lines come every 30 s

# Step dependencies: a step is skipped unless these finished OK/warning
DEPENDS = {
    'fldigi_cfg': ['setup'],
    'gpsdo_freq': ['setup', 'gpsdo'],
    'fldigi': ['setup', 'gpsdo', 'gpsdo_freq'],
    'doppler': ['fldigi'],
}


# ======================================================================
#  FLDIGI CONFIGURATION (step 5)
# ======================================================================
def find_fldigi():
    """The fldigi to launch: the first of FLDIGI_CANDIDATES that exists, is executable and
    actually runs (`--version` succeeds).  The environment variable PSWS_FLDIGI, if set,
    is tried first.  A candidate that is present but will not run - a missing shared
    library, for example, makes it exit at once with a non-zero code - is skipped, and
    the reason is reported if no candidate works.  Returns (path, version text)."""
    candidates = list(FLDIGI_CANDIDATES)
    if os.environ.get('PSWS_FLDIGI'):
        candidates.insert(0, os.environ['PSWS_FLDIGI'])
    problems = []
    for path in candidates:
        if not os.path.isfile(path):
            problems.append(f'{path}: not found')
            continue
        if not os.access(path, os.X_OK):
            problems.append(f'{path}: not executable')
            continue
        rc, out, err = run_cmd([path, '--version'], timeout=15)
        text = (out + '\n' + err).strip()
        version = next((ln.strip() for ln in text.splitlines()
                        if re.search(r'fldigi\D{0,20}\d+\.\d+', ln, re.I)), None)
        if rc == 0 or version:
            return path, version or (text.splitlines()[0].strip() if text else 'version unknown')
        problems.append(f'{path}: execution failed (exit code {rc}): '
                        f'{last_line(err or out)}')
    raise RuntimeError('No runnable fldigi found - ' + '; '.join(problems))


def configure_fldigi(info, log):
    """Set the receive frequency in fldigi.prefs to the WWV beacon frequency minus 1 kHz,
    and (PLACE_FLDIGI) move fldigi's window to the top-right corner of the screen.

    fldigi 4.1.x keeps the frequency as   noCATfreq:<Hz>
    fldigi 4.2.x keeps it as              noCATfreqH:<high 32 bits>  and  noCATfreqL:<low 32 bits>
    Whichever entries the file contains are updated.  (For 5-25 MHz, H is 0 and L is
    the frequency in Hz.)  The window position is main_x / main_y.

    info : dict from PSWSsetupForm.load_station_info(), plus screen_w / screen_h
    log  : call log('text') to add a line to the monitor's event log"""
    hz = gpsdo_reference_hz(info['beaconfreq'])
    try:
        with open(FLDIGI_PREFS, 'r', newline='') as f:
            text = f.read()
    except OSError as err:
        raise RuntimeError(f'Cannot read {FLDIGI_PREFS}: {err}')

    def count(key):
        return len(re.findall(r'(?m)^' + key + r':', text))

    wanted = {}
    if count('noCATfreqH') or count('noCATfreqL'):
        wanted['noCATfreqH'] = hz >> 32
        wanted['noCATfreqL'] = hz & 0xFFFFFFFF
    if count('noCATfreq'):
        wanted['noCATfreq'] = hz
    if not wanted:
        raise RuntimeError(f'No noCATfreq or noCATfreqH/noCATfreqL entry in {FLDIGI_PREFS}')
    freq_keys = list(wanted)
    for key in freq_keys:
        n = count(key)
        if n != 1:
            raise RuntimeError(f'{key} found {n} times in {FLDIGI_PREFS} '
                               f'(expected exactly once)')

    if PLACE_FLDIGI and info.get('screen_w') and count('main_x') == 1 and count('main_y') == 1:
        width = re.search(r'(?m)^main_w:(\d+)', text)
        height = re.search(r'(?m)^main_h:(\d+)', text)
        if width:
            _, _, x, y = fit_corner(info['screen_w'], info['screen_h'], int(width.group(1)),
                                    int(height.group(1)) if height else 600, 'top-right')
            wanted['main_x'], wanted['main_y'] = x, y

    old = {key: re.search(r'(?m)^' + key + r':([^\r\n]*)', text).group(1).strip()
           for key in wanted}
    summary = ', '.join(f'{k}={wanted[k]}' for k in freq_keys)
    if 'main_x' in wanted:
        summary += f'; window at +{wanted["main_x"]}+{wanted["main_y"]}'
    if all(old[key] == str(value) for key, value in wanted.items()):
        return f'{summary} already set (WWV {info["beaconfreq"]} - 1 kHz)'

    new_text = text
    for key, value in wanted.items():
        new_text = re.sub(r'(?m)^' + key + r':[^\r\n]*',
                          lambda m, k=key, v=value: f'{k}:{v}', new_text)
    backup = FLDIGI_PREFS + '.psws-backup'            # keep the original, once
    temp = FLDIGI_PREFS + '.psws-tmp'
    try:
        if not os.path.exists(backup):
            shutil.copy2(FLDIGI_PREFS, backup)
        with open(temp, 'w', newline='') as f:
            f.write(new_text)
        shutil.copymode(FLDIGI_PREFS, temp)
        os.replace(temp, FLDIGI_PREFS)
    except OSError as err:
        raise RuntimeError(f'Cannot update {FLDIGI_PREFS}: {err}')
    log('fldigi.prefs: ' + ', '.join(f'{k} {old[k]} -> {v}' for k, v in wanted.items()
                                     if old[k] != str(v)))
    return f'{summary} (WWV {info["beaconfreq"]} - 1 kHz)'


# ======================================================================
#  GPSDO SUPPORT
# ======================================================================
def last_line(text):
    lines = [ln.strip() for ln in (text or '').splitlines() if ln.strip()]
    return lines[-1] if lines else 'no output'


def find_lb_hidraw(sys_root='/sys/class/hidraw'):
    """Return the /dev/hidrawN node of the Leo Bodnar GPSDO, or None.

    Reads the kernel's sysfs HID entries (no root needed).  If several are present
    the highest-numbered (most recently connected) wins.  Falls back to parsing
    `dmesg` for the LB device name, as suggested in the project notes."""
    candidates = []
    for uevent in glob.glob(os.path.join(sys_root, 'hidraw*', 'device', 'uevent')):
        number = os.path.basename(os.path.dirname(os.path.dirname(uevent)))[len('hidraw'):]
        if not number.isdigit():
            continue
        try:
            with open(uevent) as f:
                lines = f.read().splitlines()
        except OSError:
            continue
        name = hid_id = ''
        for line in lines:
            if line.startswith('HID_NAME='):
                name = line[len('HID_NAME='):]
            elif line.startswith('HID_ID='):
                hid_id = line[len('HID_ID='):].lower()
        lowered = name.lower()
        if 'gps' in lowered and ('leo bodnar' in lowered or '1dd2' in hid_id):
            candidates.append(int(number))
    if candidates:
        return f'/dev/hidraw{max(candidates)}'

    rc, out, _ = run_cmd(['dmesg'])
    if rc == 0:
        for line in reversed(out.splitlines()):
            match = re.search(r'hidraw(\d+).*' + re.escape(LB_NAME), line)
            if match and os.path.exists(f'/dev/hidraw{match.group(1)}'):
                return f'/dev/hidraw{match.group(1)}'
    return None


def parse_mvr_status(line):
    """Parse an MVR status line such as
        [6420] GPS: GPS fix, 12 sats | Loop: LOCKED | CLK0 9999000Hz CLK1 off CLK2 off
    Returns a dict, or None if the line is not a status line."""
    line = line.strip()
    if 'GPS:' not in line or 'Loop:' not in line:
        return None
    fix = 'GPS: GPS fix' in line or 'GPS: DGPS fix' in line
    gps = re.search(r'GPS:\s*([^,|]+)', line)
    loop = re.search(r'Loop:\s*(\w+)', line)
    sats = re.search(r'(\d+)\s+sats?', line)
    clk0 = re.search(r'CLK0\s+(\d+)\s*Hz', line)
    return dict(locked=fix and 'Loop: LOCKED' in line,
                gps=gps.group(1).strip() if gps else '?',
                loop=loop.group(1) if loop else '?',
                sats=int(sats.group(1)) if sats else None,
                clk0_hz=int(clk0.group(1)) if clk0 else None)


class GpsdoDevice:
    """One GPSDO (Leo Bodnar over HID, or TAPR MVR over serial).

    Every access to the device must hold self.lock so the polling thread and the
    frequency-programming step never collide."""

    def __init__(self, kind, name, port, simulated=False):
        self.kind, self.name, self.port = kind, name, port
        self.simulated = simulated
        self.serial = None                    # MVR only
        self.lock = threading.RLock()
        self.on_log = lambda text: None       # the monitor points this at its event log
        self.status_detail = ''               # extra text for the "GPS lock" row
        self.status_time = None               # when that status was produced
        self.programmed_hz = None
        self.firmware = None                  # MVR menu banner line
        self._rx = ''                         # MVR receive buffer (status lines)
        self._mvr_buf = ''                    # MVR receive buffer (menu dialog)
        self._mvr_status = None               # last parsed MVR status line
        self._t0 = time.time()
        if kind == 'leo_bodnar':
            self.poll_seconds = LB_POLL_SECONDS
            self.poll_note = f'running lb-gps-linux-status every {LB_POLL_SECONDS} s'
        elif kind == 'tapr_mvr':
            self.poll_seconds = MVR_POLL_SECONDS
            self.poll_note = 'reading its status line (sent every 30 s)'
        else:
            self.poll_seconds = 2
            self.poll_note = 'simulated'

    def log(self, text):
        self.on_log(text)

    # ------------------------------------------------------------ open / close
    def open(self):
        if self.simulated:
            return
        if self.kind == 'leo_bodnar':
            if not os.path.exists(LB_STATUS_CMD):
                raise RuntimeError(f'{LB_STATUS_CMD} not found')
            return
        import serial                                  # pyserial
        with self.lock:
            self.serial = serial.Serial(self.port, timeout=0.1,
                                        **SERIAL_SETTINGS[self.kind])
            self._rx = ''

    def close(self):
        with self.lock:
            if self.serial is not None:
                try:
                    self.serial.close()
                except Exception:
                    pass
                self.serial = None

    def _lb_node(self):
        """The hidraw node; re-detected if the device re-enumerated."""
        if not os.path.exists(self.port):
            node = find_lb_hidraw()
            if node:
                self.log(f'Leo Bodnar GPSDO is now {node}')
                self.port = node
        return self.port

    # ---------------------------------------------------------------- polling
    def poll_lock_status(self):
        """Return True (GPS locked), False (not locked) or None (unknown).
        Sets self.status_detail and self.status_time for the display."""
        with self.lock:
            if self.simulated:
                self.status_time = time.time()
                self.status_detail = 'simulated'
                return (time.time() - self._t0) > 10
            if self.kind == 'leo_bodnar':
                return self._poll_leo_bodnar()
            return self._poll_tapr_mvr()

    def _poll_leo_bodnar(self):
        # exit code: 0 = locked, 1 = satellites unlocked, 2 = PLL unlocked, 3 = both
        rc, out, err = run_cmd(self._lb_cmd(LB_STATUS_CMD, self._lb_node()), timeout=15)
        self.status_time = time.time()
        fields = {}
        for line in out.splitlines():
            key, sep, value = line.partition(':')
            if sep:
                fields[key.strip()] = value.strip()
        summary = ', '.join(f'{label}: {fields[key]}' for key, label in (
            ('Sat Status', 'Satellites'), ('PLL Status', 'PLL'),
            ('Loss of Signal Count', 'Loss-of-signal count')) if key in fields)
        got_status = 'PLL Status' in fields or 'Sat Status' in fields
        if rc == 0 and got_status:
            self.status_detail = summary
            return True
        if rc in LB_STATUS_CODES and got_status:
            self.status_detail = f'{summary}  (code {rc}: {LB_STATUS_CODES[rc]})'
            return False
        self.status_detail = (f'status command failed (code {rc}): '
                              f'{last_line(err or out)}')
        return None

    def _poll_tapr_mvr(self):
        ser = self.serial
        if ser is None:
            raise RuntimeError('MVR serial port is not open')
        waiting = ser.in_waiting
        if waiting:
            self._rx += ser.read(waiting).decode('ascii', errors='replace')
        *lines, self._rx = self._rx.split('\n')
        self._rx = self._rx[-4000:]
        for line in lines:
            status = parse_mvr_status(line)
            if status:
                self._mvr_status = status
                self.status_time = time.time()

        status = self._mvr_status
        if status is None:
            self.status_detail = 'waiting for the first status line from the MVR'
            return None
        age = time.time() - self.status_time
        if age > MVR_STATUS_STALE_SECONDS:
            self.status_detail = f'no status line from the MVR for {int(age)} s'
            return None
        parts = [status['gps']]
        if status['sats'] is not None:
            parts.append(f"{status['sats']} sats")
        parts.append(f"loop {status['loop']}")
        if status['clk0_hz'] is not None:
            parts.append(f"CLK0 {status['clk0_hz']:,} Hz")
        detail = ', '.join(parts)
        if (self.programmed_hz and status['clk0_hz'] is not None
                and status['clk0_hz'] != self.programmed_hz):
            detail += f'  [differs from programmed {self.programmed_hz:,} Hz]'
        self.status_detail = detail
        return status['locked']

    # ------------------------------------------------------------ programming
    def set_frequency_hz(self, hz):
        """Program the output frequency (and drive strength).
        Returns a short description of what was done."""
        with self.lock:
            if self.simulated:
                self.programmed_hz = hz
                return 'simulated'
            if self.kind == 'leo_bodnar':
                result = self._set_leo_bodnar(hz)
            else:
                result = self._program_mvr(hz)
            self.programmed_hz = hz
            return result

    def _lb_cmd(self, *args):
        """An lb-gps-linux command line, run through `sudo -n` when LB_USE_SUDO is set."""
        return (['sudo', '-n'] if LB_USE_SUDO else []) + list(args)

    def _set_leo_bodnar(self, hz):
        args = LB_FREQ_ARGS.get(hz)
        if args is None:
            raise RuntimeError(f'No Leo Bodnar settings for {hz:,} Hz '
                               f'(table has {", ".join(f"{k:,}" for k in LB_FREQ_ARGS)})')
        node = self._lb_node()
        self.log(f'Programming Leo Bodnar GPSDO on {node} to {hz:,} Hz')
        rc, out, err = run_cmd(self._lb_cmd(LB_PROGRAM_CMD, node, '--gps', *args.split()),
                               timeout=30)
        if rc != 0:
            raise RuntimeError(f'lb-gps-linux failed (code {rc}): {last_line(err or out)}')
        # the tool echoes the settings it applied ("Current" then "New"): check the last one
        shown = re.findall(r'Clock Out 1\s*=\s*([\d.]+)\s*Hz', out)
        if shown and abs(float(shown[-1]) - hz) > 1:
            raise RuntimeError(f'Leo Bodnar reports Clock Out 1 = {float(shown[-1]):,.0f} Hz, '
                               f'expected {hz:,} Hz')
        time.sleep(1)
        node = self._lb_node()                        # the device may have re-enumerated
        rc, out2, err = run_cmd(self._lb_cmd(LB_PROGRAM_CMD, node, '--ds', str(LB_DRIVE_MA)),
                                timeout=30)
        if rc != 0:
            raise RuntimeError(f'Setting drive strength failed (code {rc}): '
                               f'{last_line(err or out2)}')
        drive = re.findall(r'Drivestrength\s*=\s*(\d+)', out2)
        if drive and int(drive[-1]) != LB_DRIVE_MA:
            raise RuntimeError(f'Leo Bodnar reports drive strength {drive[-1]} mA, '
                               f'expected {LB_DRIVE_MA} mA')
        verified = 'verified' if (shown and drive) else 'not verified'
        return f'Clock Out 1 {hz:,} Hz, drive {LB_DRIVE_MA} mA ({verified})'

    # ---- TAPR MVR menu protocol ----
    def _mvr_read(self, until=None, prompt=False, timeout=5.0, quiet=1.0):
        """Read text from the MVR.  Returns (text, matched).
        until=...   stop when that text appears (text after it stays buffered)
        prompt=True stop when the text ends with the '>' menu prompt
        neither     stop after `quiet` seconds of silence
        Always stops after `timeout` seconds."""
        ser = self.serial
        start = last = time.time()
        while True:
            buf = self._mvr_buf
            if until and until in buf:
                end = buf.index(until) + len(until)
                self._mvr_buf = buf[end:]
                return buf[:end], True
            if prompt and buf.rstrip().endswith('>'):
                self._mvr_buf = ''
                return buf, True
            if until is None and not prompt and buf and time.time() - last >= quiet:
                self._mvr_buf = ''
                return buf, True
            if time.time() - start >= timeout:
                self._mvr_buf = ''
                return buf, False
            data = ser.read(ser.in_waiting or 1)       # waits up to ser.timeout (0.1 s)
            if data:
                self._mvr_buf += data.decode('ascii', errors='replace')
                last = time.time()

    def _mvr_drain(self):
        """Throw away anything received but not yet read."""
        if self.serial.in_waiting:
            self.serial.read(self.serial.in_waiting)
        self._mvr_buf = ''

    def _mvr_send(self, text):
        self.serial.write(text.encode('ascii') + MVR_EOL)

    @staticmethod
    def _mvr_menu_values(text):
        """(CLK0 Hz, drive mA) shown in the MVR menu text; None where not found."""
        hz = re.search(r'1\)\s*Set CLK0 frequency\s*\(currently\s+(\d+)\s*Hz', text)
        ma = re.search(r'4\)\s*Set drive strength[^(]*\(currently\s+(\d+)\s*mA', text)
        return (int(hz.group(1)) if hz else None, int(ma.group(1)) if ma else None)

    def _program_mvr(self, hz):
        ser = self.serial
        if ser is None:
            raise RuntimeError('MVR serial port is not open')
        ser.reset_input_buffer()
        self._mvr_buf = ''
        ser.write(MVR_EOL)                               # any character opens the menu
        try:
            text, ok = self._mvr_read(prompt=True, timeout=8)
            if not ok:
                raise RuntimeError('MVR did not show its menu: ' + last_line(text))
            banner = re.search(r'=== MVR GPSDO[^\r\n]*===', text)
            if banner:
                self.firmware = banner.group(0)
                self.log(f'MVR firmware: {self.firmware}')
            current_hz, current_ma = self._mvr_menu_values(text)

            if current_hz != hz:
                self.log(f'Programming MVR CLK0 to {hz:,} Hz')
                self._mvr_send('1')
                text, ok = self._mvr_read('Enter new frequency', timeout=5)
                if not ok:
                    raise RuntimeError('MVR did not ask for a frequency: ' + last_line(text))
                self._mvr_send(str(hz))
                text, ok = self._mvr_read('(y/n)', timeout=5)
                if not ok:
                    raise RuntimeError('MVR did not ask to accept the frequency: '
                                       + last_line(text))
                achieved = re.search(r'Achieved:\s*([\d.]+)\s*Hz', text)
                if achieved and abs(float(achieved.group(1)) - hz) > 0.5:
                    self._mvr_send('n')
                    raise RuntimeError(f'MVR cannot synthesize {hz:,} Hz exactly '
                                       f'(achieved {achieved.group(1)} Hz)')
                self._mvr_send('y')
                text, ok = self._mvr_read('CLK0 set to', timeout=8)
                if not ok:
                    raise RuntimeError('MVR did not confirm the new frequency: '
                                       + last_line(text))
                self._mvr_read(prompt=True, timeout=8)     # menu is shown again

            if current_ma != MVR_DRIVE_MA:
                self.log(f'Programming MVR drive strength to {MVR_DRIVE_MA} mA')
                self._mvr_send('4')
                self._mvr_read(quiet=1.0, timeout=5)        # prompt for the value
                self._mvr_send(str(MVR_DRIVE_MA))
                self._mvr_read(prompt=True, timeout=8)      # menu is shown again

            # read the settings back from the menu to verify
            self._mvr_drain()
            self._mvr_send('5')
            text, ok = self._mvr_read(prompt=True, timeout=8)
            new_hz, new_ma = self._mvr_menu_values(text)
            if new_hz is not None and new_hz != hz:
                raise RuntimeError(f'MVR reports CLK0 = {new_hz:,} Hz, expected {hz:,} Hz')
            if new_ma is not None and new_ma != MVR_DRIVE_MA:
                raise RuntimeError(f'MVR reports drive strength {new_ma} mA, '
                                   f'expected {MVR_DRIVE_MA} mA')
            verified = 'verified' if (new_hz is not None and new_ma is not None) \
                else 'could not read back'
            return f'CLK0 {hz:,} Hz, drive {MVR_DRIVE_MA} mA ({verified})'
        finally:
            try:
                self._mvr_send('99')                        # leave the menu
                self._mvr_read(quiet=1.0, timeout=3)
            except Exception:
                pass
            self._rx = ''
            self._mvr_buf = ''
            self._mvr_status = None                         # wait for a fresh status line


# ======================================================================
#  HELPERS (network, clock, GPSDO detection)
# ======================================================================
def run_cmd(args, timeout=15):
    """Run a command; returns (returncode, stdout, stderr).  Never raises."""
    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
        return r.returncode, r.stdout, r.stderr
    except OSError as err:
        return 127, '', f'{args[0]}: cannot be executed ({err.strerror or err})'
    except subprocess.TimeoutExpired:
        return 124, '', f'{args[0]}: timed out'


def split_terse(line):
    """Split one line of `nmcli -t` output on unescaped colons."""
    fields, cur, i = [], [], 0
    while i < len(line):
        c = line[i]
        if c == '\\' and i + 1 < len(line):
            cur.append(line[i + 1])
            i += 2
            continue
        if c == ':':
            fields.append(''.join(cur))
            cur = []
        else:
            cur.append(c)
        i += 1
    fields.append(''.join(cur))
    return fields


def nm_devices():
    """Ethernet and Wi-Fi interfaces known to NetworkManager."""
    rc, out, err = run_cmd(['nmcli', '-t', '-f', 'DEVICE,TYPE,STATE', 'device'])
    if rc != 0:
        raise RuntimeError(err.strip() or 'nmcli failed')
    devices = []
    for line in out.splitlines():
        parts = split_terse(line)
        if len(parts) >= 3 and parts[1] in ('ethernet', 'wifi'):
            devices.append(dict(device=parts[0], type=parts[1], state=parts[2]))
    return devices


def active_connection():
    """Description of the first connected Ethernet/Wi-Fi interface, or None."""
    for d in nm_devices():
        if d['state'].startswith('connected'):
            rc, out, _ = run_cmd(['nmcli', '-g', 'IP4.ADDRESS', 'device', 'show', d['device']])
            lines = out.strip().replace('|', '\n').splitlines() if rc == 0 else []
            ip = lines[0] if lines else 'no IPv4 address'
            kind = 'Wi-Fi' if d['type'] == 'wifi' else 'Ethernet'
            return f"{kind} {d['device']} - {ip}"
    return None


def wifi_scan():
    """[(ssid, signal %, security)] strongest first."""
    rc, out, _ = run_cmd(['nmcli', '-t', '-f', 'SSID,SIGNAL,SECURITY', 'device', 'wifi',
                          'list', '--rescan', 'yes'], timeout=30)
    best = {}
    for line in out.splitlines():
        p = split_terse(line)
        if len(p) < 3 or not p[0]:
            continue
        try:
            signal = int(p[1])
        except ValueError:
            signal = 0
        if p[0] not in best or signal > best[p[0]][0]:
            best[p[0]] = (signal, p[2])
    return sorted(((s, v[0], v[1]) for s, v in best.items()), key=lambda n: -n[1])


def wifi_connect(ssid, password, hidden):
    """Connect with nmcli.  Returns (success, message)."""
    cmd = ['nmcli', 'device', 'wifi', 'connect', ssid]
    if password:
        cmd += ['password', password]
    if hidden:
        cmd += ['hidden', 'yes']
    rc, out, err = run_cmd(cmd, timeout=60)
    return rc == 0, (err or out).strip()


def ntp_synchronized():
    """True when the kernel clock is NTP-synchronized (works for chrony and timesyncd)."""
    rc, out, _ = run_cmd(['timedatectl', 'show', '-p', 'NTPSynchronized', '--value'])
    return rc == 0 and out.strip() == 'yes'


def time_gov_offset():
    """Approximate UTC from https://time.gov (HTTP Date header, whole-second resolution).
    Returns (utc datetime, seconds that time.gov is ahead of the system clock)."""
    req = urllib.request.Request('https://time.gov', method='HEAD',
                                 headers={'User-Agent': 'PSWS-Grape1-monitor'})
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=10) as resp:
        date_header = resp.headers['Date']
    t1 = time.time()
    remote = email.utils.parsedate_to_datetime(date_header)
    local = datetime.fromtimestamp((t0 + t1) / 2, timezone.utc)
    return remote, (remote - local).total_seconds()


def detect_gpsdo(simulate=False):
    """Returns (list of GpsdoDevice found, list of descriptions of what was seen).

    Leo Bodnar: USB HID device found through /sys/class/hidraw (dmesg as fallback).
    TAPR MVR  : USB serial port matched by vendor/product ID or name."""
    if simulate:
        return [GpsdoDevice('simulated', 'Simulated GPSDO', 'sim', simulated=True)], []

    found, seen = [], []
    node = find_lb_hidraw()
    if node:
        found.append(GpsdoDevice('leo_bodnar', LB_NAME, node))
    hid = sorted(glob.glob('/dev/hidraw*'))
    seen.append('HID devices: ' + (', '.join(hid) or 'none'))

    try:
        from serial.tools import list_ports
    except ImportError:
        if not found:
            raise RuntimeError('No Leo Bodnar GPSDO found, and pyserial is not installed '
                               '(sudo apt install python3-serial)')
        return found, seen
    ports = list(list_ports.comports())
    for p in ports:
        text = ' '.join(filter(None, (p.manufacturer, p.product, p.description))).lower()
        for spec in SERIAL_GPSDOS:
            id_match = (spec['vid'] is not None and p.vid == spec['vid']
                        and spec['pid'] in (None, p.pid))
            if id_match or any(word in text for word in spec['keywords']):
                found.append(GpsdoDevice(spec['kind'], spec['name'], p.device))
                break
    seen += [(f'{p.device} [{p.vid:04x}:{p.pid:04x}] {p.description}' if p.vid is not None
              else f'{p.device} {p.description}') for p in ports]
    return found, seen


# ======================================================================
#  GPS POLLING THREAD
# ======================================================================
class GpsPoller(threading.Thread):
    """Polls the GPSDO (every device.poll_seconds) and reports the lock status."""

    def __init__(self, device, post):
        super().__init__(name='gps-poller', daemon=True)
        self.device, self.post = device, post
        self.stop_event = threading.Event()
        self.locked = None                 # True / False / None (unknown)

    def run(self):
        while not self.stop_event.is_set():
            try:
                locked = self.device.poll_lock_status()
            except NotImplementedError:
                locked = None
            except Exception as err:       # keep polling no matter what
                locked = None
                self.device.status_detail = f'poll error: {err}'
                self.post('log', f'GPSDO poll error: {err}')
            self.locked = locked
            self.post('gps', locked, self.device.status_time or time.time(),
                      self.device.status_detail)
            self.stop_event.wait(self.device.poll_seconds)
        self.device.close()

    def stop(self):
        self.stop_event.set()


# ======================================================================
#  WI-FI CREDENTIALS DIALOG
# ======================================================================
class WifiDialog(tk.Toplevel):
    def __init__(self, parent, networks, error=''):
        super().__init__(parent)
        self.title('Connect to Wi-Fi')
        self.transient(parent)
        self.resizable(False, False)
        self.result = None
        self.display = {f'{ssid}   ({signal}%, {sec or "open"})': ssid
                        for ssid, signal, sec in networks}

        frame = ttk.Frame(self, padding=14)
        frame.grid()
        ttk.Label(frame, text='No network connection.  Choose a Wi-Fi network,\n'
                              'or type the name of a hidden network:').grid(
            row=0, column=0, columnspan=2, sticky='w', pady=(0, 8))
        row = 1
        if error:
            ttk.Label(frame, text=error, foreground='red3', wraplength=380).grid(
                row=row, column=0, columnspan=2, sticky='w', pady=(0, 8))
            row += 1

        ttk.Label(frame, text='Network:').grid(row=row, column=0, sticky='e', padx=(0, 8))
        self.ssid_var = tk.StringVar(value=next(iter(self.display), ''))
        self.combo = ttk.Combobox(frame, textvariable=self.ssid_var,
                                  values=list(self.display), width=44)
        self.combo.grid(row=row, column=1, pady=3)
        row += 1
        ttk.Label(frame, text='Password:').grid(row=row, column=0, sticky='e', padx=(0, 8))
        self.pw_var = tk.StringVar()
        self.pw_entry = ttk.Entry(frame, textvariable=self.pw_var, show='*', width=46)
        self.pw_entry.grid(row=row, column=1, pady=3)
        row += 1
        buttons = ttk.Frame(frame)
        buttons.grid(row=row, column=0, columnspan=2, pady=(10, 0))
        ttk.Button(buttons, text='Connect', command=self._connect).pack(side='left', padx=5)
        ttk.Button(buttons, text='Skip', command=self._skip).pack(side='left', padx=5)

        self.bind('<Return>', lambda e: self._connect())
        self.bind('<Escape>', lambda e: self._skip())
        self.protocol('WM_DELETE_WINDOW', self._skip)

    def _connect(self):
        text = self.ssid_var.get().strip()
        if not text:
            return
        self.result = (self.display.get(text, text), self.pw_var.get(),
                       text not in self.display)
        self.destroy()

    def _skip(self):
        self.result = None
        self.destroy()

    def show(self):
        self.update_idletasks()
        self.wait_visibility()
        self.grab_set()
        self.pw_entry.focus_set()
        self.wait_window(self)
        return self.result


# ======================================================================
#  MAIN WINDOW
# ======================================================================
class CloseDialog(tk.Toplevel):
    """'Closing the monitor also stops ...' with just Close and Cancel buttons."""

    def __init__(self, parent, programs):
        super().__init__(parent)
        self.title('Close PSWS monitor')
        self.transient(parent)
        self.resizable(False, False)
        self.result = False
        frame = ttk.Frame(self, padding=16)
        frame.grid()
        ttk.Label(frame, justify='left',
                  text='Closing the monitor will also stop ' + ' and '.join(programs)
                       + '.').grid(row=0, column=0, columnspan=2, pady=(0, 12))
        buttons = ttk.Frame(frame)
        buttons.grid(row=1, column=0, columnspan=2)
        self.close_button = ttk.Button(buttons, text='Close', command=self._close)
        self.close_button.pack(side='left', padx=6)
        ttk.Button(buttons, text='Cancel', command=self._cancel).pack(side='left', padx=6)
        self.bind('<Return>', lambda e: self._close())
        self.bind('<Escape>', lambda e: self._cancel())
        self.protocol('WM_DELETE_WINDOW', self._cancel)

    def _close(self):
        self.result = True
        self.destroy()

    def _cancel(self):
        self.result = False
        self.destroy()

    def show(self):
        """True if the person chose Close."""
        self.update_idletasks()
        self.wait_visibility()
        self.grab_set()
        self.close_button.focus_set()
        self.wait_window(self)
        return self.result


class StepCancelled(Exception):
    pass


STATE_TEXT = {'pending': '○ pending', 'running': '… running', 'ok': '✓ OK',
              'warn': '! warning', 'fail': '✗ FAILED', 'skipped': '– skipped'}
STATE_COLOR = {'pending': 'gray50', 'running': 'royal blue', 'ok': 'green4',
               'warn': 'dark orange', 'fail': 'red3', 'skipped': 'gray50'}
LEVEL_COLOR = {'ok': 'green4', 'warn': 'dark orange', 'bad': 'red3', 'info': 'gray20'}

STATUS_ROWS = [('station', 'Station'), ('network', 'Network'), ('clock', 'Clock'),
               ('gpsdo', 'GPSDO'), ('gps', 'GPS lock'), ('fldigi', 'fldigi'),
               ('doppler', 'Doppler plot')]


class MonitorApp(tk.Tk):
    def __init__(self, simulate=False):
        super().__init__(className='PSWSmonitor')
        self.withdraw()                    # hidden until placed (see _place_initial)
        self.simulate = simulate
        self.title('PSWS Grape1 Monitor' + ('  [SIMULATION]' if simulate else ''))
        self.minsize(820, 600)
        self.detail_shown = True           # Startup sequence + Event log visible
        self._full_height = None
        set_window_icon(self)

        self.events = queue.Queue()        # worker threads -> GUI
        self.cancel = threading.Event()    # stops a running startup sequence
        self.closing = threading.Event()
        self._restarting = False           # a restart for a software update is under way
        try:
            os.remove(RESTART_FLAG)        # a request left from before this start is stale
        except OSError:
            pass
        self.seq_thread = None
        self.force_setup = False
        self.setup_changed = False         # the setup form changed a setting
        self.results = {}                  # step key -> final state (worker thread)
        self.step_states = {}              # step key -> displayed state (GUI thread)
        self.gps_device = None
        self.gps_poller = None
        self.last_gps = None
        self.procs = {}                    # 'fldigi' / 'doppler' -> Popen
        self.stopped = set()
        self.reported_exit = set()

        self.net_ok = None                 # last network state seen by the status loop
        self.net_desc = None
        self.ntp_ok = None                 # last NTP state seen by the status loop
        self._log_date = None
        self._log_error_shown = False
        self.event_log_path = EVENT_LOG
        self.screen_w, self.screen_h = self.winfo_screenwidth(), self.winfo_screenheight()
        self.steps = [
            ('network', '1. Network', self.step_network),
            ('clock', '2. Clock sync (NTP)', self.step_clock),
            ('gpsdo', '3. GPSDO detection', self.step_gpsdo),
            ('setup', '4. PSWS setup data', self.step_setup),
            ('fldigi_cfg', '5. fldigi configuration', self.step_fldigi_config),
            ('gpsdo_freq', '6. GPSDO reference frequency', self.step_gpsdo_freq),
            ('fldigi', '7. fldigi (after GPS lock)', self.step_fldigi),
            ('doppler', '8. Doppler display', self.step_doppler),
        ]
        try:
            psws_setup.ensure_directories()       # so ~/PSWS/Sstat exists for the event log
            dir_error = None
        except OSError as err:
            dir_error = err
        self._build_ui()
        self.protocol('WM_DELETE_WINDOW', self.on_close)
        self._place_initial()
        if dir_error:
            self._append_log(f'WARNING: cannot create the PSWS directories: {dir_error}')
        self._check_date()                        # first line of the log: Date YYYY-MM-DD

        self.after(100, self._drain_events)
        self.after(1000, self._tick)
        threading.Thread(target=self._status_loop, name='status', daemon=True).start()
        self.after(500, self.start_sequence)

    # ------------------------------------------------------------------ UI
    def _build_ui(self):
        root = ttk.Frame(self, padding=10)
        root.pack(fill='both', expand=True)

        header = ttk.Frame(root)
        header.pack(fill='x')
        self.header_frame = header
        # The clock is packed first: pack gives space in packing order, so it keeps its
        # room however wide the title block is.
        self.utc_var = tk.StringVar()
        ttk.Label(header, textvariable=self.utc_var,
                  font=('Monospace', 11)).pack(side='right', padx=(10, 0))
        logo = make_logo_label(header)
        if logo is not None:
            logo.pack(side='left', padx=(0, 10))
        titles = ttk.Frame(header)
        titles.pack(side='left')
        ttk.Label(titles, text='PSWS Grape1 Monitor',
                  font=('TkDefaultFont', 16, 'bold')).pack(anchor='w')
        ttk.Label(titles, foreground='gray40',
                  text='HamSCI Personal Space Weather Station').pack(anchor='w')

        # Startup sequence table
        box = ttk.LabelFrame(root, text='Startup sequence', padding=6)
        box.pack(fill='x', pady=(10, 0))
        self.startup_box = box
        self.tree = ttk.Treeview(box, columns=('status', 'detail'),
                                 height=len(self.steps), selectmode='none')
        self.tree.heading('#0', text='Step')
        self.tree.heading('status', text='Status')
        self.tree.heading('detail', text='Detail')
        self.tree.column('#0', width=250, stretch=False)
        self.tree.column('status', width=100, stretch=False)
        self.tree.column('detail', width=440)
        for state, color in STATE_COLOR.items():
            self.tree.tag_configure(state, foreground=color)
        for key, title, _ in self.steps:
            self.tree.insert('', 'end', iid=key, text=title,
                             values=(STATE_TEXT['pending'], ''), tags=('pending',))
        self.tree.pack(fill='x')

        # Live status
        live = ttk.LabelFrame(root, text='Live status', padding=6)
        live.pack(fill='x', pady=(10, 0))
        self.status_labels = {}
        for row, (key, name) in enumerate(STATUS_ROWS):
            ttk.Label(live, text=name + ':', width=16, anchor='e').grid(
                row=row, column=0, sticky='e', padx=(0, 8))
            label = ttk.Label(live, text='-', anchor='w', wraplength=660, justify='left')
            label.grid(row=row, column=1, sticky='w')
            self.status_labels[key] = label

        # Buttons
        buttons = ttk.Frame(root)
        buttons.pack(fill='x', pady=10)
        self.buttons_frame = buttons
        self.btn_start = ttk.Button(buttons, text='Restart', command=self.start_sequence)
        self.btn_start.pack(side='left', padx=(0, 6))
        self.btn_setup = ttk.Button(buttons, text='Run Setup...', command=self.run_setup)
        self.btn_setup.pack(side='left', padx=6)
        ttk.Button(buttons, text='Stop programs', command=self.stop_programs).pack(
            side='left', padx=6)
        ttk.Button(buttons, text='Close', command=self.on_close).pack(side='right')
        self.btn_detail = ttk.Button(buttons, text='Show less', command=self.toggle_detail)
        self.btn_detail.pack(side='right', padx=6)
        checks = ttk.Frame(buttons)
        checks.pack(side='right', padx=6)
        self.audio_var = tk.BooleanVar(value=False)
        if HAS_AUDIO_MONITOR:
            ttk.Checkbutton(checks, text='Audio', variable=self.audio_var,
                            command=self.on_audio_toggle).pack(anchor='w')
        self.lock_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(checks, text='Lock WF cursor', variable=self.lock_var,
                        command=self.on_lock_toggle).pack(anchor='w')

        # Event log
        logbox = ttk.LabelFrame(root, text='Event log (UTC)', padding=6)
        logbox.pack(fill='both', expand=True)
        self.logbox = logbox
        self.log_text = tk.Text(logbox, height=9, wrap='word', state='disabled',
                                font=('Monospace', 9))
        scroll = ttk.Scrollbar(logbox, command=self.log_text.yview)
        self.log_text.configure(yscrollcommand=scroll.set)
        scroll.pack(side='right', fill='y')
        self.log_text.pack(side='left', fill='both', expand=True)

    def _place_initial(self):
        """Start in the bottom-left corner of the screen, clear of the taskbar."""
        self.update_idletasks()
        width = max(self.winfo_reqwidth(), 820)
        height = max(self.winfo_reqheight(), 700)
        w, h, x, y = fit_corner(self.winfo_screenwidth(), self.winfo_screenheight(),
                                width, height, 'bottom-left')
        self.geometry(f'{w}x{h}+{x}+{y}')
        self.update_idletasks()
        self.deiconify()

    def _apply_geometry(self, geom):
        """Set size and position.  See REMAP_FOR_PLACEMENT."""
        if REMAP_FOR_PLACEMENT:
            self.withdraw()
            self.geometry(geom)
            self.update_idletasks()
            self.deiconify()
        else:
            self.geometry(geom)

    def _clear_lock_commands(self):
        for path in (LOCK_CMD_FILE, UNLOCK_CMD_FILE, AUDIO_ON_FILE, AUDIO_OFF_FILE):
            try:
                os.unlink(path)
            except OSError:
                pass

    def on_lock_toggle(self):
        """Ask the fldigi analysis modem to lock or unlock its waterfall carrier.  Each
        request is a file the modem removes after acting on it.  The modem always starts
        locked, so the checkbox is set again whenever fldigi is (re)started."""
        locked = self.lock_var.get()
        if not self._alive('fldigi'):
            self.lock_var.set(True)
            self._append_log('fldigi is not running - the waterfall cursor is locked when '
                             'it starts')
            return
        want, other = (LOCK_CMD_FILE, UNLOCK_CMD_FILE) if locked else (UNLOCK_CMD_FILE,
                                                                       LOCK_CMD_FILE)
        try:
            self._send_command(want, other)
        except OSError as err:
            self._append_log(f'WARNING: could not send the lock request: {err}')
            self.lock_var.set(not locked)
            return
        self._append_log('Waterfall cursor ' + ('locked to the saved carrier' if locked
                                                 else 'unlocked - it can be moved'))

    def _send_command(self, want, other):
        """Create the command file `want` for fldigi (and remove `other`)."""
        os.makedirs(os.path.dirname(want), exist_ok=True)
        try:
            os.unlink(other)
        except OSError:
            pass
        with open(want, 'w'):
            pass

    def on_audio_toggle(self):
        """Ask fldigi to start / stop playing the receiver audio on its monitor device.
        fldigi always starts with it off, so the box is cleared when fldigi is not
        running."""
        on = self.audio_var.get()
        if not self._alive('fldigi'):
            self.audio_var.set(False)
            self._append_log('fldigi is not running - the audio is off when it starts')
            return
        try:
            self._send_command(*((AUDIO_ON_FILE, AUDIO_OFF_FILE) if on
                                 else (AUDIO_OFF_FILE, AUDIO_ON_FILE)))
        except OSError as err:
            self._append_log(f'WARNING: could not send the audio request: {err}')
            self.audio_var.set(not on)
            return
        self._append_log('Receiver audio ' + ('requested on the fldigi monitor device '
                         '(see fldigi Configure / Soundcard / Devices)' if on else 'off'))

    def toggle_detail(self):
        """Hide / show the Startup sequence and Event log panels.  The window's bottom
        edge stays where it is, so it shrinks and grows upward."""
        parsed = parse_geometry(self.geometry())
        if self.detail_shown:
            if parsed:
                self._full_height = parsed[1]
            self.startup_box.pack_forget()
            self.logbox.pack_forget()
            self.minsize(820, 1)
            self.btn_detail.configure(text='Show more')
        else:
            self.startup_box.pack(fill='x', pady=(10, 0), after=self.header_frame)
            self.logbox.pack(fill='both', expand=True, after=self.buttons_frame)
            self.minsize(820, 600)
            self.btn_detail.configure(text='Show less')
        self.detail_shown = not self.detail_shown

        self.update_idletasks()
        width = parsed[0] if parsed else self.winfo_width()
        height = (self.winfo_reqheight() if not self.detail_shown
                  else (self._full_height or self.winfo_reqheight()))
        width, height, _, _ = fit_corner(self.winfo_screenwidth(), self.winfo_screenheight(),
                                         width, height)
        if parsed:
            _, old_h, x, y = parsed
            y = max(PANEL_TOP_PX + TITLEBAR_PX, y + old_h - height)
            self._apply_geometry(f'{width}x{height}+{x}+{y}')
        else:
            self._apply_geometry(f'{width}x{height}')

    # ----------------------------------------------- GUI-thread display helpers
    def _append_log(self, text, stamp=None):
        """Add a line to the event log window and to the event log file (GUI thread only)."""
        stamp = stamp or time.strftime('%H:%M:%S', time.gmtime())
        line = f'[{stamp}] {text}'
        self._show_log_line(line)
        try:
            with open(self.event_log_path, 'a') as f:
                f.write(line + '\n')
        except OSError as err:
            if not self._log_error_shown:
                self._log_error_shown = True
                self._show_log_line(f'[{stamp}] WARNING: cannot write '
                                    f'{self.event_log_path}: {err}')

    def _show_log_line(self, line):
        self.log_text.configure(state='normal')
        self.log_text.insert('end', line + '\n')
        if int(self.log_text.index('end-1c').split('.')[0]) > 1000:
            self.log_text.delete('1.0', '200.0')
        self.log_text.see('end')
        self.log_text.configure(state='disabled')

    def _check_date(self, now=None):
        """Write 'Date YYYY-MM-DD' to the log at program start and again at 00:00:00 UTC."""
        today = time.strftime('%Y-%m-%d', time.gmtime(now))
        if today != self._log_date:
            first = self._log_date is None
            self._log_date = today
            self._append_log(f'Date {today}', stamp=None if first else '00:00:00')

    def _set_step(self, key, state, detail=''):
        self.step_states[key] = state
        self.tree.item(key, values=(STATE_TEXT[state], detail), tags=(state,))

    def _set_status(self, key, text, level='info'):
        self.status_labels[key].configure(text=text, foreground=LEVEL_COLOR[level])

    def _on_gps(self, locked, when, detail=''):
        stamp = time.strftime('%H:%M:%S', time.gmtime(when))
        if locked is True:
            text, level = 'GPS LOCKED', 'ok'
        elif locked is False:
            text, level = 'NOT LOCKED', 'bad'
        else:
            text, level = 'unknown (no status available)', 'warn'
        extra = f'   {detail}' if detail else ''
        self._set_status('gps', f'{text}{extra}   (updated {stamp} UTC)', level)
        if locked != self.last_gps:
            self._append_log(f'GPS lock status: {text}' + (f' - {detail}' if detail else ''))
            if self.last_gps is True and locked is not True and self._alive('fldigi'):
                self._append_log('WARNING: GPS lock lost while fldigi is running')
        self.last_gps = locked

    def _on_ntp(self, synced):
        if synced:
            self._set_status('clock', 'Synchronized to NTP', 'ok')
            if self.ntp_ok is not True:
                self._append_log('Clock: synchronized to NTP'
                                 + (' (recovered)' if self.ntp_ok is False else ''))
            if self.step_states.get('clock') == 'warn':
                self._set_step('clock', 'ok', 'System clock synchronized to NTP (late)')
        else:
            self._set_status('clock', 'NOT synchronized - waiting for NTP', 'warn')
            if self.ntp_ok is not False:
                self._append_log('Clock: NOT synchronized to NTP')
        self.ntp_ok = synced

    def _on_network(self, desc, reason=''):
        if desc:
            self._set_status('network', desc, 'ok')
            if self.net_ok is False:
                self._append_log(f'Network: connection restored - {desc}')
            elif self.net_ok is True and desc != self.net_desc:
                self._append_log(f'Network: changed - {desc}')
            self.net_ok, self.net_desc = True, desc
        else:
            self._set_status('network', 'No network connection', 'bad')
            if self.net_ok is not False:
                self._append_log('Network: NO CONNECTION' + (f' ({reason})' if reason else ''))
            self.net_ok, self.net_desc = False, None

    def _drain_events(self):
        self.after(100, self._drain_events)    # reschedule first: dialogs may block below
        while True:
            try:
                ev = self.events.get_nowait()
            except queue.Empty:
                break
            kind = ev[0]
            if kind == 'log':
                self._append_log(ev[1])
            elif kind == 'step':
                self._set_step(*ev[1:])
            elif kind == 'status':
                self._set_status(*ev[1:])
            elif kind == 'network':
                self._on_network(*ev[1:])
            elif kind == 'gps':
                self._on_gps(*ev[1:])
            elif kind == 'ntp':
                self._on_ntp(*ev[1:])
            elif kind == 'call':
                ev[1]()

    def _tick(self):
        self.after(1000, self._tick)
        self.utc_var.set(time.strftime('%Y-%m-%d  %H:%M:%S UTC', time.gmtime()))
        self._check_date()
        if os.path.exists(RESTART_FLAG):
            self._restart_for_update()
        if not self._alive('fldigi') and (not self.lock_var.get() or self.audio_var.get()):
            self.lock_var.set(True)           # fldigi ended: its next start is locked,
            self.audio_var.set(False)         # with the audio monitor off
            self._clear_lock_commands()
        now = time.time()
        for name in ('fldigi', 'doppler'):
            text, level = self._program_status(name, now)
            self._set_status(name, text, level)
            proc = self.procs.get(name)
            if (level == 'bad' and proc is not None and name not in self.stopped
                    and name not in self.reported_exit):
                self.reported_exit.add(name)
                self._append_log(f'WARNING: {name} exited unexpectedly '
                                 f'(code {proc.returncode})')
        busy = self.seq_thread is not None and self.seq_thread.is_alive()
        for button in (self.btn_start, self.btn_setup):
            button.state(['disabled'] if busy else ['!disabled'])

    def _program_status(self, name, now):
        """(text, level) for the fldigi and Doppler rows of Live status.  The analysis
        file names follow the UTC date, so they change by themselves at midnight."""
        proc = self.procs.get(name)
        if name in self.stopped:
            return 'stopped', 'info'
        if proc is None:
            return 'not started', 'info'
        if proc.poll() is not None:
            return f'EXITED (code {proc.returncode})', 'bad'
        if name == 'fldigi':
            today = analysis_filename(now)
            if self.simulate or os.path.exists(os.path.join(SRAW_DIR, today)):
                return f'Writing file: {today}', 'ok'
            return f'Waiting for {today} ...', 'warn'
        if self.simulate:
            names = [analysis_filename(now - 86400), analysis_filename(now)]
        else:
            names = analysis_files(now)
        if names:
            return 'Reading files: ' + ', '.join(names), 'ok'
        return 'Waiting for analysis files ...', 'warn'

    # --------------------------------------------------- worker-thread helpers
    def post(self, *event):
        self.events.put(event)

    def sleep(self, seconds):
        """Interruptible sleep for worker threads."""
        if self.cancel.wait(seconds):
            raise StepCancelled()

    def call_in_ui(self, fn):
        """Run fn() on the GUI thread and return its result (used for dialogs)."""
        result, done = {}, threading.Event()

        def runner():
            try:
                result['value'] = fn()
            except Exception as err:
                result['error'] = err
            finally:
                done.set()

        self.post('call', runner)
        while not done.wait(0.2):
            if self.cancel.is_set():
                raise StepCancelled()
        if 'error' in result:
            raise result['error']
        return result.get('value')

    def _alive(self, name):
        proc = self.procs.get(name)
        return proc is not None and proc.poll() is None

    def _launch(self, name, command):
        try:
            proc = subprocess.Popen(command, start_new_session=True,
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError as err:
            raise RuntimeError(f'could not start {command[0]}: {err.strerror or err}')
        self.procs[name] = proc
        self.stopped.discard(name)
        self.reported_exit.discard(name)
        self.sleep(1.5)
        if proc.poll() is not None:
            raise RuntimeError(f'{name} exited immediately with exit code {proc.returncode} '
                               f'(run {command[0]} in a terminal to see why)')
        return proc

    def _status_loop(self):
        """Background refresh of network and clock status."""
        n = 0
        while not self.closing.is_set():
            self.post('ntp', True if self.simulate else ntp_synchronized())
            if n % 3 == 0:
                reason = ''
                try:
                    desc = ('Simulated Ethernet eth0 - 192.0.2.10' if self.simulate
                            else active_connection())
                except Exception as err:
                    desc, reason = None, str(err)
                self.post('network', desc, reason)
            n += 1
            self.closing.wait(5)

    # ------------------------------------------------------------ sequencing
    def start_sequence(self, keys=None, force_setup=False, follow_up=None):
        """Run the startup steps in `keys` (default: all) on a worker thread.  `follow_up`
        steps are added after the 'setup' step, but only if setup changed a setting."""
        if self.seq_thread is not None and self.seq_thread.is_alive():
            return
        self.cancel.clear()
        all_keys = [k for k, _, _ in self.steps]
        keys = keys or all_keys
        if keys == all_keys:
            self.results.clear()
            for key in all_keys:
                self.post('step', key, 'pending', '')
        self.force_setup = force_setup
        self.setup_changed = False
        self.seq_thread = threading.Thread(target=self._run_steps, args=(keys, follow_up),
                                           name='startup', daemon=True)
        self.seq_thread.start()

    def run_setup(self):
        """Run the setup form.  If it changed any setting, fldigi and the Doppler plot are
        stopped and steps 5-8 run again, so the GPSDO and fldigi use the new values."""
        self.start_sequence(['setup'], force_setup=True,
                            follow_up=['fldigi_cfg', 'gpsdo_freq', 'fldigi', 'doppler'])

    def _run_steps(self, keys, follow_up=None):
        titles = {k: t for k, t, _ in self.steps}
        funcs = {k: f for k, _, f in self.steps}
        keys = list(keys)
        self.post('log', 'Startup sequence started' if follow_up is None
                  else 'Running PSWS setup')
        completed, index = True, 0
        while index < len(keys):
            if self.cancel.is_set():
                completed = False
                break
            key = keys[index]
            index += 1
            missing = [d for d in DEPENDS.get(key, []) if self.results.get(d) not in ('ok', 'warn')]
            if missing:
                self.results[key] = 'skipped'
                self.post('step', key, 'skipped', 'needs: ' + ', '.join(missing))
                continue
            self.post('step', key, 'running', '')
            try:
                state, detail = funcs[key]()
            except StepCancelled:
                self.post('step', key, 'pending', 'cancelled')
                self.post('log', 'Startup sequence cancelled')
                return
            except Exception as err:
                state, detail = 'fail', f'{type(err).__name__}: {err}'
            self.results[key] = state
            self.post('step', key, state, detail)
            self.post('log', f'{titles[key]}: {detail}')
            if key == 'setup' and follow_up:
                if self.setup_changed:
                    keys.extend(follow_up)
                else:
                    self.post('log', 'Setup unchanged - fldigi and the GPSDO left as they are')
                follow_up = None
        if completed:
            self.post('log', 'Startup sequence finished - monitoring')

    # ----------------------------------------------------------------- steps
    def step_network(self):
        if self.simulate:
            return 'ok', 'Simulated Ethernet'
        conn = active_connection()
        if conn:
            return 'ok', conn
        devices = nm_devices()
        if not devices:
            return 'fail', 'No Ethernet or Wi-Fi interfaces found'

        for d in (d for d in devices if d['type'] == 'ethernet'):
            self.post('step', 'network', 'running', f"Trying {d['device']} ...")
            rc, _, _ = run_cmd(['nmcli', 'device', 'connect', d['device']], timeout=30)
            if rc == 0:
                for _ in range(10):
                    self.sleep(1)
                    conn = active_connection()
                    if conn:
                        return 'ok', conn

        if not any(d['type'] == 'wifi' for d in devices):
            return 'fail', 'No network connection and no Wi-Fi interface'
        run_cmd(['nmcli', 'radio', 'wifi', 'on'])
        error = ''
        while True:
            self.post('step', 'network', 'running', 'Scanning for Wi-Fi networks ...')
            networks = wifi_scan()
            creds = self.call_in_ui(lambda: WifiDialog(self, networks, error).show())
            if creds is None:
                return 'warn', 'No network connection (Wi-Fi setup skipped)'
            ssid, password, hidden = creds
            self.post('step', 'network', 'running', f'Connecting to {ssid} ...')
            ok, message = wifi_connect(ssid, password, hidden)
            if ok:
                return 'ok', active_connection() or f'Wi-Fi {ssid}'
            error = f'Could not connect to {ssid}: {message}'
            self.post('log', error)

    def step_clock(self):
        if self.simulate:
            return 'ok', 'Simulated: NTP synchronized'
        start = time.time()
        while time.time() - start < NTP_WAIT_SECONDS:
            if ntp_synchronized():
                return 'ok', 'System clock synchronized to NTP'
            waited = int(time.time() - start)
            self.post('step', 'clock', 'running',
                      f'Waiting for NTP sync ... {waited} s of {NTP_WAIT_SECONDS} s')
            self.sleep(1)
        try:
            remote, offset = time_gov_offset()
        except Exception as err:
            return 'warn', (f'Not synchronized after {NTP_WAIT_SECONDS} s; '
                            f'time.gov unreachable ({err})')
        return 'warn', (f'Not synchronized; time.gov says {remote:%H:%M:%S} UTC '
                        f'(system clock is off by {-offset:+.0f} s, +/-1 s). '
                        f'Still waiting for NTP.')

    def step_gpsdo(self):
        if self.gps_poller is not None and self.gps_poller.is_alive():
            return 'ok', f'{self.gps_device.name} on {self.gps_device.port}'
        found, seen = detect_gpsdo(self.simulate)
        if not found:
            self.post('status', 'gpsdo', 'Not detected', 'bad')
            return 'fail', 'No supported GPSDO found. ' + '; '.join(seen)
        device = found[0]
        if len(found) > 1:
            self.post('log', f'{len(found)} GPSDOs found; using {device.name} on {device.port}')
        device.on_log = lambda text: self.post('log', text)
        device.open()
        self.gps_device = device
        self.gps_poller = GpsPoller(device, self.post)
        self.gps_poller.start()
        text = f'{device.name} on {device.port}'
        self.post('status', 'gpsdo', text, 'ok')
        return 'ok', f'{text}; {device.poll_note}'

    def _run_setup_form(self):
        proc = subprocess.Popen([sys.executable, str(SETUP_SCRIPT)])
        try:
            while proc.poll() is None:
                self.sleep(0.5)
        except StepCancelled:
            proc.terminate()
            raise

    def _post_station(self):
        info = psws_setup.load_station_info()
        self.post('status', 'station',
                  f"{info['call']}   node {info['node']}   grid {info['grid']}   "
                  f"WWV {info['beaconfreq']}", 'ok')

    def step_setup(self):
        ok, problems = psws_setup.check_setup()
        if ok and not self.force_setup:
            self._post_station()
            return 'ok', 'Setup data found'
        for problem in problems:
            self.post('log', f'Setup check: {problem}')
        first_time = not ok                        # there was no valid setup before
        before = psws_setup.load_station_info()
        while True:
            self.post('step', 'setup', 'running', 'Waiting for the PSWS setup form ...')
            self._run_setup_form()
            self.force_setup = False
            ok, problems = psws_setup.check_setup()
            if ok:
                self._post_station()
                after = psws_setup.load_station_info()
                names = {f['key']: f['label'] for f in psws_setup.FIELDS}
                names['grid'] = 'Grid Square'
                changed = [names.get(k, k) for k in after if after[k] != before.get(k)]
                if first_time:
                    self.setup_changed = True
                    return 'ok', 'Setup data collected'
                if not changed:
                    return 'ok', 'Setup unchanged'
                self.setup_changed = True
                self._stop_for_new_setup(changed)
                return 'ok', 'Setup changed: ' + ', '.join(changed)
            for problem in problems:
                self.post('log', f'Setup check: {problem}')
            message = ('Setup data is incomplete:\n\n' + '\n'.join(problems[:8])
                       + '\n\nRun setup again?')
            if not self.call_in_ui(lambda: messagebox.askretrycancel(
                    'PSWS setup incomplete', message, parent=self)):
                return 'fail', f'Setup incomplete ({len(problems)} problem(s))'

    def _stop_for_new_setup(self, changed):
        """fldigi and the Doppler plot must stop before the new settings are applied.  fldigi
        is allowed to exit completely first: it rewrites fldigi.prefs when it quits, which
        would undo the edit made in step 5."""
        running = [n for n in ('fldigi', 'doppler') if self._alive(n)]
        if not running:
            return
        self.post('log', 'Setup changed (' + ', '.join(changed) + ') - stopping fldigi and '
                  'the Doppler plot, then applying the new settings')
        for name in running:
            self.post('step', name, 'pending', 'restarting after the setup change')
        killed = self.stop_processes(running)[1]
        for name in killed:
            self.post('log', f'{name} did not exit when asked - it was killed')

    def step_fldigi_config(self):
        info = psws_setup.load_station_info()
        info['screen_w'], info['screen_h'] = self.screen_w, self.screen_h
        try:
            message = configure_fldigi(info, lambda text: self.post('log', text))
        except NotImplementedError:
            return 'warn', 'fldigi configuration not implemented'
        if self._alive('fldigi'):
            self.post('log', 'fldigi is running - restart it to pick up the new configuration')
        return 'ok', message or 'fldigi configuration updated'

    def step_gpsdo_freq(self):
        info = psws_setup.load_station_info()
        hz = gpsdo_reference_hz(info['beaconfreq'])
        target = f"{hz:,} Hz (WWV {info['beaconfreq']} - 1 kHz)"
        try:
            result = self.gps_device.set_frequency_hz(hz)
        except NotImplementedError:
            return 'warn', f'GPSDO programming not implemented. Target: {target}'
        return 'ok', f'Reference frequency set to {target}' + (f' - {result}' if result else '')

    def step_fldigi(self):
        if self._alive('fldigi'):
            return 'ok', f"Already running (pid {self.procs['fldigi'].pid})"
        if self.simulate:
            command, version = FAKE_PROGRAM, 'simulated fldigi'
        else:
            path, version = find_fldigi()                  # fail early if there is none
            command = [path] + FLDIGI_ARGS
            self.post('log', f'fldigi to launch: {path} ({version})')
        start = time.time()
        while self.gps_poller.locked is not True:
            self.post('step', 'fldigi', 'running',
                      f'Waiting for GPS lock ... {int(time.time() - start)} s')
            self.sleep(1)
        self.post('log', 'GPS locked - launching fldigi')
        self._clear_lock_commands()           # a new fldigi session always starts locked
        proc = self._launch('fldigi', command)
        return 'ok', f'Launched {version} (pid {proc.pid})'

    def step_doppler(self):
        if self._alive('doppler'):
            return 'ok', f"Already running (pid {self.procs['doppler'].pid})"
        command = DOPPLER_COMMAND + (['--demo'] if self.simulate else [])
        proc = self._launch('doppler', command)
        return 'ok', f'Launched (pid {proc.pid})'

    # --------------------------------------------------------------- buttons
    def stop_processes(self, names, timeout=8.0):
        """Ask the named programs to quit and wait for them; any still running after
        `timeout` seconds is killed.  Returns (names stopped, names that had to be killed).
        Safe to call from any thread."""
        procs = []
        for name in names:
            proc = self.procs.get(name)
            if proc is not None and proc.poll() is None:
                self.stopped.add(name)
                try:
                    proc.terminate()
                except OSError:
                    pass
                procs.append((name, proc))
        killed = []
        deadline = time.time() + timeout
        for name, proc in procs:
            try:
                proc.wait(max(0.1, deadline - time.time()))
            except subprocess.TimeoutExpired:
                killed.append(name)
                try:
                    proc.kill()
                    proc.wait(2)
                except (OSError, subprocess.TimeoutExpired):
                    pass
        return [n for n, _ in procs], killed

    def stop_programs(self):
        self.cancel.set()                      # also ends a running startup sequence
        for name in ('fldigi', 'doppler'):
            proc = self.procs.get(name)
            if proc is not None and proc.poll() is None:
                proc.terminate()
                self.stopped.add(name)
                self._append_log(f'{name} stopped')
                self.after(5000, lambda p=proc: p.poll() is None and p.kill())

    def _restart_for_update(self):
        """A software update was installed (PSWSupdate.sh): stop fldigi and the Doppler
        plot, then replace this process by a fresh copy of the monitor, which runs the
        new code in the same terminal and display session."""
        if self._restarting:
            return
        self._restarting = True
        try:
            os.remove(RESTART_FLAG)
        except OSError:
            pass
        self.cancel.set()                          # stop a running startup sequence
        self.closing.set()
        running = [n for n in ('fldigi', 'doppler') if self._alive(n)]
        self._append_log('Software update installed - stopping '
                         + (' and '.join(running) if running else 'nothing else')
                         + ', then restarting the monitor')
        self.update()
        for name in self.stop_processes(running)[1]:
            self._append_log(f'{name} did not exit when asked - it was killed')
        if self.gps_poller is not None:
            self.gps_poller.stop()
        try:
            os.execv(sys.executable, [sys.executable] + sys.argv)
        except OSError as err:                     # the monitor keeps running (old code)
            self._append_log(f'WARNING: could not restart the monitor: {err}')
            self._restarting = False
            self.closing.clear()

    def on_close(self):
        running = [n for n in ('fldigi', 'doppler') if self._alive(n)]
        if running:
            pretty = {'fldigi': 'fldigi', 'doppler': 'the Doppler plot'}
            if not CloseDialog(self, [pretty[n] for n in running]).show():
                return
            self.cancel.set()                      # stop a running startup sequence
            self._append_log('Closing - stopping ' + ' and '.join(running))
            self.update()
            killed = self.stop_processes(running)[1]
            for name in killed:
                self._append_log(f'{name} did not exit when asked - it was killed')
        self.cancel.set()
        self.closing.set()
        if self.gps_poller is not None:
            self.gps_poller.stop()
        self.destroy()


def main():
    parser = argparse.ArgumentParser(description='PSWS Grape1 monitor console')
    parser.add_argument('--simulate', action='store_true',
                        help='fake the network, NTP, GPSDO and fldigi so the GUI can be '
                             'tested on any computer')
    args = parser.parse_args()
    MonitorApp(simulate=args.simulate).mainloop()


if __name__ == '__main__':
    main()
