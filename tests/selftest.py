import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import main as m  # noqa: E402
import web_ui  # noqa: E402


class Selftest(unittest.TestCase):
    def test_config_loads(self):
        cfg = m.load_config()
        self.assertIn("preferred_sizes", cfg)
        self.assertIn("deny_keywords", cfg)

    def test_fetch_events_filtering(self):
        fake_page = {
            "data": {
                "hasNext": False,
                "content": [
                    {
                        "id": 1001,
                        "state": "OPEN",
                        "name": "남성 울 니트 체험단 5명 모집",
                        "brand": {"name": "무신사 스탠다드"},
                        "startDate": "2026-12-01",
                        "endDate": "2026-12-07",
                        "recruitmentCount": 5,
                        "applicantsCount": 50,
                        "mainImage": "https://example.com/a.jpg",
                    },
                    {
                        "id": 1002,
                        "state": "OPEN",
                        "name": "우먼즈 크롭 니트 체험단 5명 모집",
                        "brand": {"name": "효지"},
                        "startDate": "2026-12-01",
                        "endDate": "2026-12-07",
                        "recruitmentCount": 5,
                        "applicantsCount": 100,
                        "mainImage": "https://example.com/b.jpg",
                    },
                ],
            }
        }
        with patch.object(m, "_fetch_json_direct", return_value=fake_page):
            items = m.fetch_preuser_events(max_pages=1, use_browser_fallback=False)
        self.assertEqual(len(items), 2)
        self.assertIsNone(items[0]["excluded_reason"])
        self.assertEqual(items[1]["excluded_reason"], "우먼즈")
        self.assertEqual(items[0]["ratio"], 10.0)

    def test_web_ui_html_present(self):
        self.assertIn("무신사 체험단 조종판", web_ui.HTML_PAGE)
        self.assertIn("/api/inspect", web_ui.HTML_PAGE)


if __name__ == "__main__":
    unittest.main()
