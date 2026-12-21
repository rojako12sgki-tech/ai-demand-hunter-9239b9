import gc
import tempfile
import unittest
from pathlib import Path
from hunter_v2.collector import parse_feed
from hunter_v2.analysis import examine
from hunter_v2.economics import evaluate, score
from hunter_v2.critic import review
from hunter_v2.storage import init, record, rows, decide, update_source, list_sources
from hunter_v2.network import related_pairs

class CoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.db = Path(self.tmp.name) / "test.sqlite"
        init(self.db)
    def tearDown(self):
        gc.collect()
        self.tmp.cleanup()
    def example(self):
        return {"uid":"demo-1", "source":"fixture", "title":"Python Excel task",
                "body":"Budget: $100.00; worldwide", "url":"https://example.org/job"}
    def test_rss(self):
        xml = b'<rss><channel><item><title>Python task</title><description>Budget: $100</description><link>https://example.org/job</link><guid>demo-1</guid></item></channel></rss>'
        self.assertEqual(len(parse_feed(xml, "fixture")), 1)
    def test_analysis_and_critic(self):
        item = self.example()
        a = examine(item)
        ec = evaluate(a["potential_usd"], 40, 10, 0.5)
        self.assertEqual(ec["net_profit_usd"], 50.0)
        self.assertEqual(ec["expected_profit_usd"], 25.0)
        cr = review(item, a, ec)
        self.assertEqual(cr["verdict"], "needs_review")
        self.assertGreater(score(25, cr["confidence"]), 0.0)
    def test_geography(self):
        x = self.example(); x["body"] = "US only Budget: $100"
        self.assertEqual(examine(x)["eligibility"], "excluded")
    def test_no_budget_guess(self):
        x = self.example(); x["body"] = "Salary $120k yearly"
        self.assertIsNone(examine(x)["potential_usd"])
    def test_storage_and_sources(self):
        update_source("WWR", True, 10, None, self.db)
        self.assertEqual(list_sources(self.db)[0]["ok_runs"], 1)
        x = self.example()
        self.assertTrue(record(x, examine(x), self.db))
        self.assertFalse(record(x, examine(x), self.db))
        self.assertTrue(decide("demo-1", "approved_for_review", self.db))
        self.assertFalse(decide("demo-1", "approved_for_review", self.db))
        self.assertEqual(rows(self.db)[0]["decision"], "approved_for_review")
    def test_network(self):
        a = self.example(); b = dict(a, uid="demo-2", title="Python integration")
        self.assertGreaterEqual(len(related_pairs([a, b])), 1)

if __name__ == "__main__":
    unittest.main()