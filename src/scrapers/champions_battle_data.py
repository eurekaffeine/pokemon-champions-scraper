"""Pokémon Champions Battle Data scraper for daily in-game Singles rankings.

Reads the daily ranked Singles snapshot from https://championsbattledata.com/.
Battle data provided by Pokémon Champions Battle Data.

Pokémon Champions exposes popularity as an ordinal rank rather than a usage
percentage, so public ``usage_rate`` remains 0.0 (and teammate ``usage`` remains
0.0 in source rank order) for mobile-schema compatibility.
"""

from __future__ import annotations

import json
import logging
import time
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Optional
from urllib.parse import quote

from src.models.schema import (
    AbilityUsage,
    ItemUsage,
    MoveUsage,
    PokemonUsage,
    Season,
    TeammateUsage,
)
from src.name_resolver import (
    resolve_ability_id,
    resolve_item_id,
    resolve_move_id,
    resolve_pokemon_ability_ids,
    resolve_pokemon_id,
)
from src.scrapers.base import BaseScraper, ParseError

logger = logging.getLogger(__name__)

SINGLES_FORMAT_CODE = "championssingles"
_PUBLIC_LIST_LIMIT = 10
_MIN_RANKED_POKEMON = 100
_SEASON_REGULATIONS: dict[str, tuple[str, str]] = {
    "M9": ("champions-singles-regmd", "Battle Stadium Singles Regulation Set M-D"),
    "M8": ("champions-singles-regmc", "Battle Stadium Singles Regulation Set M-C"),
    "M7": ("champions-singles-regmc", "Battle Stadium Singles Regulation Set M-C"),
    "M6": ("champions-singles-regmc", "Battle Stadium Singles Regulation Set M-C"),
}


@dataclass(frozen=True)
class ChampionsBattleDataSeasonInfo:
    season_code: str
    raw_date: str
    snapshot_date: date
    start_date: date
    data_date: str
    generated_at: Optional[str] = None
    format_code: str = SINGLES_FORMAT_CODE


def _form_slug(name: str) -> Optional[str]:
    if "-" not in name:
        return None
    return name.partition("-")[2].strip().lower() or None


def _parse_snapshot_date(raw_date: str) -> Optional[date]:
    try:
        return datetime.strptime(raw_date.strip(), "%d_%m_%Y").date()
    except (AttributeError, ValueError):
        return None


def _parse_percent(value: Any) -> float:
    try:
        numeric = float(str(value).replace("%", "").strip())
    except (TypeError, ValueError):
        return 0.0
    return min(1.0, max(0.0, numeric / 100.0))


