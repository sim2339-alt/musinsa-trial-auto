# 👟 무신사 체험단 자동화 (`musinsa-trial-auto`)

자택 PC에서 Playwright + 로컬 웹 조종판(`http://127.0.0.1:8766`)으로 무신사 체험단 목록을 불러오고, 응모 화면 구조(DOM·API) 수집 및 자동 응모를 수행하는 도구입니다.

## 빠른 시작 (Windows)
1. `run.bat` 더블클릭 (Python 3·Playwright·Chromium 자동 확인/설치 후 조종판 실행)
2. 브라우저에서 `http://127.0.0.1:8766` 이 열리면 **[무신사 로그인 창 열기]** 로 로그인
3. **[진행 중 체험단 불러오기]** 로 현재 모집 중인 체험단과 경쟁률 확인
4. (최초 1회) **[🔍 응모 화면 구조 수집]** 을 누른 뒤 열린 브라우저에서 체험단 1건을 직접 신청하면 `dumps/` 폴더에 API·DOM 기록이 저장됩니다.

## 수집한 dumps 분석

```
python inspect_parser.py
python inspect_parser.py dumps/inspect_20261208_101500.json --top 3 --out dumps/report.md
```

- `dumps/inspect_*.json`(직접 수집)과 Chrome 개발자도구의 **HAR** 내보내기를 모두 읽습니다.
- POST/PUT/PATCH 요청을 URL·메서드·주요 헤더·바디 필드·응답 상태로 표로 뽑고,
  `preuser` · `apply/entry` · `event` 키워드와 `eventId`/`optionItemNo` 같은 바디 필드로 점수를 매겨 유력 후보를 위에 보여 줍니다.
- 쿠키·인증 헤더·토큰 값은 마스킹해서 출력합니다(원문 출력 없음).

## 자동 신청 (`--apply`)

```
python main.py --apply --event 51108 --size L                 # 드라이런(요청 명세만 출력)
python main.py --apply --event 51108 --size L --profile yeob2 --fetch-detail
python main.py --apply --event 51108 --size L --detail dumps/event_51108.json --send
```

- 기본은 **드라이런**입니다. `--send` 를 붙였을 때만 실제 POST 를 보냅니다(자택 PC 전용).
- `--event` 는 체험단 ID, `--size` 는 신청 사이즈(예: `L`, `32`, `260`, `M`, `100`)입니다.
- `--detail` 로 이벤트 상세 JSON(`/preuser/events/{id}` 응답)을 주면 `products[].optionItems[]` 에서
  사이즈에 맞는 `optionItemNo`·`productId` 를 자동으로 찾아 요청 바디에 채웁니다.
  `--fetch-detail` 은 상세를 직접 조회합니다(차단되는 네트워크에서는 실패).
- `--config config.yeob2.json` 또는 `--profile yeob2` 로 엽2님 기준 설정을 씁니다.
- 실패해도 스크린샷을 찍지 않고 **상태코드·응답 요약·HTML/JSON 오류 문구**만 로그로 남깁니다.
  실행 기록은 `logs/apply_YYYYMMDD.jsonl` 에도 남습니다.
- `config.json` 의 `apply` 항목에 신청 URL·헤더·바디 형식을 지정합니다. `endpoint_template` 기본값은
  공개 자료로 확인되지 않은 **가설**이므로, `inspect_parser.py` 1순위 후보로 바꿔 넣으세요.
