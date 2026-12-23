"""The database. SQLite by default; set DATABASE_URL to move to PostgreSQL.

Foreign keys enforce the most important rule of the project at the lowest level:
a finding cannot be saved with a source ID that has no source record.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Iterable
from datetime import UTC, date, datetime, timedelta
from typing import TYPE_CHECKING

from sqlalchemy import (
    JSON,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    create_engine,
    delete,
    event,
    func,
    or_,
    select,
)
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker
from sqlalchemy.types import TypeDecorator

from .schemas import AgentName, Finding, IntelligenceReport, SourceRecord, utc_now

if TYPE_CHECKING:  # pandas is large, so it is only loaded when prices are read
    import pandas as pd


class UTCDateTime(TypeDecorator):
    """Store times as UTC and always give them back with a time zone."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        return value.astimezone(UTC) if value else None

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


class Base(DeclarativeBase):
    pass


class RunRow(Base):
    __tablename__ = "runs"
    run_id: Mapped[str] = mapped_column(String(16), primary_key=True)
    kind: Mapped[str] = mapped_column(String(20))  # "briefing" or "question"
    question: Mapped[str | None] = mapped_column(Text)
    period: Mapped[str] = mapped_column(String(80), default="")
    status: Mapped[str] = mapped_column(String(20), default="running")  # running, finished, stopped, failed
    problem: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime] = mapped_column(UTCDateTime)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    usage: Mapped[dict] = mapped_column(JSON, default=dict)  # tokens per model


class EventRow(Base):
    __tablename__ = "run_events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("runs.run_id", ondelete="CASCADE"), index=True)
    at: Mapped[datetime] = mapped_column(UTCDateTime)
    message: Mapped[str] = mapped_column(Text)


class SourceRow(Base):
    __tablename__ = "sources"
    source_id: Mapped[str] = mapped_column(String(16), primary_key=True)
    url: Mapped[str] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text)
    publisher: Mapped[str] = mapped_column(String(120), index=True)
    source_type: Mapped[str] = mapped_column(String(40))
    evidence: Mapped[str] = mapped_column(String(40))
    published_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    first_retrieved_at: Mapped[datetime] = mapped_column(UTCDateTime)
    last_retrieved_at: Mapped[datetime] = mapped_column(UTCDateTime)


class SeenRow(Base):
    """Items whose feed gives no date. They count as new only the first time they appear."""

    __tablename__ = "undated_items"
    source_id: Mapped[str] = mapped_column(String(16), primary_key=True)
    first_seen_at: Mapped[datetime] = mapped_column(UTCDateTime)


class FindingRow(Base):
    __tablename__ = "findings"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("runs.run_id", ondelete="CASCADE"), index=True)
    finding_id: Mapped[str] = mapped_column(String(20))
    agent: Mapped[str] = mapped_column(String(20), index=True)
    topic: Mapped[str] = mapped_column(String(60), index=True)
    classification: Mapped[str] = mapped_column(String(10))
    headline: Mapped[str] = mapped_column(Text)
    description: Mapped[str] = mapped_column(Text)
    importance: Mapped[str] = mapped_column(String(10))
    confidence: Mapped[str] = mapped_column(String(10))
    event_date: Mapped[date | None] = mapped_column(Date, index=True)
    publication_date: Mapped[datetime | None] = mapped_column(UTCDateTime)
    payload: Mapped[dict] = mapped_column(JSON)


class FindingSourceRow(Base):
    __tablename__ = "finding_sources"
    finding: Mapped[int] = mapped_column(ForeignKey("findings.id", ondelete="CASCADE"), primary_key=True)
    source_id: Mapped[str] = mapped_column(ForeignKey("sources.source_id"), primary_key=True)


class CheckRow(Base):
    __tablename__ = "checks"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("runs.run_id", ondelete="CASCADE"), index=True)
    headline: Mapped[str] = mapped_column(Text)
    claim: Mapped[str] = mapped_column(Text)
    action: Mapped[str] = mapped_column(String(10))
    reason: Mapped[str] = mapped_column(Text)


