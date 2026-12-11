"""Native Qt + MT5 discovery workflow; isolated library, real closed-bar data.

Automated desktop evidence, not human acceptance or profitability validation.
No schema imports, manual output definitions, or orders.
"""
import argparse
import json
import time
from pathlib import Path, PureWindowsPath

from PySide6.QtCore import QTimer, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QTreeWidgetItemIterator

from indicator_lab.buffer_wizard import BufferWizard
from indicator_lab.configuration_gui import ConfigurationDialog
from indicator_lab.gui import MainWindow
from indicator_lab.library import LibraryStore
from indicator_lab.storage import load_bundle


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--ledger',type=Path,required=True,help='Existing active exposure ledger for native research')
    args=parser.parse_args()
    if not args.ledger.is_file():parser.error('--ledger must name the existing active exposure ledger')
    args.output.mkdir(parents=True,exist_ok=False)
    app=QApplication([])
    if app.platformName()!='windows':raise RuntimeError('Native Windows Qt required')
    window=MainWindow(library_database=args.output/'library.sqlite3',locks_path=args.ledger);window.show()
    page=window.data_page;started=time.monotonic()
    result={'human_acceptance':False,'platform':app.platformName(),'passed':False,'stages':[]}
    timer=QTimer();stage={'editor':False,'probe':False,'preview':False,'saved':False};errors=[]
    def wait(predicate,seconds=90):
        deadline=time.monotonic()+seconds
        while not predicate() and not errors and time.monotonic()<deadline:
            app.processEvents();time.sleep(.02)
        if errors:raise RuntimeError(errors[0])
        if not predicate():raise TimeoutError(page.status.text())
        app.processEvents()
    def drive_dialog():
        dialog=QApplication.activeModalWidget()
        try:
            if isinstance(dialog,ConfigurationDialog) and not stage['editor']:
                names=[dialog.table.item(i,1).text() for i in range(dialog.table.rowCount())]
                assert len(names)==12 and names[:3]==['Fast_MA','BBDeviation','Sensetive'],names
                dialog.table.item(0,3).setText('10')
                assert dialog.current_configuration().parameters[0].value==10
                assert dialog.grab().save(str(args.output/'edited-inputs.png'))
                result['parameter_names']=names;stage['editor']=True
                QTest.mouseClick(dialog.continue_button,Qt.LeftButton)
            elif isinstance(dialog,BufferWizard):
                if not stage['probe']:
                    stage['probe']=True;QTest.mouseClick(dialog.probe,Qt.LeftButton)
                elif dialog.report and dialog.report['state']=='complete' and not dialog.busy():
                    if not stage['preview']:
                        profile=dialog.profile()
                        assert [b.index for b in profile.buffers]==[0,1,2],profile
                        assert [b.name for b in profile.buffers]==['Signal Line','MACD histogram magnitude','MACD histogram color']
                        assert [b.sentinels for b in profile.buffers]==[(0.,),(0.,),()]
                        result['profile']=profile.to_dict();result['probe_report']=dialog.report
                        stage['preview']=True;dialog.table.setCurrentCell(1,2)
                    elif dialog.chart.frame is not None and not dialog.preview_worker.isRunning() and not stage['saved']:
                        result['preview_rows']=len(dialog.chart.frame)
                        assert dialog.grab().save(str(args.output/'named-outputs-preview.png'))
                        stage['saved']=True;QTest.mouseClick(dialog.use_profile,Qt.LeftButton)
        except Exception as error:
            errors.append(repr(error));timer.stop()
            if dialog is not None and not getattr(dialog,'busy',lambda:False)():dialog.reject()
    try:
        QTest.mouseClick(page.connect_button,Qt.LeftButton);wait(lambda:not page.busy())
        assert page.terminal,page.status.text()
        page.symbol.setCurrentText('EURUSD_o');page.timeframe.setCurrentText('H1');page.chart.clear()
        page.count.setValue(500);page.warmup.setValue(100)
        library=window.library;window.tabs.setCurrentIndex(1);library.search.setText('waddah_attar_explosion');app.processEvents()
        store=LibraryStore(page.database)
        relative=PureWindowsPath('Shared Projects/ForexPredictor/MT4-5-IndicatorCollection/MT5-Indicators/waddah_attar_explosion.ex5')
        entries=[r for r in store.entries() if PureWindowsPath(r['relative_path'])==relative]
        assert len(entries)==1,entries
        iterator=QTreeWidgetItemIterator(library.tree)
        while iterator.value() and iterator.value().data(0,Qt.UserRole)!=entries[0]['location_id']:iterator+=1
        assert iterator.value() is not None
        library.tree.setCurrentItem(iterator.value());timer.timeout.connect(drive_dialog);timer.start(80)
        QTest.mouseClick(library.start,Qt.LeftButton)
        wait(lambda:stage['editor'] and page.configuration.currentData() and not page.busy())
        result['stages'].append('named settings saved with Fast_MA=10')
        assert page.profile.currentData() is None
        QTest.mouseClick(page.run_button,Qt.LeftButton)
        wait(lambda:stage['saved'] and window.bundle_path is not None and not window.worker.isRunning(),150)
        result['stages'].append('bounded discovery, preview and automatic multi-buffer extraction')
        dataset=load_bundle(window.bundle_path)
        assert len(dataset.bars)==500
        assert [b.index for b in dataset.buffer_definitions]==[0,1,2]
        result.update(raw_rows=len(dataset.bars),bundle=str(window.bundle_path),
                      source_id=dataset.manifest['source_id'],symbol=dataset.manifest['symbol'],
                      timeframe=dataset.manifest['timeframe'],output_labels=[window.buffer.itemText(i) for i in range(window.buffer.count())],
                      preview_is_discovery_exposure=True,passed=True)
        assert window.grab().save(str(args.output/'research-results.png'))
    finally:
        timer.stop()
        if page.busy():page.cancel_work();wait(lambda:not page.busy(),40)
        result['elapsed_seconds']=time.monotonic()-started
        result['errors']=errors
        (args.output/'results.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
        window.close();app.processEvents()
    print(json.dumps({'passed':result['passed'],'elapsed_seconds':result['elapsed_seconds']}))


if __name__=='__main__':main()
