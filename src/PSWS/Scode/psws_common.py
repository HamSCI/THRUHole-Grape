#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Shared helpers for the PSWS Grape1 applications.

- HamSci logo / window icon handling
- WWV beacon frequency choices and the GPSDO reference frequency calculation

Put the HamSci logo next to the scripts as  hamsci_logo.png  (PNG or GIF).
If the file is missing the programs simply run without a logo.
"""

from pathlib import Path
import tkinter as tk
from tkinter import ttk

APP_DIR = Path(__file__).resolve().parent
LOGO_PATH = APP_DIR / 'hamsci_logo.png'

# WWV beacon frequencies selectable in the setup form
BEACON_CHOICES = ['5 MHz', '10 MHz', '15 MHz', '20 MHz', '25 MHz']
DEFAULT_BEACON = '10 MHz'


def beacon_hz(text):
    """'10 MHz' -> 10000000"""
    return int(round(float(text.split()[0]) * 1_000_000))


def gpsdo_reference_hz(text):
    """GPSDO reference frequency = WWV beacon frequency minus 1 kHz."""
    return beacon_hz(text) - 1000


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
