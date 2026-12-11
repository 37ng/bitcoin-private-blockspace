import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import run_ms


ONCHAIN = {"bar_blocks": 10, "bars": [
    {"first_block": b, "last_block": b + 9, "blocks": 10,
     "first_time": b * 600, "last_time": b * 600 + 5400,
     "subsidy_sats": 0, "fee_sats": 0, "pools": []}
    for b in (0, 10, 20, 30)]}


def test_aggregate_bar_sums_bid_boost_per_pool_and_user_payments():
    records = [
        {"status": "completed", "minedByPoolUniqueId": 44, "bidBoost": 25,
         "feeDelta": 2000},
        {"status": "completed_provisional", "minedByPoolUniqueId": 111,
         "bidBoost": 50},
        {"status": "completed", "minedByPoolUniqueId": 44, "bidBoost": 100},
        {"status": "completed", "minedByPoolUniqueId": 999, "bidBoost": 75,
         "feeDelta": 3000, "effectiveVsize": 1001},
        {"status": "failed", "minedByPoolUniqueId": 44, "bidBoost": 9},
    ]

    bar = run_ms.aggregate_bar(ONCHAIN["bars"][1], records,
                               {44: "AntPool", 111: "Foundry USA"})

    assert bar == {"first_block": 10, "last_block": 19, "blocks": 10,
                   "first_time": 6000, "last_time": 11400,
                   "pools": {"AntPool": 125, "Foundry USA": 50}, "sum": 175,
                   "bid": 5000, "paid": 5000 + 4 * 75_000 + 50_000}


def test_bar_records_fetches_once_and_keeps_the_bar_heights(tmp_path, monkeypatch):
    calls = []

    def fetch(start, end):
        calls.append((start, end))
        return [{"blockHeight": h} for h in (9, 10, 19, 20, None)]

    monkeypatch.setattr(run_ms, "fetch", fetch)
    bar = ONCHAIN["bars"][1]

    assert run_ms.bar_records(bar, tmp_path) == [{"blockHeight": 10},
                                                {"blockHeight": 19}]
    assert run_ms.bar_records(bar, tmp_path) == [{"blockHeight": 10},
                                                {"blockHeight": 19}]
    assert calls == [(6000 - run_ms.ADDED_BEFORE_BAR, 11401)]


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


def test_run_appends_only_the_missing_bars(tmp_path, monkeypatch):
    onchain_path = tmp_path / "onchain.json"
    onchain_path.write_text(json.dumps(ONCHAIN))
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    for first, boost in ((10, 5), (20, 7), (30, 9)):
        (data_dir / f"{first}.json").write_text(json.dumps([
            {"status": "completed", "blockHeight": first,
             "minedByPoolUniqueId": 44, "bidBoost": boost}]))
    monkeypatch.setattr(run_ms, "FIRST_BLOCK", 10)
    monkeypatch.setattr(run_ms, "fetch_pool_names", lambda: {44: "AntPool"})
    output_path = tmp_path / "by-height.json"
    output_path.write_text(json.dumps({"bars": [
        {"first_block": 10, "pools": {"AntPool": 1}, "sum": 1}]}))

    run_ms.run(data_dir, output_path, onchain_path)

    payload = json.loads(output_path.read_text())
    assert payload["bar_blocks"] == 10
    assert [bar["pools"] for bar in payload["bars"]] == [
        {"AntPool": 1}, {"AntPool": 7}, {"AntPool": 9}]
    assert output_path.read_text().endswith("\n")
