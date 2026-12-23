"""Market prices (Yahoo Finance through yfinance) and economic figures (FRED).

Every number here comes straight from the data provider or is calculated in this
file. The AI model never supplies a price or a percentage.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta

import numpy as np
import pandas as pd

from ..dates import read_day
from ..registry import EconomySeries, MarketItem, MarketPair, Registry
from ..schemas import Evidence, MarketLink, MarketSnapshot, SourceRecord, SourceType, utc_now
from ..text import source_id_for
from .http import FetchError, Http

History = tuple[pd.Series, dict]  # closing prices, and the provider's notes about the symbol
Loader = Callable[[str], History]

FRED_URL = "https://api.stlouisfed.org/fred/series/observations"
MIN_PAIRS = 30


def yahoo_history(symbol: str, period: str = "6mo") -> History:
    import yfinance  # imported here because it is slow to load

    logging.getLogger("yfinance").setLevel(logging.CRITICAL)  # problems are reported once, as gaps
    ticker = yfinance.Ticker(symbol)
    frame = ticker.history(period=period, interval="1d", auto_adjust=False)
    if frame.empty or "Close" not in frame:
        raise FetchError("Yahoo Finance returned no prices")
    notes = ticker.get_history_metadata() or {}
    return with_latest_price(frame["Close"].dropna(), notes), notes


def with_latest_price(closes: pd.Series, notes: dict) -> pd.Series:
    """Add the last trading day if its closing price is not in the history yet.

    For some hours after the close, Yahoo lists the day without a price. Its notes already have the last price paid.
    """
    price, moment = notes.get("regularMarketPrice"), _moment(notes.get("regularMarketTime"))
    if closes.empty or moment is None or not isinstance(price, (int, float)) or not price > 0:
        return closes
    last = pd.Timestamp(moment).tz_convert(closes.index.tz) if closes.index.tz else pd.Timestamp(moment).tz_localize(None)
    if last.date() <= closes.index[-1].date():
        return closes
    return pd.concat([closes, pd.Series([float(price)], index=pd.DatetimeIndex([last]))])


def load_markets(
    items: list[MarketItem], registry: Registry, loader: Loader, now: datetime
) -> tuple[list[MarketSnapshot], list[SourceRecord], dict[str, pd.Series], list[str]]:
    """Latest value, previous close and change for every symbol, plus the price history."""

    def one(item: MarketItem) -> tuple[MarketItem, History | None, str]:
        try:
            return item, loader(item.symbol), ""
        except Exception as error:  # yfinance raises many kinds of error
            return item, None, str(error) or type(error).__name__

    snapshots, sources, history, gaps = [], [], {}, []
    missing: dict[str, list[str]] = {}
    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(one, items))
    for item, loaded, problem in results:
        if loaded is None or len(loaded[0]) < 2:
            missing.setdefault(problem or "too little data", []).append(item.name)
            continue
        closes, notes = loaded
        snapshot, source = _snapshot(item, closes, notes, registry, now)
        if (now.date() - snapshot.trading_date) > timedelta(days=7):
            gaps.append(f"{item.name}: the latest price is from {snapshot.trading_date:%d %b %Y}, so it is left out")
            continue
        snapshots.append(snapshot)
        sources.append(source)
        history[item.symbol] = _by_day(closes)
    gaps += [f"No current price for {', '.join(names)}: {problem}" for problem, names in missing.items()]
    return snapshots, sources, history, gaps


def _snapshot(
    item: MarketItem, closes: pd.Series, notes: dict, registry: Registry, now: datetime
) -> tuple[MarketSnapshot, SourceRecord]:
    value, previous = float(closes.iloc[-1]), float(closes.iloc[-2])
    change = (value / previous - 1) * 100 if previous else None
    trading_date = closes.index[-1].date()
    as_of = _moment(notes.get("regularMarketTime"))
    session_end = _moment(((notes.get("currentTradingPeriod") or {}).get("regular") or {}).get("end"))
    if session_end and closes.index.tz is not None:
        session_end = session_end.astimezone(closes.index.tz)
    is_open = session_end is not None and trading_date == session_end.date() and now < session_end

    publisher = registry.publishers["yahoo"]
    url = publisher.page_for(item.symbol)
    unit = f" {item.unit}" if item.unit else ""
    summary = (
        f"{item.name} ({item.region}): latest value {value:,.2f}{unit}, previous close {previous:,.2f}{unit}, "
        f"change {change:+.2f}%, trading date {trading_date.isoformat()}."
    )
    source = SourceRecord(
        source_id=source_id_for(url),
        url=url,
        title=f"{item.name} ({item.symbol})",
        publisher=publisher.name,
        owner=publisher.group,
        source_type=SourceType.DATA,
        evidence=Evidence.DATA,
        published_at=as_of,
        retrieved_at=now,
        summary=summary,
        topics=["Stock markets" if item.group == "Index" else "Oil, gold and currencies"],
        collected_by="yfinance",
    )
    return (
        MarketSnapshot(
            symbol=item.symbol,
            name=item.name,
            group=item.group,
            region=item.region,
            value=round(value, 4),
            previous_close=round(previous, 4),
            change_pct=round(change, 2) if change is not None else None,
            unit=item.unit,
            trading_date=trading_date,
            as_of=as_of,
            session="Market open" if is_open else "Closed",
            source_id=source.source_id,
        ),
        source,
    )


def _moment(raw: object) -> datetime | None:
    """Yahoo gives times as seconds since 1970; newer yfinance versions convert them."""
    if raw is None:
        return None
    if isinstance(raw, (int, float)):
        return datetime.fromtimestamp(raw, tz=UTC)
    moment = pd.Timestamp(raw)
    if pd.isna(moment):
        return None
    return (moment.tz_localize("UTC") if moment.tzinfo is None else moment.tz_convert("UTC")).to_pydatetime()


def _by_day(closes: pd.Series) -> pd.Series:
    """Index by calendar day in the market's own time zone."""
    series = closes.copy()
    series.index = pd.DatetimeIndex([pd.Timestamp(moment.date()) for moment in series.index])
    return series[~series.index.duplicated(keep="last")].sort_index()


