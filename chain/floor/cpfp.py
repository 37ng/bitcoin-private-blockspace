import json
from collections import defaultdict


def effective_rates(txs):
    """Return ancestor totals and the best descendant package rate per transaction."""
    amounts = {}
    inputs = {}
    for tx in txs:
        get = getattr(tx, "get", tx.__getitem__)
        h = get("tx_hash")
        amounts[h] = int(get("fee") or 0), int(get("virtual_size") or 0)
        inputs[h] = get("parent_hashes")
    parents = {h: _parents(hashes, amounts) for h, hashes in inputs.items()}
    totals = {}
    best = {}
    for h in _parents_first(parents):
        fee, vsize = amounts[h]
        count = 1
        if len(parents[h]) == 1:
            parent_fee, parent_size, parent_count = totals[parents[h][0]]
            fee += parent_fee
            vsize += parent_size
            count += parent_count
        elif parents[h]:
            for ancestor in _unique_ancestors(h, parents):
                ancestor_fee, ancestor_size = amounts[ancestor]
                fee += ancestor_fee
                vsize += ancestor_size
                count += 1
        totals[h] = fee, vsize, count
        if vsize:
            best[h] = fee / vsize

    # Children pass their best descendant rate to each parent before that parent runs.
    for h in reversed(totals):
        if h in best:
            rate = best[h]
            for parent in parents[h]:
                if parent not in best or best[parent] < rate:
                    best[parent] = rate

    return [{"tx_hash": h,
             "effective_fee_rate": best.get(h),
             "ancestor_count": totals[h][2],
             "ancestor_vsize": totals[h][1]} for h in sorted(amounts)]


def _parents(hashes, amounts):
    if isinstance(hashes, str):
        hashes = json.loads(hashes) if hashes.strip() else []
    if hashes is None:
        return ()
    return tuple(dict.fromkeys(p for p in hashes if p in amounts))


def _parents_first(parents):
    children = defaultdict(list)
    waiting = {}
    ready = []
    for h, inputs in parents.items():
        if not inputs:
            ready.append(h)
        else:
            waiting[h] = len(inputs)
            for parent in inputs:
                children[parent].append(h)
    while ready:
        h = ready.pop()
        yield h
        for child in children.get(h, ()):
            waiting[child] -= 1
            if waiting[child] == 0:
                ready.append(child)
    if any(waiting.values()):
        raise ValueError("cycle in transaction dependencies")


def _unique_ancestors(h, parents):
    seen = set()
    pending = list(parents[h])
    while pending:
        ancestor = pending.pop()
        if ancestor not in seen:
            seen.add(ancestor)
            pending.extend(parents[ancestor])
    return seen
