"""Monthly recompute and reporting helpers."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.config.settings import AppSettings
from app.db.enums import MetricScope, Outcome, ReportMode, ReviewStatus
from app.db.models import Analyst, MonthlyMetric, ReviewQueueItem, TradeOutcome, TradeSignal


@dataclass(slots=True)
class MonthlyReportRow:
    """User-facing monthly report row."""

    scope_name: str
    wins: int
    losses: int
    breakevens: int
    open_trades: int
    ambiguous: int
    cancelled: int
    win_rate_pct: Decimal | None


class ReportingService:
    """Refresh outcome caches and build simple monthly summaries."""

    def __init__(self, settings: AppSettings) -> None:
        self.settings = settings

    def recompute_all(self, session: Session, *, mode: ReportMode) -> int:
        """Recompute all known signals for a report mode."""
        signal_ids = session.scalars(select(TradeSignal.id).order_by(TradeSignal.opened_at.asc())).all()
        count = 0
        from app.services.ingestion import IngestionService

        ingestion_service = IngestionService(self.settings)
        for signal_id in signal_ids:
            ingestion_service._recompute_signal_outcome(session, signal_id, mode=mode)
            count += 1
        return count

    def refresh_monthly_metrics(self, session: Session, *, year: int, month: int, mode: ReportMode) -> list[MonthlyMetric]:
        """Refresh the cached monthly rows for both analysts and the server book."""
        month_bucket = date(year, month, 1)
        start = datetime(year, month, 1, tzinfo=timezone.utc)
        if month == 12:
            end = datetime(year + 1, 1, 1, tzinfo=timezone.utc)
        else:
            end = datetime(year, month + 1, 1, tzinfo=timezone.utc)

        rows = session.execute(
            select(
                Analyst.display_name,
                TradeSignal.analyst_id,
                TradeOutcome.outcome,
                TradeOutcome.included_in_winrate,
            )
            .join(TradeSignal, TradeSignal.id == TradeOutcome.trade_signal_id)
            .join(Analyst, Analyst.id == TradeSignal.analyst_id)
            .where(
                TradeOutcome.mode == mode,
                TradeOutcome.resolved_at >= start,
                TradeOutcome.resolved_at < end,
            )
        ).all()

        session.execute(
            delete(MonthlyMetric).where(MonthlyMetric.month_bucket == month_bucket, MonthlyMetric.mode == mode)
        )

        by_analyst: dict[tuple[int, str], list[tuple[Outcome, bool]]] = {}
        overall: list[tuple[Outcome, bool]] = []
        for display_name, analyst_id, outcome, included in rows:
            by_analyst.setdefault((analyst_id, display_name), []).append((Outcome(outcome), bool(included)))
            overall.append((Outcome(outcome), bool(included)))

        metrics: list[MonthlyMetric] = []
        for (analyst_id, display_name), values in by_analyst.items():
            metrics.append(
                MonthlyMetric(
                    month_bucket=month_bucket,
                    mode=mode,
                    scope_type=MetricScope.ANALYST,
                    scope_id=analyst_id,
                    scope_name=display_name,
                    **self._aggregate(values),
                    refreshed_at=datetime.now(timezone.utc),
                )
            )

        metrics.append(
            MonthlyMetric(
                month_bucket=month_bucket,
                mode=mode,
                scope_type=MetricScope.SERVER,
                scope_id=0,
                scope_name="Server Book",
                **self._aggregate(overall),
                refreshed_at=datetime.now(timezone.utc),
            )
        )

        for metric in metrics:
            session.add(metric)
        return metrics

    def get_monthly_report(self, session: Session, *, year: int, month: int, mode: ReportMode) -> list[MonthlyReportRow]:
        """Load cached monthly metrics, refreshing them if missing."""
        month_bucket = date(year, month, 1)
        existing = session.scalars(
            select(MonthlyMetric)
            .where(MonthlyMetric.month_bucket == month_bucket, MonthlyMetric.mode == mode)
            .order_by(MonthlyMetric.scope_type.asc(), MonthlyMetric.scope_name.asc())
        ).all()
        if not existing:
            self.refresh_monthly_metrics(session, year=year, month=month, mode=mode)
            existing = session.scalars(
                select(MonthlyMetric)
                .where(MonthlyMetric.month_bucket == month_bucket, MonthlyMetric.mode == mode)
                .order_by(MonthlyMetric.scope_type.asc(), MonthlyMetric.scope_name.asc())
            ).all()

        return [
            MonthlyReportRow(
                scope_name=row.scope_name,
                wins=row.wins,
                losses=row.losses,
                breakevens=row.breakevens,
                open_trades=row.open_trades,
                ambiguous=row.ambiguous,
                cancelled=row.cancelled,
                win_rate_pct=row.win_rate_pct,
            )
            for row in existing
        ]

    def review_backlog_size(self, session: Session) -> int:
        """Return the number of queued review items for Airflow/integrity checks."""
        return int(
            session.scalar(
                select(func.count()).select_from(ReviewQueueItem).where(ReviewQueueItem.status == ReviewStatus.QUEUED)
            )
            or 0
        )

    def _aggregate(self, rows: list[tuple[Outcome, bool]]) -> dict[str, int | Decimal | None]:
        wins = sum(1 for outcome, included in rows if included and outcome is Outcome.WIN)
        losses = sum(1 for outcome, included in rows if included and outcome is Outcome.LOSS)
        breakevens = sum(1 for outcome, _ in rows if outcome is Outcome.BREAKEVEN)
        open_trades = sum(1 for outcome, _ in rows if outcome is Outcome.OPEN)
        ambiguous = sum(1 for outcome, _ in rows if outcome is Outcome.AMBIGUOUS)
        cancelled = sum(1 for outcome, _ in rows if outcome is Outcome.CANCELLED)
        denom = wins + losses
        win_rate_pct = None if denom == 0 else (Decimal(wins) / Decimal(denom)) * Decimal("100")
        return {
            "wins": wins,
            "losses": losses,
            "breakevens": breakevens,
            "open_trades": open_trades,
            "ambiguous": ambiguous,
            "cancelled": cancelled,
            "win_rate_pct": win_rate_pct.quantize(Decimal("0.01")) if win_rate_pct is not None else None,
        }