# ---------------------------------------------------------------- how markets move together


def measure_link(first: pd.Series, second: pd.Series, lag: int) -> tuple[float, int, date, date] | None:
    """Correlation of daily returns. With lag 1, each day in `first` is paired with
    the next trading day in `second`, because the second market opens later."""
    a, b = first.pct_change().dropna(), second.pct_change().dropna()
    if lag == 0:
        paired = pd.concat([a, b], axis=1, join="inner").dropna()
        paired.columns = ["a", "b"]
    else:
        position = np.searchsorted(b.index.values, a.index.values, side="right") + (lag - 1)
        usable = position < len(b)
        paired = pd.DataFrame({"a": a.values[usable], "b": b.values[position[usable]]}, index=b.index[position[usable]])
        # After a holiday several days point at the same next day. Keep the closest one.
        paired = paired[~paired.index.duplicated(keep="last")]
    if len(paired) < MIN_PAIRS or paired["a"].std() == 0 or paired["b"].std() == 0:
        return None
    return float(paired["a"].corr(paired["b"])), len(paired), paired.index[0].date(), paired.index[-1].date()


def market_links(pairs: list[MarketPair], history: dict[str, pd.Series], snapshots: list[MarketSnapshot]) -> list[MarketLink]:
    by_symbol = {s.symbol: s for s in snapshots}
    links = []
    for pair in pairs:
        if pair.first not in history or pair.second not in history:
            continue
        measured = measure_link(history[pair.first], history[pair.second], pair.lag)
        if measured is None:
            continue
        correlation, count, start, end = measured
        links.append(
            MarketLink(
                first=by_symbol[pair.first].name,
                second=by_symbol[pair.second].name,
                lag_days=pair.lag,
                correlation=round(correlation, 2),
                observations=count,
                start=start,
                end=end,
                source_ids=[by_symbol[pair.first].source_id, by_symbol[pair.second].source_id],
            )
        )
    return links


def link_strength(correlation: float) -> str:
    size = abs(correlation)
    word = "almost no" if size < 0.2 else "a weak" if size < 0.4 else "a moderate" if size < 0.6 else "a strong"
    direction = "" if size < 0.2 else " positive" if correlation > 0 else " negative"
    return f"{word}{direction} link"


# ---------------------------------------------------------------- economic figures


def load_economy(
    series: list[EconomySeries], api_key: str, registry: Registry, http: Http
) -> tuple[list[MarketSnapshot], list[SourceRecord], list[str]]:
    snapshots, sources, gaps = [], [], []
    publisher, now = registry.publishers["fred"], utc_now()
    for item in series:
        params = {
            "series_id": item.series,
            "api_key": api_key,
            "file_type": "json",
            "sort_order": "desc",
            "limit": "30",
        }
        try:
            rows = http.get(FRED_URL, params=params).json().get("observations", [])
        except (FetchError, ValueError) as error:
            gaps.append(f"{item.name}: {error}")
            continue
        points = [(read_day(row["date"]), float(row["value"])) for row in rows if row.get("value") not in (None, ".", "")]
        latest = _economy_value(points, item.show)
        if latest is None:
            gaps.append(f"{item.name}: FRED returned too few figures")
            continue
        value, previous, day = latest
        url = publisher.page_for(item.series)
        source = SourceRecord(
            source_id=source_id_for(url),
            url=url,
            title=f"{item.name} ({item.series})",
            publisher=publisher.name,
            owner=publisher.group,
            source_type=SourceType.DATA,
            evidence=Evidence.DATA,
            retrieved_at=now,
            summary=(
                f"{item.name}: latest {value:,.2f} {item.unit} for the period starting {day.isoformat()}, "
                f"previous {previous:,.2f} {item.unit}."
            ),
            topics=["Central banks and interest rates" if item.series.startswith(("DFED", "DGS")) else "Inflation and jobs"],
            collected_by="fred",
        )
        sources.append(source)
        snapshots.append(
            MarketSnapshot(
                symbol=item.series,
                name=item.name,
                group="Economy",
                region="United States",
                value=round(value, 2),
                previous_close=round(previous, 2),
                change_pct=None,
                unit=item.unit,
                trading_date=day,
                source_id=source.source_id,
            )
        )
    return snapshots, sources, gaps


def _economy_value(points: list[tuple[date, float]], show: str) -> tuple[float, float, date] | None:
    """Points are newest first. Returns (latest, previous, period)."""
    if show == "level" and len(points) >= 2:
        return points[0][1], points[1][1], points[0][0]
    if show == "monthly_change" and len(points) >= 3:
        return points[0][1] - points[1][1], points[1][1] - points[2][1], points[0][0]
    if show == "yearly_change":
        by_month = {(day.year, day.month): value for day, value in points}
        changes = []
        for day, value in points[:2]:
            year_ago = by_month.get((day.year - 1, day.month))
            if year_ago is None:
                return None
            changes.append((value / year_ago - 1) * 100)
        if len(changes) == 2:
            return changes[0], changes[1], points[0][0]
    return None
