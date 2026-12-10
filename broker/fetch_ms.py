# fetch accelerated txs from mempool.space(ms)

import time

import requests

API = "https://mempool.space/api/v1/services/accelerator/accelerations/history"
CALL_INTERVAL_SEC = 10
MAX_PAGE_LENGTH = 50
TIMEOUT = 30
HEADERS = {"User-Agent": "bitcoin-private-blockspace/1.0 (research)"}


def fetch(from_timestamp: int, to_timestamp: int) -> list[dict]:
	data = []
	page = 1
	while True:
		print(f"\rfetching page {page}", end="", flush=True)
		response = requests.get(
			API,
			params={
				"from": from_timestamp,
				"to": to_timestamp,
				"page": page,
				"pageLength": MAX_PAGE_LENGTH,
			},
			headers=HEADERS,
			timeout=TIMEOUT,
		)
		response.raise_for_status()
		time.sleep(CALL_INTERVAL_SEC)
		page_data = response.json()
		if not page_data:
			print()
			return data
		page += 1
		data.extend(page_data)
