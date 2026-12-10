"""Exercise the visible getting-started workflow without contacting a terminal."""
import time

import pandas as pd
import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from indicator_lab.gui import MainWindow
from indicator_lab.storage import load_bundle


def wait(app, worker):
    deadline = time.monotonic() + 10
    while worker.isRunning() and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(.01)
    assert worker.wait(1000)
    app.processEvents()


def assert_reachable(widget, window):
    """A visible widget may still lie outside an ancestor scroll viewport."""
    parent = widget.parentWidget()
    while parent is not None:
        origin = widget.mapTo(parent, widget.rect().topLeft())
        assert parent.rect().contains(origin)
        assert parent.rect().contains(widget.mapTo(parent, widget.rect().bottomRight()))
        if parent is window:break
        parent = parent.parentWidget()


def test_visible_sample_to_signal_template_to_direction(tmp_path, monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError('The offline workflow must not connect to MT5')
    monkeypatch.setattr('indicator_lab.data_gui.discover_terminal', forbidden)
    app = QApplication.instance() or QApplication([])
    window = MainWindow(library_database=tmp_path/'library.sqlite3')
    window.show();app.processEvents()
    try:
        assert not window.signals.run_button.isEnabled()
        QTest.mouseClick(window.data_page.sample_button, Qt.LeftButton)
        wait(app, window.worker)
        path = window.bundle_path
        original = (path/'data.csv').read_bytes()
        assert window.data_table.rowCount() == 36
        assert window.source_badge.text() == 'SYNTHETIC SAMPLE'
        assert window.data_table.item(0, 0).text() == '2024-01-01 00:00:00'
        assert '1704067200' in window.data_table.item(0, 0).toolTip()
        QTest.mouseClick(window.next_step, Qt.LeftButton);app.processEvents()
        assert window.tabs.currentIndex() == window.navigation.currentRow() == 2
        assert_reachable(window.signals.run_button, window)
        QTest.mouseClick(window.signals.apply_template_button, Qt.LeftButton)
        QTest.mouseClick(window.signals.run_button, Qt.LeftButton)
        wait(app, window.signals.worker)
        assert window.signals.result is not None, window.signals.status.text()
        assert window.signals.result[1]['n_long'] > 0
        assert window.signals.result[1]['n_short'] > 0
        QTest.mouseClick(window.next_step, Qt.LeftButton);app.processEvents()
        assert window.tabs.currentIndex() == window.navigation.currentRow() == 3
        QTest.mouseClick(window.research.run, Qt.LeftButton)
        wait(app, window.research.worker)
        assert window.research.result is not None, window.research.status.text()
        rows = window.research.result[0]
        assert (rows.loc[rows['group'].isin(['Long', 'Short']), 'n'] > 0).all()
        assert (path/'data.csv').read_bytes() == original
        pd.testing.assert_frame_equal(load_bundle(path).bars, window.signals.dataset.bars)
    finally:
        window.close();app.processEvents()


def test_navigation_and_advanced_controls_fit_and_preserve_values(tmp_path):
    app = QApplication.instance() or QApplication([])
    window = MainWindow(library_database=tmp_path/'library.sqlite3')
    window.resize(1280, 820);window.show();app.processEvents()
    try:
        assert window.width() == 1280 and window.height() == 820
        assert window.navigation.count() == window.tabs.count() == 10
        assert not window.tabs.tabBar().isVisible()
        for index in range(10):
            item = window.navigation.item(index)
            QTest.mouseClick(window.navigation.viewport(), Qt.LeftButton,
                             pos=window.navigation.visualItemRect(item).center())
            app.processEvents()
            assert window.tabs.currentIndex() == index
            assert window.page_title.text() == item.text()
        window.tabs.setCurrentIndex(6);app.processEvents()
        assert window.navigation.currentRow() == 6
        page = window.reliability
        assert not page.advanced.isExpanded()
        before = (page.blocks.text(), page.replicates.value(), page.minimum.value(), page.correction.currentData())
        QTest.mouseClick(page.advanced.toggle, Qt.LeftButton);app.processEvents()
        assert page.blocks.isVisible()
        page.blocks.setText('10,20,40')
        QTest.mouseClick(page.advanced.toggle, Qt.LeftButton);app.processEvents()
        assert page.blocks.text() == '10,20,40' and before[1:] == (page.replicates.value(), page.minimum.value(), page.correction.currentData())
        window.reliability_workspace.setCurrentIndex(2);app.processEvents()
        walk = window.walk_forward
        assert not walk.advanced.isExpanded()
        QTest.mouseClick(walk.advanced.toggle, Qt.LeftButton);app.processEvents()
        assert walk.regularization.isVisible() and walk.regularization.value() == 1
        assert window.width() == 1280
    finally:
        window.close();app.processEvents()


def test_visible_error_recovers_and_date_range_labels_follow_controls(tmp_path):
    app = QApplication.instance() or QApplication([])
    window = MainWindow(library_database=tmp_path/'library.sqlite3')
    window.show();app.processEvents()
    try:
        page = window.data_page
        assert page.dates_label.isHidden() and page.date_row.isHidden()
        page.range_mode.setCurrentIndex(1)
        assert not page.dates_label.isHidden() and not page.date_row.isHidden()
        window.load_path(tmp_path/'missing');wait(app, window.worker)
        assert window.error_banner.isVisible() and window.error_banner.text()
        page.open_sample();wait(app, window.worker)
        assert window.error_banner.isHidden() and window.data_table.rowCount() == 36
        successful_path = window.bundle_path
        window.load_path(tmp_path/'still-missing');wait(app, window.worker)
        assert window.bundle_path == successful_path and window.data_table.rowCount() == 36
        assert_reachable(page.run_button, window)
        page.preview_section.setExpanded(True);app.processEvents()
        assert window.data_table.isVisible()
        window.dataset_details.setExpanded(True)
        assert window.context.isVisible() and window.align_button.isVisible()
    finally:
        window.close();app.processEvents()


@pytest.mark.parametrize('size',[(1280,820),(1366,768),(1280,720)])
def test_primary_research_actions_reachable_without_scrolling_and_context_is_readable(tmp_path,size):
    app=QApplication.instance() or QApplication([])
    window=MainWindow(library_database=tmp_path/'library.sqlite3')
    window.resize(*size);window.show();app.processEvents()
    try:
        assert not window.data_page.indices.isVisible()
        assert window.history_workspace.currentWidget() is window.batch
        window.data_page.open_sample();wait(app,window.worker)
        assert window.buffer.currentData()=='buffer_0' and window.buffer.currentText()=='Output 1'
        assert 'Synthetic reference' in window.dataset_summary.text()
        for index,page,button in [(2,window.signals,window.signals.run_button),
                                   (6,window.reliability,window.reliability.run),
                                   (7,window.comparison,window.comparison.run)]:
            window.tabs.setCurrentIndex(index);app.processEvents()
            assert button.isVisible()
            assert_reachable(button,window)
            assert window.signals.dataset.configuration_id[:12] not in page.context.text()
        window.dataset_details.setExpanded(True);app.processEvents()
        assert window.context.isVisible() and window.align_button.isVisible()
        window.dataset_details.setExpanded(False);app.processEvents()
        assert not window.context.isVisible() and window.dataset_details.toggle.isVisible()
        assert window.relationships.neutral.currentData()=='three_way'
        window.relationships.neutral.setCurrentIndex(1)
        assert window.relationships.neutral.currentData()=='conditional_binary'
    finally:window.close();app.processEvents()
