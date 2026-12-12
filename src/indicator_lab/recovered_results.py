"""Read-only retrieval of retained discovery summaries."""
from contextlib import ExitStack
from pathlib import Path, PureWindowsPath
import re
import stat

from .batch import BatchStore
from .recovered_workflow import _read
from .workspace_backup import _check_path, recovered_source_choices


def archived_case_result(folder, campaign, stage, ordinal, *, include_targets=False, include_identity=False):
    """Return a verified summary, or a historical status without a result."""
    if type(ordinal) is not int or ordinal < 0:
        raise ValueError("Invalid archived case ordinal")
    folder = Path(folder)
    recovered_source_choices(folder, include_aliases=True)
    data = folder / "data"
    with ExitStack() as stack:
        research, flows, batches = [
            stack.enter_context(_read(folder, name))
            for name in ("research_stages.sqlite3", "workflows.sqlite3", "batches.sqlite3")
        ]
        for db in (research, flows, batches):
            if db.execute("PRAGMA user_version").fetchone()[0] != 1:
                raise ValueError("Unsupported archived registry schema")
            db.execute("BEGIN")
        case = research.execute(
            "SELECT c.local_ordinal,s.workflow_id FROM cases c JOIN stages s "
            "ON s.id=c.stage_id AND s.campaign=c.campaign "
            "WHERE c.campaign=? AND c.stage_id=? AND c.ordinal=?",
            (campaign, stage, ordinal),
        ).fetchone()
        if case is None:
            raise ValueError("Unknown archived case in stage")
        local, workflow = case
        flow = flows.execute(
            "SELECT discovery_id FROM workflows WHERE id=?", (workflow,)
        ).fetchone()
        if flow is None or not flow[0]:
            return "No historical discovery batch", None
        if flows.execute("SELECT 1 FROM trials WHERE workflow=? AND ordinal=?",
                         (workflow, local)).fetchone() is None:
            raise ValueError("Archived workflow trial is missing")
        job = batches.execute(
            "SELECT status,task_id,path FROM jobs WHERE batch=? AND ordinal=?",
            (flow[0], local),
        ).fetchone()
    if job is None:
        return "No historical analysis job", None
    status, task, old_path = job
    if status not in ("completed", "cached"):
        return "Historical job: " + str(status), None
    if not isinstance(task, str) or not re.fullmatch("[a-f0-9]{64}", task):
        raise ValueError("Invalid archived task identity")
    if not isinstance(old_path, str):
        raise ValueError("Missing archived result path")
    # Only the generated directory name is retained; never follow the old path.
    name = PureWindowsPath(old_path).name
    if not re.fullmatch(re.escape(task) + "-[a-f0-9]{32}", name):
        raise ValueError("Invalid archived result directory identity")
    root = data / "batch_results"
    result = root / name
    for directory in (root, result):
        if not directory.exists():
            return "Historical result files unavailable", None
        if not stat.S_ISDIR(_check_path(directory).st_mode):
            raise ValueError("Invalid archived result directory")
    for member in ("COMPLETE", "summary.parquet", "targets.parquet", "result.json", "traces.parquet"):
        path = result / member
        if member == "traces.parquet" and not path.exists() and not path.is_symlink():
            continue
        if not stat.S_ISREG(_check_path(path).st_mode):
            raise ValueError("Invalid archived result member")
    loaded = BatchStore(data / "batches.sqlite3", data / "research_locks.sqlite3").load(
        result, task, include_targets=include_targets, include_identity=include_identity)
    return "Verified retained discovery result", loaded
