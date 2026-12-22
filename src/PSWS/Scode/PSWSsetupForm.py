#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Grape Personal Space Weather Station (PSWS) Setup - form version

Form-based conversion of PSWSsetupV1_04.py (original by jcgibbons N8OBJ).

- Creates the ~/PSWS directory structure (same folders and permissions as before)
- Shows the current station information from ~/PSWS/Sinfo in an editable form
- Validates entries with the same rules as the console version
- Saves changed items back to the same files in ~/PSWS/Sinfo
- Recalculates and saves the Grid Square when Lat/Long/Elev change

Leave a field empty and press Save to keep its existing value
(same as pressing <enter> in the console version).
"""

import os
import re
import tkinter as tk
from tkinter import ttk, messagebox

try:
    import maidenhead as mh
except ImportError:          # fall back to a built-in calculation
    mh = None

from psws_common import (BEACON_CHOICES, DEFAULT_BEACON, VERSION,
                         set_window_icon, make_logo_label)

# ~ points to users home directory - usually /home/pi/
HOME = os.path.expanduser('~')

PSWS_DIR = HOME + "/PSWS/"
INFO_DIR = PSWS_DIR + 'Sinfo/'

# (directory, permissions) - same as the console version
DIRECTORIES = [
    (PSWS_DIR,              0o774),
    (PSWS_DIR + 'Srawdata/', 0o764),
    (INFO_DIR,              0o764),
    (PSWS_DIR + 'Scmd/',    0o774),
    (PSWS_DIR + 'Stemp/',   0o764),
    (PSWS_DIR + 'Sstat/',   0o764),
    (PSWS_DIR + 'Scode/',   0o774),
    (PSWS_DIR + 'Splot/',   0o764),
    (PSWS_DIR + 'Sdata/',   0o764),
    (PSWS_DIR + 'Sxfer/',   0o764),
]

LLE_PATH = INFO_DIR + "LatLonElv.txt"
LLE_DEFAULT = '00.000000, -00.000000, 000'
GS_PATH = INFO_DIR + "GridSqr"
BEACON_PATH = INFO_DIR + "Beacon1"
META_PATH = INFO_DIR + "Metadata.txt"

FREQ_STANDARDS = ['XTAL', 'TCXO', 'OCXO', 'GPSDO', 'LB GPSDO', 'TAPR MVR GPSDO',
                  'Rubidium', 'Cesium', 'Custom']


# ---------------------------------------------------------------
# File helpers
# ---------------------------------------------------------------
def ensure_directories():
    """Create any missing PSWS directories. Returns list of those created."""
    created = []
    for directory, mode in DIRECTORIES:
        if not os.path.exists(directory):
            os.mkdir(directory)
            os.chmod(directory, mode)
            created.append(directory)
    return created


def write_line(path, text):
    with open(path, 'w') as f:
        f.write(text + '\n')
    os.chmod(path, 0o764)


def metadata_text(s):
    """The station metadata block, from a dict of saved values (the keys of
    load_station_info() plus 'beacon').  It is shown in the form's lower box and saved
    to PSWSinfo<node>.txt."""
    lines = [
        '#######################################',
        '# MetaData for Grape Gen 1 Station',
        '#',
        f"# Station Node Number      {s['node']}",
        f"# Callsign                 {s['call']}",
        f"# Grid Square              {s['grid']}",
        f"# Lat, Long, Elv           {s['lat']}, {s['lon']}, {s['elev']}",
        f"# City State               {s['city']}",
        f"# Radio1                   {s['radio']}",
        f"# Radio1ID                 {s['radioid']}",
        f"# Antenna                  {s['ant']}",
        f"# Frequency Standard       {s['freq']}",
        f"# WWV Beacon Frequency     {s['beaconfreq']}",
        f"# System Info              {s['sys']}",
        '#',
        f"# Beacon Now Decoded       {s['beacon']}",
        '#',
        '#######################################',
    ]
    # Optional extra metadata file
    if os.path.exists(META_PATH):
        with open(META_PATH, 'r') as f:
            lines += ['# ' + f.readline().rstrip('\r\n'), '# ',
                      '#######################################']
    return '\n'.join(lines)


def metadata_path(node):
    """~/PSWS/Sinfo/PSWSinfo<node>.txt, e.g. PSWSinfoN0000033.txt."""
    return INFO_DIR + 'PSWSinfo' + re.sub(r'[^A-Za-z0-9_-]', '_', node) + '.txt'


def read_line(path, default):
    """Return first line of file (no newline). Create file with default if missing."""
    if os.path.exists(path):
        with open(path, 'r') as f:
            return f.readline().rstrip('\r\n')
    write_line(path, default)
    return default


def to_gridsquare(lat, lon):
    """6-character Maidenhead grid square."""
    if mh is not None:
        return mh.to_maiden(lat, lon)
    lon = min(max(lon + 180.0, 0.0), 359.999999)
    lat = min(max(lat + 90.0, 0.0), 179.999999)
    return (chr(65 + int(lon // 20)) + chr(65 + int(lat // 10)) +
            str(int((lon % 20) // 2)) + str(int(lat % 10)) +
            chr(97 + int((lon % 2) * 12)) + chr(97 + int((lat % 1) * 24)))


# ---------------------------------------------------------------
# Validators: return an error message, or None if the entry is OK
# ---------------------------------------------------------------
def min_length(n):
    def check(s):
        if len(s) < n:
            return f'Too short - need at least {n} characters (got {len(s)})'
        return None
    return check


def check_node(s):
    if len(s) != 8:
        return f'Wrong length of {len(s)} - must be exactly 8 characters'
    if s[0] != 'N':
        return f'Must start with the letter N (got {s[0]})'
    return None


def check_city_state(s):
    if len(s) < 6:
        return f'Too short - need at least 6 characters (got {len(s)})'
    if ',' in s:
        return 'Do not use commas'
    return None


def _number(s):
    try:
        return float(s)
    except ValueError:
        return None


def check_lat(s):
    value = _number(s)
    if value is None:
        return 'Not a valid number'
    if not -90 <= value <= 90:
        return 'Must be between -90 and 90'
    if len(s) < 7:
        return f'Too short - use format 00.000000 (got {len(s)} characters)'
    return None


def check_lon(s):
    value = _number(s)
    if value is None:
        return 'Not a valid number'
    if not -180 <= value <= 180:
        return 'Must be between -180 and 180'
    if len(s) < 8:
        return f'Too short - use format -000.000000 (got {len(s)} characters)'
    return None


def check_elev(s):
    if _number(s) is None:
        return 'Not a valid number'
    if len(s) < 2:
        return f'Too short - use format 000 (got {len(s)} characters)'
    return None


def check_beacon(s):
    if s not in BEACON_CHOICES:
        return 'Choose one of: ' + ', '.join(BEACON_CHOICES)
    return None


# ---------------------------------------------------------------
# Field definitions (in the same order as the console prompts)
# file=None means the value is stored in LatLonElv.txt
# ---------------------------------------------------------------
FIELDS = [
    dict(key='node', label='Node Number', file='NodeNum.txt',
         default='N0000000', hint='Format N1234567', check=check_node),
    dict(key='call', label='CallSign', file='CallSign.txt',
         default='NoCall', hint='At least 3 characters', check=min_length(3)),
    dict(key='lat', label='Latitude', file=None,
         hint='Format 00.000000', check=check_lat),
    dict(key='lon', label='Longitude', file=None,
         hint='Format -000.000000', check=check_lon),
    dict(key='elev', label='Elevation (meters)', file=None,
         hint='Format 000', check=check_elev),
    dict(key='city', label='City State', file='CityState.txt',
         default='NOCity NOState', hint='City State - NO commas',
         check=check_city_state),
    dict(key='freq', label='Frequency Standard', file='FreqStd.txt',
         default='Unknown FreqStd', hint='Pick one or type your own (4+ chars)',
         check=min_length(4), choices=FREQ_STANDARDS),
    dict(key='beaconfreq', label='WWV Beacon Frequency', file='BeaconFreq.txt',
         default=DEFAULT_BEACON, hint='GPSDO runs 1 kHz below this',
         check=check_beacon, choices=BEACON_CHOICES, readonly=True,
         default_ok=True),
    dict(key='radio', label='Radio1', file='Radio1.txt',
         default='NO Radio1', hint='At least 6 characters', check=min_length(6)),
    dict(key='radioid', label='Radio1 ID', file='Radio1ID.txt',
         default='N0', hint='At least 2 characters', check=min_length(2)),
    dict(key='ant', label='Antenna', file='Antenna.txt',
         default='50 Ohm Dummy Load', hint='Model Make (3+ chars)',
         check=min_length(3)),
    dict(key='sys', label='System Info', file='System.txt',
         default='A Computer running Linux', hint='CPU, OS, Software Ver (4+ chars)',
         check=min_length(4)),
]

def read_existing(path):
    """First line of a file, or None if it does not exist. Never creates files."""
    try:
        with open(path, 'r') as f:
            return f.readline().rstrip('\r\n')
    except OSError:
        return None


def check_setup():
    """Has PSWSsetup been run and populated with user values?

    Returns (ok, problems).  Read-only: nothing is created or modified."""
    problems = []

    for directory, _mode in DIRECTORIES:
        if not os.path.isdir(directory):
            problems.append(f'Missing directory {directory}')

    for f in FIELDS:
        if not f['file']:
            continue
        value = read_existing(INFO_DIR + f['file'])
        if value is None:
            problems.append(f"Missing file {f['file']}")
            continue
        value = value.strip()
        if not value:
            problems.append(f"{f['label']} is empty")
        elif value == f['default'] and not f.get('default_ok'):
            problems.append(f"{f['label']} still has its default value ('{value}')")
        else:
            error = f['check'](value)
            if error:
                problems.append(f"{f['label']}: {error}")

    lle = read_existing(LLE_PATH)
    if lle is None:
        problems.append('Missing file LatLonElv.txt')
    else:
        parts = [p.strip() for p in lle.split(',')]
        if len(parts) != 3:
            problems.append('LatLonElv.txt does not contain Lat,Long,Elev')
        else:
            for key, value in zip(('lat', 'lon', 'elev'), parts):
                field = next(f for f in FIELDS if f['key'] == key)
                error = field['check'](value)
                if error:
                    problems.append(f"{field['label']}: {error}")
            if _number(parts[0]) == 0 and _number(parts[1]) == 0:
                problems.append('Latitude/Longitude are still the default (0, 0)')

    if read_existing(GS_PATH) is None:
        problems.append('Missing file GridSqr')

    return (not problems), problems


def load_station_info():
    """Saved station data as a dict of strings (read-only; missing items are empty).
    Keys: every key in FIELDS (node, call, lat, lon, elev, city, freq, beaconfreq,
    radio, radioid, ant, sys) plus 'grid'."""
    info = {}
    for f in FIELDS:
        if f['file']:
            info[f['key']] = (read_existing(INFO_DIR + f['file']) or '').strip()
    parts = [p.strip() for p in (read_existing(LLE_PATH) or '').split(',')] + ['', '', '']
    info['lat'], info['lon'], info['elev'] = parts[:3]
    info['grid'] = (read_existing(GS_PATH) or '').strip()
    return info


HINT_COLOR = 'gray40'
ERROR_COLOR = 'red3'


class SetupForm(tk.Tk):
    def __init__(self):
        super().__init__(className='PSWSsetup')
        self.title(f'PSWS Grape1 Setup v{VERSION}')
        self.resizable(False, False)

        style = ttk.Style(self)
        style.configure('Bad.TEntry', fieldbackground='#ffd6d6')
        style.configure('Bad.TCombobox', fieldbackground='#ffd6d6')

        try:
            created = ensure_directories()
        except OSError as err:
            messagebox.showerror('Directory error',
                                 f'Could not create PSWS directories:\n{err}')
            raise SystemExit(1)

        self.saved = {}      # values currently stored on disk
        self.vars = {}       # key -> StringVar
        self.inputs = {}     # key -> widget
        self.hints = {}      # key -> hint/error label
        self.grid_var = tk.StringVar()
        self.beacon_var = tk.StringVar()
        self.status_var = tk.StringVar()

        self._build_ui()
        self.load_saved()

        if created:
            self.set_status(f'Created {len(created)} missing director'
                            f'{"y" if len(created) == 1 else "ies"} under {PSWS_DIR}')
        else:
            self.set_status(f'PSWS directory structure OK ({PSWS_DIR})')

    # -----------------------------------------------------------
    # UI
    # -----------------------------------------------------------
    def _build_ui(self):
        frame = ttk.Frame(self, padding=14)
        frame.grid(row=0, column=0)

        set_window_icon(self)
        logo = make_logo_label(frame)
        if logo is not None:
            logo.grid(row=0, column=0, rowspan=2, sticky='w')
        ttk.Label(frame, text='Grape Personal Space Weather Station (PSWS) Setup',
                  font=('TkDefaultFont', 12, 'bold')).grid(
            row=0, column=0, columnspan=3, pady=(0, 2))
        ttk.Label(frame, text='Empty field + Save = keep existing value',
                  foreground=HINT_COLOR).grid(row=1, column=0, columnspan=3,
                                              pady=(0, 10))

        row = 2
        for f in FIELDS:
            ttk.Label(frame, text=f['label']).grid(row=row, column=0, sticky='e',
                                                   padx=(0, 8), pady=3)
            var = tk.StringVar()
            if 'choices' in f:
                widget = ttk.Combobox(frame, textvariable=var, values=f['choices'],
                                      width=38,
                                      state='readonly' if f.get('readonly') else 'normal')
            else:
                widget = ttk.Entry(frame, textvariable=var, width=40)
            widget.grid(row=row, column=1, sticky='w', pady=3)
            hint = ttk.Label(frame, text=f['hint'], foreground=HINT_COLOR, width=44,
                             wraplength=340)
            hint.grid(row=row, column=2, sticky='w', padx=(8, 0))
            self.vars[f['key']] = var
            self.inputs[f['key']] = widget
            self.hints[f['key']] = hint
            row += 1

        ttk.Separator(frame).grid(row=row, column=0, columnspan=3,
                                  sticky='ew', pady=8)
        row += 1
        ttk.Label(frame, text='Grid Square (auto)').grid(row=row, column=0,
                                                         sticky='e', padx=(0, 8))
        ttk.Label(frame, textvariable=self.grid_var).grid(row=row, column=1,
                                                          sticky='w')
        row += 1
        ttk.Label(frame, text='Beacon Now Decoded').grid(row=row, column=0,
                                                         sticky='e', padx=(0, 8))
        ttk.Label(frame, textvariable=self.beacon_var).grid(row=row, column=1,
                                                            sticky='w')
        row += 1

        buttons = ttk.Frame(frame)
        buttons.grid(row=row, column=0, columnspan=3, pady=(12, 4))
        ttk.Button(buttons, text='Save', command=self.save).pack(side='left', padx=5)
        ttk.Button(buttons, text='Reload from files',
                   command=self.load_saved).pack(side='left', padx=5)
        ttk.Button(buttons, text='Quit', command=self.destroy).pack(side='left', padx=5)
        row += 1

        self.status_label = ttk.Label(frame, textvariable=self.status_var,
                                      foreground='green4', wraplength=640, justify='center')
        self.status_label.grid(row=row, column=0, columnspan=3, pady=(0, 6))
        row += 1

        ttk.Label(frame, text='Station metadata').grid(row=row, column=0,
                                                       columnspan=3, sticky='w')
        row += 1
        self.summary = tk.Text(frame, width=70, height=18, state='disabled',
                               font=('Monospace', 10))
        self.summary.grid(row=row, column=0, columnspan=3)

    def set_status(self, text, error=False):
        self.status_label.configure(foreground=ERROR_COLOR if error else 'green4')
        self.status_var.set(text)

    # -----------------------------------------------------------
    # Loading / displaying saved values
    # -----------------------------------------------------------
    def load_saved(self):
        for f in FIELDS:
            if f['file']:
                self.saved[f['key']] = read_line(INFO_DIR + f['file'], f['default'])

        parts = [p.strip() for p in read_line(LLE_PATH, LLE_DEFAULT).split(',')]
        defaults = [p.strip() for p in LLE_DEFAULT.split(',')]
        parts += defaults[len(parts):]          # pad if the file was short
        self.saved['lat'], self.saved['lon'], self.saved['elev'] = parts[:3]

        # Grid square: read it, or work it out if the file is missing
        if os.path.exists(GS_PATH):
            grid = read_line(GS_PATH, '')
        else:
            try:
                grid = to_gridsquare(float(self.saved['lat']), float(self.saved['lon']))
            except ValueError:
                grid = 'Unknown'
            write_line(GS_PATH, grid)
        self.saved['grid'] = grid

        self.saved['beacon'] = (read_line(BEACON_PATH, 'Unknown')
                                if os.path.exists(BEACON_PATH) else 'Unknown')

        for f in FIELDS:
            self.vars[f['key']].set(self.saved[f['key']])
            self._mark(f, None)
        self.grid_var.set(self.saved['grid'])
        self.beacon_var.set(self.saved['beacon'])
        self.refresh_summary()
        self.set_status('Loaded current values from ' + INFO_DIR)

    def refresh_summary(self):
        self.summary.configure(state='normal')
        self.summary.delete('1.0', 'end')
        self.summary.insert('1.0', metadata_text(self.saved))
        self.summary.configure(state='disabled')

    # -----------------------------------------------------------
    # Validation / saving
    # -----------------------------------------------------------
    def _mark(self, field, error):
        """Show or clear the error state on a field."""
        widget = self.inputs[field['key']]
        hint = self.hints[field['key']]
        base = 'TCombobox' if 'choices' in field else 'TEntry'
        if error:
            hint.configure(text=error, foreground=ERROR_COLOR)
            widget.configure(style='Bad.' + base)
        else:
            hint.configure(text=field['hint'], foreground=HINT_COLOR)
            widget.configure(style=base)

    def save(self):
        errors = {}
        values = {}

        for f in FIELDS:
            key = f['key']
            value = self.vars[key].get().strip()
            if value == '':                      # blank = keep existing
                value = self.saved[key]
                self.vars[key].set(value)
                self._mark(f, None)
                values[key] = value
                continue
            problem = f['check'](value)
            self._mark(f, problem)
            if problem:
                errors[key] = problem
            values[key] = value

        if errors:
            names = {f['key']: f['label'] for f in FIELDS}
            first = next(f['key'] for f in FIELDS if f['key'] in errors)
            self.inputs[first].focus_set()
            self.set_status(f'{len(errors)} problem(s) found - nothing was saved',
                            error=True)
            messagebox.showerror(
                'Please correct these entries',
                '\n'.join(f'{names[k]}: {msg}' for k, msg in errors.items()))
            return

        changed = []
        try:
            # Simple one-line files
            for f in FIELDS:
                if f['file'] and values[f['key']] != self.saved[f['key']]:
                    write_line(INFO_DIR + f['file'], values[f['key']])
                    self.saved[f['key']] = values[f['key']]
                    changed.append(f['label'])

            # Lat / Long / Elev share one file and drive the grid square
            lle_keys = ('lat', 'lon', 'elev')
            if any(values[k] != self.saved[k] for k in lle_keys):
                for k, name in zip(lle_keys, ('Latitude', 'Longitude', 'Elevation')):
                    if values[k] != self.saved[k]:
                        changed.append(name)
                    self.saved[k] = values[k]
                write_line(LLE_PATH, ','.join(values[k] for k in lle_keys))
                grid = to_gridsquare(float(values['lat']), float(values['lon']))
                write_line(GS_PATH, grid)
                self.saved['grid'] = grid
                self.grid_var.set(grid)
                changed.append('Grid Square (calculated)')

            # The metadata is written on every save, so the file always matches the form
            meta_file = metadata_path(self.saved['node'])
            write_line(meta_file, metadata_text(self.saved))
        except OSError as err:
            self.set_status('Save failed', error=True)
            messagebox.showerror('Save failed', f'Could not write file:\n{err}')
            return

        self.refresh_summary()
        meta_name = os.path.basename(meta_file)
        if changed:
            self.set_status('Saved: ' + ', '.join(changed) + f'   (metadata: {meta_name})')
        else:
            self.set_status(f'No changes to save   (metadata: {meta_name} rewritten)')


if __name__ == '__main__':
    SetupForm().mainloop()
