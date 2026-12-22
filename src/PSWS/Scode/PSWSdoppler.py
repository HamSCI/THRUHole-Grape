#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
PSWS Grape1 Doppler display

Plots the Freq Err column of the analysis modem's daily data files,
    ~/PSWS/Srawdata/analysis<YYMMDD>.csv      (one line per second, UTC)
for the last 24 hours:

  horizontal axis : Frequency (Freq Err), -5 Hz ... +5 Hz
  vertical axis   : elapsed hours, 0 (now) at the BOTTOM, 24 hours ago at the TOP
  points          : coloured by amplitude (dBV, derived from Vpk): blue = weak, red = strong
  heading         : the WWV beacon frequency (~/PSWS/Sinfo/BeaconFreq.txt)

On start it reads yesterday's file to rebuild the history, then follows today's file as
it grows, switching to the new file at 00:00 UTC.  Lines that are incomplete (still
being written) or that are not data are ignored.

Run with --demo to see synthetic data, or --datadir DIR to read another folder.
"""

import argparse
import calendar
import math
import os
import random
import time
from collections import deque
import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk

from psws_common import (SRAW_DIR, VERSION, analysis_files, analysis_filename, make_logo_label,
                         place_in_corner, read_beacon_label, set_window_icon)

# ---- display settings -------------------------------------------------------
SPAN_HOURS = 24
SPAN_S = SPAN_HOURS * 3600
LIMIT_HZ = 5.0                    # horizontal axis is +/- this
MAJOR_TICK_HOURS = 6              # labelled tick marks: 0, 6, 12, 18, 24
MINOR_TICK_HOURS = 1              # small tick marks
FONT_REDUCTION_PT = 1             # label and axis fonts: this many points below the default
COLORBAR_FRACTION = 0.20          # height of the colour bar, as a fraction of the plot height
DBV_MIN, DBV_MAX = -60.0, -10.0   # amplitude range of the colour scale
MARKER_W = 2                      # point width in pixels (height is 1 pixel row)
SHOW_CENTER_LINE = False          # thin line at 0 Hz
REDRAW_SECONDS = 10               # the picture is rebuilt this often
POLL_MS = 1000                    # how often the data file is checked
# Window size, placed in the bottom-right corner of the screen
WINDOW_W, WINDOW_H = 640, 552


# ==============================================================================
#  DATA (no Tk - testable on its own)
# ==============================================================================
_epoch_cache = {}


def parse_sample(line):
    """'2026-12-04T23:59:57Z,  9999999.701, -0.299, 0.064689, -23.78'
    -> (epoch seconds, freq_err_hz, dbv), or None if the line is not a data line."""
    if (len(line) < 25 or line[0] == '#' or line[4] != '-' or line[10] != 'T'
            or line[19] != 'Z'):
        return None
    day = line[:10]
    base = _epoch_cache.get(day)
    if base is None:
        try:
            base = calendar.timegm(time.strptime(day, '%Y-%m-%d'))
        except ValueError:
            return None
        _epoch_cache[day] = base
    try:
        t = base + int(line[11:13]) * 3600 + int(line[14:16]) * 60 + int(line[17:19])
        fields = line.split(',')
        err, dbv = float(fields[2]), float(fields[4])
    except (ValueError, IndexError):
        return None
    if not (math.isfinite(err) and math.isfinite(dbv)):
        return None
    return t, err, dbv


class SampleStore:
    """The samples of the last 24 hours, oldest first.  Out-of-order or repeated
    timestamps (for example when a file is read again) are ignored."""

    def __init__(self):
        self.samples = deque()
        self.last_t = 0

    def add(self, sample):
        if sample[0] <= self.last_t:
            return False
        self.samples.append(sample)
        self.last_t = sample[0]
        return True

    def trim(self, now):
        cutoff = now - SPAN_S - 60
        while self.samples and self.samples[0][0] < cutoff:
            self.samples.popleft()


class FileTail:
    """Reads a growing text file.  Only lines that end in a newline are returned; a
    partly written last line is kept until the rest arrives."""

    def __init__(self, path):
        self.path = path
        self.pos = 0
        self.buf = b''
        self.inode = None

    def read_new_lines(self):
        try:
            st = os.stat(self.path)
        except OSError:
            return []                                  # the file does not exist (yet)
        if st.st_ino != self.inode or st.st_size < self.pos:
            self.inode, self.pos, self.buf = st.st_ino, 0, b''     # new or truncated file
        if st.st_size == self.pos:
            return []
        try:
            with open(self.path, 'rb') as f:
                f.seek(self.pos)
                data = f.read()
        except OSError:
            return []
        self.pos += len(data)
        *lines, self.buf = (self.buf + data).split(b'\n')
        return [ln.decode('ascii', 'replace').rstrip('\r') for ln in lines]


class DataFollower:
    """Loads the history and follows today's file, switching files at 00:00 UTC."""

    def __init__(self, directory, store):
        self.directory = directory
        self.store = store
        self.tail = None
        self.tail_name = None

    filename = staticmethod(analysis_filename)

    def _ingest(self, lines, cutoff):
        added = 0
        for line in lines:
            sample = parse_sample(line)
            if sample and sample[0] >= cutoff and self.store.add(sample):
                added += 1
        return added

    def load_history(self, now):
        """Read yesterday's file (the 24 hour window can reach back into it)."""
        cutoff = now - SPAN_S
        previous = FileTail(os.path.join(self.directory, self.filename(now - 86400)))
        return self._ingest(previous.read_new_lines(), cutoff)

    def poll(self, now):
        """Read what has been added to today's file.  Returns the number of new samples."""
        cutoff = now - SPAN_S
        name = self.filename(now)
        added = 0
        if name != self.tail_name:
            if self.tail is not None:                  # finish the old file first
                added += self._ingest(self.tail.read_new_lines(), cutoff)
            self.tail = FileTail(os.path.join(self.directory, name))
            self.tail_name = name
        return added + self._ingest(self.tail.read_new_lines(), cutoff)