class ReportRow(Base):
    __tablename__ = "reports"
    run_id: Mapped[str] = mapped_column(ForeignKey("runs.run_id", ondelete="CASCADE"), primary_key=True)
    payload: Mapped[dict] = mapped_column(JSON)


class PriceRow(Base):
    __tablename__ = "market_history"
    symbol: Mapped[str] = mapped_column(String(20), primary_key=True)
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    close: Mapped[float] = mapped_column(Float)


class PageRow(Base):
    __tablename__ = "watched_pages"
    url: Mapped[str] = mapped_column(String(400), primary_key=True)
    text: Mapped[str] = mapped_column(Text)
    checked_at: Mapped[datetime] = mapped_column(UTCDateTime)


class FeedRow(Base):
    __tablename__ = "feed_health"
    feed_id: Mapped[str] = mapped_column(String(60), primary_key=True)
    ok: Mapped[bool]
    message: Mapped[str] = mapped_column(Text)
    items: Mapped[int] = mapped_column(Integer, default=0)
    checked_at: Mapped[datetime] = mapped_column(UTCDateTime)
    last_worked_at: Mapped[datetime | None] = mapped_column(UTCDateTime)


def _sqlite_connect(connection, _record) -> None:
    connection.isolation_level = None  # transactions are started by _sqlite_begin instead
    cursor = connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.execute("PRAGMA busy_timeout=30000")
    cursor.close()


def _sqlite_begin(connection) -> None:
    """Writers take SQLite's lock at the start and wait their turn. The agents write in
    parallel, and a lock taken halfway through a transaction would fail at once."""
    writing = connection.get_execution_options().get("writing", False)
    connection.exec_driver_sql("BEGIN IMMEDIATE" if writing else "BEGIN")


