import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import inspect_parser  # noqa: E402
import main as m  # noqa: E402
import web_ui  # noqa: E402


EVENT_DETAIL = {
    "data": {
        "eventId": 51108,
        "name": "놈브레 플레어 스웻 팬츠 체험단 5명 모집",
        "state": "OPEN",
        "registrationPolicy": {"minimumMemberLevel": 2},
        "products": [
            {
                "productId": 79160,
                "uniqueId": "4604792",
                "optionItems": [
                    {
                        "no": 27678820,
                        "managedCode": "A. 멜란지그레이^S",
                        "optionValues": [
                            {"name": "A. 멜란지그레이", "code": "A. 멜란지그레이", "optionName": "컬러"},
                            {"name": "S", "code": "S", "optionName": "사이즈"},
                        ],
                        "outOfStock": False,
                    },
                    {
                        "no": 27678822,
                        "managedCode": "A. 멜란지그레이^L",
                        "optionValues": [
                            {"name": "A. 멜란지그레이", "code": "A. 멜란지그레이", "optionName": "컬러"},
                            {"name": "L", "code": "L", "optionName": "사이즈"},
                        ],
                        "outOfStock": False,
                    },
                    {
                        "no": 27678823,
                        "managedCode": "A. 멜란지그레이^XL",
                        "optionValues": [
                            {"name": "A. 멜란지그레이", "code": "A. 멜란지그레이", "optionName": "컬러"},
                            {"name": "XL", "code": "XL", "optionName": "사이즈"},
                        ],
                        "outOfStock": True,
                    },
                    {
                        "no": 27700001,
                        "managedCode": "아동^100",
                        "optionValues": [
                            {"name": "아동", "code": "아동", "optionName": "컬러"},
                            {"name": "100", "code": "100", "optionName": "사이즈"},
                        ],
                        "outOfStock": False,
                    },
                ],
            }
        ],
    }
}