# ==============================================================================
#  RENDERING (no Tk)
# ==============================================================================
def _ramp(f):
    """Colour for f in 0..1: blue -> light blue -> green -> amber -> red (readable on white)."""
    stops = [(0.00, (40, 40, 220)), (0.25, (0, 150, 220)), (0.50, (0, 170, 70)),
             (0.75, (230, 170, 0)), (1.00, (210, 20, 20))]
    for (f0, c0), (f1, c1) in zip(stops, stops[1:]):
        if f <= f1:
            k = (f - f0) / (f1 - f0)
            return '#%02x%02x%02x' % tuple(int(a + (b - a) * k) for a, b in zip(c0, c1))
    return '#%02x%02x%02x' % stops[-1][1]


PALETTE = [_ramp(i / 255.0) for i in range(256)]
BACKGROUND = '#ffffff'


def color_level(dbv):
    """0..255 position of a dBV value on the colour scale."""
    level = int((dbv - DBV_MIN) / (DBV_MAX - DBV_MIN) * 255)
    return 0 if level < 0 else 255 if level > 255 else level


def render_rows(samples, now, pw, ph):
    """The plot as ph rows of pw colour strings.  Each pixel shows the strongest sample
    that falls on it; samples outside +/-LIMIT_HZ are drawn at the edge."""
    scale_y = (ph - 1) / SPAN_S
    scale_x = (pw - MARKER_W) / (2 * LIMIT_HZ)
    cells = {}
    for t, err, dbv in samples:
        age = now - t
        if age < 0 or age > SPAN_S:
            continue
        if err > LIMIT_HZ:
            err = LIMIT_HZ
        elif err < -LIMIT_HZ:
            err = -LIMIT_HZ
        key = ((ph - 1) - int(age * scale_y)) * pw + int((err + LIMIT_HZ) * scale_x)
        level = color_level(dbv)
        if cells.get(key, -1) < level:
            cells[key] = level
    rows = [[BACKGROUND] * pw for _ in range(ph)]
    for key, level in cells.items():
        y, x = divmod(key, pw)
        rows[y][x:x + MARKER_W] = [PALETTE[level]] * MARKER_W
    return rows


def rows_to_tcl(rows):
    """The format PhotoImage.put() takes: '{#rrggbb #rrggbb ...} {...}'."""
    return ' '.join('{' + ' '.join(row) + '}' for row in rows)


