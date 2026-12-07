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
                        "name": "립스틱 틴트 체험단 5명 모집",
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
        self.assertEqual(items[1]["excluded_reason"], "립스틱")
        self.assertEqual(items[0]["ratio"], 10.0)
        self.assertEqual(items[0]["suggested_size"], "L / XL / 100 / 105")

    def test_size_rules(self):
        import sizes

        cfg = m.load_config()
        rules = cfg.get("size_rules")
        self.assertTrue(rules)  # config.json 에 사이즈 규칙이 있어야 함

        men = sizes.suggest("남성 오버핏 맨투맨", "무신사 스탠다드", rules)
        self.assertEqual((men["target"], men["size"]), ("men", "L / XL / 100 / 105"))
        men_shoes = sizes.suggest("남성 스니커즈", "아키클래식", rules)
        self.assertEqual(men_shoes["size"], "270 / 275")
        men_bottom = sizes.suggest("남성 와이드 데님 팬츠", "디키즈", rules)
        self.assertEqual(men_bottom["size"], "32 / 33 / 34")

        women = sizes.suggest("우먼즈 크롭 니트", "효지", rules)
        self.assertEqual((women["target"], women["size"]), ("women", "M / FREE"))
        women_shoes = sizes.suggest("여성 스트랩 부츠", "무신사 스탠다드", rules)
        self.assertEqual(women_shoes["size"], "230")

        kids = sizes.suggest("아동운동화 [블랙]", "지프 슈즈", rules)
        self.assertEqual(kids["target"], "kids")
        self.assertIn("4세", kids["size"])
        kids_top = sizes.suggest("키즈 기모 맨투맨", "피아네르 키즈", rules)
        self.assertEqual(kids_top["size"], "100(4세) / 120(8세)")

        false_friend = sizes.suggest("디키즈 카고 팬츠", "", rules)
        self.assertNotEqual(false_friend["target"], "kids")

        unknown = sizes.suggest("코지 플리스 집업 니트", "더니트컴퍼니", rules)
        self.assertTrue(unknown["assumed"])
        self.assertEqual(unknown["target"], "men")

    def test_web_ui_html_present(self):
        self.assertIn("무신사 체험단 조종판", web_ui.HTML_PAGE)
        self.assertIn("/api/inspect", web_ui.HTML_PAGE)


if __name__ == "__main__":
    unittest.main()
