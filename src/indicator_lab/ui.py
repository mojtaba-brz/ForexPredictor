"""Shared desktop presentation: readable controls and optional advanced sections."""
from pathlib import PureWindowsPath
import re
from PySide6.QtCore import Qt
from PySide6.QtGui import QPalette,QColor
from PySide6.QtWidgets import QWidget,QVBoxLayout,QToolButton,QFrame,QTableWidget,QApplication


class CollapsibleSection(QWidget):
    def __init__(self,title,parent=None,*,expanded=False):
        super().__init__(parent)
        layout=QVBoxLayout(self);layout.setContentsMargins(0,0,0,0);layout.setSpacing(6)
        self.toggle=QToolButton();self.toggle.setText(title);self.toggle.setCheckable(True);self.toggle.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.toggle.setProperty('sectionHeader',True);self.toggle.setSizePolicy(self.sizePolicy().horizontalPolicy(),self.sizePolicy().verticalPolicy())
        self.content=QFrame();self.content.setObjectName('SectionContent');self.body=QVBoxLayout(self.content);self.body.setContentsMargins(12,8,12,10)
        layout.addWidget(self.toggle);layout.addWidget(self.content);self.toggle.toggled.connect(self.setExpanded);self.setExpanded(expanded)
    def setExpanded(self,expanded):
        self.toggle.setChecked(bool(expanded));self.toggle.setArrowType(Qt.DownArrow if expanded else Qt.RightArrow);self.content.setVisible(bool(expanded))
    def isExpanded(self):return self.toggle.isChecked()


class WorkspaceSurface(QWidget):
    """Let a workspace shrink to its layout minimum before using outer scrolling.

    Qt's default height-for-width uses the preferred heights of every nested tab,
    which otherwise pushes action rows below the viewport even when they fit.
    """
    def __init__(self, page):
        super().__init__()
        self.setObjectName('SetupSurface')
        layout=QVBoxLayout(self);layout.setContentsMargins(0,0,0,0);layout.addWidget(page)

    def heightForWidth(self, width):
        return self.minimumSizeHint().height()


def primary(button):button.setProperty('primary',True)


def fit_initial_window(window,width,height):
    area=window.screen().availableGeometry()
    window.resize(min(width,max(320,area.width()-24)),min(height,max(240,area.height()-48)))


def indicator_label(dataset):
    indicator=dataset.manifest['indicator']
    return (PureWindowsPath(indicator.get('relative_path','')).stem
            or {'builtin_ma':'Moving average','synthetic_reference':'Synthetic reference'}.get(indicator['kind'],'Indicator data'))


def output_label(dataset,column):
    match=re.fullmatch(r'buffer_(\d+)',column)
    if not match:return 'Selected output'
    index=int(match[1])
    for definition in dataset.buffer_definitions:
        if definition.index==index and definition.name:return definition.name
    return f'Output {index+1}'


def analysis_context(dataset,column=None):
    fields=[dataset.manifest['symbol'],dataset.manifest['timeframe'],indicator_label(dataset)]
    if column is not None:fields.append(output_label(dataset,column))
    return ' | '.join(fields)


