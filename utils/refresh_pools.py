import requests

SOURCE = "https://raw.githubusercontent.com/mempool/mining-pools/master/pools-v2.json"


def fetch():
    response = requests.get(SOURCE, timeout=30,
                            headers={"User-Agent": "private-blockspace-audit/1.0"})
    response.raise_for_status()
    return response.json()


def convert(payload):
    if isinstance(payload, dict):
        entries = [dict(entry, name=entry.get("name") or name)
                   for name, entry in payload.items()
                   if isinstance(entry, dict)]
    elif isinstance(payload, list):
        entries = [entry for entry in payload if isinstance(entry, dict)]
    else:
        return {}

    out = {}
    for entry in entries:
        name = entry.get("name")
        if not isinstance(name, str) or not name:
            continue
        tags = [t for t in entry.get("tags") or [] if isinstance(t, str) and t]
        addresses = [a for a in entry.get("addresses") or []
                     if isinstance(a, str) and a]
        if not (tags or addresses):
            continue
        row: dict = {"tags": tags, "addresses": addresses}
        pool_id = entry.get("id")
        if isinstance(pool_id, int) and not isinstance(pool_id, bool):
            row["id"] = pool_id
        out[name] = row
    return out
