from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
import uuid

from .bridge import (cancel, discover_terminal, submit, terminal_identity,
                     terminal_mailbox, wait_for_job)
from .domain import ExtractionRequest, TIMEFRAMES, canonical_json, digest
from .fixtures import create_synthetic_bundle
from .logging_config import command_logger
from .storage import import_bundle, load_bundle
from .targets import analysis_summary
from .library import LibraryStore


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(description="MT5 Indicator Research Lab — simulated research only")
    commands = root.add_subparsers(dest="command", required=True)
    demo = commands.add_parser("demo", help="create explicit deterministic synthetic bundle")
    demo.add_argument("destination", type=Path)
    analyze = commands.add_parser("analyze", help="validate bundle and calculate exact close targets")
    analyze.add_argument("bundle", type=Path)
    analyze.add_argument("--horizons", nargs="+", type=int, default=[1, 2, 3, 5, 10])
    analyze.add_argument("--output", type=Path, required=True)
    analyze.add_argument("--buffer-column", help="explicit selected CSV buffer column")
    importer = commands.add_parser("import", help="preserve raw bundle and convert to Parquet")
    importer.add_argument("bundle", type=Path)
    importer.add_argument("--store", type=Path, default=Path("data"))
    gui = commands.add_parser("gui", help="launch integrated desktop shell")
    gui.add_argument("--bundle", type=Path)
    discovery = commands.add_parser("discover", help="read terminal status and actual symbols")
    discovery.add_argument("--terminal", type=Path, required=True)
    discovery.add_argument("--timeout-ms", type=int, default=60000)
    library = commands.add_parser("library", help="scan/list indicator files and persist user choices")
    library.add_argument("--database", type=Path, default=Path("data/library.sqlite3"))
    library_commands = library.add_subparsers(dest="library_command", required=True)
    scan = library_commands.add_parser("scan")
    scan.add_argument("directory", type=Path)
    scan.add_argument("--max-binary-bytes", type=int, default=256 * 1024 * 1024)
    listing = library_commands.add_parser("list")
    listing.add_argument("--search", default="")
    listing.add_argument("--favourites", action="store_true")
    listing.add_argument("--enabled-only", action="store_true")
    choice = library_commands.add_parser("set")
    choice.add_argument("location_id")
    choice.add_argument("--enabled", choices=("yes", "no"))
    choice.add_argument("--favourite", choices=("yes", "no"))
    configuration = commands.add_parser("configuration", help="import/export/list immutable typed presets")
    configuration.add_argument("--database", type=Path, default=Path("data/library.sqlite3"))
    config_commands = configuration.add_subparsers(dest="configuration_command", required=True)
    config_commands.add_parser("list")
    preset_import = config_commands.add_parser("import")
    preset_import.add_argument("preset", type=Path)
    preset_import.add_argument("--alias", required=True)
    preset_export = config_commands.add_parser("export")
    preset_export.add_argument("identifier")
    preset_export.add_argument("--output", type=Path, required=True)
    settings=commands.add_parser('settings-backup',help='back up or merge indicator settings; no research results or holdouts')
    settings.add_argument('--database',type=Path,default=Path('data/library.sqlite3'))
    settings_actions=settings.add_subparsers(dest='settings_action',required=True)
    settings_export=settings_actions.add_parser('export');settings_export.add_argument('output',type=Path)
    settings_import=settings_actions.add_parser('import');settings_import.add_argument('source',type=Path)
    settings_import.add_argument('--indicator-root',type=Path,help='already scanned target library for exact-binary rebinding')
    protection=commands.add_parser('protection-backup',help='archive research exposure; import protection only, never reopen holdouts')
    protection.add_argument('--ledger',type=Path,help='research exposure ledger (default: active research ledger)')
    protection_actions=protection.add_subparsers(dest='protection_action',required=True)
    protection_export=protection_actions.add_parser('export');protection_export.add_argument('output',type=Path)
    protection_import=protection_actions.add_parser('import');protection_import.add_argument('source',type=Path)
    protection_import.add_argument('--declaration',required=True,
        help='Confirm latest known exposure history and that all archived reservations become consumed, not runnable')
    aliases=protection_actions.add_parser('declare-related',help='permanently protect two related feed/symbol identities; no clock equivalence claim')
    aliases.add_argument('--left-source',required=True);aliases.add_argument('--left-symbol',required=True)
    aliases.add_argument('--right-source',required=True);aliases.add_argument('--right-symbol',required=True)
    aliases.add_argument('--synthetic',action='store_true',help='both markets are synthetic fixtures')
    aliases.add_argument('--declaration',required=True)
    protection_actions.add_parser('related-markets',help='list monotonic related-market protection declarations')
    workspace=commands.add_parser('workspace-backup',help='archive and restore retained research data into a new inactive directory')
    workspace_actions=workspace.add_subparsers(dest='workspace_action',required=True)
    workspace_export=workspace_actions.add_parser('export')
    workspace_export.add_argument('output',type=Path);workspace_export.add_argument('--data-root',type=Path,default=Path('data'))
    workspace_export.add_argument('--active-ledger',type=Path,help='Existing shared exposure ledger, when separate from the data root')
    workspace_export.add_argument('--include-bundle',type=Path,action='append',default=[],help='Additional retained dataset bundle')
    workspace_export.add_argument('--declaration',required=True,help='Confirm all workspace writers have stopped')
    workspace_import=workspace_actions.add_parser('restore')
    workspace_import.add_argument('source',type=Path);workspace_import.add_argument('destination',type=Path)
    recovery=workspace_import.add_mutually_exclusive_group(required=True)
    recovery.add_argument('--active-ledger',type=Path)
    recovery.add_argument('--new-workspace',action='store_true',help='No live workspace exists; recover using latest known archive only')
    workspace_import.add_argument('--declaration',required=True,help='Confirm latest exposure history and consumed archived reservations')
    prepare=workspace_actions.add_parser('prepare',help='create a new workspace from recovered indicator settings')
    prepare.add_argument('folder',type=Path);prepare.add_argument('destination',type=Path)
    prepare.add_argument('--active-ledger',type=Path,required=True);prepare.add_argument('--declaration',required=True)
    activate=workspace_actions.add_parser('activate',help='select a prepared workspace for next desktop launch')
    activate.add_argument('folder',type=Path)
    home=workspace_actions.add_parser('return-home',help='return to the original workspace on next desktop launch')
    selected=workspace_actions.add_parser('selected',help='inspect the next desktop workspace selection')
    for action in (activate,home,selected):
        action.add_argument('--home-library',type=Path,default=Path('data/library.sqlite3'))
        action.add_argument('--active-ledger',type=Path)
    for action in (activate,home):
        action.add_argument('--declaration',required=True,help='Confirm all other workspace writers are stopped')
    campaigns=workspace_actions.add_parser('list-campaigns',help='read archived campaign or stage metadata without restoring executable plans')
    campaigns.add_argument('folder',type=Path);campaigns.add_argument('--search',default='')
    campaigns.add_argument('--page',type=int,default=0);campaigns.add_argument('--campaign')
    fresh=workspace_actions.add_parser('fresh-campaign',help='register a new coarse campaign from an archived definition and a fresh reservation')
    fresh.add_argument('folder',type=Path);fresh.add_argument('campaign_id');fresh.add_argument('stage_id',nargs='?')
    fresh.add_argument('--stage-map',type=Path,help='JSON object mapping every archived coarse stage ID to a fresh extraction ID')
    fresh.add_argument('--reservation',required=True);fresh.add_argument('--extraction')
    fresh.add_argument('--label',required=True);fresh.add_argument('--declaration',required=True)
    fresh.add_argument('--database',type=Path,default=Path('data/research_stages.sqlite3'))
    fresh.add_argument('--workflows',type=Path,default=Path('data/workflows.sqlite3'))
    fresh.add_argument('--extractions',type=Path,default=Path('data/extractions.sqlite3'))
    fresh.add_argument('--batches',type=Path,default=Path('data/batches.sqlite3'))
    fresh.add_argument('--library',type=Path,default=Path('data/library.sqlite3'))
    fresh.add_argument('--active-ledger',type=Path,required=True)
    recovered_list=workspace_actions.add_parser('list-discovery',help='list archived discovery plans without executing them')
    recovered_list.add_argument('folder',type=Path);recovered_list.add_argument('--offset',type=int,default=0)
    recovered_plan=workspace_actions.add_parser('reuse-discovery',help='register a new verified exploratory batch from recovered data')
    recovered_plan.add_argument('folder',type=Path);recovered_plan.add_argument('batch_id')
    recovered_plan.add_argument('--database',type=Path,default=Path('data/batches.sqlite3'))
    recovered_plan.add_argument('--active-ledger',type=Path,required=True)
    recovered_plan.add_argument('--declaration',required=True)
    recovered_extractions=workspace_actions.add_parser('list-extractions',help='list completed archived extraction plans')
    recovered_extractions.add_argument('folder',type=Path);recovered_extractions.add_argument('--offset',type=int,default=0)
    recovered_extraction=workspace_actions.add_parser('reuse-extraction',help='register a new exact extraction family; never run it automatically')
    recovered_extraction.add_argument('folder',type=Path);recovered_extraction.add_argument('plan_id');recovered_extraction.add_argument('--reference',type=Path,required=True)
    recovered_extraction.add_argument('--database',type=Path,default=Path('data/extractions.sqlite3'));recovered_extraction.add_argument('--library',type=Path,default=Path('data/library.sqlite3'))
    recovered_extraction.add_argument('--active-ledger',type=Path,required=True);recovered_extraction.add_argument('--declaration',required=True)
    recovered_workflows=workspace_actions.add_parser('list-workflows',help='list archived workflows')
    recovered_workflows.add_argument('folder',type=Path);recovered_workflows.add_argument('--offset',type=int,default=0)
    recovered_workflow=workspace_actions.add_parser('reuse-workflow',help='register a new standalone workflow without starting it')
    recovered_workflow.add_argument('folder',type=Path);recovered_workflow.add_argument('workflow_id');recovered_workflow.add_argument('--reference',type=Path,required=True)
    recovered_workflow.add_argument('--database',type=Path,default=Path('data/workflows.sqlite3'));recovered_workflow.add_argument('--extractions',type=Path,default=Path('data/extractions.sqlite3'))
    recovered_workflow.add_argument('--batches',type=Path,default=Path('data/batches.sqlite3'));recovered_workflow.add_argument('--library',type=Path,default=Path('data/library.sqlite3'))
    recovered_workflow.add_argument('--active-ledger',type=Path,required=True);recovered_workflow.add_argument('--declaration',required=True)
    profile_import = config_commands.add_parser("from-profile")
    profile_import.add_argument("location_id")
    profile_import.add_argument("profile", type=Path)
    profile_import.add_argument("--alias", required=True)
    enqueue = commands.add_parser("enqueue", help="submit a legacy default or saved typed multi-buffer extraction")
    enqueue.add_argument("--terminal-data", type=Path, required=True)
    enqueue.add_argument("--symbol", required=True, help="exact broker symbol, never guessed")
    enqueue.add_argument("--timeframe", choices=TIMEFRAMES, default="H1")
    enqueue.add_argument("--start", type=int, required=True, help="MQL5 source-clock integer, inclusive")
    enqueue.add_argument("--stop", type=int, required=True, help="MQL5 source-clock integer, inclusive")
    enqueue.add_argument("--custom", default="", help="zero-shift Indicators-relative EX5 path without extension")
    enqueue.add_argument("--configuration", help="saved configuration alias/ID, mutually exclusive with --custom")
    enqueue.add_argument("--library", type=Path, default=Path("data/library.sqlite3"))
    enqueue.add_argument("--buffers", type=int, nargs="+", help="ordered indices for a configured multi-buffer job")
    enqueue.add_argument("--buffer-profile",type=Path,help="explicit saved/exported buffer definitions; configured jobs only")
    enqueue.add_argument("--buffer", type=int, default=0)
    enqueue.add_argument("--period", type=int, default=14)
    enqueue.add_argument("--warmup", type=int, default=20)
    enqueue.add_argument("--attempts", type=int, default=30)
    for command in ("wait", "cancel"):
        sub = commands.add_parser(command)
        sub.add_argument("--terminal-data", type=Path, required=True)
        sub.add_argument("--job", required=True)
        if command == "wait":
            sub.add_argument("--timeout", type=float, default=65.0)
    probe=commands.add_parser('probe-buffers',help='bounded per-index observations; never infer exact count or semantics')
    probe.add_argument('--terminal-data',type=Path,required=True);probe.add_argument('--configuration',required=True)
    probe.add_argument('--library',type=Path,default=Path('data/library.sqlite3'));probe.add_argument('--symbol',required=True)
    probe.add_argument('--timeframe',choices=TIMEFRAMES,default='H1');probe.add_argument('--start',type=int,required=True);probe.add_argument('--stop',type=int,required=True)
    probe.add_argument('--indices',type=int,nargs='+',default=[0,1,2,3]);probe.add_argument('--candidate-budget',type=int,default=16)
    probe.add_argument('--attempts',type=int,default=3);probe.add_argument('--timeout',type=float,default=20);probe.add_argument('--warmup',type=int,default=0)
    probe.add_argument('--report',type=Path,required=True,help='new report for a new run, or same report to resume observation')
    signals=commands.add_parser('signals',help='causal single-configuration feature/rule traces; no inference')
    signals.add_argument('bundle',type=Path);source=signals.add_mutually_exclusive_group(required=True)
    source.add_argument('--feature');source.add_argument('--schema',type=Path)
    signals.add_argument('--long',default='False');signals.add_argument('--short',default='False')
    signals.add_argument('--mode',choices=('event','state'),default='state');signals.add_argument('--conflict',choices=('ambiguous','long_priority','short_priority','neutral'),default='ambiguous')
    signals.add_argument('--output',type=Path,required=True);signals.add_argument('--save-alias');signals.add_argument('--library',type=Path,default=Path('data/library.sqlite3'))
    execution=commands.add_parser('simulate',help='research-only fixed-horizon execution under explicit contract/cost assumptions')
    execution.add_argument('bundle',type=Path);execution.add_argument('--schema',type=Path,required=True,help='feature/signal definitions')
    execution.add_argument('--execution',type=Path,required=True,help='serialized ExecutionSpec JSON')
    execution.add_argument('--output',type=Path,required=True)
    execution.add_argument('--audit-database',type=Path,help='default: research audit beside the active exposure ledger')
    execution.add_argument('--research',action='store_true',help='also compare costs/benchmark and calculate exploratory uncertainty')
    execution.add_argument('--research-plan',type=Path,help='optional serialized ProfitResearchSpec; implies --research')
    align=commands.add_parser('align',help='map one configured source to fully closed target decisions; retain both native inputs')
    align.add_argument('--price-bundle',type=Path,required=True);align.add_argument('--indicator-bundle',type=Path,required=True)
    align.add_argument('--holding',choices=('last_closed','at_close_only'),default='last_closed')
    align.add_argument('--max-age-seconds',type=int,help='explicit maximum publication age; default no expiry within verified query coverage')
    align.add_argument('--outside-coverage',choices=('missing','error'),default='missing')
    align.add_argument('--output',type=Path,required=True)
    plan=commands.add_parser('plan-parameters',help='validate/estimate a bounded parameter plan; never submit MT5 jobs')
    plan.add_argument('document',type=Path);plan.add_argument('--output',type=Path,required=True)
    plan.add_argument('--save-alias');plan.add_argument('--library',type=Path,default=Path('data/library.sqlite3'))
    graphs=commands.add_parser('plan-graph-extraction',help='register explicit source graph variants; no native jobs start')
    graphs.add_argument('document',type=Path);graphs.add_argument('--reference',type=Path,required=True)
    graphs.add_argument('--terminal-data',type=Path,required=True)
    graphs.add_argument('--database',type=Path,default=Path('data/extractions.sqlite3'))
    graphs.add_argument('--library',type=Path,default=Path('data/library.sqlite3'))
    graphs.add_argument('--start',type=int,required=True);graphs.add_argument('--stop',type=int,required=True)
    graphs.add_argument('--symbols',nargs='+');graphs.add_argument('--timeframes',nargs='+',choices=TIMEFRAMES)
    graphs.add_argument('--warmup',type=int,default=100);graphs.add_argument('--budget',type=int,default=100)
    graphs.add_argument('--buffer-declaration',required=True)
    clock=commands.add_parser('assess-clock',help='assess declared historical UTC intervals; no native verification or manifest changes')
    clock.add_argument('mapping',type=Path);clock.add_argument('timeline',type=Path)
    clock.add_argument('--source-id',required=True);clock.add_argument('--clock-semantics',required=True)
    clock.add_argument('--output',type=Path,required=True)
    mapped=commands.add_parser('map-fx',help='prepare exact-valuation FX quotes from declared clocks and supplied ticks; exploratory only')
    mapped.add_argument('bundle',type=Path);mapped.add_argument('evidence',type=Path)
    mapped.add_argument('--output',type=Path,required=True,help='new JSON evidence and quote receipt')
    return root