class Storage:
    def __init__(self, url: str):
        options = {}
        if url.startswith("postgresql"):  # check connections before use, and stay compatible with connection poolers
            options = {"pool_pre_ping": True, "connect_args": {"prepare_threshold": None}}
        self.engine = create_engine(url, **options)
        if self.engine.dialect.name == "sqlite":
            event.listen(self.engine, "connect", _sqlite_connect)
            event.listen(self.engine, "begin", _sqlite_begin)
        Base.metadata.create_all(self.engine)
        self._sessions = sessionmaker(self.engine, expire_on_commit=False)
        self._writers = sessionmaker(self.engine.execution_options(writing=True), expire_on_commit=False)

    def _write(self) -> Session:
        return self._writers.begin()

    def _write_with_retry(self, work: Callable[[Session], None]) -> None:
        """On PostgreSQL two writers can insert the same row at once. The second then updates it."""
        try:
            with self._write() as db:
                work(db)
        except IntegrityError:
            with self._write() as db:
                work(db)

    # ------------------------------------------------------------ runs

    def start_run(self, kind: str, question: str | None) -> str:
        run_id = uuid.uuid4().hex[:12]
        with self._write() as db:
            db.add(RunRow(run_id=run_id, kind=kind, question=question, started_at=utc_now(), usage={}))
        return run_id

    def log(self, run_id: str, message: str) -> None:
        with self._write() as db:
            db.add(EventRow(run_id=run_id, at=utc_now(), message=message))

    def end_run(self, run_id: str, status: str, problem: str, usage: dict | None = None) -> None:
        """For a run that ends without a report. status is "failed" or "stopped"."""
        with self._write() as db:
            run = db.get(RunRow, run_id)
            run.status, run.problem, run.finished_at, run.usage = status, problem, utc_now(), usage or {}

    def delete_run(self, run_id: str) -> None:
        """Remove a run with its report, findings, checks and log. Its sources stay, because others may use them."""
        with self._write() as db:
            db.execute(delete(RunRow).where(RunRow.run_id == run_id))

    def finish_run(self, report: IntelligenceReport, usage: dict) -> None:
        """Save the report, its findings, sources and checks in one step."""

        def work(db: Session) -> None:
            self._save_sources(db, report.sources)
            db.flush()
            for finding in report.findings:
                row = FindingRow(
                    run_id=report.run_id,
                    finding_id=finding.finding_id,
                    agent=finding.agent_name.value,
                    topic=finding.topic_category,
                    classification=finding.classification.value,
                    headline=finding.headline,
                    description=finding.description,
                    importance=finding.importance.value,
                    confidence=finding.confidence.value,
                    event_date=finding.event_date,
                    publication_date=finding.publication_date,
                    payload=finding.model_dump(mode="json"),
                )
                db.add(row)
                db.flush()
                db.add_all(FindingSourceRow(finding=row.id, source_id=s) for s in finding.source_ids)
            db.add_all(
                CheckRow(run_id=report.run_id, headline=c.headline, claim=c.claim, action=c.action, reason=c.reason)
                for c in report.checks
            )
            db.add(ReportRow(run_id=report.run_id, payload=report.model_dump(mode="json")))
            run = db.get(RunRow, report.run_id)
            run.status, run.finished_at, run.usage = "finished", utc_now(), usage
            run.period = report.window.label

        self._write_with_retry(work)

    @staticmethod
    def _save_sources(db: Session, sources: Iterable[SourceRecord]) -> None:
        for source in sources:
            row = db.get(SourceRow, source.source_id)
            if row is None:
                row = SourceRow(source_id=source.source_id, first_retrieved_at=source.retrieved_at)
                db.add(row)
            row.url, row.title, row.publisher = source.url, source.title, source.publisher
            row.source_type, row.evidence = source.source_type.value, source.evidence.value
            row.published_at, row.last_retrieved_at = source.published_at, source.retrieved_at

    def runs(self, limit: int = 50) -> list[RunRow]:
        with self._sessions() as db:
            return list(db.scalars(select(RunRow).order_by(RunRow.started_at.desc()).limit(limit)))

    def finished_runs(self, limit: int = 100) -> list[tuple[RunRow, int]]:
        """Runs that have a report, newest first, each with its number of findings."""
        counts = select(FindingRow.run_id, func.count().label("findings")).group_by(FindingRow.run_id).subquery()
        query = (
            select(RunRow, func.coalesce(counts.c.findings, 0))
            .outerjoin(counts, counts.c.run_id == RunRow.run_id)
            .where(RunRow.status == "finished")
            .order_by(RunRow.started_at.desc())
            .limit(limit)
        )
        with self._sessions() as db:
            return [(run, count) for run, count in db.execute(query)]

    def run(self, run_id: str) -> RunRow | None:
        with self._sessions() as db:
            return db.get(RunRow, run_id)

    def events(self, run_id: str) -> list[EventRow]:
        with self._sessions() as db:
            return list(db.scalars(select(EventRow).where(EventRow.run_id == run_id).order_by(EventRow.id)))

    def close_abandoned_runs(self, quiet_for: timedelta = timedelta(minutes=10)) -> None:
        """A run whose program was closed never finishes. Mark it, so it doesn't look alive."""
        with self._write() as db:
            for run in db.scalars(select(RunRow).where(RunRow.status == "running")):
                last = db.scalar(select(func.max(EventRow.at)).where(EventRow.run_id == run.run_id)) or run.started_at
                if utc_now() - last > quiet_for:
                    run.status, run.finished_at = "failed", utc_now()
                    run.problem = "The program was closed before this run finished."

    # ------------------------------------------------------------ reports

    def report(self, run_id: str) -> IntelligenceReport | None:
        with self._sessions() as db:
            row = db.get(ReportRow, run_id)
            return IntelligenceReport.model_validate(row.payload) if row else None

    def latest_report(
        self, kind: str = "briefing", agent: AgentName | None = None, everyone: bool = False
    ) -> IntelligenceReport | None:
        """The newest report of this kind, that a given agent took part in, or that all of them did."""
        wanted = set(AgentName) if everyone else {agent} if agent else set()
        with self._sessions() as db:
            query = (
                select(ReportRow.payload)
                .join(RunRow, RunRow.run_id == ReportRow.run_id)
                .where(RunRow.kind == kind)
                .order_by(RunRow.started_at.desc())
                .limit(30)
            )
            for payload in db.scalars(query):
                if wanted <= set(payload["agents"]):
                    return IntelligenceReport.model_validate(payload)
        return None

    def recent_findings(
        self, agent: AgentName | None = None, days: int = 30, words: str = "", limit: int = 400
    ) -> list[Finding]:
        """Newest version of each finding, one per lead source."""
        with self._sessions() as db:
            query = (
                select(FindingRow.payload)
                .join(RunRow, RunRow.run_id == FindingRow.run_id)
                .where(RunRow.started_at >= utc_now() - timedelta(days=days))
                .order_by(RunRow.started_at.desc(), FindingRow.id)
                .limit(limit)
            )
            if agent:
                query = query.where(FindingRow.agent == agent.value)
            for word in words.split():
                pattern = f"%{word}%"
                query = query.where(or_(FindingRow.headline.ilike(pattern), FindingRow.description.ilike(pattern)))
            newest: dict[str, Finding] = {}
            for payload in db.scalars(query):
                finding = Finding.model_validate(payload)
                newest.setdefault(finding.source_ids[0], finding)
            return list(newest.values())

    # ------------------------------------------------------------ sources and health

    def sources(self, limit: int = 1000) -> list[SourceRow]:
        with self._sessions() as db:
            return list(db.scalars(select(SourceRow).order_by(SourceRow.last_retrieved_at.desc()).limit(limit)))

    def sources_by_id(self, source_ids: Iterable[str]) -> dict[str, SourceRow]:
        with self._sessions() as db:
            rows = db.scalars(select(SourceRow).where(SourceRow.source_id.in_(list(source_ids))))
            return {row.source_id: row for row in rows}

    def seen_before(self, source_ids: list[str], moment: datetime) -> set[str]:
        """Which of these undated items were first seen before this moment? New ones are remembered."""
        if not source_ids:
            return set()
        with self._sessions() as db:
            rows = db.scalars(select(SeenRow).where(SeenRow.source_id.in_(source_ids))).all()
        known = {row.source_id: row.first_seen_at for row in rows}
        new = [i for i in dict.fromkeys(source_ids) if i not in known]

        def work(db: Session) -> None:
            for source_id in new:
                if db.get(SeenRow, source_id) is None:
                    db.add(SeenRow(source_id=source_id, first_seen_at=utc_now()))

        if new:
            self._write_with_retry(work)
        return {source_id for source_id, seen in known.items() if seen < moment}

    def record_feed(self, feed_id: str, ok: bool, message: str, items: int = 0) -> None:
        def work(db: Session) -> None:
            row = db.get(FeedRow, feed_id)
            if row is None:
                row = FeedRow(feed_id=feed_id)
                db.add(row)
            row.ok, row.message, row.items, row.checked_at = ok, message, items, utc_now()
            if ok:
                row.last_worked_at = row.checked_at

        self._write_with_retry(work)

    def feed_health(self) -> dict[str, FeedRow]:
        with self._sessions() as db:
            return {row.feed_id: row for row in db.scalars(select(FeedRow))}

    # ------------------------------------------------------------ watched pages and prices

    def page_text(self, url: str) -> str | None:
        with self._sessions() as db:
            row = db.get(PageRow, url)
            return row.text if row else None

    def save_page(self, url: str, text: str) -> None:
        self._write_with_retry(lambda db: db.merge(PageRow(url=url, text=text, checked_at=utc_now())))

    def save_history(self, history: dict[str, pd.Series]) -> None:
        def work(db: Session) -> None:
            for symbol, closes in history.items():
                first = closes.index[0].date()
                db.execute(delete(PriceRow).where(PriceRow.symbol == symbol, PriceRow.day >= first))
                db.add_all(PriceRow(symbol=symbol, day=day.date(), close=float(value)) for day, value in closes.items())

        self._write_with_retry(work)

    def history(self, symbols: list[str]) -> pd.DataFrame:
        """Closing prices: one row per day, one column per symbol."""
        import pandas as pd

        with self._sessions() as db:
            rows = db.execute(select(PriceRow.day, PriceRow.symbol, PriceRow.close).where(PriceRow.symbol.in_(symbols))).all()
        if not rows:
            return pd.DataFrame()
        frame = pd.DataFrame(rows, columns=["day", "symbol", "close"])
        frame["day"] = pd.to_datetime(frame["day"])
        return frame.pivot(index="day", columns="symbol", values="close").sort_index()
