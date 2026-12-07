import argparse
import json
import os
import sys
import time
import urllib.request
from datetime import datetime
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
CONFIG_PATH = BASE_DIR / "config.json"
STATE_PATH = BASE_DIR / "musinsa_state.json"
PROFILE_DIR = BASE_DIR / "musinsa_profile"
DUMPS_DIR = BASE_DIR / "dumps"
ACCOUNTS_PATH = BASE_DIR / "accounts.txt"

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


try:  # 사이즈 규칙 모듈 (없어도 예전처럼 동작)
    import sizes as size_rule_mod
except Exception:  # pragma: no cover
    size_rule_mod = None


def _suggest_size(name: str, brand: str, rules: dict | None) -> dict:
    if size_rule_mod is None:
        return {"target": "", "category": "", "size": "", "assumed": False}
    try:
        return size_rule_mod.suggest(name, brand, rules)
    except Exception:
        return {"target": "", "category": "", "size": "", "assumed": False}


def load_config() -> dict:
    defaults = {
        "deny_categories": ["BEAUTY"],
        "deny_keywords": [],
        "preferred_sizes": ["L", "XL", "100", "105", "32", "33", "34", "FREE", "F"],
        "max_ratio": 0,
    }
    if CONFIG_PATH.exists():
        try:
            data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            defaults.update({k: v for k, v in data.items() if not k.startswith("_")})
        except Exception:
            pass
    return defaults


def load_accounts() -> list[str]:
    if not ACCOUNTS_PATH.exists():
        return []
    lines = []
    for raw in ACCOUNTS_PATH.read_text(encoding="utf-8").splitlines():
        s = raw.strip()
        if s and not s.startswith("#"):
            lines.append(s)
    return lines


def get_login_status() -> dict:
    if not STATE_PATH.exists():
        return {"logged_in": False, "cookies": 0}
    try:
        data = json.loads(STATE_PATH.read_text(encoding="utf-8"))
        cookies = data.get("cookies", [])
        musinsa_cookies = [
            c for c in cookies if "musinsa.com" in c.get("domain", "")
        ]
        has_auth = any(
            c.get("name", "").lower() in {"musinsa_uid", "atk", "rtk", "ms_login", "session"}
            or "auth" in c.get("name", "").lower()
            or "token" in c.get("name", "").lower()
            for c in musinsa_cookies
        )
        return {
            "logged_in": len(musinsa_cookies) > 0 and has_auth or len(musinsa_cookies) >= 5,
            "cookies": len(musinsa_cookies),
        }
    except Exception:
        return {"logged_in": False, "cookies": 0}


def _launch_context(p, headless: bool = False, mobile: bool = False):
    launch_kwargs = {
        "headless": headless,
        "ignore_default_args": ["--enable-automation"],
        "args": ["--disable-blink-features=AutomationControlled"],
    }
    try:
        browser = p.chromium.launch(channel="chrome", **launch_kwargs)
    except Exception:
        browser = p.chromium.launch(**launch_kwargs)
    if mobile:
        kwargs = {
            "locale": "ko-KR",
            "timezone_id": "Asia/Seoul",
            "viewport": {"width": 412, "height": 915},
            "is_mobile": True,
            "has_touch": True,
            "user_agent": (
                "Mozilla/5.0 (Linux; Android 14; SM-S928N Build/UP1A.231005.007; wv) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 "
                "Chrome/131.0.0.0 Mobile Safari/537.36 MusinsaApp/5.0"
            ),
        }
    else:
        kwargs = {
            "locale": "ko-KR",
            "timezone_id": "Asia/Seoul",
            "viewport": {"width": 1280, "height": 900},
        }
    if STATE_PATH.exists():
        kwargs["storage_state"] = str(STATE_PATH)
    ctx = browser.new_context(**kwargs)
    ctx.add_init_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined});")
    orig_close = ctx.close

    def _close_both():
        try:
            orig_close()
        finally:
            try:
                browser.close()
            except Exception:
                pass

    ctx.close = _close_both
    return ctx