def main(argv: list[str] | None = None) -> int:
    from .validation import open_research_bundle,ValidationStore,default_locks
    args = parser().parse_args(argv)
    logger = command_logger()
    try:
        if args.command == 'plan-graph-extraction':
            from .graph_family import load_graph_family
            from .extraction_batches import ExtractionStore
            from .configurations import BufferDefinition
            family=load_graph_family(args.document)
            reference=load_bundle(args.reference,native_only=True).manifest
            family.verify_reference(reference)
            buffers=tuple(BufferDefinition(**{**row,'configuration_id':family.configuration.configuration_id,
                'sentinels':tuple(row['sentinels'])}) for row in reference['indicator']['buffers'])
            store=ExtractionStore(args.database,args.library)
            identity=store.plan(family,args.terminal_data,reference,buffers,args.symbols or [reference['symbol']],
                args.timeframes or [reference['timeframe']],args.start,args.stop,warmup_rows=args.warmup,
                budget=args.budget,buffer_declaration=args.buffer_declaration)
            print(json.dumps({'plan_id':identity,'native_jobs_started':False}))
        elif args.command == 'map-fx':
            from .mapped_fx import load_mapped_fx
            if args.output.exists() or args.output.is_symlink():raise ValueError('Choose a new mapped FX receipt file')
            dataset=open_research_bundle(args.bundle,reason='CLI mapped FX valuation scenario')
            quotes,receipt,document=load_mapped_fx(args.evidence,dataset)
            with args.output.open('xb') as stream:stream.write(canonical_json({'receipt':receipt,'document':document}))
            print(json.dumps({'receipt_id':receipt['receipt_id'],'quote_id':quotes.quote_id,
                              'native_utc_verified':False,'deferred_final_source':False}))
        elif args.command == 'assess-clock':
            from .historical_clock import HistoricalClockMap
            for file in (args.mapping,args.timeline):
                if file.stat().st_size>32*1024**2:raise ValueError('Clock evidence exceeds input budget')
            mapping=HistoricalClockMap.from_dict(json.loads(args.mapping.read_bytes()))
            timestamps=json.loads(args.timeline.read_bytes())
            if not isinstance(timestamps,list):raise ValueError('Timeline must be a JSON list of integer source timestamps')
            result=mapping.assess(args.source_id,args.clock_semantics,timestamps)
            with args.output.open('xb') as stream:stream.write(canonical_json(result))
            print(json.dumps({'mapping_id':result['mapping_id'],'rows':len(result['rows']),'native_utc_verified':False}))
        elif args.command == "demo":
            print(create_synthetic_bundle(args.destination))
        elif args.command == "analyze":
            dataset = open_research_bundle(args.bundle,reason='CLI analysis')
            column = args.buffer_column or dataset.buffer_columns[0]
            frame, summaries = analysis_summary(dataset.analysis_bars(column), args.horizons, column)
            args.output.mkdir(parents=True, exist_ok=False)
            frame.to_parquet(args.output / "targets.parquet", index=False)
            report = {"dataset_id": dataset.dataset_id, "horizons": args.horizons,
                      "buffer_column": column,
                      "diagnostics": dataset.diagnostics, "results": summaries}
            (args.output / "summary.json").write_bytes(canonical_json(report))
            print(json.dumps(report, indent=2, allow_nan=False))
        elif args.command == "import":
            dataset, location = import_bundle(args.bundle, args.store)
            dataset=ValidationStore(default_locks()).research_view(dataset,args.bundle,'CLI import diagnostics')
            print(json.dumps({"dataset_id": dataset.dataset_id, "location": str(location),
                              "diagnostics": dataset.diagnostics}, indent=2))
        elif args.command == "discover":
            print(json.dumps(discover_terminal(args.terminal, timeout_ms=args.timeout_ms), indent=2, ensure_ascii=False))
        elif args.command == "library":
            store = LibraryStore(args.database)
            if args.library_command == "scan":
                result = store.refresh(args.directory, max_binary_bytes=args.max_binary_bytes)
            elif args.library_command == "list":
                result = store.entries(search=args.search, favourites_only=args.favourites, enabled_only=args.enabled_only)
            else:
                store.set_preferences(args.location_id,
                                      enabled=None if args.enabled is None else args.enabled == "yes",
                                      favourite=None if args.favourite is None else args.favourite == "yes")
                result = {"location_id": args.location_id, "saved": True}
            print(json.dumps(result, indent=2, ensure_ascii=False))
        elif args.command == "configuration":
            from .configurations import IndicatorConfiguration, configuration_from_profile
            from .library import IndicatorDefinition
            store = LibraryStore(args.database)
            if args.configuration_command == "list":
                result = store.configuration_aliases()
            elif args.configuration_command == "export":
                config = store.load_configuration(args.identifier)
                with args.output.open("xb") as stream:
                    stream.write(canonical_json(config.to_dict()))
                result = {"configuration_id": config.configuration_id, "output": str(args.output)}
            else:
                if args.configuration_command == "import":
                    config = IndicatorConfiguration.from_dict(json.loads(args.preset.read_text(encoding="utf-8")))
                else:
                    row = next((r for r in store.entries() if r["location_id"] == args.location_id), None)
                    if row is None:
                        raise ValueError("Unknown library location")
                    definition = IndicatorDefinition(**{k: row[k] for k in ("schema_version", "scope_id", "relative_path", "binary_sha256")})
                    config = configuration_from_profile(definition, json.loads(args.profile.read_text(encoding="utf-8")))
                result = {"configuration_id": store.save_configuration(config, args.alias), "alias": args.alias}
            print(json.dumps(result, indent=2, ensure_ascii=False))
        elif args.command == 'settings-backup':
            from .settings_backup import export_settings,import_settings
            store=LibraryStore(args.database)
            result=(export_settings(store,args.output) if args.settings_action=='export' else
                    import_settings(store,args.source,target_root=args.indicator_root))
            print(json.dumps(result,indent=2,ensure_ascii=False))
        elif args.command == 'protection-backup':
            from .protection_backup import export_protection,import_protection
            from .validation import default_locks
            ledger=args.ledger or default_locks()
            if args.protection_action=='declare-related':
                left={'source_id':args.left_source,'symbol':args.left_symbol,'synthetic':args.synthetic}
                right={'source_id':args.right_source,'symbol':args.right_symbol,'synthetic':args.synthetic}
                result=ValidationStore(ledger).declare_related_market(left,right,declaration=args.declaration)
            elif args.protection_action=='related-markets':
                result={'related_markets':ValidationStore(ledger).related_market_declarations()}
            else:
                result=(export_protection(ledger,args.output) if args.protection_action=='export' else
                        import_protection(ledger,args.source,declaration=args.declaration))
            print(json.dumps(result,indent=2,ensure_ascii=False))
        elif args.command == 'workspace-backup':
            from .workspace_backup import export_workspace,restore_workspace
            if args.workspace_action=='export':
                result=export_workspace(args.data_root,args.output,declaration=args.declaration,additional_bundles=args.include_bundle,active_ledger=args.active_ledger)
            elif args.workspace_action=='restore':
                result=restore_workspace(args.source,args.destination,active_ledger=args.active_ledger,declaration=args.declaration)
            elif args.workspace_action=='prepare':
                from .workspace_activation import prepare_workspace
                result=prepare_workspace(args.folder,args.destination,active_ledger=args.active_ledger,declaration=args.declaration)
            elif args.workspace_action in ('activate','return-home','selected'):
                from .workspace_activation import ACTIVE_POINTER,activate_workspace,return_to_home,startup_workspace
                from .validation import workspace_locks
                ledger=workspace_locks(args.home_library.parent,args.active_ledger)
                if args.workspace_action=='selected':
                    result=startup_workspace(args.home_library,active_ledger=ledger)
                else:
                    if not args.declaration.strip():raise ValueError('Confirm all other workspace writers are stopped')
                    if args.workspace_action=='activate':
                        result=activate_workspace(args.folder,args.home_library.parent/ACTIVE_POINTER,
                            active_ledger=ledger,home_library=args.home_library)
                    else:result=return_to_home(args.home_library,active_ledger=ledger)
            elif args.workspace_action=='list-campaigns':
                from .recovered_campaigns import archived_campaigns
                result=archived_campaigns(args.folder,search=args.search,page=args.page,campaign=args.campaign)
            elif args.workspace_action=='fresh-campaign':
                from .batch import BatchStore
                from .extraction_batches import ExtractionStore
                from .workflows import WorkflowStore
                from .research_stages import ResearchStages
                from .recover_campaign import register_fresh_campaign,register_fresh_campaign_family,load_stage_map
                from .validation import workspace_locks
                ledger=workspace_locks(args.database.parent,args.active_ledger)
                store=ResearchStages(args.database,WorkflowStore(args.workflows,ExtractionStore(args.extractions,args.library),
                    BatchStore(args.batches,ledger)),ValidationStore(ledger))
                if args.stage_map is not None:
                    if args.stage_id is not None or args.extraction is not None:raise ValueError('Use either a single stage/extraction or a complete --stage-map')
                    mapping=load_stage_map(args.stage_map)
                    result=register_fresh_campaign_family(args.folder,args.campaign_id,mapping,store,args.reservation,
                        label=args.label,declaration=args.declaration)
                else:
                    if args.stage_id is None or args.extraction is None:raise ValueError('Supply stage ID and --extraction, or --stage-map')
                    result=register_fresh_campaign(args.folder,args.campaign_id,args.stage_id,store,args.reservation,args.extraction,
                        label=args.label,declaration=args.declaration)
            elif args.workspace_action=='list-discovery':
                from .recovered_discovery import recovered_batches
                result=recovered_batches(args.folder,offset=args.offset)
            elif args.workspace_action=='reuse-discovery':
                from .batch import BatchStore
                from .recovered_discovery import register_recovered_discovery
                result={'batch_id':register_recovered_discovery(args.folder,args.batch_id,
                    BatchStore(args.database,args.active_ledger),declaration=args.declaration),
                    'final_plans_restored':False}
            elif args.workspace_action=='list-extractions':
                from .recovered_extraction import recovered_extractions
                result=recovered_extractions(args.folder,offset=args.offset)
            elif args.workspace_action=='reuse-extraction':
                from .extraction_batches import ExtractionStore
                from .recovered_extraction import register_recovered_extraction
                result={'plan_id':register_recovered_extraction(args.folder,args.plan_id,ExtractionStore(args.database,args.library),args.reference,
                    active_ledger=args.active_ledger,declaration=args.declaration),'old_attempts_reused':False}
            elif args.workspace_action=='list-workflows':
                from .recovered_workflow import recovered_workflows
                result=recovered_workflows(args.folder,offset=args.offset)
            else:
                from .batch import BatchStore
                from .extraction_batches import ExtractionStore
                from .workflows import WorkflowStore
                from .recovered_workflow import recover_workflow
                store=WorkflowStore(args.database,ExtractionStore(args.extractions,args.library),BatchStore(args.batches,args.active_ledger))
                result={'workflow_id':recover_workflow(args.folder,args.workflow_id,store,args.reference,declaration=args.declaration),'old_attempts_reused':False}
            print(json.dumps(result,indent=2,ensure_ascii=False))
        elif args.command == 'probe-buffers':
            from .probing import probe_buffers
            store=LibraryStore(args.library);configuration=store.load_configuration(args.configuration)
            result=probe_buffers(store,configuration,args.terminal_data,args.symbol,args.timeframe,args.start,args.stop,args.indices,args.report,
                                 max_attempts=args.attempts,timeout_per_job=args.timeout,candidate_budget=args.candidate_budget,warmup_rows=args.warmup,locks_path=default_locks())
            print(json.dumps(result,indent=2,allow_nan=False))
        elif args.command == 'plan-parameters':
            import itertools
            from .input_metadata import ParameterPlan
            plan=ParameterPlan.from_dict(json.loads(args.document.read_text(encoding='utf-8')))
            estimate=plan.estimate();preview=[c.to_dict() for c in itertools.islice(plan.configurations(),5)] if estimate['within_budget'] else []
            args.output.mkdir(parents=True,exist_ok=False)
            (args.output/'plan.json').write_bytes(canonical_json(plan.to_dict()))
            (args.output/'estimate.json').write_bytes(canonical_json(estimate));(args.output/'preview.json').write_bytes(canonical_json(preview))
            (args.output/'COMPLETE').write_bytes(canonical_json({'plan_id':plan.plan_id,'members':{name:digest((args.output/name).read_bytes()) for name in ('plan.json','estimate.json','preview.json')}}))
            if args.save_alias:LibraryStore(args.library).save_research_definition('parameter_plan',plan.to_dict(),args.save_alias)
            print(json.dumps({'plan_id':plan.plan_id,'estimate':estimate},indent=2))
        elif args.command == 'align':
            from .alignment import AlignmentPolicy,write_alignment
            policy=AlignmentPolicy(args.holding,args.max_age_seconds,args.outside_coverage)
            for path in (args.price_bundle,args.indicator_bundle):ValidationStore(default_locks()).observe(load_bundle(path),'CLI alignment source/diagnostics')
            dataset,path=write_alignment(args.price_bundle,args.indicator_bundle,args.output,policy)
            print(json.dumps({'dataset_id':dataset.dataset_id,'alignment':str(path),'diagnostics':dataset.diagnostics},indent=2,allow_nan=False))
        elif args.command == 'simulate':
            from .signals import evaluate_signals,definitions_from_schema
            from .profitability import ExecutionSpec,registered_execution,export_execution
            if args.output.exists():raise ValueError('Choose a fresh simulation export directory')
            plan=None
            if args.research or args.research_plan:
                from .profitability_research import ProfitResearchSpec,research_execution,export_profit_research
                plan=ProfitResearchSpec.from_dict(json.loads(args.research_plan.read_text(encoding='utf-8-sig'))) if args.research_plan else ProfitResearchSpec()
            dataset=open_research_bundle(args.bundle,reason='CLI execution simulation')
            feature,signal=definitions_from_schema(json.loads(args.schema.read_text(encoding='utf-8-sig')))
            spec=ExecutionSpec.from_dict(json.loads(args.execution.read_text(encoding='utf-8-sig')))
            signals=evaluate_signals(dataset,feature,signal);audit=args.audit_database or default_locks().parent/'research_audit.sqlite3'
            if plan is not None:
                research=research_execution(dataset,signals,spec,plan,audit);export_profit_research(research,args.output)
                print(json.dumps({'preview_id':research['metadata']['preview_id'],'family':research['metadata']['family'],'annualized_risk':research['annualized_risk']},indent=2,allow_nan=False))
            else:
                result=registered_execution(dataset,signals,spec,audit)
                export_execution(result,args.output)
                print(json.dumps({'simulation_id':result['metadata']['simulation_id'],'summary':result['summary']},indent=2,allow_nan=False))
        elif args.command == 'signals':
            from .features import FeatureDefinition,compile_expression
            from .signals import SignalDefinition,evaluate_signals,definitions_from_schema
            dataset=open_research_bundle(args.bundle,reason='CLI signals')
            if args.schema:
                document=json.loads(args.schema.read_text(encoding='utf-8'))
                feature,signal=definitions_from_schema(document)
            else:
                feature=FeatureDefinition.from_expression(dataset.configuration_id,compile_expression(args.feature,dataset.bars.columns))
                signal=SignalDefinition.from_expressions(dataset.configuration_id,compile_expression(args.long,dataset.bars.columns),compile_expression(args.short,dataset.bars.columns),args.mode,args.conflict)
            frame,summary=evaluate_signals(dataset,feature,signal)
            args.output.mkdir(parents=True,exist_ok=False)
            frame.to_parquet(args.output/'traces.parquet',index=False)
            (args.output/'schemas.json').write_bytes(canonical_json({'schema_version':1,'feature':feature.to_dict(),'signal':signal.to_dict()}))
            (args.output/'summary.json').write_bytes(canonical_json(summary))
            (args.output/'COMPLETE').write_bytes(canonical_json({'dataset_id':dataset.dataset_id,'members':{name:digest((args.output/name).read_bytes()) for name in ('traces.parquet','schemas.json','summary.json')}}))
            if args.save_alias:
                store=LibraryStore(args.library);store.save_research_definition('feature',feature.to_dict(),args.save_alias);store.save_research_definition('signal',signal.to_dict(),args.save_alias)
            print(json.dumps({key:value for key,value in summary.items() if key!='node_traces'},indent=2,allow_nan=False))
        elif args.command == "enqueue":
            if args.configuration:
                from .configurations import ConfiguredExtractionRequest, BufferDefinition
                if args.custom:
                    raise ValueError("Choose a saved configuration or a legacy --custom path")
                store = LibraryStore(args.library)
                config = store.load_configuration(args.configuration)
                from .probing import verify_configuration_location
                verify_configuration_location(store,config,args.terminal_data)
                selected = args.buffers or [args.buffer]
                if args.buffer_profile:
                    from .probing import BufferProfile
                    profile=BufferProfile.from_dict(json.loads(args.buffer_profile.read_text(encoding='utf-8')))
                    if profile.configuration_id!=config.configuration_id:raise ValueError('Buffer profile belongs to another configuration')
                    if args.buffers is not None:raise ValueError('Choose --buffer-profile or --buffers explicitly, not both')
                    bindings=profile.buffers
                else:bindings=tuple(BufferDefinition(config.configuration_id,i) for i in selected)
                request = ConfiguredExtractionRequest(uuid.uuid4().hex, terminal_identity(args.terminal_data), args.symbol,
                    args.timeframe, args.start, args.stop, config,
                    bindings, args.warmup, args.attempts)
                location = submit(terminal_mailbox(args.terminal_data), request)
                print(json.dumps({"job_id": request.job_id, "location": str(location), "configuration_id": config.configuration_id}, indent=2))
                logger.info("Command completed", extra={"event": "command_completed", "command": args.command})
                return 0
            if args.buffers is not None or args.buffer_profile is not None:
                raise ValueError("--buffers/--buffer-profile require --configuration")
            terminal_id = terminal_identity(args.terminal_data)
            kind = "custom_default" if args.custom else "builtin_ma"
            # Validate relative path before ever touching an indicator file.
            request = ExtractionRequest(
                uuid.uuid4().hex, terminal_id, args.symbol, args.timeframe, args.start, args.stop,
                kind, args.custom, args.buffer, args.period, args.warmup, args.attempts,
                "0" * 64 if args.custom else "")
            if args.custom:
                indicators = (args.terminal_data / "MQL5" / "Indicators").resolve(strict=True)
                indicator = (indicators / (args.custom.replace("\\", "/") + ".ex5")).resolve(strict=True)
                if not indicator.is_relative_to(indicators):
                    raise ValueError("custom indicator resolves outside selected Indicators directory")
                request = ExtractionRequest(**{**request.to_dict(), "indicator_sha256": digest(indicator.read_bytes())})
            location = submit(terminal_mailbox(args.terminal_data), request)
            print(json.dumps({"job_id": request.job_id, "location": str(location)}, indent=2))
        elif args.command == "wait":
            location = wait_for_job(terminal_mailbox(args.terminal_data), args.job, args.timeout)
            dataset = open_research_bundle(location,reason='CLI extraction diagnostics')
            print(json.dumps({"bundle": str(location), "diagnostics": dataset.diagnostics}, indent=2))
        elif args.command == "cancel":
            cancel(terminal_mailbox(args.terminal_data), args.job)
        elif args.command == "gui":
            from .gui import launch
            return launch(args.bundle)
        logger.info("Command completed", extra={"event": "command_completed", "command": args.command})
        return 0
    except (ValueError, OSError, RuntimeError, TimeoutError, ImportError) as error:
        logger.error(str(error), extra={"event": "command_failed", "command": args.command})
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
