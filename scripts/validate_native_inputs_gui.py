"""Exercise the visible Windows indicator-to-named-editor path using real MT5.

Fresh isolated library, compiled-only ReferenceTyped, no imported input schema.
Closes the settings editor without saving. This is native UI automation evidence,
not human user acceptance or validation of arbitrary indicator compatibility.
"""
import argparse
from dataclasses import replace
import json
import os
from pathlib import Path, PureWindowsPath
import time

from PySide6.QtCore import QTimer, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QTreeWidgetItemIterator, QPushButton

from indicator_lab.configuration_gui import ConfigurationDialog
from indicator_lab.gui import MainWindow
from indicator_lab.library import LibraryStore
from indicator_lab.configurations import TypedParameter


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--legacy-saved', action='store_true', help='Stage old numbered settings with edited values, then use Edit settings')
    args = parser.parse_args()
    if os.environ.get('QT_QPA_PLATFORM', 'windows') != 'windows':
        raise RuntimeError('This acceptance check requires native Windows Qt')
    args.output.mkdir(parents=True, exist_ok=False)
    app = QApplication([])
    window = MainWindow(library_database=args.output / 'library.sqlite3')
    window.resize(1280, 820)
    window.show()
    page = window.data_page
    result = {'native_platform': app.platformName(), 'human_acceptance': False,
              'device_pixel_ratio': window.devicePixelRatioF(),
              'available_screen': [app.primaryScreen().availableGeometry().width(),
                                   app.primaryScreen().availableGeometry().height()]}
    started = time.monotonic()
    def wait(predicate, seconds=30):
        deadline = time.monotonic() + seconds
        while not predicate() and time.monotonic() < deadline:
            app.processEvents()
            time.sleep(.02)
        if not predicate():
            raise TimeoutError(page.status.text())
        app.processEvents()
    try:
        QTest.mouseClick(page.connect_button, Qt.LeftButton)
        wait(lambda: not page.busy())
        assert page.terminal, page.status.text()
        page.symbol.setCurrentText('EURUSD_o')
        page.timeframe.setCurrentText('H1')
        # A previous worker-chart artifact must not force a missing chart.
        page.chart.clear()
        window.tabs.setCurrentIndex(1)
        library = window.library
        library.search.setText('ReferenceTyped')
        app.processEvents()
        store = LibraryStore(page.database)
        expected = PureWindowsPath('Shared Projects/ForexPredictor/mt5/ReferenceTyped.ex5')
        entries = [r for r in store.entries() if PureWindowsPath(r['relative_path']) == expected]
        assert len(entries) == 1
        entry = entries[0]
        assert not store.configuration_aliases(entry['definition_id'])
        root = Path(page.terminal['data_path']) / 'MQL5/Indicators'
        assert not root.joinpath(*expected.with_suffix('.mq5').parts).exists()
        legacy=None
        if args.legacy_saved:
            from indicator_lab.default_setup import discover_defaults_automatically
            probe=discover_defaults_automatically(store,entry,page.terminal['executable'],Path(page.terminal['data_path']),'EURUSD_o','H1')
            if probe['configuration'] is None:raise RuntimeError(str(probe['status']))
            factory=probe['configuration']
            values=tuple(TypedParameter(p.mql_type,True if i==0 else 2.5 if i==12 else p.value,f'Input {i+1}')
                         for i,p in enumerate(factory.parameters))
            legacy=replace(factory,parameters=values)
            store.save_configuration(legacy,'Legacy edited settings')
            page.refresh_presets()
            assert page.configuration.currentData()==legacy.configuration_id
            assert not store.input_metadata_aliases(entry['definition_id'])
        iterator = QTreeWidgetItemIterator(library.tree)
        while iterator.value() and iterator.value().data(0, Qt.UserRole) != entry['location_id']:
            iterator += 1
        assert iterator.value() is not None
        library.tree.setCurrentItem(iterator.value())
        observed = []
        timer = QTimer()
        def inspect():
            dialog = QApplication.activeModalWidget()
            if not isinstance(dialog, ConfigurationDialog):
                return
            try:
                names = [dialog.table.item(i, 1).text() for i in range(dialog.table.rowCount())]
                assert len(names) == 15 and names[0] == 'InpFlag' and names[-1] == 'InpEnum', names
                assert dialog.table.isColumnHidden(0) and dialog.table.isColumnHidden(2)
                assert dialog.current_configuration().parameters[12].value == (2.5 if legacy else 1.)
                if legacy:
                    assert dialog.current_configuration().parameters[0].value is True
                    assert dialog.metadata.parameters[0].default is False
                    assert dialog.metadata.parameters[12].default == 1.
                assert not dialog.advanced.isExpanded()
                result['editor_frame_inside_screen']=dialog.screen().availableGeometry().contains(dialog.frameGeometry())
                assert result['editor_frame_inside_screen']
                parent=dialog.continue_button.parentWidget()
                assert parent is dialog and dialog.rect().contains(dialog.continue_button.geometry())
                assert 'SHA-256' not in dialog.status.text()
                assert not any(c.isVisible() for c in dialog.findChildren(QPushButton)
                               if c.text() in ('Import preset...', 'Load input profile...', 'Load inputs from bundle...'))
                assert dialog.alias.text() == ('Legacy edited settings' if legacy else 'ReferenceTyped default settings')
                result.update(names=names, metadata=dialog.metadata.to_dict(),
                              screenshot=str(args.output / 'named-editor.png'))
                assert dialog.grab().save(result['screenshot'])
                if legacy:
                    result['saved_values_retained']=True
                    dialog.table.scrollToItem(dialog.table.item(12,3));app.processEvents()
                    assert dialog.grab().save(str(args.output/'edited-values.png'))
                observed.append(True)
            except Exception as error:
                result['error'] = str(error)
                observed.append(False)
            finally:
                timer.stop()
                dialog.reject()
        timer.timeout.connect(inspect)
        timer.start(50)
        if legacy:
            window.tabs.setCurrentIndex(0);app.processEvents()
            QTest.mouseClick(page.edit_button,Qt.LeftButton)
        else:QTest.mouseClick(library.start, Qt.LeftButton)
        wait(lambda: bool(observed), 45)
        assert observed == [True], result.get('error', page.status.text())
        if legacy:assert store.load_configuration('Legacy edited settings')==legacy
        else:assert not store.configuration_aliases(entry['definition_id'])
        assert store.input_metadata_aliases(entry['definition_id'])
        result['passed'] = True
    finally:
        if page.busy():
            page.cancel_work()
            wait(lambda: not page.busy(), 35)
        result['elapsed_seconds'] = time.monotonic() - started
        (args.output / 'results.json').write_text(json.dumps(result, indent=2), encoding='utf-8')
        window.close()
        app.processEvents()
    print(json.dumps({'passed': result['passed'], 'names': result['names'],
                      'elapsed_seconds': result['elapsed_seconds']}))


if __name__ == '__main__':
    main()