def run_login(login_id: str | None = None, timeout_sec: int = 300) -> dict:
    from playwright.sync_api import sync_playwright

    print("[로그인] 무신사 로그인 창을 엽니다...", flush=True)
    with sync_playwright() as p:
        ctx = _launch_context(p, headless=False)
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto("https://www.musinsa.com/mypage", wait_until="domcontentloaded")
        time.sleep(2)
        if login_id:
            try:
                id_box = page.locator("input[type='text'], input[name*='id'], input[placeholder*='이메일'], input[placeholder*='통합계정']").first
                if id_box.is_visible(timeout=3000):
                    id_box.fill(login_id)
            except Exception:
                pass
        print("[로그인] 브라우저에서 로그인을 완료해 주세요. (로그인 완료 후 창을 닫아도 저장됩니다)", flush=True)
        start = time.time()
        logged_in = False
        while time.time() - start < timeout_sec:
            if page.is_closed():
                break
            try:
                cur_url = page.url
                if "member.one.musinsa.com" not in cur_url and "musinsa.com" in cur_url:
                    has_logout = page.evaluate(
                        """() => {
                            const t = document.body ? document.body.innerText : '';
                            return t.includes('로그아웃') || !!document.querySelector('a[href*="logout"], button[aria-label*="로그아웃"]');
                        }"""
                    )
                    if has_logout:
                        logged_in = True
                        print("[로그인] 로그인 확인됨! 2초 뒤 저장하고 닫습니다.", flush=True)
                        time.sleep(2)
                        break
            except Exception:
                pass
            time.sleep(1)
        try:
            ctx.storage_state(path=str(STATE_PATH))
        except Exception:
            pass
        ctx.close()
    print(f"[로그인] 완료 (상태: {'성공' if logged_in else '창 닫힘'})", flush=True)
    return {"logged_in": logged_in}