# ==============================================================================
#  WINDOW
# ==============================================================================
def smaller_font(base='TkDefaultFont', points=FONT_REDUCTION_PT, **options):
    """A copy of a named Tk font, `points` smaller (Tk sizes below zero are pixels)."""
    font = tkfont.nametofont(base).copy()
    size = font.cget('size')
    if size > 0:
        size = max(6, size - points)
    else:
        size = min(-8, size + int(round(points * 4 / 3.0)))
    font.configure(size=size, **options)
    return font


class DopplerPlot(tk.Canvas):
    def __init__(self, parent, store):
        super().__init__(parent, background='white', highlightthickness=0)
        self.store = store
        self.heading = ''                 # WWV beacon frequency, drawn above the plot
        self._img = None                  # keep a reference so the image is not freed
        self._pending = None

        self.label_font = smaller_font()
        self.heading_font = smaller_font(points=-1, weight='bold')
        lh = self.label_font.metrics('linespace')
        self.line_h = lh
        # margins that follow the font size
        self.LEFT = lh + self.label_font.measure('24') + 20
        self.RIGHT = lh + self.label_font.measure('-60') + 50
        self.TOP = self.heading_font.metrics('linespace') + 10
        self.BOTTOM = 2 * lh + 20
        self.bind('<Configure>', self._on_configure)

    def _on_configure(self, event):
        if self._pending is not None:
            self.after_cancel(self._pending)
        self._pending = self.after(150, self.redraw)

    def redraw(self):
        self._pending = None
        self.delete('all')
        left, top, lh, font = self.LEFT, self.TOP, self.line_h, self.label_font
        pw = self.winfo_width() - self.LEFT - self.RIGHT
        ph = self.winfo_height() - self.TOP - self.BOTTOM
        if pw < 120 or ph < 80:
            return
        now = time.time()

        img = tk.PhotoImage(width=pw, height=ph)
        img.put(rows_to_tcl(render_rows(self.store.samples, now, pw, ph)), to=(0, 0))
        self._img = img
        self.create_image(left, top, image=img, anchor='nw')
        self.create_rectangle(left - 1, top - 1, left + pw, top + ph, outline='gray40')

        def x_of(hz):
            return left + (hz + LIMIT_HZ) * (pw - MARKER_W) / (2 * LIMIT_HZ) + MARKER_W / 2

        def y_of(age):                                # age in seconds: 0 = bottom, SPAN_S = top
            return top + (ph - 1) - age * (ph - 1) / SPAN_S

        if self.heading:                              # chart heading, top centre
            self.create_text(left + pw / 2, 4, anchor='n', font=self.heading_font,
                             text=self.heading)

        if SHOW_CENTER_LINE:
            self.create_line(x_of(0), top, x_of(0), top + ph, fill='gray60')

        # horizontal axis: frequency
        for hz in range(-int(LIMIT_HZ), int(LIMIT_HZ) + 1):
            self.create_line(x_of(hz), top + ph, x_of(hz), top + ph + 5, fill='gray40')
            self.create_text(x_of(hz), top + ph + 7, anchor='n', font=font,
                             text=f'{hz:+d}' if hz else '0')
        self.create_text(left + pw / 2, top + ph + 11 + lh, anchor='n', font=font,
                         text='Frequency (Hz)')

        # vertical axis: elapsed hours (0 = now at the bottom)
        for hour in range(0, SPAN_HOURS + 1, MINOR_TICK_HOURS):
            y = y_of(hour * 3600)
            if hour % MAJOR_TICK_HOURS == 0:
                self.create_line(left - 6, y, left, y, fill='gray40')
                self.create_text(left - 9, y, anchor='e', font=font, text=str(hour))
            else:
                self.create_line(left - 3, y, left, y, fill='gray40')
        self.create_text(6 + lh / 2, top + ph / 2, angle=90, font=font, text='Time (H)')

        # colour bar: amplitude, strongest at the top
        bx = left + pw + 16
        bar_h = max(30, int(ph * COLORBAR_FRACTION))
        segments = 32
        for i in range(segments):
            y0 = top + bar_h * i / segments
            self.create_rectangle(bx, y0, bx + 14, y0 + bar_h / segments + 1, outline='',
                                  fill=PALETTE[int(255 * (1 - (i + 0.5) / segments))])
        self.create_rectangle(bx, top, bx + 14, top + bar_h, outline='gray40')
        for dbv in (DBV_MAX, (DBV_MAX + DBV_MIN) / 2, DBV_MIN):
            y = top + bar_h * (DBV_MAX - dbv) / (DBV_MAX - DBV_MIN)
            self.create_line(bx + 14, y, bx + 19, y, fill='gray40')
            self.create_text(bx + 22, y, anchor='w', font=font, text=f'{dbv:.0f}')
        label_x = bx + 22 + font.measure('-60') + 6 + lh / 2
        self.create_text(label_x, top + bar_h / 2, angle=90, font=font,
                         text='Amplitude (dBV)')


