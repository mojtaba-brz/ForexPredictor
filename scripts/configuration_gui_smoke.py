"""Render the real typed editor for a saved, explicitly selected configuration."""
import argparse
import os
from pathlib import Path
import json

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtWidgets import QApplication
from indicator_lab.configuration_gui import ConfigurationDialog
from indicator_lab.gui import configure_application_font
from indicator_lab.library import LibraryStore

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--database',type=Path,default=Path('data/library.sqlite3'))
parser.add_argument('--alias',default='Waddah fast 10')
parser.add_argument('--output',type=Path,default=Path('artifacts/configuration-gui.png'))
args = parser.parse_args()
app = QApplication([])
configure_application_font()
store = LibraryStore(args.database)
config = store.load_configuration(args.alias)
row = store.active_location(config)
window = ConfigurationDialog(store,row)
window.set_configuration(config)
window.alias.setText(args.alias)
window.show()
app.processEvents()
assert window.current_configuration() == config
args.output.parent.mkdir(parents=True,exist_ok=True)
assert window.grab().save(str(args.output))
print(json.dumps({'configuration_id':config.configuration_id,'inputs':window.table.rowCount(),
                  'screenshot':str(args.output),'interactive_acceptance':False},indent=2))
window.close()
