import json
import os
from pathlib import Path
import sys

from PySide6.QtCore import QEventLoop
from PySide6.QtWidgets import QApplication, QTableWidget
from indicator_lab.data_gui import DataPage

app = QApplication([])
database = Path(os.environ['INDICATOR_LAB_PROBE_DB'])
page = DataPage(database, QTableWidget())
page.terminal = {'data_path': os.environ['INDICATOR_LAB_TERMINAL_DATA'],
                 'executable': os.environ['INDICATOR_LAB_TERMINAL_EXE']}
page.chart.clear()
page.prepare_worker()
if page.worker is None:
    raise RuntimeError('Worker task did not start')
loop = QEventLoop()
page.worker.finished.connect(loop.quit)
if page.worker.isRunning():
    loop.exec()
status = page.status.text()
print(json.dumps({'status': status, 'chart': page.chart.text(),
                  'success': status.startswith('Lab worker verified on ')}), flush=True)
sys.exit(0 if status.startswith('Lab worker verified on ') else 1)
