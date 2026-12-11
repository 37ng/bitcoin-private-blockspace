import os
import string
import sys
import time

import config

_client = None


def client():
    global _client
    if _client is None:
        from google.cloud import bigquery
        _client = bigquery.Client(project=config.PROJECT,
                                  location=config.LOCATION)
    return _client


def sql_vars(extra=None):
    return {**config.template_vars(), **(extra or {})}


def render(path, extra=None):
    with open(path) as fh:
        text = fh.read()
    try:
        return string.Template(text).substitute(sql_vars(extra))
    except KeyError as exc:
        raise KeyError(f"{os.path.basename(path)}: no value for {exc}") from exc


def human_bytes(n):
    if n is None:
        return "unknown"
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:.1f} {unit}" if unit != "B" else f"{int(n)} B"
        n /= 1024.0


def usd(n_bytes):
    if not n_bytes:
        return 0.0
    return n_bytes / (1024 ** 4) * config.USD_PER_TIB


def dry_run(sql):
    from google.cloud import bigquery
    job = client().query(
        sql,
        job_config=bigquery.QueryJobConfig(dry_run=True, use_query_cache=False),
    )
    return job.total_bytes_processed


def month_usage():
    """Bytes billed to this user's queries since the start of the month."""
    return list(client().query(f"""
      SELECT COALESCE(SUM(total_bytes_billed), 0)
      FROM `region-{config.LOCATION.lower()}`.INFORMATION_SCHEMA.JOBS_BY_USER
      WHERE creation_time >= TIMESTAMP_TRUNC(CURRENT_TIMESTAMP(), MONTH)
        AND job_type = 'QUERY'
    """).result())[0][0]


def within_free_tier(sql, label):
    scanned = dry_run(sql) or 0
    used = int(month_usage())
    if used + scanned > config.MONTH_LIMIT_BYTES:
        sys.exit(f"{label}: {human_bytes(scanned)} on top of {human_bytes(used)} "
                 f"used this month passes the monthly limit; stopped")
    return scanned


def run(sql, label="query", verbose=True):
    within_free_tier(sql, label)
    started = time.time()
    job = client().query(sql)
    result = job.result()
    scanned = job.total_bytes_processed or 0
    if verbose:
        print(f"    {label}: scanned {human_bytes(scanned)} "
              f"(${usd(scanned):.2f}) in {time.time() - started:.1f}s")
    return job, result


def stream(sql, label="query"):
    within_free_tier(sql, label)
    for frame in client().query(sql).result().to_dataframe_iterable():
        frame = frame.astype(object).where(frame.notna(), None)
        yield from frame.to_dict("records")


def ensure_dataset():
    from google.cloud import bigquery
    from google.cloud.exceptions import NotFound
    ref = config.dst()
    try:
        client().get_dataset(ref)
    except NotFound:
        ds = bigquery.Dataset(ref)
        ds.location = config.LOCATION
        client().create_dataset(ds)
        print(f"created dataset {ref} in {config.LOCATION}")


def confirm(prompt):
    if not sys.stdin.isatty():
        return False
    return input(f"{prompt} [y/N] ").strip().lower() in ("y", "yes")