def _fetch_json_direct(url: str) -> dict | None:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": UA, "Accept": "application/json, text/plain, */*"},
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return json.loads(r.read().decode("utf-8"))
    except Exception:
        return None


def fetch_preuser_events(max_pages: int = 5, use_browser_fallback: bool = True) -> list[dict]:
    cfg = load_config()
    deny_kw = [k.lower() for k in cfg.get("deny_keywords", [])]
    all_items: list[dict] = []

    # 1) 직접 JSON 요청 시도
    direct_ok = True
    for page_idx in range(max_pages):
        url = f"https://www.musinsa.com/preuser/main?page={page_idx}&size=50"
        data = _fetch_json_direct(url)
        if data is None:
            direct_ok = False
            break
        block = data.get("data", {})
        items = block.get("content", [])
        all_items.extend(items)
        if not block.get("hasNext"):
            break

    # 2) Cloudflare 403 시 실제 Chrome으로 챌린지 통과 후 읽기
    if not direct_ok and use_browser_fallback:
        from playwright.sync_api import sync_playwright

        print("[목록] Chrome 창을 열어 무신사 체험단 목록을 불러옵니다...", flush=True)
        all_items = []
        captured_pages: dict[int, dict] = {}
        captured_api_base: list[str] = []

        with sync_playwright() as p:
            ctx = _launch_context(p, headless=False)
            page = ctx.pages[0] if ctx.pages else ctx.new_page()

            def _on_response(resp):
                try:
                    u = resp.url
                    ct = (resp.headers.get("content-type") or "").lower()
                    if "json" in ct and "preuser" in u and resp.status == 200:
                        data = resp.json()
                        if isinstance(data, dict) and isinstance((data.get("data") or {}).get("content"), list):
                            captured_pages[0] = data
                            if not captured_api_base:
                                captured_api_base.append(u)
                except Exception:
                    pass

            page.on("response", _on_response)
            try:
                page.bring_to_front()
            except Exception:
                pass

            print("[목록] 열린 Chrome 창에 '사람인지 확인' 체크박스가 뜨면 직접 한 번 클릭해 주세요.", flush=True)
            page.goto("https://www.musinsa.com/preuser/main?page=0&size=50&gf=A", wait_until="domcontentloaded")
            try:
                page.bring_to_front()
            except Exception:
                pass

            first_json = None
            for _ in range(45):
                if page.is_closed():
                    break
                if 0 in captured_pages:
                    first_json = captured_pages[0]
                    print("[목록] 네트워크 응답에서 체험단 JSON을 바로 수신했습니다!", flush=True)
                    break
                try:
                    title = page.title()
                    body_text = page.evaluate("() => document.body ? document.body.innerText.trim() : ''")
                except Exception:
                    time.sleep(1)
                    continue
                if body_text.startswith("{") and '"data"' in body_text:
                    try:
                        first_json = json.loads(body_text)
                        break
                    except Exception:
                        pass
                if "Just a moment" not in title and "잠시만" not in title and "보안 확인" not in body_text and "체험단" in body_text:
                    # 페이지가 정상 로드됐으면 ctx.request(쿠키 공유)로 JSON 엔드포인트 직접 호출
                    try:
                        r = ctx.request.get(
                            "https://www.musinsa.com/preuser/main?page=0&size=50&gf=A",
                            headers={"Accept": "application/json"},
                        )
                        if r.ok:
                            txt = r.text()
                            if txt.lstrip().startswith("{"):
                                first_json = json.loads(txt)
                                print("[목록] 세션 쿠키 기반 JSON API 수신 성공!", flush=True)
                                break
                    except Exception:
                        pass
                    # 그래도 HTML만 오면 DOM 카드에서 직접 추출
                    dom_items = page.evaluate(
                        """() => {
                            const cards = [];
                            const links = document.querySelectorAll('a[href*="/preuser/events/"]');
                            const seen = new Set();
                            for (const a of links) {
                                const href = a.getAttribute('href') || '';
                                const m = href.match(/\\/preuser\\/events\\/(\\d+)/);
                                if (!m) continue;
                                const id = parseInt(m[1], 10);
                                if (seen.has(id)) continue;
                                seen.add(id);
                                const text = (a.innerText || '').split('\\n').map(s => s.trim()).filter(Boolean);
                                const img = a.querySelector('img');
                                const imgSrc = img ? (img.getAttribute('src') || img.getAttribute('data-src') || '') : '';
                                cards.push({ id, text, imgSrc });
                            }
                            return cards;
                        }"""
                    )
                    if dom_items and len(dom_items) > 0:
                        print(f"[목록] 화면 카드에서 {len(dom_items)}건 직접 추출 성공!", flush=True)
                        converted = []
                        for c in dom_items:
                            lines = c.get("text") or []
                            end_date = ""
                            rec_cnt = 0
                            app_cnt = 0
                            brand = ""
                            name = ""
                            import re as _re
                            rest = []
                            for ln in lines:
                                dm = _re.match(r"D-(\d+)", ln)
                                if dm:
                                    end_date = ln
                                    continue
                                if "명 신청" in ln:
                                    nums = _re.findall(r"[\d,]+", ln)
                                    if nums:
                                        app_cnt = int(nums[0].replace(",", ""))
                                    continue
                                if "명 모집" in ln:
                                    nums = _re.findall(r"[\d,]+", ln)
                                    if nums:
                                        rec_cnt = int(nums[0].replace(",", ""))
                                    continue
                                rest.append(ln)
                            if len(rest) >= 2:
                                brand = rest[0]
                                name = " ".join(rest[1:])
                            elif len(rest) == 1:
                                name = rest[0]
                            converted.append({
                                "id": c["id"],
                                "state": "OPEN",
                                "name": name,
                                "brand": {"name": brand},
                                "startDate": "",
                                "endDate": end_date,
                                "recruitmentCount": rec_cnt,
                                "applicantsCount": app_cnt,
                                "mainImage": c.get("imgSrc") or "",
                            })
                        first_json = {"data": {"content": converted, "hasNext": False}}
                        break
                time.sleep(1)

            if not first_json:
                try:
                    preview = page.evaluate("() => document.body ? document.body.innerText.slice(0, 200) : ''")
                except Exception:
                    preview = ""
                ctx.close()
                raise RuntimeError(f"Cloudflare 보안 확인 시간 초과 또는 목록 JSON 수신 실패: {preview[:120]}")

            block0 = first_json.get("data", {})
            all_items.extend(block0.get("content", []))
            has_next = bool(block0.get("hasNext"))

            for page_idx in range(1, max_pages):
                if not has_next:
                    break
                try:
                    r = ctx.request.get(
                        f"https://www.musinsa.com/preuser/main?page={page_idx}&size=50&gf=A",
                        headers={"Accept": "application/json"},
                    )
                    if not r.ok or not r.text().lstrip().startswith("{"):
                        break
                    block = (json.loads(r.text())).get("data", {})
                    all_items.extend(block.get("content", []))
                    has_next = bool(block.get("hasNext"))
                except Exception:
                    break
            try:
                ctx.storage_state(path=str(STATE_PATH))
            except Exception:
                pass
            ctx.close()

    results = []
    for item in all_items:
        if item.get("state") != "OPEN":
            continue
        name = item.get("name", "")
        brand_name = (item.get("brand") or {}).get("name", "")
        text_lower = f"{name} {brand_name}".lower()
        excluded_reason = next((kw for kw in deny_kw if kw in text_lower), None)
        rec = item.get("recruitmentCount") or 0
        app = item.get("applicantsCount") or 0
        ratio = round(app / rec, 1) if rec > 0 else 0
        size_pick = _suggest_size(name, brand_name, cfg.get("size_rules"))
        results.append(
            {
                "id": item.get("id"),
                "name": name,
                "brand": brand_name,
                "startDate": item.get("startDate"),
                "endDate": item.get("endDate"),
                "recruitmentCount": rec,
                "applicantsCount": app,
                "ratio": ratio,
                "mainImage": item.get("mainImage"),
                "excluded_reason": excluded_reason,
                "target": size_pick["target"],
                "target_category": size_pick["category"],
                "suggested_size": size_pick["size"],
                "size_assumed": size_pick["assumed"],
                "url": f"https://www.musinsa.com/preuser/events/{item.get('id')}",
            }
        )
    return results


def run_inspect(event_id: int | None = None, timeout_sec: int = 300) -> str:
    from playwright.sync_api import sync_playwright

    DUMPS_DIR.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    out_path = DUMPS_DIR / f"inspect_{ts}.json"
    network_logs: list[dict] = []
    dom_snapshots: list[dict] = []

    target_url = (
        f"https://www.musinsa.com/preuser/events/{event_id}"
        if event_id
        else "https://www.musinsa.com/preuser/main"
    )
    print(f"[수집] 브라우저를 엽니다(모바일 웹뷰 모드): {target_url}", flush=True)
    print("[수집] 열린 브라우저에서 체험단 1건을 직접 클릭해 '브랜드 좋아요 -> 옵션 선택 -> 신청하기'까지 진행한 뒤 창을 닫아 주세요!", flush=True)

    with sync_playwright() as p:
        ctx = _launch_context(p, headless=False, mobile=True)
        page = ctx.pages[0] if ctx.pages else ctx.new_page()

        def on_request(req):
            if req.resource_type in {"xhr", "fetch"} and "musinsa.com" in req.url:
                entry = {
                    "ts": datetime.now().isoformat(timespec="seconds"),
                    "method": req.method,
                    "url": req.url,
                    "post_data": req.post_data[:2000] if req.post_data else None,
                }
                network_logs.append(entry)
                if req.method != "GET":
                    print(f"[API {req.method}] {req.url}", flush=True)

        def on_response(resp):
            if resp.request.resource_type in {"xhr", "fetch"} and "musinsa.com" in resp.url:
                try:
                    ct = resp.headers.get("content-type", "")
                    if "json" in ct:
                        body = resp.text()[:2000]
                        network_logs.append(
                            {
                                "ts": datetime.now().isoformat(timespec="seconds"),
                                "type": "response",
                                "status": resp.status,
                                "url": resp.url,
                                "body": body,
                            }
                        )
                except Exception:
                    pass

        page.on("request", on_request)
        page.on("response", on_response)
        page.goto(target_url, wait_until="domcontentloaded")

        start = time.time()
        last_url = ""
        while time.time() - start < timeout_sec:
            if page.is_closed():
                break
            try:
                cur_url = page.url
                if cur_url != last_url:
                    last_url = cur_url
                    time.sleep(1.5)
                    snap = page.evaluate(
                        """() => {
                            const els = Array.from(document.querySelectorAll('button, a, input, select, textarea'));
                            return els.slice(0, 120).map(el => ({
                                tag: el.tagName.toLowerCase(),
                                type: el.getAttribute('type'),
                                id: el.id || null,
                                name: el.getAttribute('name'),
                                cls: (el.className || '').toString().slice(0, 100),
                                text: (el.innerText || el.value || '').trim().slice(0, 60),
                                aria: el.getAttribute('aria-label'),
                                href: el.getAttribute('href'),
                            }));
                        }"""
                    )
                    dom_snapshots.append({"url": cur_url, "elements": snap})
                    print(f"[DOM 캡처] {cur_url} (요소 {len(snap)}개)", flush=True)
            except Exception:
                pass
            time.sleep(1)

        try:
            ctx.storage_state(path=str(STATE_PATH))
        except Exception:
            pass
        ctx.close()

    payload = {
        "captured_at": datetime.now().isoformat(timespec="seconds"),
        "network_logs": network_logs,
        "dom_snapshots": dom_snapshots,
    }
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[수집] 저장 완료: {out_path}", flush=True)
    return str(out_path)


def main():
    parser = argparse.ArgumentParser(description="무신사 체험단 자동화 CLI")
    parser.add_argument("--login", action="store_true", help="무신사 로그인 창 열기")
    parser.add_argument("--login-id", type=str, default=None, help="로그인 아이디 자동 입력")
    parser.add_argument("--list", action="store_true", help="진행 중 체험단 목록 출력")
    parser.add_argument("--out", type=str, default=None, help="--list 결과를 저장할 JSON 파일 경로")
    parser.add_argument("--inspect", action="store_true", help="응모 화면 DOM/네트워크 수집기 실행")
    parser.add_argument("--event-id", type=int, default=None, help="특정 체험단 ID로 바로 이동")
    args = parser.parse_args()

    if args.login:
        run_login(login_id=args.login_id)
    elif args.inspect:
        run_inspect(event_id=args.event_id)
    elif args.list:
        items = fetch_preuser_events()
        if args.out:
            out_p = Path(args.out)
            out_p.parent.mkdir(parents=True, exist_ok=True)
            out_p.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")
            print(f"[목록] 완료: {len(items)}건 저장됨 ({out_p.name})", flush=True)
        else:
            print(json.dumps(items, ensure_ascii=False, indent=2))
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
