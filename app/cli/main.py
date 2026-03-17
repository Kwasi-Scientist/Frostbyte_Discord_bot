"""Repository CLI entrypoints."""

from __future__ import annotations

import argparse
import sys

from app.bot.discord_bot import BackfillClient, IcebergDiscordBot
from app.config.logging import configure_logging
from app.config.settings import SettingsError, load_settings
from app.db.enums import ReportMode, ReviewStatus
from app.db.session import ping_database, session_scope
from app.services.demo import seed_demo_data
from app.services.ingestion import IngestionService
from app.services.reporting import ReportingService
from app.services.review import ReviewService


def build_parser() -> argparse.ArgumentParser:
    """Build the command-line interface."""
    parser = argparse.ArgumentParser(description="Iceberg Discord trade bot")
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("bot", help="Run the live Discord listener.")

    backfill = subparsers.add_parser("backfill", help="Backfill one registered channel.")
    backfill.add_argument("--channel-id", type=int, required=True)
    backfill.add_argument("--limit", type=int, default=500)

    register_channel = subparsers.add_parser("register-channel", help="Register or update a tracked channel.")
    register_channel.add_argument("--guild-id", type=int, required=True)
    register_channel.add_argument("--guild-name", required=True)
    register_channel.add_argument("--channel-id", type=int, required=True)
    register_channel.add_argument("--channel-name", required=True)
    register_channel.add_argument("--analyst-name", required=True)
    register_channel.add_argument("--parser-profile", default="generic")

    report = subparsers.add_parser("report", help="Generate a monthly cached report.")
    report.add_argument("--year", type=int, required=True)
    report.add_argument("--month", type=int, required=True)
    report.add_argument("--mode", choices=[mode.value for mode in ReportMode], default=ReportMode.OFFICIAL.value)

    recompute = subparsers.add_parser("recompute", help="Recompute all trade outcomes.")
    recompute.add_argument("--mode", choices=[mode.value for mode in ReportMode], default=ReportMode.OFFICIAL.value)

    subparsers.add_parser("healthcheck", help="Check database connectivity.")

    review_list = subparsers.add_parser("review-list", help="List queued review items.")
    review_list.add_argument("--limit", type=int, default=25)

    review_resolve = subparsers.add_parser("review-resolve", help="Resolve a review item.")
    review_resolve.add_argument("--review-id", type=int, required=True)
    review_resolve.add_argument("--status", choices=[status.value for status in ReviewStatus], required=True)
    review_resolve.add_argument("--note", required=True)
    review_resolve.add_argument("--trade-signal-id")

    subparsers.add_parser("seed-demo", help="Seed a small local demo lifecycle.")
    return parser


def main(argv: list[str] | None = None) -> int:
    """Execute the requested CLI command."""
    args = build_parser().parse_args(argv)
    require_discord = args.command in {"bot", "backfill"}

    try:
        settings = load_settings(require_discord=require_discord)
    except SettingsError as exc:
        print(str(exc), file=sys.stderr)
        return 2

    configure_logging(settings.log_level)

    if args.command == "bot":
        bot = IcebergDiscordBot(settings)
        if settings.discord_token is None:
            raise SettingsError("DISCORD_TOKEN is required for bot mode.")
        bot.run(settings.discord_token, log_handler=None)
        return 0

    if args.command == "backfill":
        client = BackfillClient(settings, channel_id=args.channel_id, limit=args.limit)
        if settings.discord_token is None:
            raise SettingsError("DISCORD_TOKEN is required for backfill mode.")
        client.run(settings.discord_token, log_handler=None)
        return 0

    if args.command == "healthcheck":
        ping_database(settings)
        print("database=ok")
        return 0

    with session_scope(settings) as session:
        if args.command == "register-channel":
            ingestion_service = IngestionService(settings)
            channel = ingestion_service.register_channel(
                session,
                guild_id=args.guild_id,
                guild_name=args.guild_name,
                channel_id=args.channel_id,
                channel_name=args.channel_name,
                analyst_name=args.analyst_name,
                parser_profile=args.parser_profile,
            )
            print(f"registered_channel={channel.discord_channel_id} parser_profile={channel.parser_profile}")
            return 0

        if args.command == "recompute":
            reporting_service = ReportingService(settings)
            total = reporting_service.recompute_all(session, mode=ReportMode(args.mode))
            print(f"recomputed_signals={total} mode={args.mode}")
            return 0

        if args.command == "report":
            reporting_service = ReportingService(settings)
            reporting_service.recompute_all(session, mode=ReportMode(args.mode))
            report_rows = reporting_service.get_monthly_report(
                session,
                year=args.year,
                month=args.month,
                mode=ReportMode(args.mode),
            )
            for report_row in report_rows:
                print(
                    f"{report_row.scope_name}: W {report_row.wins} | L {report_row.losses} | "
                    f"BE {report_row.breakevens} | Open {report_row.open_trades} | "
                    f"Ambig {report_row.ambiguous} | Cancelled {report_row.cancelled} | "
                    f"Win Rate {report_row.win_rate_pct}%"
                )
            return 0

        if args.command == "review-list":
            review_service = ReviewService()
            review_rows = review_service.list_queue(session, limit=args.limit)
            for review_row in review_rows:
                print(f"{review_row.id}: raw_message_id={review_row.raw_message_id} reason={review_row.reason}")
            return 0

        if args.command == "review-resolve":
            review_service = ReviewService()
            item = review_service.resolve_item(
                session,
                review_id=args.review_id,
                status=ReviewStatus(args.status),
                note=args.note,
                trade_signal_id=args.trade_signal_id,
            )
            print(f"review_id={item.id} status={item.status}")
            return 0

        if args.command == "seed-demo":
            ingestion_service = IngestionService(settings)
            seed_demo_data(session, ingestion_service)
            print("seed_demo=ok")
            return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
