"""Read an already prepared H1 lab chart's Data Window; never click the chart.

Requires Waddah defaults and ReferenceMissing attached, visible closed bars and
the English Data Window. X positions are explicit chart-client coordinates,
chosen by inspecting the chart. No setup, trade or security commands are sent.
"""
from __future__ import annotations

import argparse
import calendar
from datetime import datetime
import json
from pathlib import Path
import site
import time

import numpy as np
import pandas as pd

from diagnose_mt5 import desktop_name
from indicator_lab.domain import canonical_json
from indicator_lab.storage import load_bundle


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chart", required=True)
    parser.add_argument("--waddah-run", type=Path, required=True)
    parser.add_argument("--missing-bundle", type=Path, required=True)
    parser.add_argument("--x-positions", type=int, nargs="+", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    if desktop_name() != "Default":
        raise RuntimeError("Data Window comparison requires the normal Default desktop")
    project = Path(__file__).resolve().parents[1]
    site.addsitedir(str(project / "artifacts/windows-ui-tools"))
    import win32gui
    import win32process
    import win32api
    import win32con
    from pywinauto.application import Application
    from PySide6.QtWidgets import QApplication
    # Qt initializes DPI awareness. Do that before measuring native coordinates;
    # otherwise the hover origin can be scaled after it was measured.
    qapp = QApplication.instance() or QApplication([])
    windows = []
    win32gui.EnumWindows(lambda h, _: windows.append(h)
                        if win32gui.GetClassName(h) == "MetaQuotes::MetaTrader::5.00"
                        and win32gui.IsWindowVisible(h) else None, None)
    if len(windows) != 1:
        raise RuntimeError("Expected one visible terminal")
    app = Application(backend="win32").connect(process=win32process.GetWindowThreadProcessId(windows[0])[1])
    if app.windows(class_name="#32770", visible_only=True):
        raise RuntimeError("Existing MT5 dialog; no mouse movement performed")
    # Windows can refuse activation after another app takes foreground focus.
    # A released Alt key permits activation; no menu command is selected.
    if win32gui.GetForegroundWindow() != windows[0]:
        win32api.keybd_event(win32con.VK_MENU, 0, 0, 0)
        win32api.keybd_event(win32con.VK_MENU, 0, win32con.KEYEVENTF_KEYUP, 0)
        win32gui.SetForegroundWindow(windows[0])
        time.sleep(.2)
    if win32gui.GetForegroundWindow() != windows[0]:
        raise RuntimeError("Terminal could not become foreground; no comparison attempted")
    window = app.window(handle=windows[0])
    mdi = window.descendants(class_name="MDIClient")
    charts = [c for c in window.descendants() if win32gui.GetParent(c.handle) == mdi[0].handle
              and c.window_text() == args.chart]
    if len(charts) != 1 or not args.chart.endswith(",H1"):
        raise RuntimeError("Expected exactly the prepared H1 chart")
    chart = charts[0]
    panes = [p for p in window.descendants() if p.is_visible()
             and p.class_name() == "SysListView32" and p.control_id() == 32844]
    if len(panes) != 1:
        raise RuntimeError("Expected one visible Data Window")
    pane = panes[0]
    missing = load_bundle(args.missing_bundle)
    aligned = pd.read_parquet(args.waddah_run / "aligned-buffers.parquet").set_index("bar_open_timestamp")
    raw = missing.bars.set_index("bar_open_timestamp")
    if args.chart != missing.manifest["symbol"] + ",H1":
        raise RuntimeError("Reference symbol/timeframe does not match prepared chart")
    client = win32gui.GetClientRect(chart.handle)
    y = min(300, client[3] - 1)
    if y < 150 or any(x < 0 or x >= client[2] for x in args.x_positions):
        raise RuntimeError("Unsupported chart dimensions or hover coordinates")
    left, top = win32gui.ClientToScreen(chart.handle, (0, 0))
    output = args.output
    output.parent.mkdir(parents=True, exist_ok=True)
    samples, skipped = {}, []

    def read_rows():
        return {pane.get_item(i, 0).text(): pane.get_item(i, 1).text()
                for i in range(pane.item_count())}

    for x in args.x_positions:
        position = (left + x, top + y)
        win32api.SetCursorPos(position)
        hit = win32gui.WindowFromPoint(position)
        if win32process.GetWindowThreadProcessId(hit)[1] != win32process.GetWindowThreadProcessId(windows[0])[1]:
            raise RuntimeError("Chart hover is covered by another application; observation stopped")
        time.sleep(.5)
        previous = read_rows()
        time.sleep(.2)
        rows = read_rows()
        if rows != previous:
            time.sleep(.5)
            previous, rows = rows, read_rows()
            if rows != previous:
                skipped.append({"x": x, "reason": "Data Window changed during observation"})
                continue
        if not rows.get("Date") or not rows.get("Time") or not rows.get("Close"):
            skipped.append({"x": x, "reason": "No populated bar at hover location"})
            continue
        if args.chart not in rows:
            raise RuntimeError("Data Window belongs to another chart")
        # Interpret displayed wall-clock fields as raw source integers only.
        # calendar.timegm is a numeric encoding, not evidence that broker time is UTC.
        timestamp = calendar.timegm(datetime.strptime(rows["Date"] + " " + rows["Time"], "%Y.%m.%d %H:%M").timetuple())
        if timestamp not in aligned.index or timestamp not in raw.index:
            skipped.append({"x": x, "reason": "Outside retained closed-bar comparison range", "timestamp": timestamp})
            continue
        expected = raw.loc[timestamp]
        for label, column in [("Open", "open"), ("High", "high"), ("Low", "low"), ("Close", "close"),
                              ("Volume", "real_volume"), ("Tick Volume", "tick_volume"), ("Spread", "spread_points")]:
            assert float(rows[label]) == expected[column], (timestamp, label, rows[label], expected[column])
        for label, column in [("Signal Line", "signal_line"), ("MACD", "negative_trend_magnitude")]:
            assert abs(float(rows[label]) - aligned.loc[timestamp, column]) <= .50001e-6, (timestamp, label)
        code = (timestamp // 3600) % 5
        displayed = rows["Reference missing/zero/sentinel"]
        if code in (0, 2):
            assert displayed == "", (timestamp, code, displayed)
            assert np.isnan(expected.buffer_0) if code == 0 else expected.buffer_0 == -999.
        else:
            assert float(displayed) == expected.buffer_0, (timestamp, code, displayed)
        screenshot = output.parent / (f"data-window-{timestamp}.png")
        assert qapp.primaryScreen().grabWindow(pane.handle).save(str(screenshot))
        samples[timestamp] = {"source_timestamp": timestamp, "fixture_code": code,
                              "displayed_rows": rows, "x": x, "screenshot": screenshot.name,
                              "ohlc_and_reference_match": True, "waddah_match_at_display_precision": True}
    report = {"chart": args.chart, "samples": list(samples.values()), "skipped": skipped,
              "utc_mapping_verified": False, "mouse_clicks": 0,
              "all_fixture_codes_compared": sorted({s["fixture_code"] for s in samples.values()}) == list(range(5)),
              "display_precision_absolute_tolerance": .50001e-6,
              "manual_visual_review_pending": True}
    output.write_bytes(canonical_json(report))
    print(json.dumps(report, indent=2))
    assert report["all_fixture_codes_compared"], "All five fixture cases must be observed"
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
