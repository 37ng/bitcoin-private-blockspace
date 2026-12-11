import json


def effective_rates(txs):
    """Per tx: in-block ancestors (itself included), their vsize, and the
    effective fee rate, the best ancestor-set rate of any tx that needs it."""
    rows = {r["tx_hash"]: r for r in map(_as_row, txs)}
    ancestors = {}
    for tx_hash in _parents_first(rows):
        found = {tx_hash}
        for parent in rows[tx_hash]["parent_hashes"]:
            if parent in rows:
                found |= ancestors[parent]
        ancestors[tx_hash] = found

    best = {}
    stats = {}
    for tx_hash, found in ancestors.items():
        fee = sum(rows[h]["fee"] for h in found)
        vsize = sum(rows[h]["virtual_size"] for h in found)
        stats[tx_hash] = (len(found), vsize)
        if not vsize:
            continue
        rate = fee / vsize
        for member in found:
            if rate > best.get(member, float("-inf")):
                best[member] = rate

    return [{"tx_hash": h,
             "effective_fee_rate": best.get(h),
             "ancestor_count": stats[h][0],
             "ancestor_vsize": stats[h][1]} for h in sorted(rows)]


def _parents_first(rows):
    children = {h: [] for h in rows}
    waiting = {}
    for h, row in rows.items():
        parents = {p for p in row["parent_hashes"] if p in rows}
        waiting[h] = len(parents)
        for p in parents:
            children[p].append(h)
    ready = sorted(h for h, n in waiting.items() if n == 0)
    while ready:
        h = ready.pop()
        yield h
        for child in children[h]:
            waiting[child] -= 1
            if waiting[child] == 0:
                ready.append(child)


def _as_row(tx):
    get = tx.get if hasattr(tx, "get") else lambda k, d=None: tx[k]
    parents = get("parent_hashes")
    if parents is None:
        parents = []
    elif isinstance(parents, str):
        parents = json.loads(parents) if parents.strip() else []
    return {
        "tx_hash": get("tx_hash"),
        "fee": int(get("fee") or 0),
        "virtual_size": int(get("virtual_size") or 0),
        "parent_hashes": list(parents),
    }
