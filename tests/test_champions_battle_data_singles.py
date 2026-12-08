import json
from datetime import date

import pytest
from click.testing import CliRunner

from src.main import cli
from src.name_resolver import get_resolver, resolve_item_id, resolve_pokemon_id
from src.scrapers.base import ParseError
from src.scrapers.champions_battle_data import ChampionsBattleDataSinglesScraper


def _build_index(seasons=None, generated_at="2026-12-08T08:01:26.782Z"):
    if seasons is None:
        seasons = [
            {
                "season": "M8",
                "dates": ["01_12_2026", "30_11_2026"],
                "formats": ["Doubles", "Singles"],
            },
            {
                "season": "M9",
                "dates": ["02_12_2026", "08_12_2026", "07_12_2026"],
                "formats": ["Doubles", "Singles"],
            },
        ]
    return json.dumps({"generatedAt": generated_at, "seasons": seasons})


def _valid_entry(position: int, abilities=None, items=None, moves=None, teammates=None):
    return {
        "position": position,
        "move": moves or [["Earthquake", 80.5, 1], ["Protect", 50.0, 2]],
        "held_item": items or [["Focus Sash", 40.0, 1]],
        "ability": abilities or [["Rough Skin", 99.0, 1]],
        "teammate": teammates or [["Primarina", 1]],
    }


def _build_snapshot(
    pokemon_map=None,
    season="M9",
    raw_date="08_12_2026",
    fmt="Singles",
):
    if pokemon_map is None:
        pokemon_map = {
            "Primarina": {
                "position": 1,
                "move": [["Moonblast", 99.3, 1], ["Sparkling Aria", 91.7, 2]],
                "held_item": [["Assault Vest", 59.5, 1], ["Sitrus Berry", 20.7, 2]],
                "ability": [["Liquid Voice", 88.2, 1], ["Torrent", 11.8, 2]],
                "teammate": [["Garchomp", 1], ["Primarina", 2], ["Greninja-Bond", 3]],
            },
            "Garchomp": _valid_entry(2),
            "Greninja-Bond": {
                "position": 23,
                "move": [["Dark Pulse", 90.0, 1]],
                "held_item": [["Greninjite", 72.5, 1], ["Focus Sash", 14.5, 2]],
                "ability": [["Battle Bond", 100.0, 1]],
                "teammate": [["Primarina", 1]],
            },
            "Greninja": {
                "position": 57,
                "move": [["Ice Beam", 70.0, 1]],
                "held_item": [["Focus Sash", 30.2, 1]],
                "ability": [["Protean", 85.4, 1], ["Torrent", 14.6, 2]],
                "teammate": [["Garchomp", 1]],
            },
            "Squawkabilly-Yellow": {
                "position": 90,
                "move": [["Brave Bird", 80.0, 1]],
                "held_item": [["Choice Scarf", 52.8, 1]],
                "ability": [["Intimidate", 92.4, 1], ["Sheer Force", 2.5, 2]],
                "teammate": [["Garchomp", 1]],
            },
            "Gourgeist-Super": {
                "position": 95,
                "move": [["Leech Seed", 70.0, 1]],
                "held_item": [["Leftovers", 60.0, 1]],
                "ability": [["Frisk", 90.0, 1]],
                "teammate": [["Primarina", 1]],
            },
            "Gourgeist": {
                "position": 105,
                "move": [["Will-O-Wisp", 65.0, 1]],
                "held_item": [["Sitrus Berry", 50.0, 1]],
                "ability": [["Pickup", 80.0, 1]],
                "teammate": [["Primarina", 1]],
            },
        }
        resolver = get_resolver()
        next_pos = 106
        for name, dex_id in resolver._mappings["pokemon"].items():
            if len(pokemon_map) >= 105:
                break
            if dex_id > 1000 or name in {
                "primarina",
                "garchomp",
                "greninja",
                "squawkabilly",
                "gourgeist",
            }:
                continue
            abilities = resolver.get_pokemon_ability_ids(dex_id)
            if not abilities:
                continue
            ability_id = next(iter(abilities))
            ability_name = next(
                (k for k, v in resolver._mappings["abilities"].items() if v == ability_id),
                None,
            )
            if not ability_name:
                continue
            pokemon_map[name.title()] = _valid_entry(
                next_pos, abilities=[[ability_name, 100.0, 1]]
            )
            next_pos += 1

    return json.dumps(
        {
            "season": season,
            "date": raw_date,
            "format": fmt,
            "generatedAt": "2026-12-08T08:01:26.782Z",
            "pokemon": pokemon_map,
        }
    )


def test_resolver_aliases_for_champions_battle_data():
    assert resolve_pokemon_id("Greninja-Bond") == 658
    assert resolve_pokemon_id("Squawkabilly-Yellow") == 931
    assert resolve_item_id("Greninjite") == 2577


