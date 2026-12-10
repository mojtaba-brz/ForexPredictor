"""Exercise the explicit Waddah buffer profile and optional live GUI extraction.

This is an automated Qt render/flow check, not interactive user acceptance.
The probe report is retained evidence from a separately executed bounded probe.
"""
import argparse
import json
import os
from pathlib import Path
import time

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
import pandas as pd
from PySide6.QtWidgets import QApplication

from indicator_lab.buffer_wizard import BufferWizard
from indicator_lab.configurations import BufferDefinition
from indicator_lab.domain import canonical_json, digest
from indicator_lab.gui import configure_application_font
from indicator_lab.library import LibraryStore
from indicator_lab.probing import BufferProfile
from indicator_lab.storage import load_bundle


def wait_for(worker, app, seconds=30):
    deadline = time.monotonic()+seconds
    while worker.isRunning() and time.monotonic()<deadline:
        app.processEvents();time.sleep(.01)
    assert worker.wait(1000), 'Worker is still live; observe the same job, do not restart'
    app.processEvents()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bundle', type=Path, required=True)
    parser.add_argument('--probe-report', type=Path, required=True)
    parser.add_argument('--configuration', default='Waddah fast 10')
    parser.add_argument('--library', type=Path, default=Path('data/library.sqlite3'))
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--extract', action='store_true', help='Publish one real native extraction from the wizard')
    args = parser.parse_args()
    dataset = load_bundle(args.bundle);store = LibraryStore(args.library)
    configuration = store.load_configuration(args.configuration)
    assert dataset.configuration_id == configuration.configuration_id
    source_path = Path('examples/profiles/waddah_attar_explosion.default.json')
    source = json.loads(source_path.read_text(encoding='utf-8'))
    assert configuration.definition.binary_sha256 == source['binary_sha256']
    entry = store.active_location(configuration)
    report = json.loads(args.probe_report.read_text(encoding='utf-8'))
    assert report['plan']['configuration_id'] == configuration.configuration_id
    app = QApplication([]);configure_application_font()
    wizard = BufferWizard(store, entry, dataset);wizard.resize(1400,1050)
    wizard.configuration.setCurrentIndex(wizard.configuration.findData(configuration.configuration_id))
    # Explicit source-backed interpretation, not inferred from probe integer values.
    profile = BufferProfile(configuration.configuration_id, tuple(
        BufferDefinition(configuration.configuration_id, b['index'], b['name'], b['role'],
                         (0.,) if b['index'] in (0,1) else ())
        for b in source['buffers'] if b['usable']))
    wizard.apply_profile(profile);wizard.alias.setText('Waddah explicit source-backed buffers')
    wizard.save_profile();wizard.report_path=args.probe_report
    wizard.observed_data=Path(wizard.data.text());wizard.show_report(report)
    wizard.show();app.processEvents();wizard.table.setCurrentCell(0,0);app.processEvents()
    assert wizard.preview_worker is not None
    wait_for(wizard.preview_worker, app)
    assert wizard.chart.frame is not None, wizard.status.text()
    assert wizard.profile() == profile
    args.output.mkdir(parents=True, exist_ok=False)
    (args.output/'buffers.json').write_bytes(canonical_json(profile.to_dict()))
    assert wizard.grab().save(str(args.output/'gui.png'))
    result = {'configuration_id':configuration.configuration_id,'buffer_profile_id':profile.profile_id,
              'probe_jobs':{str(e['index']):e['job_id'] for e in report['entries']},
              'preview_rows':len(wizard.chart.frame),'interactive_acceptance':False,
              'source_profile':str(source_path),
              'live_extraction_requested':args.extract}
    if args.extract:
        emitted=[];wizard.bundle_ready.connect(emitted.append);wizard.extract_selection()
        request=wizard.last_extraction[2];result['job_id']=request.job_id
        (args.output/'submitted.json').write_bytes(canonical_json(result))
        wait_for(wizard.worker, app, 45)
        assert emitted, wizard.status.text()
        extracted=load_bundle(Path(emitted[0]))
        assert extracted.configuration_id == configuration.configuration_id
        pd.testing.assert_frame_equal(extracted.bars[dataset.bars.columns], dataset.bars)
        assert extracted.manifest['indicator']['buffers'] == json.loads(canonical_json(profile.to_dict()))['buffers']
        result.update(bundle=emitted[0],dataset_id=extracted.dataset_id,raw_vectors_exact=True,
                      rows=len(extracted.bars),terminal_build=extracted.manifest['provenance']['terminal_build'])
        assert wizard.grab().save(str(args.output/'gui-after-extraction.png'))
    (args.output/'verification.json').write_bytes(canonical_json(result))
    members={p.name:digest(p.read_bytes()) for p in args.output.iterdir() if p.is_file()}
    (args.output/'COMPLETE').write_bytes(canonical_json({'members':members}))
    print(json.dumps(result, indent=2));wizard.close()


if __name__ == '__main__':
    main()
