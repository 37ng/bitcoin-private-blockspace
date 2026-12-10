import os
import sys
from unittest.mock import Mock, call, patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import fetch_ms


@patch("fetch_ms.requests.get")
@patch("fetch_ms.print")
@patch("fetch_ms.time.sleep")
def test_fetch_combines_pages_until_empty_response(mock_sleep, mock_print, mock_get):
	responses = [Mock(), Mock(), Mock()]
	responses[0].json.return_value = [{"txid": "first"}]
	responses[1].json.return_value = [{"txid": "second"}]
	responses[2].json.return_value = []
	mock_get.side_effect = responses

	assert fetch_ms.fetch(100, 200) == [{"txid": "first"}, {"txid": "second"}]
	params = [c.kwargs["params"] for c in mock_get.call_args_list]
	assert [p["page"] for p in params] == [1, 2, 3]
	assert {(p["from"], p["to"]) for p in params} == {(100, 200)}
	assert mock_sleep.call_args_list == [call(fetch_ms.CALL_INTERVAL_SEC)] * 3
