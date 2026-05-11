from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any

from fp.canonical.schemas import CanonicalMatch
from fp.canonical.team_identity import (
    TeamIdentityResolution,
    country_from_competition_id,
    known_team_alias_resolutions,
    resolve_team_identity,
)
from fp.config import Settings, load_settings
from fp.storage.artifacts import json_default


def sqlite_path_from_url(database_url: str) -> Path:
    prefix = "sqlite:///"
    if not database_url.startswith(prefix):
        raise ValueError("Only sqlite:/// DATABASE_URL values are supported by the local store")
    return Path(database_url[len(prefix) :])


class SQLiteStore:
    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or load_settings()
        self.path = sqlite_path_from_url(self.settings.database_url)

    def connect(self) -> sqlite3.Connection:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self.path)
        connection.row_factory = sqlite3.Row
        return connection

    def init_schema(self) -> None:
        with self.connect() as connection:
            connection.executescript(
                """
                create table if not exists matches (
                  canonical_match_id text primary key,
                  competition_id text not null,
                  season_id text not null,
                  kickoff_utc text not null,
                  home_team_id text not null,
                  away_team_id text not null,
                  home_team_name text not null,
                  away_team_name text not null,
                  home_goals integer,
                  away_goals integer,
                  status text not null,
                  source_system text not null,
                  source_match_id text not null,
                  stats_json text not null,
                  odds_json text not null
                );

                create table if not exists predictions (
                  canonical_match_id text primary key,
                  payload_json text not null,
                  created_at text default current_timestamp
                );

                create table if not exists reviews (
                  canonical_match_id text primary key,
                  payload_json text not null,
                  created_at text default current_timestamp
                );

                create table if not exists raw_snapshots (
                  snapshot_id text primary key,
                  provider text not null,
                  raw_path text not null,
                  payload_json text not null,
                  created_at text default current_timestamp
                );

                create table if not exists teams (
                  canonical_team_id text primary key,
                  display_name text not null,
                  country_code text,
                  verified integer not null default 0,
                  created_at text default current_timestamp
                );

                create table if not exists team_aliases (
                  provider text not null,
                  provider_team_id text not null,
                  provider_team_name text not null,
                  normalized_name text not null,
                  canonical_team_id text not null,
                  confidence real not null,
                  source text not null,
                  verified integer not null default 0,
                  created_at text default current_timestamp,
                  primary key (provider, provider_team_id)
                );

                create table if not exists paper_bets (
                  bet_id text primary key,
                  canonical_match_id text not null,
                  selection_key text not null,
                  decimal_odds real not null,
                  stake_amount real not null,
                  model_probability real not null,
                  recommendation_flag text not null,
                  status text not null,
                  profit_loss real not null default 0,
                  payload_json text not null,
                  created_at text default current_timestamp,
                  settled_at text
                );

                create table if not exists odds_snapshots (
                  odds_snapshot_id text primary key,
                  provider text not null,
                  source_event_id text not null,
                  sport_key text not null,
                  commence_time text not null,
                  home_team text not null,
                  away_team text not null,
                  market_key text not null,
                  selection_key text not null,
                  decimal_odds real not null,
                  clean_probability real not null,
                  overround real not null,
                  bookmaker_count integer not null,
                  best_bookmaker text,
                  raw_snapshot_path text,
                  observed_at text not null,
                  payload_json text not null,
                  created_at text default current_timestamp
                );
                """
            )

    def upsert_match(self, match: CanonicalMatch) -> None:
        self.init_schema()
        with self.connect() as connection:
            home_identity = resolve_team_identity(
                match.home_team_name,
                country_from_competition_id(match.competition_id),
                provider=match.source_system,
            )
            away_identity = resolve_team_identity(
                match.away_team_name,
                country_from_competition_id(match.competition_id),
                provider=match.source_system,
            )
            self._upsert_team_identity(connection, home_identity)
            self._upsert_team_identity(connection, away_identity)
            connection.execute(
                """
                delete from matches
                where source_system = ?
                  and source_match_id = ?
                  and canonical_match_id <> ?
                """,
                (match.source_system, match.source_match_id, match.canonical_match_id),
            )
            connection.execute(
                """
                insert into matches (
                  canonical_match_id, competition_id, season_id, kickoff_utc,
                  home_team_id, away_team_id, home_team_name, away_team_name,
                  home_goals, away_goals, status, source_system, source_match_id,
                  stats_json, odds_json
                ) values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                on conflict(canonical_match_id) do update set
                  competition_id=excluded.competition_id,
                  season_id=excluded.season_id,
                  kickoff_utc=excluded.kickoff_utc,
                  home_team_id=excluded.home_team_id,
                  away_team_id=excluded.away_team_id,
                  home_team_name=excluded.home_team_name,
                  away_team_name=excluded.away_team_name,
                  home_goals=excluded.home_goals,
                  away_goals=excluded.away_goals,
                  status=excluded.status,
                  source_system=excluded.source_system,
                  source_match_id=excluded.source_match_id,
                  stats_json=excluded.stats_json,
                  odds_json=excluded.odds_json
                """,
                (
                    match.canonical_match_id,
                    match.competition_id,
                    match.season_id,
                    match.kickoff_utc.isoformat(),
                    home_identity.canonical_team_id,
                    away_identity.canonical_team_id,
                    match.home_team_name,
                    match.away_team_name,
                    match.home_goals,
                    match.away_goals,
                    match.status,
                    match.source_system,
                    match.source_match_id,
                    json.dumps(match.stats, sort_keys=True, default=json_default),
                    json.dumps(match.odds, sort_keys=True, default=json_default),
                ),
            )

    def upsert_matches(self, matches: list[CanonicalMatch]) -> None:
        for match in matches:
            self.upsert_match(match)

    def list_matches(self, status: str | None = None) -> list[dict[str, Any]]:
        self.init_schema()
        query = "select * from matches"
        params: tuple[Any, ...] = ()
        if status is not None:
            query += " where status = ?"
            params = (status,)
        query += " order by kickoff_utc"
        with self.connect() as connection:
            return [dict(row) for row in connection.execute(query, params).fetchall()]

    def get_match(self, canonical_match_id: str) -> CanonicalMatch | None:
        self.init_schema()
        with self.connect() as connection:
            row = connection.execute(
                "select * from matches where canonical_match_id = ?",
                (canonical_match_id,),
            ).fetchone()
        if row is None:
            return None
        return self._row_to_match(dict(row))

    def list_teams(self, search: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        self.init_schema()
        query = """
            select team_id, team_name, competition_id, count(*) as match_count
            from (
              select home_team_id as team_id, home_team_name as team_name, competition_id from matches
              union all
              select away_team_id as team_id, away_team_name as team_name, competition_id from matches
            )
            group by team_id, team_name, competition_id
            order by match_count desc, team_name
        """
        with self.connect() as connection:
            raw_rows = [dict(row) for row in connection.execute(query).fetchall()]
        grouped: dict[str, dict[str, Any]] = {}
        for row in raw_rows:
            identity = resolve_team_identity(
                str(row["team_name"]),
                country_from_competition_id(str(row["competition_id"])),
                provider="stored-match",
            )
            item = grouped.setdefault(
                identity.canonical_team_id,
                {
                    "team_id": identity.canonical_team_id,
                    "team_name": identity.display_name,
                    "match_count": 0,
                    "aliases": set(),
                    "raw_team_ids": set(),
                    "verified_identity": identity.verified,
                },
            )
            item["match_count"] = int(item["match_count"]) + int(row["match_count"])
            item["aliases"].add(str(row["team_name"]))
            item["raw_team_ids"].add(str(row["team_id"]))
            item["verified_identity"] = bool(item["verified_identity"] or identity.verified)

        rows = []
        search_identity_id = None
        search_key = None
        if search:
            search_identity_id = resolve_team_identity(search, provider="search").canonical_team_id
            search_key = str(search).lower()
        for item in grouped.values():
            aliases = sorted(item.pop("aliases"))
            raw_team_ids = sorted(item.pop("raw_team_ids"))
            item["aliases"] = aliases
            item["raw_team_ids"] = raw_team_ids
            if search:
                haystack = " ".join([str(item["team_id"]), str(item["team_name"]), *aliases]).lower()
                if str(item["team_id"]) != search_identity_id and search_key not in haystack:
                    continue
            rows.append(item)
        rows.sort(key=lambda row: (-int(row["match_count"]), str(row["team_name"])))
        return rows[: int(limit)]

    def training_rows(self, limit: int | None = None) -> list[dict[str, Any]]:
        self.init_schema()
        query = """
            select
              kickoff_utc,
              competition_id,
              season_id,
              home_team_id,
              away_team_id,
              home_team_name as home_team,
              away_team_name as away_team,
              home_goals,
              away_goals,
              stats_json,
              odds_json
            from matches
            where status = 'FINISHED'
              and home_goals is not null
              and away_goals is not null
            order by kickoff_utc
        """
        params: tuple[Any, ...] = ()
        if limit is not None:
            query += " limit ?"
            params = (int(limit),)
        with self.connect() as connection:
            rows = [dict(row) for row in connection.execute(query, params).fetchall()]
        for row in rows:
            country = country_from_competition_id(str(row.get("competition_id")))
            row["home_team_id"] = resolve_team_identity(
                str(row.get("home_team") or row.get("home_team_id")),
                country,
                provider="training-row",
            ).canonical_team_id
            row["away_team_id"] = resolve_team_identity(
                str(row.get("away_team") or row.get("away_team_id")),
                country,
                provider="training-row",
            ).canonical_team_id
            stats = json.loads(str(row.pop("stats_json") or "{}"))
            odds = json.loads(str(row.pop("odds_json") or "{}"))
            if isinstance(odds, dict):
                for key, output_key in (
                    ("home", "odds_home"),
                    ("draw", "odds_draw"),
                    ("away", "odds_away"),
                ):
                    if key in odds:
                        row[output_key] = odds[key]
            for key in (
                "home_shots",
                "away_shots",
                "home_corners",
                "away_corners",
                "home_xg",
                "away_xg",
                "home_set_piece_goals",
                "away_set_piece_goals",
            ):
                if key in stats:
                    row[key] = stats[key]
        return rows

    def seed_team_aliases(self) -> int:
        self.init_schema()
        resolutions = known_team_alias_resolutions()
        with self.connect() as connection:
            for resolution in resolutions:
                self._upsert_team_identity(connection, resolution)
        return len(resolutions)

    def team_identity_report(self, limit: int = 100) -> dict[str, Any]:
        self.seed_team_aliases()
        teams = self.list_teams(limit=10000)
        coverage_rows = self._stat_coverage_by_team()
        coverage_by_id = {row["team_id"]: row for row in coverage_rows}
        enriched = []
        duplicate_alias_groups = []
        for team in teams:
            coverage = coverage_by_id.get(
                str(team["team_id"]),
                {"finished_matches": 0, "shot_sample_matches": 0, "corner_sample_matches": 0},
            )
            row = team | {
                "finished_matches": int(coverage["finished_matches"]),
                "shot_sample_matches": int(coverage["shot_sample_matches"]),
                "corner_sample_matches": int(coverage["corner_sample_matches"]),
            }
            if len(row["raw_team_ids"]) > 1 or len(row["aliases"]) > 1:
                duplicate_alias_groups.append(row)
            enriched.append(row)
        with self.connect() as connection:
            alias_count = int(connection.execute("select count(*) from team_aliases").fetchone()[0])
            verified_alias_count = int(
                connection.execute("select count(*) from team_aliases where verified = 1").fetchone()[0]
            )
        return {
            "canonical_team_count": len(teams),
            "alias_count": alias_count,
            "verified_alias_count": verified_alias_count,
            "teams": enriched[: int(limit)],
            "duplicate_alias_groups": duplicate_alias_groups[: int(limit)],
        }

    def league_summaries(self) -> list[dict[str, Any]]:
        self.init_schema()
        query = """
            select
              competition_id,
              count(*) as match_count,
              avg(home_goals + away_goals) as avg_total_goals,
              avg(case when home_goals = away_goals then 1.0 else 0.0 end) as draw_rate,
              avg(case when home_goals > 0 and away_goals > 0 then 1.0 else 0.0 end) as btts_rate,
              avg(case when home_goals + away_goals > 2.5 then 1.0 else 0.0 end) as over_2_5_rate,
              avg(home_goals) as avg_home_goals,
              avg(away_goals) as avg_away_goals
            from matches
            where status = 'FINISHED'
              and home_goals is not null
              and away_goals is not null
            group by competition_id
            order by match_count desc, competition_id
        """
        with self.connect() as connection:
            return [dict(row) for row in connection.execute(query).fetchall()]

    def data_quality_summary(self) -> dict[str, Any]:
        self.init_schema()
        with self.connect() as connection:
            status_rows = [
                dict(row)
                for row in connection.execute(
                    "select status, count(*) as count from matches group by status order by status"
                ).fetchall()
            ]
            source_rows = [
                dict(row)
                for row in connection.execute(
                    "select source_system, count(*) as count from matches group by source_system order by count desc"
                ).fetchall()
            ]
            missing_odds = int(
                connection.execute(
                    "select count(*) from matches where odds_json = '{}' or odds_json = 'null'"
                ).fetchone()[0]
            )
            missing_finished_stats = int(
                connection.execute(
                    """
                    select count(*) from matches
                    where status = 'FINISHED'
                      and (stats_json = '{}' or stats_json = 'null')
                    """
                ).fetchone()[0]
            )
            duplicate_source_rows = [
                dict(row)
                for row in connection.execute(
                    """
                    select source_system, source_match_id, count(*) as count
                    from matches
                    group by source_system, source_match_id
                    having count(*) > 1
                    """
                ).fetchall()
            ]
            total_matches = int(connection.execute("select count(*) from matches").fetchone()[0])
            finished_matches = int(
                connection.execute("select count(*) from matches where status = 'FINISHED'").fetchone()[0]
            )
        return {
            "total_matches": total_matches,
            "finished_matches": finished_matches,
            "status_counts": status_rows,
            "source_counts": source_rows,
            "missing_odds": missing_odds,
            "missing_finished_stats": missing_finished_stats,
            "duplicate_source_matches": duplicate_source_rows,
        }

    def upsert_payload(self, table: str, canonical_match_id: str, payload: dict[str, Any]) -> None:
        if table not in {"predictions", "reviews"}:
            raise ValueError("table must be predictions or reviews")
        self.init_schema()
        with self.connect() as connection:
            connection.execute(
                f"""
                insert into {table} (canonical_match_id, payload_json)
                values (?, ?)
                on conflict(canonical_match_id) do update set
                  payload_json=excluded.payload_json,
                  created_at=current_timestamp
                """,
                (canonical_match_id, json.dumps(payload, sort_keys=True, default=json_default)),
            )

    def get_payload(self, table: str, canonical_match_id: str) -> dict[str, Any] | None:
        if table not in {"predictions", "reviews"}:
            raise ValueError("table must be predictions or reviews")
        self.init_schema()
        with self.connect() as connection:
            row = connection.execute(
                f"select payload_json from {table} where canonical_match_id = ?",
                (canonical_match_id,),
            ).fetchone()
        if row is None:
            return None
        return json.loads(str(row["payload_json"]))

    def list_payloads(self, table: str, limit: int = 50) -> list[dict[str, Any]]:
        if table not in {"predictions", "reviews"}:
            raise ValueError("table must be predictions or reviews")
        self.init_schema()
        query = f"""
            select canonical_match_id, payload_json, created_at
            from {table}
            order by created_at desc
            limit ?
        """
        rows: list[dict[str, Any]] = []
        with self.connect() as connection:
            for row in connection.execute(query, (int(limit),)).fetchall():
                payload = json.loads(str(row["payload_json"]))
                payload["_stored"] = {
                    "canonical_match_id": row["canonical_match_id"],
                    "created_at": row["created_at"],
                }
                rows.append(payload)
        return rows

    def upsert_raw_snapshot(self, snapshot_id: str, provider: str, raw_path: str, payload: dict[str, Any]) -> None:
        self.init_schema()
        with self.connect() as connection:
            connection.execute(
                """
                insert into raw_snapshots (snapshot_id, provider, raw_path, payload_json)
                values (?, ?, ?, ?)
                on conflict(snapshot_id) do update set
                  provider=excluded.provider,
                  raw_path=excluded.raw_path,
                  payload_json=excluded.payload_json,
                  created_at=current_timestamp
                """,
                (snapshot_id, provider, raw_path, json.dumps(payload, sort_keys=True, default=json_default)),
            )

    def upsert_paper_bet(self, bet: dict[str, Any]) -> None:
        self.init_schema()
        with self.connect() as connection:
            connection.execute(
                """
                insert into paper_bets (
                  bet_id, canonical_match_id, selection_key, decimal_odds,
                  stake_amount, model_probability, recommendation_flag, status,
                  profit_loss, payload_json, settled_at
                ) values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                on conflict(bet_id) do update set
                  canonical_match_id=excluded.canonical_match_id,
                  selection_key=excluded.selection_key,
                  decimal_odds=excluded.decimal_odds,
                  stake_amount=excluded.stake_amount,
                  model_probability=excluded.model_probability,
                  recommendation_flag=excluded.recommendation_flag,
                  status=excluded.status,
                  profit_loss=excluded.profit_loss,
                  payload_json=excluded.payload_json,
                  settled_at=excluded.settled_at
                """,
                (
                    bet["bet_id"],
                    bet["canonical_match_id"],
                    bet["selection_key"],
                    float(bet["decimal_odds"]),
                    float(bet["stake_amount"]),
                    float(bet["model_probability"]),
                    bet["recommendation_flag"],
                    bet["status"],
                    float(bet.get("profit_loss", 0.0)),
                    json.dumps(bet, sort_keys=True, default=json_default),
                    bet.get("settled_at"),
                ),
            )

    def list_paper_bets(self, status: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
        self.init_schema()
        query = "select * from paper_bets"
        params: list[Any] = []
        if status is not None:
            query += " where status = ?"
            params.append(status)
        query += " order by created_at desc limit ?"
        params.append(int(limit))
        rows = []
        with self.connect() as connection:
            for row in connection.execute(query, tuple(params)).fetchall():
                payload = json.loads(str(row["payload_json"]))
                payload["_stored"] = {"created_at": row["created_at"], "settled_at": row["settled_at"]}
                rows.append(payload)
        return rows

    def upsert_odds_events(self, provider: str, observed_at: str, events: list[Any]) -> int:
        self.init_schema()
        inserted = 0
        with self.connect() as connection:
            for event in events:
                event_payload = event if isinstance(event, dict) else event.__dict__
                for selection_key, decimal_odds in event_payload["best_decimal_odds"].items():
                    odds_snapshot_id = (
                        f"{provider}:{event_payload['source_event_id']}:{selection_key}:{observed_at}"
                    )
                    payload = {
                        "provider": provider,
                        "observed_at": observed_at,
                        "source_event_id": event_payload["source_event_id"],
                        "sport_key": event_payload["sport_key"],
                        "commence_time": event_payload["commence_time"],
                        "home_team": event_payload["home_team"],
                        "away_team": event_payload["away_team"],
                        "market_key": "h2h",
                        "selection_key": selection_key,
                        "decimal_odds": float(decimal_odds),
                        "clean_probability": float(event_payload["clean_probabilities"][selection_key]),
                        "overround": float(event_payload["overround"]),
                        "bookmaker_count": int(event_payload["bookmaker_count"]),
                        "best_bookmaker": event_payload.get("best_bookmakers", {}).get(selection_key),
                        "raw_snapshot_path": event_payload.get("raw_snapshot_path"),
                    }
                    connection.execute(
                        """
                        insert into odds_snapshots (
                          odds_snapshot_id, provider, source_event_id, sport_key, commence_time,
                          home_team, away_team, market_key, selection_key, decimal_odds,
                          clean_probability, overround, bookmaker_count, best_bookmaker,
                          raw_snapshot_path, observed_at, payload_json
                        ) values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        on conflict(odds_snapshot_id) do update set
                          decimal_odds=excluded.decimal_odds,
                          clean_probability=excluded.clean_probability,
                          overround=excluded.overround,
                          bookmaker_count=excluded.bookmaker_count,
                          best_bookmaker=excluded.best_bookmaker,
                          raw_snapshot_path=excluded.raw_snapshot_path,
                          payload_json=excluded.payload_json,
                          created_at=current_timestamp
                        """,
                        (
                            odds_snapshot_id,
                            payload["provider"],
                            payload["source_event_id"],
                            payload["sport_key"],
                            payload["commence_time"],
                            payload["home_team"],
                            payload["away_team"],
                            payload["market_key"],
                            payload["selection_key"],
                            payload["decimal_odds"],
                            payload["clean_probability"],
                            payload["overround"],
                            payload["bookmaker_count"],
                            payload["best_bookmaker"],
                            payload["raw_snapshot_path"],
                            payload["observed_at"],
                            json.dumps(payload, sort_keys=True, default=json_default),
                        ),
                    )
                    inserted += 1
        return inserted

    def list_odds_snapshots(self, limit: int = 100) -> list[dict[str, Any]]:
        self.init_schema()
        with self.connect() as connection:
            return [
                dict(row)
                for row in connection.execute(
                    """
                    select *
                    from odds_snapshots
                    order by observed_at desc, source_event_id, selection_key
                    limit ?
                    """,
                    (int(limit),),
                ).fetchall()
            ]

    def paper_bet_summary(self) -> dict[str, Any]:
        self.init_schema()
        with self.connect() as connection:
            status_rows = [
                dict(row)
                for row in connection.execute(
                    "select status, count(*) as count from paper_bets group by status order by status"
                ).fetchall()
            ]
            totals = connection.execute(
                """
                select
                  count(*) as bet_count,
                  coalesce(sum(stake_amount), 0) as total_staked,
                  coalesce(sum(profit_loss), 0) as profit_loss
                from paper_bets
                """
            ).fetchone()
        total_staked = float(totals["total_staked"])
        profit_loss = float(totals["profit_loss"])
        return {
            "bet_count": int(totals["bet_count"]),
            "total_staked": total_staked,
            "profit_loss": profit_loss,
            "roi": 0.0 if total_staked <= 0 else profit_loss / total_staked,
            "status_counts": status_rows,
        }

    def paper_bet_summary_since(self, since_iso: str) -> dict[str, Any]:
        self.init_schema()
        with self.connect() as connection:
            status_rows = [
                dict(row)
                for row in connection.execute(
                    """
                    select status, count(*) as count
                    from paper_bets
                    where created_at >= ? or settled_at >= ?
                    group by status
                    order by status
                    """,
                    (since_iso, since_iso),
                ).fetchall()
            ]
            totals = connection.execute(
                """
                select
                  count(*) as bet_count,
                  coalesce(sum(stake_amount), 0) as total_staked,
                  coalesce(sum(profit_loss), 0) as profit_loss
                from paper_bets
                where created_at >= ? or settled_at >= ?
                """,
                (since_iso, since_iso),
            ).fetchone()
        total_staked = float(totals["total_staked"])
        profit_loss = float(totals["profit_loss"])
        return {
            "since": since_iso,
            "bet_count": int(totals["bet_count"]),
            "total_staked": total_staked,
            "profit_loss": profit_loss,
            "roi": 0.0 if total_staked <= 0 else profit_loss / total_staked,
            "status_counts": status_rows,
        }

    def counts(self) -> dict[str, int]:
        self.init_schema()
        with self.connect() as connection:
            return {
                table: int(connection.execute(f"select count(*) from {table}").fetchone()[0])
                for table in (
                    "matches",
                    "predictions",
                    "reviews",
                    "raw_snapshots",
                    "teams",
                    "team_aliases",
                    "paper_bets",
                    "odds_snapshots",
                )
            }

    @staticmethod
    def _row_to_match(row: dict[str, Any]) -> CanonicalMatch:
        country = country_from_competition_id(str(row["competition_id"]))
        home_identity = resolve_team_identity(str(row["home_team_name"]), country, provider=str(row["source_system"]))
        away_identity = resolve_team_identity(str(row["away_team_name"]), country, provider=str(row["source_system"]))
        return CanonicalMatch(
            canonical_match_id=str(row["canonical_match_id"]),
            competition_id=str(row["competition_id"]),
            season_id=str(row["season_id"]),
            kickoff_utc=datetime.fromisoformat(str(row["kickoff_utc"])),
            home_team_id=home_identity.canonical_team_id,
            away_team_id=away_identity.canonical_team_id,
            home_team_name=str(row["home_team_name"]),
            away_team_name=str(row["away_team_name"]),
            home_goals=row["home_goals"],
            away_goals=row["away_goals"],
            status=row["status"],
            source_system=str(row["source_system"]),
            source_match_id=str(row["source_match_id"]),
            stats=json.loads(str(row["stats_json"])),
            odds=json.loads(str(row["odds_json"])),
        )

    @staticmethod
    def _upsert_team_identity(connection: sqlite3.Connection, identity: TeamIdentityResolution) -> None:
        connection.execute(
            """
            insert into teams (canonical_team_id, display_name, country_code, verified)
            values (?, ?, ?, ?)
            on conflict(canonical_team_id) do update set
              display_name=excluded.display_name,
              country_code=excluded.country_code,
              verified=max(teams.verified, excluded.verified)
            """,
            (
                identity.canonical_team_id,
                identity.display_name,
                identity.country_code,
                1 if identity.verified else 0,
            ),
        )
        connection.execute(
            """
            insert into team_aliases (
              provider, provider_team_id, provider_team_name, normalized_name,
              canonical_team_id, confidence, source, verified
            ) values (?, ?, ?, ?, ?, ?, ?, ?)
            on conflict(provider, provider_team_id) do update set
              provider_team_name=excluded.provider_team_name,
              normalized_name=excluded.normalized_name,
              canonical_team_id=excluded.canonical_team_id,
              confidence=excluded.confidence,
              source=excluded.source,
              verified=max(team_aliases.verified, excluded.verified)
            """,
            (
                identity.provider,
                identity.provider_team_id,
                identity.provider_team_name,
                identity.normalized_name,
                identity.canonical_team_id,
                identity.confidence,
                identity.source,
                1 if identity.verified else 0,
            ),
        )

    def _stat_coverage_by_team(self) -> list[dict[str, Any]]:
        rows = self.training_rows()
        coverage: dict[str, dict[str, int]] = {}
        for row in rows:
            for side in ("home", "away"):
                team_id = str(row[f"{side}_team_id"])
                item = coverage.setdefault(
                    team_id,
                    {"team_id": team_id, "finished_matches": 0, "shot_sample_matches": 0, "corner_sample_matches": 0},
                )
                item["finished_matches"] += 1
                if row.get(f"{side}_shots") is not None:
                    item["shot_sample_matches"] += 1
                if row.get(f"{side}_corners") is not None:
                    item["corner_sample_matches"] += 1
        return list(coverage.values())