class ChampionsBattleDataSinglesScraper(BaseScraper):
    """Scrape daily in-game Singles battle data from championsbattledata.com."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._index_data: Optional[dict[str, Any]] = None
        self._season_info: Optional[ChampionsBattleDataSeasonInfo] = None
        self._snapshot_data: Optional[dict[str, Any]] = None
        self._details_by_name: dict[str, PokemonUsage] = {}

    @property
    def name(self) -> str:
        return "Pokémon Champions Battle Data"

    @property
    def base_url(self) -> str:
        return "https://championsbattledata.com"

    def _index_url(self) -> str:
        return f"{self.base_url}/data/meta/index.json"

    def _snapshot_url(self, season_code: str, raw_date: str) -> str:
        safe_season = quote(season_code, safe="")
        safe_date = quote(raw_date, safe="")
        return f"{self.base_url}/data/meta/{safe_season}/{safe_date}/Singles.json"

    async def _load_index(self) -> dict[str, Any]:
        if self._index_data is None:
            raw = await self._fetch(self._index_url())
            try:
                parsed = json.loads(raw)
            except json.JSONDecodeError as exc:
                raise ParseError(
                    f"Champions Battle Data index was not valid JSON: {exc}"
                ) from exc
            if not isinstance(parsed, dict):
                raise ParseError("Champions Battle Data index must be a JSON object")
            self._index_data = parsed
        return self._index_data

    @staticmethod
    def _select_latest_singles_season(
        index_data: dict[str, Any],
    ) -> ChampionsBattleDataSeasonInfo:
        seasons = index_data.get("seasons")
        if not isinstance(seasons, list) or not seasons:
            raise ParseError("Champions Battle Data index omitted seasons list")

        best_candidate: Optional[tuple[date, int, ChampionsBattleDataSeasonInfo]] = None
        for position, entry in enumerate(seasons):
            if not isinstance(entry, dict):
                continue
            formats = entry.get("formats") or []
            if "Singles" not in formats:
                continue
            season_code = str(entry.get("season", "")).strip()
            if not season_code:
                continue
            raw_dates = entry.get("dates") or []
            parsed_dates = [
                (parsed, raw)
                for raw in raw_dates
                if isinstance(raw, str) and (parsed := _parse_snapshot_date(raw)) is not None
            ]
            if not parsed_dates:
                continue
            latest_date, latest_raw = max(parsed_dates, key=lambda item: item[0])
            earliest_date = min(parsed_dates, key=lambda item: item[0])[0]
            info = ChampionsBattleDataSeasonInfo(
                season_code=season_code,
                raw_date=latest_raw,
                snapshot_date=latest_date,
                start_date=earliest_date,
                data_date=latest_date.strftime("%Y-%m"),
                generated_at=(
                    str(index_data["generatedAt"])
                    if index_data.get("generatedAt")
                    else None
                ),
            )
            candidate_key = (latest_date, -position)
            if best_candidate is None or candidate_key > (best_candidate[0], best_candidate[1]):
                best_candidate = (latest_date, -position, info)

        if best_candidate is None:
            raise ParseError(
                "Champions Battle Data index contained no valid Singles snapshot dates"
            )
        return best_candidate[2]

    async def scrape_season(self) -> ChampionsBattleDataSeasonInfo:
        if self._season_info is None:
            index_data = await self._load_index()
            self._season_info = self._select_latest_singles_season(index_data)
        return self._season_info

    def season_info_to_model(
        self, info: Optional[ChampionsBattleDataSeasonInfo]
    ) -> Optional[Season]:
        if info is None:
            return None
        season_id, season_name = _SEASON_REGULATIONS.get(
            info.season_code.upper(),
            (
                f"champions-singles-{info.season_code.lower()}",
                f"Battle Stadium Singles Season {info.season_code}",
            ),
        )
        return Season(
            id=season_id,
            name=season_name,
            format_code=info.format_code,
            data_date=info.data_date,
            start_date=info.start_date,
            end_date=None,
        )

    async def _load_snapshot(self) -> dict[str, Any]:
        if self._snapshot_data is None:
            season = await self.scrape_season()
            url = self._snapshot_url(season.season_code, season.raw_date)
            logger.info(
                "Fetching Champions Battle Data Singles snapshot %s/%s from %s",
                season.season_code,
                season.raw_date,
                url,
            )
            raw = await self._fetch(url)
            try:
                parsed = json.loads(raw)
            except json.JSONDecodeError as exc:
                raise ParseError(
                    f"Champions Battle Data Singles snapshot was not valid JSON: {exc}"
                ) from exc
            if not isinstance(parsed, dict):
                raise ParseError("Champions Battle Data snapshot must be a JSON object")
            if parsed.get("format") != "Singles":
                raise ParseError(
                    f"Unexpected Champions Battle Data format: {parsed.get('format')!r}"
                )
            if parsed.get("season") != season.season_code or parsed.get("date") != season.raw_date:
                raise ParseError(
                    "Champions Battle Data snapshot metadata mismatch: "
                    f"expected {season.season_code}/{season.raw_date}, "
                    f"got {parsed.get('season')}/{parsed.get('date')}"
                )
            pokemon_map = parsed.get("pokemon")
            if not isinstance(pokemon_map, dict) or len(pokemon_map) < _MIN_RANKED_POKEMON:
                count = len(pokemon_map) if isinstance(pokemon_map, dict) else 0
                raise ParseError(
                    f"Champions Battle Data Singles list was unexpectedly short ({count} rows)"
                )
            self._snapshot_data = parsed
        return self._snapshot_data

    @staticmethod
    def _canonical_name(names: list[str]) -> str:
        return min(names, key=lambda name: ("-" in name, len(name), name))

    @staticmethod
    def _parse_ranked_usage(
        rows: Any, resolver, model_cls, limit: int = _PUBLIC_LIST_LIMIT
    ) -> list:
        if not isinstance(rows, list):
            return []
        ordered = sorted(
            (row for row in rows if isinstance(row, list) and len(row) >= 2),
            key=lambda row: (
                int(row[2]) if len(row) >= 3 and isinstance(row[2], (int, float)) else 9999,
                -_parse_percent(row[1]),
            ),
        )
        result = []
        seen: set[int] = set()
        for row in ordered:
            resolved_id = resolver(str(row[0]))
            usage = _parse_percent(row[1])
            if resolved_id > 0 and resolved_id not in seen and usage > 0:
                seen.add(resolved_id)
                result.append(model_cls(id=resolved_id, usage=usage))
        return result[:limit]

    @staticmethod
    def _parse_teammates(
        rows: Any, self_dex_id: int, limit: int = _PUBLIC_LIST_LIMIT
    ) -> list[TeammateUsage]:
        if not isinstance(rows, list):
            return []
        ordered = sorted(
            (row for row in rows if isinstance(row, list) and len(row) >= 1),
            key=lambda row: (
                int(row[1]) if len(row) >= 2 and isinstance(row[1], (int, float)) else 9999
            ),
        )
        result: list[TeammateUsage] = []
        seen: set[int] = set()
        for row in ordered:
            dex_id = resolve_pokemon_id(str(row[0]))
            if dex_id > 0 and dex_id != self_dex_id and dex_id not in seen:
                seen.add(dex_id)
                result.append(TeammateUsage(id=dex_id, usage=0.0))
        return result[:limit]

    def _build_detail(
        self, name: str, dex_id: int, rank: int, entry: dict[str, Any]
    ) -> PokemonUsage:
        abilities = self._parse_ranked_usage(
            entry.get("ability"), resolve_ability_id, AbilityUsage
        )
        allowed = resolve_pokemon_ability_ids(dex_id)
        if not allowed:
            raise ParseError(f"No ability allow-list for {name} (dex_id={dex_id})")
        invalid = [item.id for item in abilities if item.id not in allowed]
        if invalid:
            raise ParseError(
                f"Champions Battle Data exposed invalid abilities for {name}: {invalid}"
            )

        return PokemonUsage(
            rank=rank,
            dex_id=dex_id,
            name=name,
            form=_form_slug(name),
            usage_rate=0.0,
            top_moves=self._parse_ranked_usage(
                entry.get("move"), resolve_move_id, MoveUsage
            ),
            top_items=self._parse_ranked_usage(
                entry.get("held_item"), resolve_item_id, ItemUsage
            ),
            top_abilities=abilities,
            top_teammates=self._parse_teammates(entry.get("teammate"), dex_id),
        )

    async def scrape_rankings(self, limit: int = 400) -> list[PokemonUsage]:
        snapshot = await self._load_snapshot()
        pokemon_map = snapshot["pokemon"]

        grouped: dict[int, list[tuple[int, str, dict[str, Any]]]] = defaultdict(list)
        unresolved: list[tuple[int, str]] = []
        for raw_name, entry in pokemon_map.items():
            if not isinstance(entry, dict):
                raise ParseError(f"Malformed snapshot row for {raw_name!r}")
            position = entry.get("position")
            if type(position) is not int or position < 1:
                raise ParseError(
                    f"Invalid ranking position for {raw_name!r}: {position!r}"
                )
            dex_id = resolve_pokemon_id(raw_name)
            if dex_id <= 0:
                unresolved.append((position, raw_name))
            else:
                grouped[dex_id].append((position, raw_name, entry))

        if unresolved:
            logger.warning(
                "Skipping unresolved Champions Battle Data ranking rows: %s",
                unresolved,
            )
        if len(unresolved) > 5 or any(rank <= 100 for rank, _ in unresolved):
            raise ParseError(
                "Champions Battle Data has unresolved high-impact Pokemon names: "
                + ", ".join(f"#{rank} {name}" for rank, name in unresolved)
            )

        combined: list[tuple[int, str, int, dict[str, Any]]] = []
        for dex_id, rows in grouped.items():
            source_rank, _, source_entry = min(rows, key=lambda row: (row[0], row[1]))
            output_name = self._canonical_name([name for _, name, _ in rows])
            combined.append((source_rank, output_name, dex_id, source_entry))
        combined.sort(key=lambda item: (item[0], item[1]))

        self._details_by_name.clear()
        rankings: list[PokemonUsage] = []
        failures: list[str] = []
        for rank, output_name, dex_id, source_entry in combined[:limit]:
            rankings.append(
                PokemonUsage(
                    rank=rank,
                    dex_id=dex_id,
                    name=output_name,
                    form=_form_slug(output_name),
                    usage_rate=0.0,
                )
            )
            try:
                self._details_by_name[output_name] = self._build_detail(
                    output_name, dex_id, rank, source_entry
                )
            except Exception as exc:
                failures.append(f"{output_name}: {exc}")

        if failures:
            self._stats.pokemon_failed = len(failures)
            self._stats.errors.extend(failures)
            raise ParseError(
                f"Champions Battle Data detail validation failed for {len(failures)} Pokemon: "
                + "; ".join(failures[:10])
            )

        logger.info(
            "Scraped %d asset-safe Pokemon from %d Champions Battle Data Singles rows",
            len(rankings),
            sum(len(rows) for rows in grouped.values()),
        )
        return rankings

    async def scrape_pokemon_detail(self, name: str) -> Optional[PokemonUsage]:
        if not self._details_by_name:
            await self.scrape_rankings()
        return self._details_by_name.get(name)

    async def scrape(
        self, limit: int = 400, include_details: bool = True
    ) -> list[PokemonUsage]:
        started = time.time()
        self.reset_stats()
        self._index_data = None
        self._season_info = None
        self._snapshot_data = None
        self._details_by_name.clear()
        try:
            rankings = await self.scrape_rankings(limit=limit)
            self._stats.pokemon_scraped = len(rankings)
            if not include_details:
                return rankings

            enriched: list[PokemonUsage] = []
            for pokemon in rankings:
                detail = self._details_by_name.get(pokemon.name)
                if detail is None:
                    raise ParseError(
                        f"Champions Battle Data detail missing for {pokemon.name}"
                    )
                enriched.append(self._merge_pokemon_data(pokemon, detail))
            return enriched
        finally:
            self._stats.total_time_ms = (time.time() - started) * 1000
