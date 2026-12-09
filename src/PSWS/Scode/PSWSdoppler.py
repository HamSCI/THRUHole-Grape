#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
PSWS Grape1 Doppler display (placeholder - awaiting your details)

Graph layout:
  horizontal axis : Doppler shift, -5 Hz ... +5 Hz
  vertical axis   : time, 0 h at the TOP (now) descending to 8 h ago at the BOTTOM
                    (to flip it, change y() in DopplerPlot.redraw)

Feed it data by completing read_new_samples().  Run with --demo to see synthetic data.
"""

import argparse
import math
import random
import time
from collections import deque
import tkinter as tk
from tkinter import ttk

from psws_common import make_logo_label, set_window_icon

SPAN_HOURS = 8
LIMIT_HZ = 5.0
REFRESH_MS = 1000


def read_new_samples():
    """TODO (you supply): return a list of (unix_time, doppler_hz) tuples that have
    arrived since the last call - for example, read from a file or socket written
    by fldigi.  Values outside +/-5 Hz are drawn at the edge of the graph."""
    return []


class DopplerPlot(tk.Canvas):
    LEFT, RIGHT, TOP, BOTTOM = 70, 25, 20, 50

    def __init__(self, parent):
        super().__init__(parent, background='white', highlightthickness=0)
        self.samples = deque()                       # (unix_time, doppler_hz), oldest first
        self.bind('<Configure>', lambda event: self.redraw())

    def add_sample(self, when, hz):
        self.samples.append((when, hz))

    def redraw(self):
        self.delete('all')
        width, height = self.winfo_width(), self.winfo_height()
        left, top = self.LEFT, self.TOP
        pw = width - self.LEFT - self.RIGHT
        ph = height - self.TOP - self.BOTTOM
        if pw < 100 or ph < 100:
            return

        def x(hz):
            return left + (max(-LIMIT_HZ, min(LIMIT_HZ, hz)) + LIMIT_HZ) / (2 * LIMIT_HZ) * pw

        def y(hours):                                # 0 h at top, descending
            return top + hours / SPAN_HOURS * ph

        for hz in range(-int(LIMIT_HZ), int(LIMIT_HZ) + 1):
            self.create_line(x(hz), top, x(hz), top + ph,
                             fill='royal blue' if hz == 0 else 'gray85',
                             width=2 if hz == 0 else 1)
            self.create_text(x(hz), top + ph + 12, text=f'{hz:+d}' if hz else '0')
        for hour in range(SPAN_HOURS + 1):
            self.create_line(left, y(hour), left + pw, y(hour), fill='gray85')
            self.create_text(left - 8, y(hour), text=str(hour), anchor='e')
        self.create_text(left + pw / 2, height - 12, text='Doppler shift (Hz)')
        self.create_text(18, top + ph / 2, text='Time ago (hours)', angle=90)

        now = time.time()
        while self.samples and now - self.samples[0][0] > SPAN_HOURS * 3600:
            self.samples.popleft()
        points = []
        for when, hz in self.samples:
            points += [x(hz), y((now - when) / 3600.0)]
        if len(points) >= 4:
            self.create_line(*points, fill='red3', width=1)
        elif points:
            self.create_oval(points[0] - 2, points[1] - 2, points[0] + 2, points[1] + 2,
                             fill='red3', outline='')
        self.create_rectangle(left, top, left + pw, top + ph, outline='gray40')


class DopplerApp(tk.Tk):
    def __init__(self, demo=False):
        super().__init__(className='PSWSdoppler')
        self.title('PSWS Grape1 Doppler Display' + ('  [DEMO]' if demo else ''))
        self.geometry('560x760')
        set_window_icon(self)
        self.demo = demo
        self.last_demo = 0.0

        header = ttk.Frame(self, padding=(10, 8))
        header.pack(fill='x')
        logo = make_logo_label(header, height=40)
        if logo is not None:
            logo.pack(side='left', padx=(0, 10))
        ttk.Label(header, text='Doppler Shift - last 8 hours',
                  font=('TkDefaultFont', 14, 'bold')).pack(side='left')

        self.plot = DopplerPlot(self)
        self.plot.pack(fill='both', expand=True, padx=8, pady=(0, 8))

        if demo:
            now = time.time()
            for k in range(SPAN_HOURS * 60, 0, -1):          # one sample per minute
                t = now - k * 60
                self.plot.add_sample(t, self._demo_value(t))
        self.after(REFRESH_MS, self._refresh)

    @staticmethod
    def _demo_value(t):
        return 3.0 * math.sin(2 * math.pi * (t / 3600.0) / 3.0) + random.gauss(0, 0.3)

    def _refresh(self):
        self.after(REFRESH_MS, self._refresh)
        for when, hz in read_new_samples():
            self.plot.add_sample(when, hz)
        if self.demo and time.time() - self.last_demo >= 10:
            self.last_demo = time.time()
            self.plot.add_sample(self.last_demo, self._demo_value(self.last_demo))
        self.plot.redraw()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='PSWS Grape1 Doppler display')
    parser.add_argument('--demo', action='store_true', help='show synthetic data')
    DopplerApp(demo=parser.parse_args().demo).mainloop()