def _write_dump(directory: Path) -> Path:
    payload = {
        "captured_at": "2026-12-08T10:00:00",
        "network_logs": [
            {"ts": "t", "method": "GET", "url": "https://www.musinsa.com/preuser/events/51108"},
            {
                "ts": "t",
                "method": "POST",
                "url": "https://www.musinsa.com/preuser/events/51108/apply",
                "headers": {
                    "Content-Type": "application/json",
                    "Cookie": "ms_login=SECRETCOOKIEVALUE",
                    "Origin": "https://www.musinsa.com",
                },
                "post_data": json.dumps(
                    {"eventId": 51108, "productId": 79160, "optionItemNo": 27678822},
                    ensure_ascii=False,
                ),
            },
            {
                "ts": "t",
                "method": "POST",
                "url": "https://analytics.google.com/collect",
                "post_data": "v=1&tid=G-XXXX",
            },
            {
                "ts": "t",
                "type": "response",
                "status": 200,
                "url": "https://www.musinsa.com/preuser/events/51108/apply",
                "body": '{"data":{"result":"OK"}}',
            },
        ],
        "dom_snapshots": [
            {
                "url": "https://www.musinsa.com/preuser/events/51108",
                "elements": [
                    {"tag": "button", "text": "신청하기"},
                    {"tag": "select", "text": "사이즈 선택"},
                ],
            }
        ],
    }
    path = directory / "inspect_20261208_100000.json"
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return path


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

    # ------------------------------------------------------------------
    # inspect_parser (dumps 분석)
    # ------------------------------------------------------------------
    def test_inspect_parser_ranks_apply_request_first(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = _write_dump(Path(tmp))
            candidates, warnings = inspect_parser.collect_candidates([path])
            self.assertEqual(warnings, [])
            self.assertTrue(candidates)
            top = candidates[0]
            self.assertTrue(top["url"].endswith("/preuser/events/51108/apply"))
            self.assertEqual(top["status"], 200)
            self.assertIn("optionItemNo", json.dumps(top["fields"], ensure_ascii=False))
            # 분석 모니터링 요청은 감점되어 뒤로 밀린다
            self.assertIn("analytics", candidates[-1]["url"])
            self.assertLess(candidates[-1]["score"], top["score"])

            markdown = inspect_parser.render_markdown(candidates, [path], warnings, top=2)
            self.assertIn("유력 후보 Top", markdown)
            self.assertIn("preuser/events/51108/apply", markdown)
            self.assertIn("Content-Type", markdown)
            self.assertIn("DOM 힌트", markdown)
            self.assertIn("신청하기", markdown)
            # 민감한 값은 마스킹되어 표에 남지 않는다
            self.assertNotIn("SECRETCOOKIEVALUE", markdown)
            self.assertIn("***", markdown)

    def test_inspect_parser_reads_har_and_form_body(self):
        har = {
            "log": {
                "entries": [
                    {
                        "request": {
                            "method": "POST",
                            "url": "https://www.musinsa.com/preuser/events/50377/entry",
                            "headers": [{"name": "Content-Type", "value": "application/x-www-form-urlencoded"}],
                            "postData": {"mimeType": "application/x-www-form-urlencoded", "text": "eventId=50377&optionItemNo=33490569"},
                        },
                        "response": {"status": 201, "content": {"text": "{\"ok\":true}"}},
                    }
                ]
            }
        }
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "har.json"
            path.write_text(json.dumps(har), encoding="utf-8")
            candidates, _ = inspect_parser.collect_candidates([path])
        self.assertEqual(len(candidates), 1)
        self.assertEqual(candidates[0]["status"], 201)
        self.assertEqual(candidates[0]["fields"]["optionItemNo"], "33490569")
        self.assertIn("optionItemNo", json.dumps(candidates[0]["fields"]))

    def test_inspect_parser_without_files_returns_error(self):
        with tempfile.TemporaryDirectory() as tmp, redirect_stderr(io.StringIO()) as err:
            self.assertEqual(inspect_parser.main(["--dir", tmp]), 2)
        self.assertIn("덤프 파일이 없습니다", err.getvalue())

    # ------------------------------------------------------------------
    # --apply 뼈대
    # ------------------------------------------------------------------
    def test_apply_arg_validation(self):
        self.assertEqual(m.validate_apply_args(51108, "L"), [])
        self.assertTrue(m.validate_apply_args("abc", "L"))
        self.assertTrue(m.validate_apply_args(None, "L"))
        self.assertTrue(m.validate_apply_args(0, "L"))
        self.assertTrue(m.validate_apply_args(51108, ""))
        self.assertTrue(m.validate_apply_args(51108, None))

        args = m.build_parser().parse_args(["--apply", "--event", "51108", "--size", "L"])
        self.assertTrue(args.apply)
        self.assertEqual(args.event, "51108")
        self.assertFalse(args.send)  # 기본은 드라이런

    def test_resolve_option_picks_size(self):
        option = m.resolve_option(EVENT_DETAIL, "L")
        self.assertEqual(option["option_item_no"], 27678822)
        self.assertEqual(option["product_id"], 79160)
        self.assertEqual(option["unique_id"], "4604792")
        self.assertEqual(m.resolve_option(EVENT_DETAIL, " xl ")["option_item_no"], 27678823)
        self.assertTrue(m.resolve_option(EVENT_DETAIL, "XL")["out_of_stock"])
        # 요청값이 더 자세할 때만 부분 일치 (100(4세) → 100)
        self.assertEqual(m.resolve_option(EVENT_DETAIL, "100(4세)")["option_item_no"], 27700001)
        with self.assertRaises(ValueError) as ctx:
            m.resolve_option(EVENT_DETAIL, "XXXL")
        self.assertIn("선택 가능", str(ctx.exception))

    def test_resolve_option_prefers_representative_product(self):
        detail = {
            "data": {
                "products": [
                    {
                        "productId": 2002,
                        "isRepresentative": False,
                        "optionItems": [
                            {"no": 111, "optionValues": [{"name": "L", "code": "L", "optionName": "사이즈"}]}
                        ],
                    },
                    {
                        "productId": 1001,
                        "isRepresentative": True,
                        "optionItems": [
                            {"no": 222, "optionValues": [{"name": "L", "code": "L", "optionName": "사이즈"}]}
                        ],
                    },
                ]
            }
        }
        option = m.resolve_option(detail, "L")
        self.assertEqual((option["product_id"], option["option_item_no"]), (1001, 222))

    def test_build_apply_request(self):
        req = m.build_apply_request(51108, "L", detail=EVENT_DETAIL)
        self.assertEqual(req["method"], "POST")
        self.assertIn("51108", req["url"])
        self.assertTrue(req["ready"])
        self.assertIsNone(req["error"])
        self.assertEqual(req["json"]["eventId"], "51108")
        self.assertEqual(req["json"]["productId"], "79160")
        self.assertEqual(req["json"]["optionItemNo"], "27678822")
        self.assertIn("51108", req["headers"]["Referer"])

        partial = m.build_apply_request(51108, "L")
        self.assertFalse(partial["ready"])
        self.assertIn("{option_item_no}", json.dumps(partial["json"]))

        wrong = m.build_apply_request(51108, "XXXL", detail=EVENT_DETAIL)
        self.assertFalse(wrong["ready"])
        self.assertIn("선택 가능", wrong["error"])

    def test_apply_dry_run_sends_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            detail_path = Path(tmp) / "event_51108.json"
            detail_path.write_text(json.dumps(EVENT_DETAIL, ensure_ascii=False), encoding="utf-8")
            buffer = io.StringIO()
            with patch.object(m, "_append_apply_log", lambda record: None), \
                    patch.object(m, "_post_with_session", side_effect=AssertionError("전송 금지")), \
                    redirect_stdout(buffer):
                code = m.main(["--apply", "--event", "51108", "--size", "L",
                               "--detail", str(detail_path)])
        output = buffer.getvalue()
        self.assertEqual(code, 0)
        self.assertIn("드라이런", output)
        self.assertIn("optionItemNo", output)
        self.assertIn("27678822", output)

    def test_apply_bad_inputs_return_2(self):
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            self.assertEqual(m.main(["--apply", "--event", "abc", "--size", "L"]), 2)
            self.assertEqual(m.main(["--apply", "--event", "51108"]), 2)
            self.assertEqual(m.main(["--apply"]), 2)
        self.assertIn("입력 오류", buffer.getvalue())
        self.assertIn("--event 값이 필요합니다", buffer.getvalue())

    def test_apply_refuses_unresolved_size_on_send(self):
        buffer = io.StringIO()
        with patch.object(m, "_append_apply_log", lambda record: None), \
                patch.object(m, "_post_with_session", side_effect=AssertionError("전송 금지")), \
                redirect_stdout(buffer):
            code = m.run_apply(51108, "L", send=True)
        self.assertEqual(code, 2)
        self.assertIn("전송을 중단", buffer.getvalue())

    def test_apply_profile_config_loading(self):
        cfg = m.load_config(m.resolve_config_path(None, "yeob2"))
        self.assertEqual(cfg["size_rules"]["men"]["shoes"], ["260"])
        # 프로필 파일에 apply 항목이 없어도 기본값이 살아 있어야 한다
        self.assertIn("endpoint_template", cfg["apply"])
        self.assertIn("{event_id}", cfg["apply"]["endpoint_template"])

    def test_slim_response_reports_error_text(self):
        info = m._slim_response(
            "<html><body><p>이미 신청한 체험단입니다.</p></body></html>", "text/html"
        )
        self.assertIn("이미 신청", info["error_hint"])
        self.assertNotIn("<p>", info["text"])

        info_json = m._slim_response('{"message":"모집이 마감되었습니다"}', "application/json")
        self.assertIn("마감", info_json["error_hint"])


if __name__ == "__main__":
    unittest.main()
