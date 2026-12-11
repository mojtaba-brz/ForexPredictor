"""Desktop shell: background loading, real imported values, explicit phase limits."""
from __future__ import annotations

import json
import os
from pathlib import Path, PureWindowsPath
import sys

import pandas as pd
from PySide6.QtCore import QThread, Signal, Qt, QSize
from PySide6.QtGui import QFont, QFontDatabase, QKeySequence, QShortcut
from PySide6.QtWidgets import (QApplication, QFileDialog, QHBoxLayout, QLabel, QLineEdit,
                              QListWidget, QMainWindow, QMenu, QMessageBox, QPushButton, QSplitter, QTabWidget, QComboBox,
                              QTableWidget, QTableWidgetItem, QTextEdit, QVBoxLayout, QWidget, QFrame, QScrollArea)

from .ui import CollapsibleSection, WorkspaceSurface, apply_theme, primary,indicator_label,output_label,fit_initial_window
from .storage import load_bundle
from .targets import analysis_summary
from .library_gui import LibraryPage
from .signals_gui import SignalsPage
from .data_gui import DataPage
from .research_gui import ResearchPage
from .relationships_gui import RelationshipsPage
from .horizons_gui import HorizonsPage,PreviewHistoryPage
from .comparison_gui import ComparisonPage
from .reliability_gui import ReliabilityPage
from .validation import ValidationStore,open_research_bundle,workspace_locks
from .validation_gui import LockedValidationPage
from .walk_forward_gui import WalkForwardPage
from .profitability_gui import ProfitabilityPage

TABS = ["MT5 & Data", "Indicator Library & Configurations", "Features & Signals",
        "Direction & Probability", "Returns & Relationships", "Horizons & Regimes",
        "Statistical Reliability & Validation", "Comparison", "Profitability", "Experiments & History"]


def configure_application_font() -> None:
    if QApplication.instance().style().objectName().lower()!='fusion':QApplication.instance().setStyle('Fusion')
    # Qt's offscreen Windows plugin does not discover system fonts reliably.
    # Use the same installed font for the real app and rendered acceptance images.
    font_file = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts" / "segoeui.ttf"
    if "Segoe UI" not in QFontDatabase.families() and font_file.is_file():
        QFontDatabase.addApplicationFont(str(font_file))
    if "Segoe UI" in QFontDatabase.families():
        QApplication.instance().setFont(QFont("Segoe UI", 10))


class LoadWorker(QThread):
    loaded = Signal(object)
    failed = Signal(str)

    def __init__(self, path: Path, horizons: list[int], parent=None, buffer_column=None,locks_path=None,expected_dataset_id=None):
        super().__init__(parent)
        self.path, self.horizons = path, horizons
        self.buffer_column = buffer_column
        self.locks_path=locks_path;self.expected_dataset_id=expected_dataset_id

    def run(self) -> None:
        try:
            def checked_loader(path):
                dataset=load_bundle(path)
                if self.expected_dataset_id is not None and dataset.dataset_id!=self.expected_dataset_id:
                    raise ValueError('Recovered dataset identity changed; restore the original archive again.')
                return dataset
            dataset = open_research_bundle(self.path,self.locks_path,loader=checked_loader) if self.locks_path else checked_loader(self.path)
            column = self.buffer_column if self.buffer_column in dataset.buffer_columns else dataset.buffer_columns[0]
            frame, summary = analysis_summary(dataset.analysis_bars(column), self.horizons, column)
            self.loaded.emit((dataset, frame, summary, column))
        except Exception as error:
            self.failed.emit(str(error))


