#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
PSWS Grape1 monitor console
===========================
Runs on a dedicated Raspberry Pi 4B.  At boot it:

  1. finds a network (Ethernet / Wi-Fi) and connects, prompting for Wi-Fi credentials
  2. waits up to 60 s for the system clock to sync to NTP (time.gov as a fallback reference)
  3. detects the GPSDO (Leo Bodnar or TAPR MVR), opens its serial port and starts a
     thread that polls the GPS lock status every 30 s
  4. checks whether PSWSsetupForm has been run, and launches it if not
  5. writes the station data into the fldigi configuration              (STUB)
  6. programs the GPSDO to (WWV beacon frequency - 1 kHz)               (STUB)
  7. waits for GPS lock, then launches fldigi
  8. launches the Doppler display

and then keeps showing system status.

Run with --simulate to test the GUI on any computer (fakes network, NTP, GPSDO, fldigi).

Needs:  sudo apt install python3-tk python3-serial     (NetworkManager/nmcli is standard
        on Raspberry Pi OS).  Keep all PSWS*.py files and hamsci_logo.png in one folder.
"""

import argparse
import email.utils
import queue
import subprocess
import sys
import threading
import time
import urllib.request
from datetime import datetime, timezone
import tkinter as tk
from tkinter import ttk, messagebox

import PSWSsetupForm as psws_setup
from psws_common import APP_DIR, gpsdo_reference_hz, make_logo_label, set_window_icon

# ======================================================================
#  SETTINGS
# ======================================================================
NTP_WAIT_SECONDS = 60          # then fall back to time.gov
GPS_POLL_SECONDS = 30

SETUP_SCRIPT = APP_DIR / 'PSWSsetupForm.py'
DOPPLER_SCRIPT = APP_DIR / 'PSWSdoppler.py'

# TODO: path and command line options for the customized fldigi (to be supplied)
FLDIGI_COMMAND = ['fldigi']
DOPPLER_COMMAND = [sys.executable, str(DOPPLER_SCRIPT)]

# Used by --simulate in place of fldigi
FAKE_PROGRAM = [sys.executable, '-c', 'import time; time.sleep(1e9)']

# GPSDO USB identification.  VERIFY these on the real hardware with:
#     lsusb        and        python3 -m serial.tools.list_ports -v
# A port matches if its USB vendor/product ID matches OR any keyword appears in the
# port's manufacturer / product / description text.
KNOWN_GPSDOS = [
    dict(kind='leo_bodnar', name='Leo Bodnar Mini Precision GPS Reference Clock',
         vid=0x1DD2, pid=None, keywords=('bodnar',)),            # vid believed - verify
    dict(kind='tapr_mvr', name='TAPR MVR GPSDO',
         vid=None, pid=None, keywords=('tapr', 'mvr')),          # fill in vid/pid
]

# Serial port settings per GPSDO type (placeholders - set the real values)
SERIAL_SETTINGS = {
    'leo_bodnar': dict(baudrate=9600),
    'tapr_mvr': dict(baudrate=9600),
}

# Step dependencies: a step is skipped unless these finished OK/warning
DEPENDS = {
    'fldigi_cfg': ['setup'],
    'gpsdo_freq': ['setup', 'gpsdo'],
    'fldigi': ['setup', 'gpsdo', 'gpsdo_freq'],
    'doppler': ['fldigi'],
}


# ======================================================================
#  STUBS - COMPLETE THESE WITH THE DETAILS YOU SUPPLY
# ======================================================================
def configure_fldigi(info, log):
    """Step 5: write the station data into the fldigi configuration files.

    info : dict of strings from PSWSsetupForm.load_station_info():
           node, call, lat, lon, elev, city, freq, beaconfreq, radio, radioid,
           ant, sys, grid
    log  : call log('text') to add a line to the monitor's event log
    Return a short status string.  Raise NotImplementedError until implemented."""
    raise NotImplementedError


class GpsdoDevice:
    """The GPSDO's serial port.  Any access to self.serial must hold self.lock so the
    polling thread and the frequency-programming step never collide."""

    def __init__(self, kind, name, port, simulated=False):
        self.kind, self.name, self.port = kind, name, port
        self.simulated = simulated
        self.serial = None
        self.lock = threading.RLock()
        self._t0 = time.time()

    def open(self):
        """Open the correct serial port (settings from SERIAL_SETTINGS)."""
        if self.simulated:
            return
        import serial                                  # pyserial
        with self.lock:
            self.serial = serial.Serial(self.port, timeout=2, **SERIAL_SETTINGS[self.kind])

    def close(self):
        with self.lock:
            if self.serial is not None:
                try:
                    self.serial.close()
                except Exception:
                    pass
                self.serial = None

    def poll_lock_status(self):
        """Return True (GPS locked), False (not locked) or None (unknown)."""
        with self.lock:
            if self.simulated:
                return (time.time() - self._t0) > 10
            if self.kind == 'leo_bodnar':
                return self._poll_leo_bodnar()
            return self._poll_tapr_mvr()

    def set_frequency_hz(self, hz):
        """Program the GPSDO output frequency.  Raise NotImplementedError until done."""
        with self.lock:
            if self.simulated:
                return
            if self.kind == 'leo_bodnar':
                return self._set_leo_bodnar(hz)
            return self._set_tapr_mvr(hz)

    # ---- device specific code goes here; self.serial is the open serial.Serial ----
    def _poll_leo_bodnar(self):
        return None                                    # TODO

    def _poll_tapr_mvr(self):
        return None                                    # TODO

    def _set_leo_bodnar(self, hz):
        raise NotImplementedError                      # TODO

    def _set_tapr_mvr(self, hz):
        raise NotImplementedError                      # TODO


# ======================================================================
#  HELPERS (network, clock, GPSDO detection)
# ======================================================================
def run_cmd(args, timeout=15):
    """Run a command; returns (returncode, stdout, stderr).  Never raises."""
    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
        return r.returncode, r.stdout, r.stderr
    except FileNotFoundError:
        return 127, '', f'{args[0]}: command not found'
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
    """Returns (list of GpsdoDevice found, list of descriptions of all serial ports seen)."""
    if simulate:
        return [GpsdoDevice('simulated', 'Simulated GPSDO', 'sim', simulated=True)], []
    try:
        from serial.tools import list_ports
    except ImportError:
        raise RuntimeError('pyserial is not installed (sudo apt install python3-serial)')
    ports = list(list_ports.comports())
    found = []
    for p in ports:
        text = ' '.join(filter(None, (p.manufacturer, p.product, p.description))).lower()
        for spec in KNOWN_GPSDOS:
            id_match = (spec['vid'] is not None and p.vid == spec['vid']
                        and spec['pid'] in (None, p.pid))
            if id_match or any(word in text for word in spec['keywords']):
                found.append(GpsdoDevice(spec['kind'], spec['name'], p.device))
                break
    seen = [(f'{p.device} [{p.vid:04x}:{p.pid:04x}] {p.description}' if p.vid is not None
             else f'{p.device} {p.description}') for p in ports]
    return found, seen


# ======================================================================
#  GPS POLLING THREAD
# ======================================================================
class GpsPoller(threading.Thread):
    """Polls the GPSDO every `interval` seconds and reports the lock status."""

    def __init__(self, device, post, interval):
        super().__init__(name='gps-poller', daemon=True)
        self.device, self.post, self.interval = device, post, interval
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
                self.post('log', f'GPSDO poll error: {err}')
            self.locked = locked
            self.post('gps', locked, time.time())
            self.stop_event.wait(self.interval)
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
class StepCancelled(Exception):
    pass


STATE_TEXT = {'pending': '○ pending', 'running': '… running', 'ok': '✓ OK',
              'warn': '! warning', 'fail': '✗ FAILED', 'skipped': '– skipped'}
STATE_COLOR = {'pending': 'gray50', 'running': 'royal blue', 'ok': 'green4',
               'warn': 'dark orange', 'fail': 'red3', 'skipped': 'gray50'}
LEVEL_COLOR = {'ok': 'green4', 'warn': 'dark orange', 'bad': 'red3', 'info': 'gray20'}

STATUS_ROWS = [('station', 'Station'), ('network', 'Network'), ('clock', 'Clock'),
               ('gpsdo', 'GPSDO'), ('gps', 'GPS lock'), ('fldigi', 'fldigi'),
               ('doppler', 'Doppler display')]


class MonitorApp(tk.Tk):
    def __init__(self, simulate=False):
        super().__init__(className='PSWSmonitor')
        self.simulate = simulate
        self.title('PSWS Grape1 Monitor' + ('  [SIMULATION]' if simulate else ''))
        self.minsize(820, 700)
        set_window_icon(self)

        self.events = queue.Queue()        # worker threads -> GUI
        self.cancel = threading.Event()    # stops a running startup sequence
        self.closing = threading.Event()
        self.seq_thread = None
        self.force_setup = False
        self.results = {}                  # step key -> final state (worker thread)
        self.step_states = {}              # step key -> displayed state (GUI thread)
        self.gps_device = None
        self.gps_poller = None
        self.last_gps = None
        self.procs = {}                    # 'fldigi' / 'doppler' -> Popen
        self.stopped = set()
        self.reported_exit = set()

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
        self._build_ui()
        self.protocol('WM_DELETE_WINDOW', self.on_close)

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
        logo = make_logo_label(header)
        if logo is not None:
            logo.pack(side='left', padx=(0, 10))
        titles = ttk.Frame(header)
        titles.pack(side='left')
        ttk.Label(titles, text='PSWS Grape1 Monitor',
                  font=('TkDefaultFont', 16, 'bold')).pack(anchor='w')
        ttk.Label(titles, foreground='gray40',
                  text='Personal Space Weather Station  -  HamSci Great Radio Amateur '
                       'Propagation Experiment').pack(anchor='w')
        self.utc_var = tk.StringVar()
        ttk.Label(header, textvariable=self.utc_var,
                  font=('Monospace', 11)).pack(side='right')

        # Startup sequence table
        box = ttk.LabelFrame(root, text='Startup sequence', padding=6)
        box.pack(fill='x', pady=(10, 0))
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
            label = ttk.Label(live, text='-', anchor='w')
            label.grid(row=row, column=1, sticky='w')
            self.status_labels[key] = label

        # Buttons
        buttons = ttk.Frame(root)
        buttons.pack(fill='x', pady=10)
        self.btn_start = ttk.Button(buttons, text='Start / Resume', command=self.start_sequence)
        self.btn_start.pack(side='left', padx=(0, 6))
        self.btn_setup = ttk.Button(buttons, text='Run Setup...', command=self.run_setup)
        self.btn_setup.pack(side='left', padx=6)
        ttk.Button(buttons, text='Stop programs', command=self.stop_programs).pack(
            side='left', padx=6)
        ttk.Button(buttons, text='Close', command=self.on_close).pack(side='right')

        # Event log
        logbox = ttk.LabelFrame(root, text='Event log (UTC)', padding=6)
        logbox.pack(fill='both', expand=True)
        self.log_text = tk.Text(logbox, height=9, wrap='word', state='disabled',
                                font=('Monospace', 9))
        scroll = ttk.Scrollbar(logbox, command=self.log_text.yview)
        self.log_text.configure(yscrollcommand=scroll.set)
        scroll.pack(side='right', fill='y')
        self.log_text.pack(side='left', fill='both', expand=True)

    # ----------------------------------------------- GUI-thread display helpers
    def _append_log(self, text):
        stamp = time.strftime('%H:%M:%S', time.gmtime())
        self.log_text.configure(state='normal')
        self.log_text.insert('end', f'[{stamp}] {text}\n')
        if int(self.log_text.index('end-1c').split('.')[0]) > 1000:
            self.log_text.delete('1.0', '200.0')
        self.log_text.see('end')
        self.log_text.configure(state='disabled')

    def _set_step(self, key, state, detail=''):
        self.step_states[key] = state
        self.tree.item(key, values=(STATE_TEXT[state], detail), tags=(state,))

    def _set_status(self, key, text, level='info'):
        self.status_labels[key].configure(text=text, foreground=LEVEL_COLOR[level])

    def _on_gps(self, locked, when):
        stamp = time.strftime('%H:%M:%S', time.gmtime(when))
        if locked is True:
            text, level = 'GPS LOCKED', 'ok'
        elif locked is False:
            text, level = 'NOT LOCKED', 'bad'
        else:
            text, level = 'unknown (no status available)', 'warn'
        self._set_status('gps', f'{text}      (polled {stamp} UTC)', level)
        if locked != self.last_gps:
            self._append_log(f'GPS lock status: {text}')
            if self.last_gps is True and locked is not True and self._alive('fldigi'):
                self._append_log('WARNING: GPS lock lost while fldigi is running')
        self.last_gps = locked

    def _on_ntp(self, synced):
        if synced:
            self._set_status('clock', 'Synchronized to NTP', 'ok')
            if self.step_states.get('clock') == 'warn':
                self._set_step('clock', 'ok', 'System clock synchronized to NTP (late)')
                self._append_log('Clock is now synchronized to NTP')
        else:
            self._set_status('clock', 'NOT synchronized - waiting for NTP', 'warn')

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
            elif kind == 'gps':
                self._on_gps(*ev[1:])
            elif kind == 'ntp':
                self._on_ntp(*ev[1:])
            elif kind == 'call':
                ev[1]()

    def _tick(self):
        self.after(1000, self._tick)
        self.utc_var.set(time.strftime('%Y-%m-%d  %H:%M:%S UTC', time.gmtime()))
        for name in ('fldigi', 'doppler'):
            proc = self.procs.get(name)
            if name in self.stopped:
                self._set_status(name, 'stopped', 'info')
            elif proc is None:
                self._set_status(name, 'not started', 'info')
            elif proc.poll() is None:
                self._set_status(name, f'running (pid {proc.pid})', 'ok')
            else:
                self._set_status(name, f'EXITED (code {proc.returncode})', 'bad')
                if name not in self.reported_exit:
                    self.reported_exit.add(name)
                    self._append_log(f'WARNING: {name} exited unexpectedly '
                                     f'(code {proc.returncode})')
        busy = self.seq_thread is not None and self.seq_thread.is_alive()
        for button in (self.btn_start, self.btn_setup):
            button.state(['disabled'] if busy else ['!disabled'])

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
        except FileNotFoundError:
            raise RuntimeError(f'{command[0]} not found - edit {name.upper()}_COMMAND '
                               f'in PSWSmonitor.py')
        self.procs[name] = proc
        self.stopped.discard(name)
        self.reported_exit.discard(name)
        self.sleep(1.5)
        if proc.poll() is not None:
            raise RuntimeError(f'{name} exited immediately (code {proc.returncode})')
        return proc

    def _status_loop(self):
        """Background refresh of network and clock status."""
        n = 0
        while not self.closing.is_set():
            self.post('ntp', True if self.simulate else ntp_synchronized())
            if n % 3 == 0:
                try:
                    desc = ('Simulated Ethernet eth0 - 192.0.2.10' if self.simulate
                            else active_connection())
                except Exception:
                    desc = None
                self.post('status', 'network', desc or 'No network connection',
                          'ok' if desc else 'bad')
            n += 1
            self.closing.wait(5)

    # ------------------------------------------------------------ sequencing
    def start_sequence(self, keys=None, force_setup=False):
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
        self.seq_thread = threading.Thread(target=self._run_steps, args=(keys,),
                                           name='startup', daemon=True)
        self.seq_thread.start()

    def run_setup(self):
        """Re-run the setup form, then re-apply steps 5 and 6."""
        self.start_sequence(['setup', 'fldigi_cfg', 'gpsdo_freq'], force_setup=True)

    def _run_steps(self, keys):
        titles = {k: t for k, t, _ in self.steps}
        funcs = {k: f for k, _, f in self.steps}
        self.post('log', 'Startup sequence started')
        for key in keys:
            if self.cancel.is_set():
                break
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
        else:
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
            return 'fail', ('No supported GPSDO found. Serial ports seen: '
                            + ('; '.join(seen) or 'none'))
        device = found[0]
        if len(found) > 1:
            self.post('log', f'{len(found)} GPSDOs found; using {device.name} on {device.port}')
        device.open()
        self.gps_device = device
        self.gps_poller = GpsPoller(device, self.post, GPS_POLL_SECONDS)
        self.gps_poller.start()
        text = f'{device.name} on {device.port}'
        self.post('status', 'gpsdo', text, 'ok')
        return 'ok', f'{text}; polling every {GPS_POLL_SECONDS} s'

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
        while True:
            self.post('step', 'setup', 'running', 'Waiting for the PSWS setup form ...')
            self._run_setup_form()
            self.force_setup = False
            ok, problems = psws_setup.check_setup()
            if ok:
                self._post_station()
                return 'ok', 'Setup data collected'
            for problem in problems:
                self.post('log', f'Setup check: {problem}')
            message = ('Setup data is incomplete:\n\n' + '\n'.join(problems[:8])
                       + '\n\nRun setup again?')
            if not self.call_in_ui(lambda: messagebox.askretrycancel(
                    'PSWS setup incomplete', message, parent=self)):
                return 'fail', f'Setup incomplete ({len(problems)} problem(s))'

    def step_fldigi_config(self):
        info = psws_setup.load_station_info()
        try:
            message = configure_fldigi(info, lambda text: self.post('log', text))
        except NotImplementedError:
            return 'warn', 'Not implemented yet (stub)'
        if self._alive('fldigi'):
            self.post('log', 'fldigi is running - restart it to pick up the new configuration')
        return 'ok', message or 'fldigi configuration updated'

    def step_gpsdo_freq(self):
        info = psws_setup.load_station_info()
        hz = gpsdo_reference_hz(info['beaconfreq'])
        target = f"{hz:,} Hz (WWV {info['beaconfreq']} - 1 kHz)"
        try:
            self.gps_device.set_frequency_hz(hz)
        except NotImplementedError:
            return 'warn', f'Stub - GPSDO not programmed. Target: {target}'
        return 'ok', f'Reference frequency set to {target}'

    def step_fldigi(self):
        if self._alive('fldigi'):
            return 'ok', f"Already running (pid {self.procs['fldigi'].pid})"
        start = time.time()
        while self.gps_poller.locked is not True:
            self.post('step', 'fldigi', 'running',
                      f'Waiting for GPS lock ... {int(time.time() - start)} s')
            self.sleep(1)
        self.post('log', 'GPS locked - launching fldigi')
        proc = self._launch('fldigi', FAKE_PROGRAM if self.simulate else FLDIGI_COMMAND)
        return 'ok', f'Launched (pid {proc.pid})'

    def step_doppler(self):
        if self._alive('doppler'):
            return 'ok', f"Already running (pid {self.procs['doppler'].pid})"
        command = DOPPLER_COMMAND + (['--demo'] if self.simulate else [])
        proc = self._launch('doppler', command)
        return 'ok', f'Launched (pid {proc.pid})'

    # --------------------------------------------------------------- buttons
    def stop_programs(self):
        self.cancel.set()                      # also ends a running startup sequence
        for name in ('fldigi', 'doppler'):
            proc = self.procs.get(name)
            if proc is not None and proc.poll() is None:
                proc.terminate()
                self.stopped.add(name)
                self._append_log(f'{name} stopped')
                self.after(5000, lambda p=proc: p.poll() is None and p.kill())

    def on_close(self):
        running = [n for n in ('fldigi', 'doppler') if self._alive(n)]
        if running:
            answer = messagebox.askyesnocancel(
                'Close PSWS monitor',
                'Stop fldigi and the Doppler display too?\n\n'
                'Yes = stop them and close\n'
                'No = close only the monitor (they keep running)\n'
                'Cancel = keep the monitor open', parent=self)
            if answer is None:
                return
            if answer:
                for name in running:
                    self.procs[name].terminate()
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
