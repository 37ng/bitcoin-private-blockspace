import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import main
import run_ms


ONCHAIN = {"bar_blocks": 10, "bars": [
    {"first_block": b, "last_block": b + 9, "blocks": 10,
     "first_time": b * 600, "last_time": b * 600 + 5400,
     "subsidy_sats": 0, "fee_sats": 0, "pools": []}
    for b in (0, 10, 20, 30)]}


def test_read_completed_keeps_mined_completed_records(tmp_path):
    (tmp_path / "2023-12.json").write_text("")
    (tmp_path / "2024-01.json").write_text(json.dumps([
        {"status": "completed", "blockHeight": 5, "bidBoost": 1},
        {"status": "completed_provisional", "blockHeight": 6, "bidBoost": 2},
        {"status": "failed", "blockHeight": 7, "bidBoost": 3},
        {"status": "completed", "blockHeight": None, "bidBoost": 4},
    ]))

    assert [r["bidBoost"] for r in run_ms.read_completed(tmp_path)] == [1, 2]


def test_aggregate_pool_fees_sums_bid_boost_into_covered_bars():
    records = [
        {"blockHeight": 8, "minedByPoolUniqueId": 44, "bidBoost": 1000},
        {"blockHeight": 12, "minedByPoolUniqueId": 44, "bidBoost": 25,
         "feeDelta": 2000},
        {"blockHeight": 15, "minedByPoolUniqueId": 111, "bidBoost": 50},
        {"blockHeight": 19, "minedByPoolUniqueId": 44, "bidBoost": 100},
        {"blockHeight": 21, "minedByPoolUniqueId": 999, "bidBoost": 75},
        {"blockHeight": 22, "minedByPoolUniqueId": 44, "bidBoost": 0},
        {"blockHeight": 31, "minedByPoolUniqueId": 44, "bidBoost": 9},
    ]

    bars = run_ms.aggregate_pool_fees(
        records, ONCHAIN, {44: "AntPool", 111: "Foundry USA"})

    assert bars == [
        {"first_block": 10, "last_block": 19, "blocks": 10,
         "first_time": 6000, "last_time": 11400,
         "pools": {"AntPool": 125, "Foundry USA": 50}, "sum": 175},
        {"first_block": 20, "last_block": 29, "blocks": 10,
         "first_time": 12000, "last_time": 17400,
         "pools": {"AntPool": 0}, "sum": 0},
    ]


def test_fetch_pool_names_uses_pool_url(monkeypatch):
    class Response:
        def raise_for_status(self):
            pass

        def json(self):
            return [{"id": 111, "name": "Foundry USA"}]

    def get(url, headers, timeout):
        assert url == run_ms.POOL_URL
        assert headers == run_ms.HEADERS
        assert timeout == run_ms.TIMEOUT
        return Response()

    monkeypatch.setattr(run_ms.requests, "get", get)
    assert run_ms.fetch_pool_names() == {111: "Foundry USA"}


def test_main_parses_run_ms_arguments():
    calls = []
    module = SimpleNamespace(DATA_DIR=Path("default"),
                             OUTPUT_PATH=Path("bars.json"),
                             run=lambda *args: calls.append(args))

    main.run_ms(module, ["--data-dir", "custom", "--out", "by-height.json"])

    assert calls == [(Path("custom"), Path("by-height.json"))]


def test_run_writes_bar_json(tmp_path, monkeypatch):
    onchain_path = tmp_path / "onchain.json"
    onchain_path.write_text(json.dumps(ONCHAIN))
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    (data_dir / "2024-01.json").write_text(json.dumps([
        {"status": "completed", "blockHeight": 0, "minedByPoolUniqueId": 44,
         "bidBoost": 5},
        {"status": "completed", "blockHeight": 19, "minedByPoolUniqueId": 44,
         "bidBoost": 7},
    ]))
    monkeypatch.setattr(run_ms, "fetch_pool_names", lambda: {44: "AntPool"})
    output_path = tmp_path / "by-height.json"

    run_ms.run(data_dir, output_path, onchain_path)

    payload = json.loads(output_path.read_text())
    assert payload["bar_blocks"] == 10
    assert [bar["pools"] for bar in payload["bars"]] == [
        {"AntPool": 5}, {"AntPool": 7}]
    assert output_path.read_text().endswith("\n")