class MainWindow(QMainWindow):
    def __init__(self, *, library_database=Path("data/library.sqlite3"),locks_path=None,home_library=None):
        super().__init__()
        configure_application_font()
        self.setWindowTitle("MT5 Indicator Research Lab")
        fit_initial_window(self,1280,840)
        self.worker = None
        self.workspace_root=Path(library_database).parent
        from .workspace_activation import ACTIVATION,inspect_prepared_workspace
        marker=self.workspace_root/ACTIVATION
        if marker.exists() or marker.is_symlink():
            if locks_path is None:
                raise ValueError('A prepared workspace requires the existing shared protection ledger')
            prepared=inspect_prepared_workspace(self.workspace_root,active_ledger=locks_path)
            if Path(library_database).resolve()!=Path(prepared['library']):
                raise ValueError('Select the verified prepared indicator settings')
        self.locks_path=workspace_locks(self.workspace_root,locks_path)
        self.home_library=Path(home_library) if home_library is not None else (None if marker.exists() else Path(library_database))
        if marker.exists():self.setWindowTitle('MT5 Indicator Research Lab — recovered workspace')
        self.bundle_path = None
        self._loading_path = None
        outer = QWidget()
        layout = QVBoxLayout(outer);layout.setContentsMargins(12,10,12,8);layout.setSpacing(6)
        header=QFrame();header.setObjectName('AppHeader');header_layout=QHBoxLayout(header)
        brand=QLabel('IndicatorLab');brand.setObjectName('Brand');header_layout.addWidget(brand)
        badge=QLabel('Research only');badge.setObjectName('Muted');header_layout.addWidget(badge);header_layout.addStretch()
        self.open_button=QPushButton('Open dataset');self.open_button.setToolTip('Open a completed extraction or aligned dataset (Ctrl+O)')
        self.open_button.clicked.connect(self.choose_bundle);header_layout.addWidget(self.open_button)
        self.backup_button=QPushButton('Backups');menu=QMenu(self.backup_button)
        menu.addAction('Back up research data...',lambda:self.open_workspace_backup(False))
        menu.addAction('Restore research archive...',lambda:self.open_workspace_backup(True))
        if self.home_library is not None:
            menu.addAction('Activate recovered workspace...',self.open_workspace_activation)
            if self.home_library.parent.resolve()!=self.workspace_root.resolve():
                menu.addAction('Return to original workspace...',self.return_to_original_workspace)
        menu.addAction('Reuse recovered discovery plan...',self.reuse_recovered_batch)
        menu.addAction('Reuse recovered extraction plan...',self.reuse_recovered_extraction)
        menu.addAction('Reuse recovered workflow...',self.reuse_recovered_workflow)
        menu.addAction('Browse archived campaigns...',self.browse_archived_campaigns)
        menu.addAction('Related-market exposure protection...',self.open_related_markets)
        self.backup_button.setMenu(menu);header_layout.addWidget(self.backup_button)
        self.next_step=QPushButton('Set up MT5');primary(self.next_step);self.next_index=0
        self.next_step.clicked.connect(lambda:self.tabs.setCurrentIndex(self.next_index));header_layout.addWidget(self.next_step)
        layout.addWidget(header)
        row=QHBoxLayout();self.dataset_summary=QLabel('Start with MT5 data or try the synthetic sample below.');self.dataset_summary.setObjectName('DatasetSummary')
        self.dataset_summary.setWordWrap(True);row.addWidget(self.dataset_summary,1)
        self.source_badge=QLabel('No dataset');self.source_badge.setObjectName('SourceBadge');row.addWidget(self.source_badge);layout.addLayout(row)
        self.dataset_details=CollapsibleSection('Dataset details and timeframe alignment')
        # Keep the disclosure beside the context instead of spending a full
        # workspace row on a collapsed section. Its body remains full width.
        row.addWidget(self.dataset_details.toggle)
        self.dataset_details.hide();self.dataset_details.toggle.toggled.connect(self.dataset_details.setVisible)
        self.context=QLabel('No dataset selected. Research only. No live orders.');self.context.setWordWrap(True);self.dataset_details.body.addWidget(self.context)
        self.align_button=QPushButton('Align timeframes...');self.align_button.clicked.connect(self.open_alignment)
        self.dataset_details.body.addWidget(self.align_button,0,Qt.AlignLeft);layout.addWidget(self.dataset_details)
        controls=QHBoxLayout();controls.addWidget(QLabel('Forecast candles:'))
        self.horizons=QLineEdit('1,2,3,5,10');self.horizons.setMaximumWidth(170)
        self.horizons.setToolTip('Unique positive numbers of actual future bars, separated by commas. Gaps are not filled.')
        controls.addWidget(self.horizons)
        self.recalculate=QPushButton('Apply');self.recalculate.setToolTip('Reload the dataset with these horizons (Ctrl+Enter)')
        self.recalculate.clicked.connect(lambda:self.load_path(self.bundle_path) if self.bundle_path else None);controls.addWidget(self.recalculate)
        controls.addSpacing(15);controls.addWidget(QLabel('Indicator buffer:'));self.buffer=QComboBox();self.buffer.setMinimumWidth(180);self.buffer.setMinimumContentsLength(18);self.buffer.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.buffer.currentIndexChanged.connect(lambda:self.load_path(self.bundle_path) if self.bundle_path else None);controls.addWidget(self.buffer);controls.addStretch()
        layout.addLayout(controls)
        self.error_banner=QLabel();self.error_banner.setObjectName('ErrorBanner');self.error_banner.setWordWrap(True);self.error_banner.hide();layout.addWidget(self.error_banner)
        splitter=QSplitter();splitter.setChildrenCollapsible(False)
        sidebar=QFrame();sidebar.setObjectName('Sidebar');sidebar.setMinimumWidth(180);sidebar.setMaximumWidth(200);side=QVBoxLayout(sidebar);side.setContentsMargins(5,10,5,10)
        caption=QLabel('RESEARCH WORKSPACE');caption.setObjectName('Muted');side.addWidget(caption)
        self.navigation=QListWidget();self.navigation.setObjectName('WorkspaceNavigation');side.addWidget(self.navigation,1)
        self.project_context=QLabel('No dataset loaded');self.project_context.setWordWrap(True);self.project_context.setObjectName('Muted');side.addWidget(self.project_context)
        splitter.addWidget(sidebar)
        content=QWidget();content_layout=QVBoxLayout(content);content_layout.setContentsMargins(8,0,0,0)
        self.page_title=QLabel();self.page_title.setObjectName('PageTitle');content_layout.addWidget(self.page_title)
        self.page_description=QLabel();self.page_description.setObjectName('PageDescription');self.page_description.setWordWrap(True);content_layout.addWidget(self.page_description)
        self.tabs=QTabWidget();self.tabs.tabBar().hide();content_layout.addWidget(self.tabs,1)
        self.data_table = QTableWidget()
        self.return_table = QTableWidget()
        self.provenance = QTextEdit()
        self.provenance.setReadOnly(True)
        self.library = LibraryPage(library_database, self)
        self.signals = SignalsPage(library_database,self)
        self.research=ResearchPage(self.horizons,self)
        self.signals.preview_ready.connect(self.research.set_signals)
        self.signals.preview_ready.connect(self.signal_step_ready)
        self.relationships=RelationshipsPage(self.horizons,self.return_table,self)
        self.signals.preview_ready.connect(self.relationships.set_signals)
        audit_path=Path(library_database).parent/'research_audit.sqlite3'
        self.horizon_research=HorizonsPage(self.horizons,audit_path,self)
        self.signals.preview_ready.connect(self.horizon_research.set_signals)
        self.comparison=ComparisonPage(self.horizons,audit_path,self,locks_path=self.locks_path)
        self.signals.preview_ready.connect(self.comparison.set_signals)
        self.reliability=ReliabilityPage(self.horizons,audit_path,self)
        self.signals.preview_ready.connect(self.reliability.set_signals)
        self.locked_validation=LockedValidationPage(self.horizons,self.locks_path,audit_path,
            lambda:[selection for selection in self.comparison.selections if self.comparison.included[selection.selection_id]],self)
        self.locked_validation.prefix_requested.connect(lambda path:self.load_path(Path(path)))
        self.reliability_workspace=QTabWidget();self.reliability_workspace.addTab(self.reliability,'Exploratory reliability')
        self.reliability_workspace.addTab(self.locked_validation,'Locked final validation')
        self.walk_forward=WalkForwardPage(self.horizons,audit_path,self,locks_path=self.locks_path);self.signals.preview_ready.connect(self.walk_forward.set_signals)
        self.reliability_workspace.addTab(self.walk_forward,'Walk-forward')
        self.preview_history=PreviewHistoryPage(audit_path,self)
        self.horizon_research.audit_changed.connect(self.preview_history.refresh)
        self.comparison.audit_changed.connect(self.preview_history.refresh)
        self.reliability.audit_changed.connect(self.preview_history.refresh)
        self.walk_forward.audit_changed.connect(self.preview_history.refresh)
        self.history_workspace=QTabWidget();self.history_workspace.addTab(self.provenance,'Dataset provenance')
        self.history_workspace.addTab(self.preview_history,'Research preview attempts')
        from .batch_gui import BatchPage
        self.batch=BatchPage(self.horizons,Path(library_database).parent/'batches.sqlite3',self.locks_path,self);self.history_workspace.addTab(self.batch,'Discovery batches')
        self.data_page=DataPage(library_database,self.data_table,self)
        self.profitability=ProfitabilityPage(audit_path,self,terminal_provider=lambda:self.data_page.terminal if not self.data_page.busy() else None)
        self.locked_validation.profitability_provider=lambda:(self.profitability.specification(),self.profitability.research_plan(),self.profitability.fx_source)
        self.signals.preview_ready.connect(self.profitability.set_signals)
        self.profitability.audit_changed.connect(self.preview_history.refresh)
        from .extraction_gui import ExtractionPage
        self.extractions=ExtractionPage(library_database,self);self.history_workspace.addTab(self.extractions,'MT5 parameter extractions')
        self.extractions.paths_ready.connect(self.extractions_to_discovery)
        from .workflow_gui import WorkflowPage
        self.workflows=WorkflowPage(self.extractions,self.batch,self);self.history_workspace.addTab(self.workflows,'Automated workflows')
        self.workflows.setup_requested.connect(lambda:(self.batch.setup.setExpanded(True),self.history_workspace.setCurrentWidget(self.batch)))
        self.workflows.extraction_requested.connect(lambda:(self.extractions.setup.setExpanded(True),self.history_workspace.setCurrentWidget(self.extractions)))
        self.workflows.discovery_requested.connect(self.open_workflow_discovery)
        from .research_stages_gui import ResearchStagesPage
        self.research_stages=ResearchStagesPage(self.workflows,self.batch,self.locked_validation,self);self.history_workspace.addTab(self.research_stages,'Research stages')
        self.research_stages.validation_requested.connect(self.open_stage_validation)
        self.research_stages.discovery_requested.connect(lambda:(self.batch.setup.setExpanded(True),self.history_workspace.setCurrentWidget(self.batch)))
        self.research_stages.extraction_requested.connect(lambda:(self.extractions.setup.setExpanded(True),self.history_workspace.setCurrentWidget(self.extractions)))
        self.research_stages.case_requested.connect(self.open_stage_case)
        self.history_workspace.setCurrentWidget(self.batch)
        self.data_page.open_requested.connect(self.choose_bundle)
        self.data_page.bundle_ready.connect(lambda path:self.load_path(Path(path)))
        self.data_page.terminal_ready.connect(self.terminal_selected)
        self.data_page.library_requested.connect(lambda:self.tabs.setCurrentIndex(1))
        self.library.configurations_changed.connect(self.data_page.refresh_presets)
        self.library.defaults_requested.connect(self.read_indicator_defaults)
        self.library.research_requested.connect(self.use_indicator_configuration)
        self.data_page.defaults_ready.connect(self.library.edit_configuration)
        for index, title in enumerate(TABS):
            if index == 0:
                page = self.data_page
            elif index == 1:
                page = self.library
            elif index == 2:
                page = self.signals
            elif index == 3:
                page = self.research
            elif index == 4:
                page = self.relationships
            elif index == 5:
                page = self.horizon_research
            elif index == 6:
                page = self.reliability_workspace
            elif index == 7:
                page = self.comparison
            elif index == 8:
                page = self.profitability
            elif index == 9:
                page = self.history_workspace
            else:
                page = QLabel(f"{title}\nScheduled for a later milestone; no computed results yet.")
                page.setWordWrap(True)
            scroller=QScrollArea();scroller.setWidgetResizable(True);scroller.setFrameShape(QFrame.NoFrame);scroller.setWidget(WorkspaceSurface(page))
            self.tabs.addTab(scroller, title.replace("&", "&&"))
        names=['Data & MT5','Indicators','Features & signals','Direction','Returns','Horizons & regimes','Reliability','Compare','Profitability','Batches & history']
        self.page_descriptions=[
            'Connect your terminal, choose an indicator, and extract data. You can also explore a saved dataset.',
            'Find indicators and save their input settings and buffer profiles.',
            'Define the feature and signal rules to use in your research.',
            'Study future direction and compare signals with the matched baseline.',
            'Explore forward returns, relationships, and probability forecasts.',
            'Compare forecast horizons and market conditions.',
            'Estimate uncertainty, run walk-forward models, or protect a final validation period.',
            'Compare selected indicators and rules on clearly defined samples.',
            'Simulate fixed-horizon trades with explicit contract and cost assumptions; inspect logs, equity and drawdown.',
            'Run saved-data discovery batches and review provenance and recorded research attempts.']
        self.navigation.addItems(names)
        self.navigation.setUniformItemSizes(True)
        for i,title in enumerate(TABS):
            self.navigation.item(i).setToolTip(title);self.navigation.item(i).setSizeHint(QSize(160,38))
        self.navigation.currentRowChanged.connect(self.tabs.setCurrentIndex)
        self.tabs.currentChanged.connect(self.update_navigation)
        self.navigation.setCurrentRow(0);self.update_navigation(0)
        splitter.addWidget(content);splitter.setStretchFactor(0,0);splitter.setStretchFactor(1,1);splitter.setSizes([190,1060])
        layout.addWidget(splitter, 1)
        self.setCentralWidget(outer)
        self.statusBar().showMessage("Connect to MT5 to extract data, or open a completed dataset.")
        QShortcut(QKeySequence('Ctrl+O'),self,activated=self.choose_bundle)
        QShortcut(QKeySequence('Ctrl+Return'),self,activated=self.recalculate.click)
        self.recalculate.setEnabled(False);self.buffer.setEnabled(False)
        apply_theme(self)

    def workspace_busy(self):
        pages=(self.profitability,self.research_stages,self.workflows,self.extractions,self.batch,
               self.walk_forward,self.locked_validation,self.reliability,self.comparison,
               self.horizon_research,self.relationships.forecast,self.data_page)
        return (any(page.busy() for page in pages) or self.library.is_scanning()
                or any(worker and worker.isRunning() for worker in
                       (self.worker,self.relationships.worker,self.research.worker,self.signals.worker)))

    def open_related_markets(self):
        if self.workspace_busy():
            self.statusBar().showMessage('Finish or cancel research before changing exposure protection.');return
        from .market_alias_gui import RelatedMarketDialog
        from .validation import market
        dataset=getattr(self.library,'current_dataset',None)
        RelatedMarketDialog(ValidationStore(self.locks_path),self,
            current_market=market(dataset) if dataset is not None else None).exec()

    def open_workspace_backup(self,restore):
        if self.workspace_busy():
            self.statusBar().showMessage('Finish or cancel the current research operation before managing backups.')
            return
        from .workspace_backup_gui import WorkspaceBackupDialog
        dialog=WorkspaceBackupDialog(self.workspace_root,self.locks_path,restore,self,
            additional_bundles=(self.bundle_path,) if self.bundle_path else ())
        dialog.exec()
        if dialog.selected_source:
            self.load_path(Path(dialog.selected_source['path']),expected_dataset_id=dialog.selected_source['dataset_id'])

    def open_workspace_activation(self):
        if self.workspace_busy():
            self.statusBar().showMessage('Finish or cancel research before changing workspace.');return
        from .workspace_selection_gui import WorkspaceSelectionDialog
        dialog=WorkspaceSelectionDialog(self.home_library,self.locks_path,self)
        if dialog.exec() and dialog.result_info:
            QMessageBox.information(self,'Workspace selected','The recovered workspace will open the next time you start IndicatorLab. The original workspace and its protection ledger remain intact.')
            self.close()

    def return_to_original_workspace(self):
        if self.workspace_busy():
            self.statusBar().showMessage('Finish or cancel research before changing workspace.');return
        if QMessageBox.question(self,'Return to original workspace','Confirm that other workspace writers are stopped. Return to the original workspace on next launch? The protection ledger and all research data are retained.')!=QMessageBox.StandardButton.Yes:return
        try:
            from .workspace_activation import return_to_home
            return_to_home(self.home_library,active_ledger=self.locks_path)
        except (ValueError,OSError,RuntimeError) as error:
            QMessageBox.warning(self,'Cannot change workspace',str(error));return
        self.close()

    def browse_archived_campaigns(self):
        if self.workspace_busy():
            self.statusBar().showMessage('Finish or cancel the current operation before browsing archives.');return
        folder=QFileDialog.getExistingDirectory(self,'Select recovered research folder')
        if not folder:return
        from .recovered_campaigns_gui import ArchivedCampaignDialog
        page=self.research_stages
        dialog=ArchivedCampaignDialog(folder,self,store=page.store);dialog.exec()
        if dialog.registration is None:return
        campaign,stage,reservation,extraction,label,declaration=dialog.registration
        from .recover_campaign import register_fresh_campaign,register_fresh_campaign_family
        self.tabs.setCurrentIndex(9);self.history_workspace.setCurrentWidget(page)
        def completed(result):
            page.created(result['campaign_id']);page.registered(result['stage_id'])
            page.status.setText(f"New coarse campaign registered ({len(result['stage_ids'])} stages). Prior final remains consumed; review the new cases before Run.")
        def operation(worker):
            options={'label':label,'declaration':declaration,'cancelled':worker.isInterruptionRequested}
            if isinstance(stage,dict):
                return register_fresh_campaign_family(folder,campaign,stage,page.store,reservation,**options)
            return register_fresh_campaign(folder,campaign,stage,page.store,reservation,extraction,**options)
        page.work(operation,completed)

    def reuse_recovered_batch(self):
        if self.workspace_busy():
            self.statusBar().showMessage('Finish or cancel the current operation before recovering a discovery plan.');return
        folder=QFileDialog.getExistingDirectory(self,'Select recovered research folder')
        if not folder:return
        from .workspace_backup_gui import RecoveredBatchDialog
        from .recovered_discovery import register_recovered_discovery
        dialog=RecoveredBatchDialog(folder,self);dialog.exec()
        if not dialog.batch_id:return
        identity=dialog.batch_id;declaration=dialog.confirm.text()
        self.tabs.setCurrentIndex(9);self.history_workspace.setCurrentWidget(self.batch)
        self.batch.status.setText('Verifying recovered sources and registering a new discovery family...')
        self.batch.start(lambda worker:register_recovered_discovery(folder,identity,self.batch.store,
            declaration=declaration,cancelled=worker.isInterruptionRequested),self.batch.planned)

    def reuse_recovered_extraction(self):
        if self.workspace_busy():
            self.statusBar().showMessage('Finish or cancel the current operation before recovering an extraction plan.');return
        folder=QFileDialog.getExistingDirectory(self,'Select recovered research folder')
        if not folder:return
        from .workspace_backup_gui import RecoveredExtractionDialog
        from .recovered_extraction import register_recovered_extraction
        dialog=RecoveredExtractionDialog(folder,self);dialog.exec()
        if not dialog.plan_id:return
        identity,reference,declaration=dialog.plan_id,dialog.reference,dialog.confirm.text()
        self.tabs.setCurrentIndex(9);self.history_workspace.setCurrentWidget(self.extractions)
        self.extractions.status.setText('Verifying the recovered reference and registering a new extraction family...')
        self.extractions.work(lambda worker:register_recovered_extraction(folder,identity,self.extractions.store,reference,
            active_ledger=self.locks_path,declaration=declaration,cancelled=worker.isInterruptionRequested),self.extractions.planned)

    def reuse_recovered_workflow(self):
        if self.workspace_busy():
            self.statusBar().showMessage('Finish or cancel the current operation before recovering a workflow.');return
        folder=QFileDialog.getExistingDirectory(self,'Select recovered research folder')
        if not folder:return
        from .workspace_backup_gui import RecoveredWorkflowDialog
        from .recovered_workflow import recover_workflow
        dialog=RecoveredWorkflowDialog(folder,self);dialog.exec()
        if not dialog.plan_id:return
        identity,reference,declaration=dialog.plan_id,dialog.reference,dialog.confirm.text()
        self.tabs.setCurrentIndex(9);self.history_workspace.setCurrentWidget(self.workflows)
        self.workflows.status.setText('Verifying the recovered workflow and registering a new family...')
        self.workflows.work(lambda worker:recover_workflow(folder,identity,self.workflows.store,reference,
            declaration=declaration,cancelled=worker.isInterruptionRequested),self.workflows.planned)

    def update_navigation(self,index):
        if index<0:return
        self.navigation.blockSignals(True);self.navigation.setCurrentRow(index);self.navigation.blockSignals(False)
        self.page_title.setText(self.navigation.item(index).text());self.page_description.setText(self.page_descriptions[index])

    def signal_step_ready(self,result):
        self.next_index=3;self.next_step.setText('View direction research')


    def extractions_to_discovery(self,paths):
        self.batch.paths.setPlainText('\n'.join(paths));self.tabs.setCurrentIndex(9);self.history_workspace.setCurrentWidget(self.batch)
    def open_workflow_discovery(self,batch):
        self.batch.open_saved_batch(batch);self.tabs.setCurrentIndex(9);self.history_workspace.setCurrentWidget(self.batch)
    def open_stage_validation(self,plan):
        self.locked_validation.plan_id=plan;self.locked_validation.refresh()
        if plan and self.locked_validation.store.detail(plan)['status']=='reserved':self.locked_validation.plan_kind.setCurrentIndex(0)
        self.tabs.setCurrentIndex(6);self.reliability_workspace.setCurrentWidget(self.locked_validation)
    def open_stage_case(self,case):
        self.open_workflow_discovery(case['workflow']['discovery_id'])
        if case['job']:self.batch.open_job(case['job'])

    def read_indicator_defaults(self,entry):
        self.tabs.setCurrentIndex(0);self.data_page.read_default_inputs(entry)

    def use_indicator_configuration(self,key):
        self.tabs.setCurrentIndex(0);self.data_page.select_research_configuration(key)

    def terminal_selected(self,data):
        self.extractions.data_path.setText(str(data))
        if not self.library.is_scanning():self.library.set_directory(Path(data)/'MQL5/Indicators')
        self.library.populate()

    def choose_bundle(self):
        selected = QFileDialog.getExistingDirectory(self, "Select native or aligned dataset with COMPLETE")
        if selected:
            self.load_path(Path(selected))

    def open_alignment(self):
        if self.worker and self.worker.isRunning():return
        from .alignment_gui import AlignmentDialog
        path=self.bundle_path
        if path and (path/'alignment.json').exists():path=path/'inputs/price'
        dialog=AlignmentDialog(path,self);dialog.dataset_ready.connect(lambda value:self.load_path(Path(value)));dialog.exec()

    def load_path(self, path: Path, *, expected_dataset_id=None):
        if self.signals.worker and self.signals.worker.isRunning():
            self.signals.cancel_work()
            self.statusBar().showMessage('Cancelling signal preview; load the next dataset after it finishes.')
            return
        if self.worker and self.worker.isRunning():
            return
        try:
            horizons = [int(value.strip()) for value in self.horizons.text().split(",")]
            if not horizons or any(h <= 0 for h in horizons) or len(set(horizons)) != len(horizons):
                raise ValueError("Use unique positive integer horizons")
        except ValueError as error:
            self.show_error(str(error))
            return
        self.error_banner.hide()
        self._loading_path = path
        self.open_button.setEnabled(False)
        self.recalculate.setEnabled(False)
        self.buffer.setEnabled(False)
        self.statusBar().showMessage("Loading and validating checksums, chronology and availability…")
        self.worker = LoadWorker(path, horizons, self, buffer_column=self.buffer.currentData(),locks_path=self.locks_path,expected_dataset_id=expected_dataset_id)
        self.worker.loaded.connect(self.show_dataset)
        self.worker.failed.connect(self.show_error)
        self.worker.finished.connect(self.loading_finished)
        self.worker.start()

    def loading_finished(self):
        self._loading_path=None
        self.open_button.setEnabled(True)
        self.recalculate.setEnabled(self.bundle_path is not None)
        self.buffer.setEnabled(self.bundle_path is not None)

    def show_error(self, message: str):
        self.error_banner.setText(message);self.error_banner.show()
        self.statusBar().showMessage("ERROR: " + message)

    @staticmethod
    def fill_table(table: QTableWidget, frame: pd.DataFrame):
        preview = frame.head(500)
        table.setSortingEnabled(False)
        table.clear()
        table.setColumnCount(len(preview.columns))
        table.setRowCount(len(preview))
        table.setHorizontalHeaderLabels([str(c) for c in preview.columns])
        for i, row in enumerate(preview.itertuples(index=False, name=None)):
            for j, value in enumerate(row):
                missing=pd.isna(value);name=str(preview.columns[j]);display="N/A" if missing else str(value)
                if not missing:
                    if name.endswith('_timestamp') or name.startswith('endpoint_'):
                        try:display=pd.to_datetime(value,unit='s').strftime('%Y-%m-%d %H:%M:%S')
                        except (ValueError,TypeError,OverflowError):pass
                    elif isinstance(value,float):display=f'{value:.9g}'
                item=QTableWidgetItem(display);item.setToolTip('Raw value: '+repr(value)+('; source clock, UTC mapping unverified' if name.endswith('_timestamp') or name.startswith('endpoint_') else ''))
                item.setFlags(item.flags() & ~Qt.ItemIsEditable)
                table.setItem(i, j, item)
        table.resizeColumnsToContents()

    def show_dataset(self, result):
        dataset, frame, summary, column = result
        try:ValidationStore(self.locks_path).observe(dataset,'main dataset display')
        except ValueError as error:self.show_error(str(error));return
        if self._loading_path is not None:self.bundle_path=self._loading_path
        manifest = dataset.manifest
        label = "SYNTHETIC — OFFLINE FIXTURE" if manifest["synthetic"] else "MT5 HISTORICAL — integration acceptance pending"
        if manifest.get('dataset_format')=='causal_alignment':
            label+=f" | DERIVED closed-source alignment {manifest['source_timeframe']} to {manifest['timeframe']}"
        indicator = manifest["indicator"]
        indicator_name = PureWindowsPath(indicator.get("relative_path", "")).name or indicator.get("kind", "unknown")
        selected_buffer = int(column.removeprefix("buffer_")) if dataset.buffer_definitions else indicator.get("buffer_index", "unknown")
        self.buffer.blockSignals(True)
        self.buffer.clear()
        for value in dataset.buffer_columns:
            name = output_label(dataset,value)
            self.buffer.addItem(name, value)
            self.buffer.setItemData(self.buffer.count()-1,value,Qt.ToolTipRole)
        self.buffer.setCurrentIndex(self.buffer.findData(column))
        self.buffer.blockSignals(False)
        timing=''
        if dataset.buffer_definitions:
            definition=next(b for b in indicator['buffers'] if b['index']==selected_buffer)
            units='actual source bars' if manifest.get('dataset_format')=='causal_alignment' else 'actual bars'
            timing=f"Plot shift {definition['plot_shift']} compensated; analysis availability lag {definition['availability_lag_bars']} {units}. "
        self.context.setText(f"{label} | {manifest['symbol']} {manifest['timeframe']} | "
                             f"{indicator_name} [buffer {selected_buffer}] | "
                             f"{dataset.diagnostics['rows']} bars | {manifest['clock_semantics']} | "
                             f"{timing}Raw change: price units. Return: %. Target and uncertainty settings are shown in each analysis tab.")
        if manifest.get('research_access'):self.context.setText(self.context.text()+f" Protected final holdout hidden: {manifest['research_access']['hidden_rows']} rows. Only the safe research prefix is available.")
        self.fill_table(self.data_table, dataset.bars)
        target_columns = [c for c in frame if c.startswith(("raw_change_", "return_pct_", "direction_", "endpoint_", "eligible_"))]
        self.fill_table(self.return_table, frame[["bar_open_timestamp", column, *target_columns]])
        self.provenance.setPlainText(json.dumps({"manifest": manifest, "diagnostics": dataset.diagnostics,
                                               "horizon_counts": summary, "selected_buffer_column": column,
                                               "custom_sentinel_policy": "declared sentinels excluded and availability delayed in derived analysis only; raw data preserved"}, indent=2))
        self.dataset_summary.setText(f"{manifest['symbol']}  |  {manifest['timeframe']}  |  {indicator_label(dataset)}  |  {dataset.diagnostics['rows']:,} bars")
        self.source_badge.setText('SYNTHETIC SAMPLE' if manifest['synthetic'] else 'MT5 historical data')
        self.source_badge.setToolTip('Synthetic data for learning the workflow; no broker evidence.' if manifest['synthetic'] else 'Historical extraction; broker compatibility requires separate validation.')
        self.project_context.setText(f"{manifest['symbol']} {manifest['timeframe']}\n{dataset.diagnostics['rows']:,} bars loaded")
        self.project_context.setToolTip(dataset.dataset_id)
        self.next_index=2;self.next_step.setText('Define signals');self.error_banner.hide()
        self.library.current_dataset=dataset
        self.signals.set_dataset(dataset)
        self.research.set_dataset(dataset,column)
        self.relationships.set_dataset(dataset,column)
        self.horizon_research.set_dataset(dataset,column)
        self.comparison.set_dataset(dataset,column,self.bundle_path)
        self.reliability.set_dataset(dataset,column)
        self.walk_forward.set_dataset(dataset,column)
        self.profitability.set_dataset(dataset)
        self.statusBar().showMessage("Data validated. Open Data preview or Define signals to continue.")

    def closeEvent(self, event):
        if self.profitability.busy():
            self.profitability.cancel_work();self.statusBar().showMessage('Finishing the bounded contract read or cancelling simulation; close again after it completes.');event.ignore();return
        if self.research_stages.busy():
            self.research_stages.cancel_work();self.statusBar().showMessage('Pausing research-stage work; close again after the checkpoint. Final protection stays retained.');event.ignore();return
        if self.workflows.busy():
            self.workflows.cancel_work();self.statusBar().showMessage('Pausing the workflow; close again after it reaches a checkpoint. The native job remains retained.');event.ignore();return
        if self.extractions.busy():
            self.extractions.cancel_work();self.statusBar().showMessage('Stopping extraction observation; the native job remains retained. Close again after the checkpoint.');event.ignore();return
        if self.batch.busy():
            self.batch.cancel_work();self.statusBar().showMessage('Pausing batch work; close again after it reaches a checkpoint.');event.ignore();return
        if self.walk_forward.busy():
            self.walk_forward.cancel_work();self.statusBar().showMessage('Cancelling walk-forward fitting; close again after the current solver checkpoint.');event.ignore();return
        if self.locked_validation.busy():
            self.locked_validation.cancel_work();self.statusBar().showMessage('Cancelling validation work; an opened final period remains consumed. Close again after it completes.');event.ignore();return
        if self.reliability.busy():
            self.reliability.cancel_work();self.statusBar().showMessage('Cancelling reliability calculation; close again after it completes.');event.ignore();return
        if self.comparison.busy():
            self.comparison.cancel_work();self.statusBar().showMessage('Cancelling comparison work; close again after it completes.');event.ignore();return
        if self.horizon_research.busy():
            self.horizon_research.cancel_work();self.statusBar().showMessage('Cancelling horizon research; close again after it completes.');event.ignore();return
        if self.relationships.forecast.busy():
            self.relationships.forecast.cancel_work();self.statusBar().showMessage('Finishing/cancelling model validation; close again after it completes.');event.ignore();return
        if self.relationships.worker and self.relationships.worker.isRunning():
            self.relationships.worker.requestInterruption();self.statusBar().showMessage('Cancelling relationship analysis; close again after it completes.');event.ignore();return
        if self.research.worker and self.research.worker.isRunning():
            self.statusBar().showMessage('Wait for the research calculation to finish before closing.');event.ignore();return
        if self.data_page.busy():
            self.data_page.cancel_work();self.statusBar().showMessage('Finishing or cancelling the terminal operation; close again after it completes.');event.ignore();return
        if self.signals.worker and self.signals.worker.isRunning():
            self.signals.cancel_work();self.statusBar().showMessage('Cancelling signal preview; close again after it finishes.');event.ignore();return
        if self.library.is_scanning():
            self.library.cancel_scan()
            self.statusBar().showMessage("Cancelling library scan; close again after it finishes.")
            event.ignore()
            return
        if self.worker and self.worker.isRunning():
            self.statusBar().showMessage("Please wait for the bounded import to finish before closing.")
            event.ignore()
        else:
            event.accept()


def launch(bundle: Path | None = None) -> int:
    app = QApplication.instance() or QApplication(sys.argv[:1])
    from .workspace_activation import startup_workspace
    from .validation import default_locks
    selected=startup_workspace(active_ledger=default_locks())
    window=MainWindow(library_database=Path(selected['library']),locks_path=Path(selected['active_ledger']),
                      home_library=Path(selected['home_library']))
    available=window.screen().availableGeometry()
    if window.width()>available.width() or window.height()>available.height():window.showMaximized()
    else:window.show()
    if bundle:
        window.load_path(bundle)
    return app.exec()
