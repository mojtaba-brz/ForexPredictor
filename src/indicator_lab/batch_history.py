"""Read-only, bounded metadata views for saved discovery batch history."""

PAGE_SIZE = 100


def batch_history(store, search="", page=0, *, selected=None):
    """Search literal ID/status text and relocate a selected ID on refresh."""
    if not isinstance(search, str) or len(search) > 160:
        raise ValueError("Search must be text of at most 160 characters")
    if type(page) is not int or page < 0:
        raise ValueError("Page must be a nonnegative integer")
    query = search.strip()
    where = "(instr(lower(id), lower(?)) > 0 OR instr(lower(status), lower(?)) > 0)"
    args = (query, query)
    with store.db() as db:
        db.execute("BEGIN")
        total = db.execute("SELECT COUNT(*) FROM batches WHERE " + where, args).fetchone()[0]
        if selected is not None:
            row = db.execute(
                "SELECT created,id FROM batches WHERE " + where + " AND id=?",
                (*args, selected),
            ).fetchone()
            if row is not None:
                before = db.execute(
                    "SELECT COUNT(*) FROM batches WHERE " + where
                    + " AND (created > ? OR (created = ? AND id > ?))",
                    (*args, row["created"], row["created"], row["id"]),
                ).fetchone()[0]
                page = before // PAGE_SIZE
        pages = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)
        page = min(page, pages - 1)
        rows = [dict(row) for row in db.execute(
            "SELECT id,created,status FROM batches WHERE " + where
            + " ORDER BY created DESC,id DESC LIMIT ? OFFSET ?",
            (*args, PAGE_SIZE, page * PAGE_SIZE),
        )]
    return {"rows": rows, "total": total, "page": page, "pages": pages}


def batch_detail(store, identity):
    """Load exactly the selected definition; never substitute a recent batch."""
    with store.db() as db:
        row = db.execute("SELECT * FROM batches WHERE id=?", (identity,)).fetchone()
    if row is None:
        raise ValueError("Unknown saved discovery batch")
    return dict(row)
