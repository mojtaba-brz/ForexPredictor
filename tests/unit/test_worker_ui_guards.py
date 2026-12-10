"""Fail-closed UI policy checks. Actual Windows reload is tested separately."""
import importlib.util
from pathlib import Path
from types import SimpleNamespace

import pytest


@pytest.fixture
def helper(monkeypatch):
    scripts = Path(__file__).resolve().parents[2] / "scripts"
    monkeypatch.syspath_prepend(str(scripts))
    spec = importlib.util.spec_from_file_location("worker_ui_guard_tests", scripts / "attach_mt5_worker.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Control:
    def __init__(self, control_id, text, kind="Static", visible=True, enabled=True):
        self.control_id = lambda: control_id
        self.window_text = lambda: text
        self.class_name = lambda: kind
        self.is_visible = lambda: visible
        self.is_enabled = lambda: enabled
        self.handle = 123


def dialog(title="IndicatorLabWorker 1.001 (EURUSD_o,M1)", extras=()):
    return SimpleNamespace(
        window_text=lambda: title, handle=456,
        children=lambda: [Control(10445, "Research-only file extraction worker. No order submission."), *extras],
    )


def test_portable_source_path_is_restricted_to_versioned_worker(helper,tmp_path):
    mql=tmp_path/'MQL5';mql.mkdir()
    valid=Path('Shared Projects')/'IndicatorLabPortable'/'0123456789abcdef'/'mt5'/'IndicatorLabWorker.mq5'
    assert helper.portable_source_relative(str(valid),mql)==valid
    for bad in (Path('..')/'IndicatorLabWorker.mq5',Path('Shared Projects')/'Other'/'0123456789abcdef'/'mt5'/'IndicatorLabWorker.mq5'):
        with pytest.raises(RuntimeError,match='Invalid portable'):helper.portable_source_relative(str(bad),mql)


@pytest.mark.parametrize("title", [
    "OtherEA 1.001 (EURUSD_o,M1)",
    "IndicatorLabWorker 1.001 (GBPUSD_o,M1)",
])
def test_refuse_another_ea_or_chart(helper, title):
    with pytest.raises(RuntimeError, match="expected lab worker/chart"):
        helper.safe_lab_dialog(dialog(title), "EURUSD_o,M1")


def test_hidden_market_template_controls_do_not_imply_a_restriction(helper):
    supplied = dialog(extras=[Control(10575, "Buy", kind="Button", visible=False)])
    assert helper.safe_lab_dialog(supplied, "EURUSD_o,M1").startswith("IndicatorLabWorker ")
    with pytest.raises(RuntimeError, match="restriction"):
        helper.safe_lab_dialog(dialog(extras=[Control(10575, "Buy", kind="Button")]), "EURUSD_o,M1")


@pytest.mark.parametrize("control", [
    Control(1, "Buy", kind="Button"),
    Control(1, "OK", kind="Button", visible=False),
    Control(1, "OK", kind="Button", enabled=False),
])
def test_wrong_or_inactive_button_never_invoked(helper, monkeypatch, control):
    calls = []
    monkeypatch.setitem(__import__("sys").modules, "win32gui",
                        SimpleNamespace(PostMessage=lambda *args: calls.append(args)))
    with pytest.raises(RuntimeError, match="labelled"):
        helper.press_button(dialog(extras=[control]), 1)
    assert calls == []


def test_button_command_is_bound_to_the_verified_dialog_and_control(helper, monkeypatch):
    calls = []
    monkeypatch.setitem(__import__("sys").modules, "win32gui",
                        SimpleNamespace(PostMessage=lambda *args: calls.append(args)))
    helper.press_button(dialog(extras=[Control(1, "OK", kind="Button")]), 1)
    assert calls == [(456, 0x0111, 1, 123)]


def test_foreign_advisor_replacement_prompt_is_answered_no(helper, monkeypatch):
    calls = []
    monkeypatch.setitem(__import__("sys").modules, "win32gui",
                        SimpleNamespace(PostMessage=lambda *args: calls.append(args)))
    prompt = dialog("MetaTrader 5", extras=[
        Control(6, "&Yes", kind="Button"), Control(7, "&No", kind="Button"),
    ])
    with pytest.raises(RuntimeError, match="expected lab worker/chart"):
        helper.safe_lab_dialog(prompt, "EURUSD_o,M1")
    helper.cancel_dialog(prompt)
    assert calls == [(456, 0x0111, 7, 123)]