@pytest.mark.asyncio
async def test_selects_newest_date_and_parses_mobile_shapes(monkeypatch):
    scraper = ChampionsBattleDataSinglesScraper(request_delay_ms=0)
    index_json = _build_index()
    snapshot_json = _build_snapshot()
    fetched_urls = []

    async def fake_fetch(url: str, retry_count: int = 0):
        fetched_urls.append(url)
        if url.endswith("/data/meta/index.json"):
            return index_json
        if url.endswith("/data/meta/M9/08_12_2026/Singles.json"):
            return snapshot_json
        raise AssertionError(f"Unexpected URL: {url}")

    monkeypatch.setattr(scraper, "_fetch", fake_fetch)

    result = await scraper.scrape(limit=10, include_details=True)
    assert fetched_urls == [
        "https://championsbattledata.com/data/meta/index.json",
        "https://championsbattledata.com/data/meta/M9/08_12_2026/Singles.json",
    ]

    season = scraper.season_info_to_model(await scraper.scrape_season())
    assert season is not None
    assert season.id == "champions-singles-regmd"
    assert season.name == "Battle Stadium Singles Regulation Set M-D"
    assert season.format_code == "championssingles"
    assert season.data_date == "2026-12"
    assert season.start_date == date(2026, 12, 2)

    by_name = {entry.name: entry for entry in result}
    assert result[0].name == "Primarina"
    assert result[0].rank == 1
    assert result[0].usage_rate == 0.0
    assert result[0].top_moves[0].usage == pytest.approx(0.993)
    assert [(t.id, t.usage) for t in result[0].top_teammates] == [
        (445, 0.0),
        (658, 0.0),
    ]

    greninja = by_name["Greninja"]
    assert greninja.dex_id == 658
    assert greninja.rank == 23
    assert greninja.top_items[0].id == 2577
    assert greninja.top_items[0].usage == pytest.approx(0.725)
    assert [a.id for a in greninja.top_abilities] == [210]

    squawk = by_name["Squawkabilly-Yellow"]
    assert squawk.dex_id == 931
    assert squawk.rank == 90

    gourgeist = by_name["Gourgeist"]
    assert gourgeist.dex_id == 711
    assert gourgeist.rank == 95


@pytest.mark.asyncio
async def test_future_season_code_falls_back_cleanly(monkeypatch):
    scraper = ChampionsBattleDataSinglesScraper(request_delay_ms=0)
    index_json = _build_index(
        seasons=[
            {
                "season": "M10",
                "dates": ["06_01_2027"],
                "formats": ["Doubles", "Singles"],
            }
        ]
    )

    async def fake_fetch(url: str, retry_count: int = 0):
        return index_json

    monkeypatch.setattr(scraper, "_fetch", fake_fetch)
    season = scraper.season_info_to_model(await scraper.scrape_season())
    assert season is not None
    assert season.id == "champions-singles-m10"
    assert season.name == "Battle Stadium Singles Season M10"
    assert season.data_date == "2027-01"


@pytest.mark.asyncio
async def test_rejects_mismatched_snapshot_format(monkeypatch):
    scraper = ChampionsBattleDataSinglesScraper(request_delay_ms=0)

    async def fake_fetch(url: str, retry_count: int = 0):
        if url.endswith("/index.json"):
            return _build_index()
        return _build_snapshot(fmt="Doubles")

    monkeypatch.setattr(scraper, "_fetch", fake_fetch)
    with pytest.raises(ParseError, match="Unexpected Champions Battle Data format"):
        await scraper.scrape(limit=10)


@pytest.mark.asyncio
async def test_rejects_unresolved_top_100_pokemon(monkeypatch):
    scraper = ChampionsBattleDataSinglesScraper(request_delay_ms=0)
    snap = json.loads(_build_snapshot())
    snap["pokemon"]["Definitely-Not-A-Pokemon"] = _valid_entry(15)

    async def fake_fetch(url: str, retry_count: int = 0):
        if url.endswith("/index.json"):
            return _build_index()
        return json.dumps(snap)

    monkeypatch.setattr(scraper, "_fetch", fake_fetch)
    with pytest.raises(ParseError, match="unresolved high-impact"):
        await scraper.scrape(limit=10)


@pytest.mark.asyncio
async def test_rejects_illegal_ability(monkeypatch):
    scraper = ChampionsBattleDataSinglesScraper(request_delay_ms=0)
    snap = json.loads(_build_snapshot())
    snap["pokemon"]["Garchomp"]["ability"] = [["Intimidate", 100.0, 1]]

    async def fake_fetch(url: str, retry_count: int = 0):
        if url.endswith("/index.json"):
            return _build_index()
        return json.dumps(snap)

    monkeypatch.setattr(scraper, "_fetch", fake_fetch)
    with pytest.raises(ParseError, match="detail validation failed"):
        await scraper.scrape(limit=10)


def test_cli_source_guards():
    runner = CliRunner()
    res_singles = runner.invoke(
        cli, ["scrape", "--format", "singles", "--source", "pikalytics"]
    )
    assert res_singles.exit_code != 0
    assert "Singles requires --source in:" in res_singles.output

    res_doubles = runner.invoke(
        cli, ["scrape", "--format", "doubles", "--source", "championsbattledata"]
    )
    assert res_doubles.exit_code != 0
    assert "singles-only" in res_doubles.output
