"""Read-only recovered campaign navigation. No executable plan is restored."""
from contextlib import closing
from pathlib import Path
import sqlite3

from .workspace_backup import _check_path, recovered_source_choices

PAGE_SIZE = 100


def archived_campaigns(folder, *, search="", page=0, campaign=None, stage=None):
    if not isinstance(search,str) or len(search)>160 or type(page) is not int or page<0:
        raise ValueError("Invalid archive history search or page")
    if stage is not None and campaign is None:
        raise ValueError("Archived stage requires its campaign")
    recovered_source_choices(folder,include_aliases=True)
    file=Path(folder)/"data"/"research_stages.sqlite3"
    _check_path(file)
    if not file.is_file():
        raise ValueError("Recovered campaign registry is unavailable")
    with closing(sqlite3.connect(file.resolve(strict=True).as_uri()+"?mode=ro",uri=True)) as db:
        db.row_factory=sqlite3.Row
        if db.execute("PRAGMA user_version").fetchone()[0]!=1:
            raise ValueError("Unsupported recovered campaign registry")
        db.execute("BEGIN")
        if campaign is None:
            where="instr(lower(label),lower(?))>0 OR instr(lower(id),lower(?))>0"
            args=(search.strip(),search.strip())
            total=db.execute("SELECT COUNT(*) FROM campaigns WHERE "+where,args).fetchone()[0]
            pages=max(1,(total+PAGE_SIZE-1)//PAGE_SIZE);page=min(page,pages-1)
            rows=[dict(row) for row in db.execute(
                "SELECT id,label,created FROM campaigns WHERE "+where+
                " ORDER BY created DESC,id DESC LIMIT ? OFFSET ?",(*args,PAGE_SIZE,page*PAGE_SIZE))]
        elif stage is not None:
            if not isinstance(stage,str) or not db.execute("SELECT 1 FROM stages WHERE id=? AND campaign=?",(stage,campaign)).fetchone():
                raise ValueError("Unknown archived stage in campaign")
            args=(campaign,stage)
            total=db.execute("SELECT COUNT(*) FROM cases WHERE campaign=? AND stage_id=?",args).fetchone()[0]
            pages=max(1,(total+PAGE_SIZE-1)//PAGE_SIZE);page=min(page,pages-1)
            rows=[dict(row) for row in db.execute(
                "SELECT ordinal,local_ordinal FROM cases WHERE campaign=? AND stage_id=? "
                "ORDER BY ordinal LIMIT ? OFFSET ?",(*args,PAGE_SIZE,page*PAGE_SIZE))]
        else:
            if not isinstance(campaign,str) or not db.execute("SELECT 1 FROM campaigns WHERE id=?",(campaign,)).fetchone():
                raise ValueError("Unknown archived campaign")
            total=db.execute("SELECT COUNT(*) FROM stages WHERE campaign=?",(campaign,)).fetchone()[0]
            pages=max(1,(total+PAGE_SIZE-1)//PAGE_SIZE);page=min(page,pages-1)
            rows=[dict(row) for row in db.execute(
                "SELECT s.id,s.ordinal,s.kind,s.state,(SELECT COUNT(*) FROM cases c WHERE c.stage_id=s.id) AS cases "
                "FROM stages s WHERE s.campaign=? ORDER BY s.ordinal LIMIT ? OFFSET ?",
                (campaign,PAGE_SIZE,page*PAGE_SIZE))]
        return {"rows":rows,"page":page,"pages":pages,"total":total,
                "archived":True,"runnable":False}