class DopplerApp(tk.Tk):
    def __init__(self, demo=False, datadir=SRAW_DIR):
        super().__init__(className='PSWSdoppler')
        self.title(f'PSWS Grape1 Doppler Graph v{VERSION}' + ('  [DEMO]' if demo else ''))
        place_in_corner(self, WINDOW_W, WINDOW_H, 'bottom-right')   # before the window is shown
        set_window_icon(self)
        self.demo = demo
        self.datadir = datadir
        self.store = SampleStore()
        self.follower = None if demo else DataFollower(datadir, self.store)
        self.last_draw = 0.0
        self._demo_t = 0
        self._day = None
        self._files_text = None

        header = ttk.Frame(self, padding=(10, 6))
        header.pack(fill='x')
        logo = make_logo_label(header, height=40)
        if logo is not None:
            logo.pack(side='left', padx=(0, 10))
        titles = ttk.Frame(header)
        titles.pack(side='left')
        ttk.Label(titles, text=f'{SPAN_HOURS} Hour Doppler Shift',
                  font=('TkDefaultFont', 14, 'bold')).pack(anchor='w')
        self.status = ttk.Label(titles, text='', foreground='gray40')   # analysis file names
        self.status.pack(anchor='w')

        self.plot = DopplerPlot(self, self.store)
        self.plot.pack(fill='both', expand=True, padx=8, pady=(0, 8))
        self.after(200, self._start)

    def _start(self):
        now = time.time()
        if self.demo:
            self._demo_backfill(now)
        else:
            self.follower.load_history(now)
        self._poll()

    def _poll(self):
        self.after(POLL_MS, self._poll)
        now = time.time()
        if self.demo:
            self._demo_step(now)
        else:
            self.follower.poll(now)
        self.store.trim(now)
        self._refresh_labels(now)
        if now - self.last_draw >= REDRAW_SECONDS:
            self.last_draw = now
            self.plot.redraw()

    def _refresh_labels(self, now):
        """The WWV frequency heading is read at start and again each UTC midnight (the
        station may have been set up for another beacon); the subtitle lists the analysis
        files being read, which change at midnight too."""
        day = int(now // 86400)
        if day != self._day or not self.plot.heading:
            self._day = day
            heading = '10 MHz' if self.demo else read_beacon_label()
            if heading != self.plot.heading:
                self.plot.heading = heading
                self.last_draw = 0.0                  # redraw at once
        if self.demo:
            text = 'demo data'
        else:
            text = ', '.join(analysis_files(now, self.datadir)) or 'waiting for analysis files'
        if text != self._files_text:
            self._files_text = text
            self.status.configure(text=text)

    # ---- demo data ----
    @staticmethod
    def _demo_sample(t):
        err = 0.5 * math.sin(2 * math.pi * t / 5400) + random.gauss(0, 0.12)
        dbv = -33 + 14 * math.sin(2 * math.pi * t / 21600) + random.gauss(0, 4)
        return t, err, dbv

    def _demo_backfill(self, now):
        for t in range(int(now) - SPAN_S, int(now)):
            if random.random() < 0.97:                 # a few missing seconds
                self.store.add(self._demo_sample(t))
        self._demo_t = int(now)

    def _demo_step(self, now):
        while self._demo_t < int(now):
            self._demo_t += 1
            self.store.add(self._demo_sample(self._demo_t))


def main():
    parser = argparse.ArgumentParser(description='PSWS Grape1 Doppler display')
    parser.add_argument('--demo', action='store_true', help='show synthetic data')
    parser.add_argument('--datadir', default=SRAW_DIR,
                        help='folder holding analysisYYMMDD.csv (default ~/PSWS/Srawdata)')
    args = parser.parse_args()
    DopplerApp(demo=args.demo, datadir=args.datadir).mainloop()


if __name__ == '__main__':
    main()
