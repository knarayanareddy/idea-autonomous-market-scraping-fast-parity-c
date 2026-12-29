import tempfile
import unittest
from pathlib import Path
from unittest import mock
from unittest.mock import patch

import requests

from market_parity.apify_trigger import ApifyTriggerClient
from market_parity.crawler import CrawlerError, MarketplaceCrawler, stable_external_id
from market_parity.database import DuckDBMarketStore
from market_parity.models import ListingItem, MarketplaceSource, ParityDelta
from pydantic import ValidationError


class TestHardening(unittest.TestCase):
    def test_live_crawl_failure_raises_instead_of_returning_mock(self):
        crawler = MarketplaceCrawler()
        with patch.object(crawler.session, "get", side_effect=requests.ConnectionError("down")):
            with self.assertRaises(CrawlerError):
                crawler.fetch_listings("laptop", source=MarketplaceSource.EBAY)
            with self.assertRaises(CrawlerError):
                crawler.fetch_listings("laptop", source=MarketplaceSource.MARKTPLAATS)

    def test_stable_external_id_is_deterministic_hex(self):
        first = stable_external_id("https://example.test/item")
        second = stable_external_id("https://example.test/item")
        self.assertEqual(first, second)
        self.assertEqual(len(first), 16)
        int(first, 16)

    def test_apify_token_sent_in_header_not_url(self):
        item = ListingItem(
            external_id="1",
            marketplace=MarketplaceSource.MOCK,
            title="Thing",
            price=10.0,
            url="https://example.test/1",
        )
        delta = ParityDelta(
            query="thing",
            marketplace=MarketplaceSource.MOCK,
            total_scanned=1,
            new_listings=[item],
            should_trigger_deep_scrape=True,
        )
        client = ApifyTriggerClient(api_token="secret-token-value")
        response = mock.Mock()
        response.json.return_value = {"data": {"id": "run123"}}
        response.raise_for_status.return_value = None
        with patch("market_parity.apify_trigger.requests.post", return_value=response) as post:
            result = client.trigger_actor("actor/name", delta)
        self.assertEqual(result["status"], "triggered")
        url = post.call_args.args[0]
        self.assertNotIn("secret-token-value", url)
        self.assertEqual(post.call_args.kwargs["headers"]["Authorization"], "Bearer secret-token-value")

    def test_apify_error_is_redacted(self):
        item = ListingItem(
            external_id="1",
            marketplace=MarketplaceSource.MOCK,
            title="Thing",
            price=10.0,
            url="https://example.test/1",
        )
        delta = ParityDelta(
            query="thing",
            marketplace=MarketplaceSource.MOCK,
            total_scanned=1,
            new_listings=[item],
            should_trigger_deep_scrape=True,
        )
        client = ApifyTriggerClient(api_token="secret-token-value")
        with patch(
            "market_parity.apify_trigger.requests.post",
            side_effect=requests.ConnectionError("secret-token-value leaked"),
        ):
            result = client.trigger_actor("actor/name", delta)
        self.assertEqual(result["status"], "error")
        self.assertNotIn("secret-token-value", str(result))

    def test_custom_db_path_creates_parent_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "nested" / "store.duckdb"
            store = DuckDBMarketStore(db_path=db_path)
            store.close()
            self.assertTrue(db_path.exists())

    def test_negative_price_rejected(self):
        with self.assertRaises(ValidationError):
            ListingItem(
                external_id="1",
                marketplace=MarketplaceSource.MOCK,
                title="Bad",
                price=-1.0,
                url="https://example.test/1",
            )


if __name__ == "__main__":
    unittest.main()
