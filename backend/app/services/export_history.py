"""Resolve legacy clean-task exports without modifying stored request filters."""
from collections import Counter, defaultdict
import re

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.schemas import (
    Category, CleanedDataRecord, CleanJobItemRecord, CleanJobRecord, ExportDownload, ExportJob,
    ExportJobOut, RawDataRecord, User,
)


def clean_scopes(db: Session, tasks: list[CleanJobRecord]) -> dict[int, dict]:
    scopes = {}
    incomplete = []
    for task in tasks:
        source = task.source_scope if isinstance(task.source_scope, dict) else {}
        values = source.get("months")
        if not isinstance(values, list) or not values:
            values = [source.get("month")]
        months = {int(m) for m in values if re.fullmatch(r"[1-9][0-9]{3}(?:0[1-9]|1[0-2])", str(m))}
        platforms = source.get("platforms")
        if not isinstance(platforms, list):
            platforms = []
        platforms = [p.strip() for p in platforms if isinstance(p, str) and p.strip()]
        if not platforms and task.platform:
            platforms = [task.platform]
        scopes[task.id] = dict(
            months=sorted(months), platforms=list(dict.fromkeys(platforms)),
            category_code=task.category_code, period_type="week" if task.week_of_month else "month",
            weeks=[task.week_of_month] if task.week_of_month else [],
        )
        if not months or not platforms:
            incomplete.append(task.id)

    # Early dispatch snapshots only carry file/batch IDs. A file can span
    # multiple tasks, so only inspect the rows belonging to this task.
    if incomplete:
        rows = (db.query(CleanJobItemRecord.clean_job_id, RawDataRecord.month, RawDataRecord.platform)
                .join(RawDataRecord, RawDataRecord.id == CleanJobItemRecord.raw_data_id)
                .filter(CleanJobItemRecord.clean_job_id.in_(incomplete)).distinct())
        # Pre-snapshot tasks may only have cleaned rows.
        rows = rows.union(db.query(CleanedDataRecord.clean_job_id, CleanedDataRecord.month,
                                   CleanedDataRecord.platform)
                          .filter(CleanedDataRecord.clean_job_id.in_(incomplete)))
        months_by_task = defaultdict(set)
        platforms_by_task = defaultdict(set)
        for task_id, month, platform in rows:
            if month:
                months_by_task[task_id].add(month)
            if platform:
                platforms_by_task[task_id].add(platform)
        for task_id in incomplete:
            scope = scopes[task_id]
            scope["months"] = scope["months"] or sorted(months_by_task[task_id])
            scope["platforms"] = scope["platforms"] or sorted(platforms_by_task[task_id])
    return scopes


def history_rows(db: Session, jobs: list[ExportJob]) -> list[ExportJobOut]:
    if not jobs:
        return []
    # New files carry the scope at generation time. Older ones only have an ID.
    ids = {j.clean_job_id for j in jobs if j.clean_job_id is not None and not j.category_code}
    tasks = db.query(CleanJobRecord).filter(CleanJobRecord.id.in_(ids)).all() if ids else []
    scopes = clean_scopes(db, tasks)
    rows = []
    for job in jobs:
        row = ExportJobOut.model_validate(job)
        if not job.category_code and job.clean_job_id in scopes:
            row = row.model_copy(update=scopes[job.clean_job_id])
        rows.append(row)
    codes = {row.category_code for row in rows if row.category_code}
    names = dict(db.query(Category.code, Category.name).filter(Category.code.in_(codes)).all())
    downloads = defaultdict(list)
    for entry in (db.query(ExportDownload).filter(ExportDownload.job_id.in_([j.id for j in jobs]))
                  .order_by(ExportDownload.id)):
        downloads[entry.job_id].append(entry)
    for row in rows:
        row.category_name = names.get(row.category_code)
        entries = downloads[row.id]
        counts = Counter(e.display_name for e in entries)
        row.downloaders = [e.display_name if counts[e.display_name] == 1
                           else f"{e.display_name}（{e.username}）" for e in entries]
    return rows


def record_download(db: Session, job: ExportJob, user: User) -> None:
    key = dict(job_id=job.id, user_id=user.id)
    existing = db.query(ExportDownload.id).filter_by(**key)
    if existing.first():
        return
    db.add(ExportDownload(**key, username=user.username,
                          display_name=(user.name or "").strip() or user.username))
    try:
        db.commit()
    except IntegrityError:
        # Simultaneous first downloads of the same file by the same account.
        db.rollback()
        if not existing.first():
            raise