def apply_theme(window):
    palette=window.palette()
    for role,color in [(QPalette.Window,'#f3f6fa'),(QPalette.WindowText,'#233247'),(QPalette.Base,'#ffffff'),
                       (QPalette.AlternateBase,'#f5f8fc'),(QPalette.Text,'#233247'),(QPalette.Button,'#ffffff'),
                       (QPalette.ButtonText,'#233247'),(QPalette.Highlight,'#dce9fc'),(QPalette.HighlightedText,'#193b6c'),
                       (QPalette.ToolTipBase,'#ffffff'),(QPalette.ToolTipText,'#233247')]:palette.setColor(role,QColor(color))
    if QApplication.instance().palette()!=palette:QApplication.instance().setPalette(palette)
    window.setPalette(palette)
    window.setStyleSheet('''
        QMainWindow { background: #f3f6fa; }
        QWidget#SetupSurface { background: white; }
        QWidget { color: #233247; font-size: 13px; }
        QFrame#AppHeader, QFrame#Sidebar { background: white; border: 0; }
        QLabel#Brand { font-size: 21px; font-weight: 700; color: #172941; }
        QLabel#PageTitle { font-size: 20px; font-weight: 600; }
        QLabel#Muted, QLabel#PageDescription { color: #65748b; }
        QLabel#DatasetSummary { font-weight: 600; }
        QLabel#SourceBadge { background: #e8eefb; color: #274c93; padding: 5px 9px; border-radius: 5px; }
        QLabel#ErrorBanner { background: #fff0ef; color: #a5292c; padding: 9px; border: 1px solid #efb6b5; border-radius: 5px; }
        QPushButton, QToolButton { background: #ffffff; border: 1px solid #d5deea; border-radius: 5px; padding: 6px 11px; min-height: 23px; }
        QPushButton:hover, QToolButton:hover { background: #edf3fd; border-color: #9eb4da; }
        QPushButton:pressed, QToolButton:pressed { background: #dce8fa; }
        QPushButton[primary="true"] { background: #285dca; color: white; border-color: #285dca; font-weight: 600; }
        QPushButton[primary="true"]:hover { background: #204eae; }
        QPushButton:disabled, QToolButton:disabled { background: #f3f5f8; color: #8290a3; border-color: #e1e6ee; }
        QToolButton[sectionHeader="true"] { border: 0; background: transparent; padding-left: 0; font-weight: 600; text-align: left; }
        QFrame#SectionContent { background: #f7f9fc; border: 1px solid #e1e7f0; border-radius: 6px; }
        QLineEdit, QComboBox, QAbstractSpinBox, QDateTimeEdit { background: white; border: 1px solid #d5deea; border-radius: 4px; padding: 4px 6px; min-height: 22px; }
        QLineEdit:focus, QComboBox:focus, QAbstractSpinBox:focus { border-color: #3974dd; }
        QLineEdit:disabled, QComboBox:disabled, QAbstractSpinBox:disabled { background: #f4f6f9; color: #79879b; }
        QComboBox::drop-down { border: 0; width: 21px; }
        QTabWidget::pane { border: 1px solid #dce3ed; border-radius: 5px; background: white; }
        QTabBar::tab { background: #edf1f7; border: 0; padding: 7px 11px; margin-right: 2px; color: #56667c; }
        QTabBar::tab:selected { background: white; color: #214f9f; font-weight: 600; }
        QListWidget#WorkspaceNavigation { background: white; border: 0; outline: 0; }
        QListWidget#WorkspaceNavigation::item { padding: 8px 9px; border-radius: 5px; margin: 1px 5px; }
        QListWidget#WorkspaceNavigation::item:selected { background: #e8effc; color: #204d9c; font-weight: 600; }
        QListWidget#WorkspaceNavigation::item:hover { background: #f0f4fb; }
        QGroupBox { background: white; border: 1px solid #dce3ed; border-radius: 6px; margin-top: 12px; padding: 12px 9px 7px; font-weight: 600; }
        QGroupBox::title { subcontrol-origin: margin; left: 10px; padding: 0 5px; }
        QTreeView { background: white; color: #233247; border: 1px solid #e0e6ef; selection-background-color: #dce9fc; selection-color: #193b6c; }
        QTreeView::branch { background: white; }
        QSplitter::handle { background: #dfe7f3; }
        QScrollBar:vertical { background: #f0f3f8; width: 10px; margin: 0; }
        QScrollBar:horizontal { background: #f0f3f8; height: 10px; margin: 0; }
        QScrollBar::handle { background: #b6c3d6; border-radius: 4px; min-height: 24px; min-width: 24px; }
        QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
        QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }
        QTableView { background: white; alternate-background-color: #f5f8fc; border: 1px solid #e0e6ef; gridline-color: #edf1f7; selection-background-color: #dce9fc; selection-color: #193b6c; }
        QHeaderView::section { background: #edf2f8; border: 0; border-bottom: 1px solid #dae2ee; padding: 6px; font-weight: 600; }
        QTextEdit, QPlainTextEdit { background: white; border: 1px solid #dce3ed; border-radius: 5px; }
        QProgressBar { border: 1px solid #dce3ed; background: #edf2f8; border-radius: 4px; text-align: center; min-height: 17px; }
        QProgressBar::chunk { background: #4079d8; border-radius: 3px; }
        QScrollArea { border: 0; background: transparent; }
        QStatusBar { background: #f3f6fa; color: #65748b; }
    ''')
    for table in window.findChildren(QTableWidget):table.setAlternatingRowColors(True);table.verticalHeader().hide()
