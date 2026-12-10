"""Actual MT5 duplicate-worker, interrupted-request and committed-replay checks.

Uses only the supplied worker, one explicitly empty secondary chart and an
owned test request. Never replaces another advisor. Normal desktop only.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import csv
from datetime import datetime, timezone
import json
from pathlib import Path
import site
import time
import uuid

from diagnose_mt5 import desktop_name
from indicator_lab.bridge import atomic_write, cancel, submit, terminal_identity, terminal_mailbox, wait_for_job
from indicator_lab.domain import ExtractionRequest, canonical_json, digest
from indicator_lab.storage import load_bundle


@contextmanager
def mailbox_guard(root, expected_job=None):
    lock = root / "enqueue.lock"
    owned = False
    try:
        with lock.open("x", encoding="utf-8") as stream:
            owned = True
            stream.write("recovery-validation-" + uuid.uuid4().hex)
            stream.flush()
            active = root / "request.csv"
            if expected_job is None:
                if active.exists():
                    raise RuntimeError("Another request is active; recovery UI not touched")
            else:
                with active.open(encoding="utf-8", newline="") as request:
                    values = list(csv.DictReader(request))
                if len(values) != 1 or values[0]["job_id"] != expected_job:
                    raise RuntimeError("Pending request is not the owned recovery test")
            yield
    finally:
        if owned:
            lock.unlink()


class LabDesktop:
    def __init__(self, data, project, executable=Path('C:/Program Files/MetaTrader 5/terminal64.exe')):
        site.addsitedir(str(project / "artifacts/windows-ui-tools"))
        import win32gui
        import win32process
        from pywinauto.application import Application
        from indicator_lab.native_inputs_windows import process_path
        self.native = win32gui
        self.known_empty = set()
        windows = []
        win32gui.EnumWindows(lambda h, _: windows.append(h)
                            if win32gui.GetClassName(h) == "MetaQuotes::MetaTrader::5.00"
                            and process_path(win32process.GetWindowThreadProcessId(h)[1]) == executable.resolve(strict=True) else None, None)
        if len(windows) != 1 or not win32gui.IsWindowVisible(windows[0]):
            raise RuntimeError("Expected one visible exact selected terminal executable")
        self.main = windows[0]
        self.pid = win32process.GetWindowThreadProcessId(self.main)[1]
        self.app = Application(backend="win32").connect(process=self.pid)
        self.window = self.app.window(handle=self.main)
        if self.app.windows(class_name="#32770", visible_only=True):
            raise RuntimeError("Existing modal dialog; recovery not started")
        self.mdi = self.window.descendants(class_name="MDIClient")
        if len(self.mdi) != 1:
            raise RuntimeError("Ambiguous chart workspace")
        self.relative = (project / "mt5/IndicatorLabWorker.mq5").relative_to(data / "MQL5").with_suffix("")
        installed = data / "MQL5/Experts" / self.relative.with_suffix(".ex5")
        self.binary_hash = digest(installed.read_bytes())
        if installed.read_bytes() != (project / "build/mt5/IndicatorLabWorker.ex5").read_bytes():
            raise RuntimeError("Installed worker differs from the staged reviewed binary")

    def activate(self, label):
        from attach_mt5_worker import focus_terminal
        charts = [c for c in self.window.descendants()
                  if self.native.GetParent(c.handle) == self.mdi[0].handle and c.window_text() == label]
        if len(charts) != 1:
            raise RuntimeError("Chart missing or ambiguous: " + label)
        focus_terminal(self.window)
        self.native.SendMessage(self.mdi[0].handle, 0x0222, charts[0].handle, 0)
        if self.native.SendMessage(self.mdi[0].handle, 0x0229, 0, 0) != charts[0].handle:
            raise RuntimeError("Intended chart did not become active")

    def experts(self):
        from attach_mt5_worker import chart_menu_command, wait_dialog
        self.native.PostMessage(self.main, 0x0111, chart_menu_command(self.main, "Expert List"), 0)
        dialog = wait_dialog(self.app)
        if dialog.window_text() != "Experts":
            raise RuntimeError("Unexpected Experts dialog")
        tables = dialog.children(class_name="SysListView32")
        if len(tables) != 1:
            raise RuntimeError("Ambiguous Experts list")
        table = tables[0]
        rows = [(table.get_item(i, 0).text(), table.get_item(i, 1).text()) for i in range(table.item_count())]
        return dialog, table, rows

    def close(self, dialog):
        from attach_mt5_worker import press_button, wait_condition
        press_button(dialog, 2)
        wait_condition(lambda: not self.native.IsWindow(dialog.handle), "Verified dialog did not close")

    def expert_rows(self):
        dialog, _, rows = self.experts()
        self.close(dialog)
        return rows

    def remove_primary(self, label):
        from attach_mt5_worker import press_button, wait_dialog, safe_lab_dialog, permission_states
        self.activate(label)
        dialog, table, rows = self.experts()
        if rows.count(("IndicatorLabWorker", label)) != 1:
            self.close(dialog)
            raise RuntimeError("No unique primary lab worker; nothing removed")
        table.get_item(rows.index(("IndicatorLabWorker", label))).select()
        press_button(dialog, 10001)
        props = wait_dialog(self.app, exclude_handle=dialog.handle)
        safe_lab_dialog(props, label)
        permissions = permission_states(props)
        self.close(props)
        press_button(dialog, 10000)
        self.close(dialog)
        self.known_empty.add(label)
        return permissions

    def attach_empty(self, label, expected_permissions=None):
        from attach_mt5_worker import (focus_terminal, navigator_command, wait_dialog,
                                      safe_lab_dialog, permission_states, press_button, cancel_dialog)
        self.activate(label)
        # With no advisors, MT5 may ignore Expert List rather than open an empty
        # dialog. A chart just emptied by our verified Remove action is known
        # empty. A foreign-EA replacement prompt is still declined below.
        if label not in self.known_empty:
            if any(chart == label for _, chart in self.expert_rows()):
                raise RuntimeError("Target chart has an advisor; replacement prohibited")
        trees = self.window.descendants(class_name="SysTreeView32")
        if len(trees) != 1:
            raise RuntimeError("Ambiguous Navigator")
        tree, nodes = trees[0], trees[0].roots()
        for component in ["MetaTrader 5", "Expert Advisors", *self.relative.parts]:
            matches = [n for n in nodes if n.text().removesuffix(".ex5") == component]
            if len(matches) != 1:
                raise RuntimeError("Navigator path absent/ambiguous: " + component)
            item = matches[0]
            item.expand()
            nodes = item.children()
        focus_terminal(self.window)
        navigator_command(tree, item, "Attach to Chart", self.pid)
        props = wait_dialog(self.app)
        try:
            safe_lab_dialog(props, label)
            permissions = permission_states(props)
            if expected_permissions is not None and permissions != expected_permissions:
                raise RuntimeError("Permission defaults changed; new worker not confirmed")
        except Exception:
            cancel_dialog(props)
            raise
        press_button(props, 1)
        self.known_empty.discard(label)
        from attach_mt5_worker import wait_condition
        wait_condition(lambda: not self.native.IsWindow(props.handle), "Attachment properties did not close")
        return permissions


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--terminal-data", type=Path, required=True)
    parser.add_argument("--primary-chart", required=True)
    parser.add_argument("--empty-chart", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--expected-bridge", default="0.16")
    args = parser.parse_args(argv)
    if desktop_name() != "Default" or args.primary_chart == args.empty_chart:
        raise RuntimeError("Distinct existing charts and the normal desktop are required")
    data = args.terminal_data.resolve(strict=True)
    root = terminal_mailbox(data)
    project = Path(__file__).resolve().parents[1]
    import MetaTrader5 as mt5
    try:
        if not mt5.initialize(timeout=60000):
            raise RuntimeError(f"MT5 initialization failed: {mt5.last_error()}")
        info = mt5.terminal_info()
        if info is None or Path(info.data_path).resolve() != data:
            raise RuntimeError("Connected terminal differs from selected data directory")
        symbol = args.primary_chart.rsplit(",", 1)[0]
        rates = mt5.copy_rates_from_pos(symbol, mt5.TIMEFRAME_H1, 1, 80)
        if rates is None or len(rates) != 80:
            raise RuntimeError("Need 80 closed H1 bars")
    finally:
        mt5.shutdown()
    from attach_mt5_worker import worker_running, wait_condition
    from validate_mt5_lifecycle import observe
    desktop = LabDesktop(data, project, Path(info.path)/'terminal64.exe')
    report = {"timestamp_utc": datetime.now(timezone.utc).isoformat(), "terminal_build": info.build,
              "worker_binary_sha256": desktop.binary_hash, "success": False, "settings_changed": False,
              "jobs": [], "primary_chart": args.primary_chart, "secondary_chart": args.empty_chart}
    removed, restored, active = False, False, None

    def probe():
        request = ExtractionRequest(uuid.uuid4().hex, terminal_identity(data), symbol, "H1",
                                    int(rates[-2]["time"]), int(rates[-1]["time"]), ma_period=1, warmup_rows=0)
        job = submit(root, request)
        report["jobs"].append(request.to_dict())
        wait_for_job(root, job.name, timeout=15)
        result = load_bundle(job)
        assert result.manifest["provenance"]["bridge_version"] == args.expected_bridge
        assert len(result.bars) == 2 and (result.bars.buffer_0 == result.bars.close).all()
        return job, result

    try:
        rows = desktop.expert_rows()
        if rows.count(("IndicatorLabWorker", args.primary_chart)) != 1:
            raise RuntimeError('Expected exact research-worker/chart pairing not found; no recovery action taken. Observed: '+repr(rows))
        if any(chart == args.empty_chart for _, chart in rows):
            raise RuntimeError('Secondary chart has an advisor; replacement prohibited')
        completed, completed_dataset = probe()
        with mailbox_guard(root):
            rows = desktop.expert_rows()
            assert rows.count(("IndicatorLabWorker", args.primary_chart)) == 1
            assert not any(chart == args.empty_chart for _, chart in rows), "Secondary chart has an advisor"
            desktop.known_empty.add(args.empty_chart)
            diagnostic = root / "last_lock_rejection.json"
            before = diagnostic.read_bytes() if diagnostic.exists() else None
            report["secondary_permissions_unchanged"] = desktop.attach_empty(args.empty_chart)
            wait_condition(lambda: diagnostic.exists() and diagnostic.read_bytes() != before,
                           "No fresh lock-rejection diagnostic")
            rejected = json.loads(diagnostic.read_text())
            assert rejected["event"] == "worker_lock_not_acquired" and rejected["bridge_version"] == args.expected_bridge
            assert rejected["chart_symbol"] == args.empty_chart.rsplit(",", 1)[0] and rejected["error"] != 0
            rows = desktop.expert_rows()
            assert not any(chart == args.empty_chart for _, chart in rows), "Second worker was not unloaded"
            assert rows.count(("IndicatorLabWorker", args.primary_chart)) == 1
            assert worker_running(root / "worker.lock")
            report["second_worker_rejection"] = rejected
            report["secondary_chart_empty_after_rejection"] = True
        desktop.activate(args.primary_chart)
        relative = "Shared Projects\\ForexPredictor\\mt5\\ReferenceMissing"
        binary = data / "MQL5/Indicators" / (relative + ".ex5")
        request = ExtractionRequest(uuid.uuid4().hex, terminal_identity(data), symbol, "H1",
                                    int(rates[0]["time"]), int(rates[-1]["time"]), kind="custom_default",
                                    indicator_path=relative, buffer_index=1, warmup_rows=0, max_attempts=30,
                                    indicator_sha256=digest(binary.read_bytes()))
        active = submit(root, request)
        report["jobs"].append(request.to_dict())
        original_request = (active / "request.csv").read_bytes()
        observe(active, {"waiting_history"})
        with mailbox_guard(root, request.job_id):
            permissions = desktop.remove_primary(args.primary_chart)
            removed = True
            wait_condition(lambda: not worker_running(root / "worker.lock"), "Primary worker did not stop")
            interrupted = observe(active, {"interrupted"})
            counter = int((active / "attempt.txt").read_text())
            assert interrupted["attempt"] == counter and counter > 0
            assert (root / "request.csv").read_bytes() == original_request
            desktop.attach_empty(args.primary_chart, permissions)
            restored = True
            wait_condition(lambda: worker_running(root / "worker.lock"), "Primary worker did not restart")
            wait_condition(lambda: json.loads((active / "status.json").read_text())["attempt"] > counter,
                           "Restarted job did not preserve/increment its counter", timeout=8)
            resumed = observe(active, {"waiting_history"})
            assert counter < resumed["attempt"] <= request.max_attempts
            assert (active / "request.csv").read_bytes() == original_request
            cancel(root, request.job_id)
            cancelled = observe(active, {"cancelled"})
            assert not (active / "COMPLETE").exists()
            wait_condition(lambda: not (root / "request.csv").exists(), "Cancelled mailbox not cleared")
            report["interrupted_job"] = {"job_id": request.job_id, "interrupted": interrupted,
                                         "resumed": resumed, "cancelled": cancelled,
                                         "request_bytes_unchanged": True, "retry_budget_preserved": True,
                                         "permission_states_unchanged": permissions}
        # Simulate the precise crash window after COMPLETE but before mailbox
        # cleanup. The immutable committed payload must be reused, not extracted.
        immutable = {name: digest((completed / name).read_bytes()) for name in ("data.csv", "manifest.json", "COMPLETE")}
        old_attempts = (completed / "attempt.txt").read_bytes()
        with mailbox_guard(root):
            atomic_write(root / "request.csv", (completed / "request.csv").read_bytes())
            wait_condition(lambda: not (root / "request.csv").exists(), "Committed replay mailbox not cleared", timeout=8)
            state = json.loads((completed / "status.json").read_text())
            assert state["state"] == "complete" and state["detail"] == "existing committed result retained"
            assert immutable == {name: digest((completed / name).read_bytes()) for name in immutable}
            assert (completed / "attempt.txt").read_bytes() == old_attempts
            assert load_bundle(completed).dataset_id == completed_dataset.dataset_id
            report["committed_replay"] = {"job_id": completed.name, "status": state,
                                          "immutable_hashes": immutable, "attempt_counter_unchanged": True}
        final_job, _ = probe()
        report["restored_probe_job_id"] = final_job.name
        desktop.activate(args.primary_chart)
        report["success"] = True
    except Exception as error:
        report["error"] = str(error)
        raise
    finally:
        # Restore only our verified primary worker if a test interruption failed.
        if removed and not restored:
            try:
                desktop.attach_empty(args.primary_chart)
                report["cleanup_primary_restored"] = True
            except Exception as error:
                report["cleanup_primary_error"] = str(error)
        if active is not None and (root / "request.csv").exists():
            with (root / "request.csv").open(encoding="utf-8", newline="") as stream:
                pending = next(csv.DictReader(stream))
            if pending["job_id"] == active.name:
                cancel(root, active.name)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_bytes(canonical_json(report))
        print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
