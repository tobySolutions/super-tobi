import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import twitter_feed as feed


def page(**payload):
    return Mock(status_code=200, json=Mock(return_value=payload))


@patch.dict(os.environ, TWITTER_FEED_PROVIDER="blipbird", BLIPBIRD_API_KEY="sample")
@patch("time.sleep")
@patch.object(feed.requests, "get")
class FeedTest(unittest.TestCase):
    def test_full_feed_uses_one_page_per_source(self, get, sleep):
        tweet = {"id": "1", "author": {"userName": "example"}}
        get.side_effect = [
            page(tweets=[tweet]),
            page(data={"tweets": [dict(tweet, id="2")]}),
            page(tweets=[tweet] * 4, has_next_page=True, next_cursor="more"),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp, "content", "feed.json")
            with patch.object(feed, "TWITTER_CACHE", str(cache)), \
                    patch.object(feed, "INTEREST_TOPICS", ["AI"]):
                feed.pull_full_feed()
            result = json.loads(cache.read_text())
        self.assertEqual(result["mentions"][0]["author"], "example")
        self.assertEqual(result["own_tweets"][0]["id"], "2")
        self.assertEqual(len(result["topics"]), 3)
        self.assertEqual(get.call_count, 3)
        endpoints = ["user/mentions", "user/last_tweets", "tweet/advanced_search"]
        for call, endpoint in zip(get.call_args_list, endpoints):
            self.assertEqual(call.args[0], "https://api.blipbird.com/twitter/" + endpoint)
            self.assertEqual(call.kwargs["headers"], {"X-API-Key": "sample"})
            self.assertFalse(call.kwargs["allow_redirects"])
        self.assertEqual(get.call_args.kwargs["params"], {"query": "AI", "queryType": "Top"})

    def test_failed_pull_preserves_cache_and_empty_timeline_does_not_buy_search(self, get, sleep):
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp, "feed.json")
            cache.write_text("previous")
            get.side_effect = [page(tweets=[]), Mock(status_code=402), page(data={"tweets": []})]
            with patch.object(feed, "TWITTER_CACHE", str(cache)), self.assertRaisesRegex(RuntimeError, "402"):
                feed.pull_full_feed()
            self.assertEqual(cache.read_text(), "previous")
            self.assertEqual(feed.get_user_tweets(), [])
            self.assertEqual(get.call_count, 3)

    def test_credential_isolation(self, get, sleep):
        with patch.object(feed, "get_api_key", return_value="legacy") as read_key:
            with patch.dict(os.environ, BLIPBIRD_API_KEY=""), self.assertRaises(RuntimeError):
                feed.get_mentions()
            read_key.assert_not_called()
            get.assert_not_called()
            with patch.dict(os.environ, TWITTER_FEED_PROVIDER=""):
                get.return_value = page(tweets=[])
                feed.get_mentions()
            self.assertEqual(get.call_args.args[0], "https://api.twitterapi.io/twitter/user/mentions")
            self.assertEqual(get.call_args.kwargs["headers"], {"X-API-Key": "legacy"})
