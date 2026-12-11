import json


def effective_rates(txs):
    """Per tx: in-block ancestors (itself included), their vsize, and the
    effective fee rate, the best ancestor-set rate of any tx that needs it."""
    listed = [_as_row(t) for t in txs]
    rows = {r["tx_id"]: r for r in listed}
    if len(rows) != len(listed):
        raise ValueError("two txs in one block share a tx_id")
    ancestors = {}
    for tx_id in _parents_first(rows):
        found = {tx_id}
        for parent in rows[tx_id]["parent_ids"]:
            if parent in rows:
                found |= ancestors[parent]
        ancestors[tx_id] = found

    best = {}
    stats = {}
    for tx_id, found in ancestors.items():
        fee = sum(rows[h]["fee"] for h in found)
        vsize = sum(rows[h]["virtual_size"] for h in found)
        stats[tx_id] = (len(found), vsize)
        if not vsize:
            continue
        rate = fee / vsize
        for member in found:
            if rate > best.get(member, float("-inf")):
                best[member] = rate

    return [{"tx_id": h,
             "effective_fee_rate": best.get(h),
             "ancestor_count": stats[h][0],
             "ancestor_vsize": stats[h][1]} for h in sorted(rows)]


def _parents_first(rows):
    children = {h: [] for h in rows}
    waiting = {}
    for h, row in rows.items():
        parents = {p for p in row["parent_ids"] if p in rows}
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
    parents = get("parent_ids")
    if parents is None:
        parents = []
    elif isinstance(parents, str):
        parents = json.loads(parents) if parents.strip() else []
    return {
        "tx_id": get("tx_id"),
        "fee": int(get("fee") or 0),
        "virtual_size": int(get("virtual_size") or 0),
        "parent_ids": list(parents),
    }
