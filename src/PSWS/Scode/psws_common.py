#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Shared helpers for the PSWS Grape1 applications.

- HamSci logo / window icon handling
- WWV beacon frequency choices and the GPSDO reference frequency calculation

Put the HamSci logo next to the scripts as  hamsci_logo.png  (PNG or GIF).
If the file is missing the programs simply run without a logo.
"""

import os
import re
import time
from pathlib import Path
import tkinter as tk
from tkinter import ttk

# Software version, shown in the title bar of every PSWS window
VERSION = '0.5.0'

APP_DIR = Path(__file__).resolve().parent
LOGO_PATH = APP_DIR / 'hamsci_logo.png'

# Station data folders (created by PSWSsetupForm)
SRAW_DIR = os.path.expanduser('~/PSWS/Srawdata')      # analysis<YYMMDD>.csv data files
INFO_DIR = os.path.expanduser('~/PSWS/Sinfo')         # station information files

# WWV beacon frequencies selectable in the setup form
BEACON_CHOICES = ['5 MHz', '10 MHz', '15 MHz', '20 MHz', '25 MHz']
DEFAULT_BEACON = '10 MHz'


def beacon_hz(text):
    """'10 MHz' -> 10000000"""
    return int(round(float(text.split()[0]) * 1_000_000))


def gpsdo_reference_hz(text):
    """GPSDO reference frequency = WWV beacon frequency minus 1 kHz."""
    return beacon_hz(text) - 1000


def analysis_filename(epoch):
    """Name of the analysis data file for the UTC day containing `epoch`."""
    return time.strftime('analysis%y%m%d.csv', time.gmtime(epoch))


def analysis_files(now, directory=None):
    """Names of the analysis files the Doppler plot reads at time `now`: yesterday's and
    today's (UTC), oldest first, limited to those that exist."""
    directory = directory or SRAW_DIR
    names = [analysis_filename(now - 86400), analysis_filename(now)]
    return [n for n in names if os.path.exists(os.path.join(directory, n))]


def read_beacon_label(directory=None):
    """The WWV beacon frequency from BeaconFreq.txt as e.g. '10 MHz', or '' if the file
    is missing or unreadable."""
    directory = directory or INFO_DIR
    try:
        with open(os.path.join(directory, 'BeaconFreq.txt')) as f:
            text = f.readline()
    except OSError:
        return ''
    match = re.search(r'(\d+(?:\.\d+)?)', text)
    if not match:
        return ''
    value = float(match.group(1))
    if value >= 1000:                      # tolerate a value written in Hz
        value /= 1e6
    return f'{value:g} MHz'


def _load_logo():
    try:
        return tk.PhotoImage(file=str(LOGO_PATH))
    except (tk.TclError, OSError):
        return None


def set_window_icon(window):
    """Use the HamSci logo as the window / taskbar icon (if the file exists)."""
    img = _load_logo()
    if img is not None:
        window.iconphoto(True, img)
        window._icon_ref = img          # keep a reference so it is not garbage collected


def make_logo_label(parent, height=48):
    """Return a ttk.Label showing the logo scaled to about `height` pixels,
    or None if there is no logo file.  The caller places it with pack/grid."""
    img = _load_logo()
    if img is None:
        return None
    factor = max(1, img.height() // height)
    if factor > 1:
        img = img.subsample(factor, factor)
    label = ttk.Label(parent, image=img)
    label.image = img                   # keep a reference
    return label


# ----------------------------------------------------------------------
# Window placement.  Tk cannot see the desktop panel (taskbar), so the space
# to keep clear is set here.  Defaults match a 1920x1080 Raspberry Pi OS (Trixie)
# desktop with the panel along the top.
# ----------------------------------------------------------------------
PANEL_BOTTOM_PX = 23      # space kept clear at the bottom (23 px: the legacy Grape1 desktop)
PANEL_TOP_PX = 37         # taskbar along the top of the screen (0 if none)
TITLEBAR_PX = 26          # window title bar height
EDGE_PX = 6               # gap between a window and the screen edge


def parse_geometry(text):
    """'840x700+10+20' -> (840, 700, 10, 20), or None if it does not parse."""
    match = re.match(r'^(\d+)x(\d+)\+(-?\d+)\+(-?\d+)$', text)
    return tuple(int(g) for g in match.groups()) if match else None


def fit_corner(screen_w, screen_h, width, height, corner='bottom-left'):
    """(width, height, x, y) for a window in a screen corner: shrunk if it is too big
    for the screen, and kept clear of the taskbar.
    corner is 'bottom-left', 'bottom-right', 'top-left' or 'top-right'."""
    width = min(width, screen_w - 2 * EDGE_PX)
    height = min(height, screen_h - PANEL_TOP_PX - PANEL_BOTTOM_PX - TITLEBAR_PX - 2 * EDGE_PX)
    x = EDGE_PX if 'left' in corner else screen_w - width - EDGE_PX
    if 'bottom' in corner:
        y = screen_h - PANEL_BOTTOM_PX - EDGE_PX - height
    else:
        y = PANEL_TOP_PX + TITLEBAR_PX + EDGE_PX
    return width, height, x, y


def place_in_corner(window, width, height, corner='bottom-left'):
    """Size the window and move it into a screen corner."""
    w, h, x, y = fit_corner(window.winfo_screenwidth(), window.winfo_screenheight(),
                            width, height, corner)
    window.geometry(f'{w}x{h}+{x}+{y}')
