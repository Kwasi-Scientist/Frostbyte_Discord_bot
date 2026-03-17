"""Optional scheduled maintenance DAG for reporting and integrity checks."""

from __future__ import annotations

from datetime import datetime

from airflow import DAG
from airflow.operators.python import PythonOperator

from app.config.settings import load_settings
from app.db.enums import ReportMode
from app.db.session import session_scope
from app.services.reporting import ReportingService


def recompute_official() -> None:
    """Refresh official outcomes for all signals."""
    settings = load_settings(require_discord=False)
    with session_scope(settings) as session:
        ReportingService(settings).recompute_all(session, mode=ReportMode.OFFICIAL)


def report_current_month() -> None:
    """Refresh the current month's cached metrics."""
    settings = load_settings(require_discord=False)
    now = datetime.utcnow()
    with session_scope(settings) as session:
        service = ReportingService(settings)
        service.recompute_all(session, mode=ReportMode.OFFICIAL)
        service.refresh_monthly_metrics(session, year=now.year, month=now.month, mode=ReportMode.OFFICIAL)


def check_review_backlog() -> None:
    """Fail the task when the manual review queue grows too large."""
    settings = load_settings(require_discord=False)
    with session_scope(settings) as session:
        queued = ReportingService(settings).review_backlog_size(session)
    if queued > 100:
        raise RuntimeError(f"Review queue backlog too large: {queued}")


with DAG(
    dag_id="trade_maintenance",
    description="Scheduled maintenance for Discord trade analytics",
    start_date=datetime(2026, 1, 1),
    schedule="0 2 * * *",
    catchup=False,
    tags=["iceberg", "trading", "discord"],
) as dag:
    recompute_task = PythonOperator(task_id="recompute_official", python_callable=recompute_official)
    monthly_task = PythonOperator(task_id="report_current_month", python_callable=report_current_month)
    backlog_task = PythonOperator(task_id="check_review_backlog", python_callable=check_review_backlog)

    recompute_task >> monthly_task >> backlog_task
