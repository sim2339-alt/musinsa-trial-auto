"""체험단 신청 사이즈 규칙 (config.json 의 size_rules 를 읽어 대상·추천 사이즈를 계산).

사이즈 값은 하드코딩하지 않고 config.json 의 size_rules 에서 읽는다.
config.yeob2.json 처럼 프로필 파일을 따로 두고 config.json 자리에 복사해 쓰면 된다.

main.py 가 import 해서 목록 결과에 target / suggested_size 를 붙인다.
이 파일이 없거나 size_rules 가 비어 있어도 main.py 는 예전처럼 동작한다.
"""

KIDS_WORDS = (
    "키즈", "주니어", "아동", "유아", "베이비", "아기", "어린이", "초등", "초딩",
    "kids", "kid", "junior", "baby", "toddler",
)
WOMEN_WORDS = (
    "우먼", "우먼즈", "여성", "레이디", "원피스", "스커트", "블라우스", "브라",
    "women", "woman", "ladies",
)
MEN_WORDS = ("남성", "남자", "멘즈", "men's", "mens", "man's")

SHOES_WORDS = (
    "신발", "스니커즈", "운동화", "부츠", "슬리퍼", "샌들", "로퍼", "구두",
    "슬라이드", "스텝", "shoes", "shoe", "sneakers", "boots",
)
BOTTOM_WORDS = (
    "팬츠", "바지", "데님", "슬랙스", "숏츠", "쇼츠", "반바지", "레깅스",
    "카고", "트레이닝", "pants", "jeans", "shorts", "slacks",
)

DEFAULT_RULES = {
    "men": {"top": ["L"], "bottom": ["32", "33"], "shoes": ["260"]},
    "women": {"top": ["M", "FREE"], "bottom": ["M", "FREE"], "shoes": ["230"]},
    "kids": {
        "top": ["100(4세)", "120(8세)"],
        "bottom": ["100(4세)", "120(8세)"],
        "shoes": ["150~160(4세)", "190~200(8세)"],
    },
}


def _has_any(text: str, words) -> bool:
    return any(w in text for w in words)


# 브랜드 이름만으로 키즈/여성으로 오인하면 안 되는 브랜드 ("디키즈" = Dickies)
BRAND_FALSE_FRIENDS = ("디키즈", "dickies")


def _segment_of(text: str) -> str:
    if _has_any(text, KIDS_WORDS):
        return "kids"
    if _has_any(text, WOMEN_WORDS):
        return "women"
    if _has_any(text, MEN_WORDS):
        return "men"
    return ""


def _strip_false_friends(text: str) -> str:
    for word in BRAND_FALSE_FRIENDS:
        text = text.replace(word, "")
    return text


def detect_segment(name: str, brand: str = "") -> str:
    """상품명·브랜드로 대상 구분: kids / women / men / unknown.

    상품명을 먼저 보고, 상품명에 대상 표기가 없을 때만 브랜드를 본다.
    (예: 브랜드 "디키즈"는 키즈가 아니다 — 상품명에 들어 있어도 마찬가지)
    """
    seg = _segment_of(_strip_false_friends((name or "").lower()))
    if seg:
        return seg
    brand_text = _strip_false_friends((brand or "").lower())
    return _segment_of(brand_text) or "unknown"


def detect_category(name: str) -> str:
    """상품명으로 품목 구분: shoes / bottom / top."""
    text = name.lower()
    if _has_any(text, SHOES_WORDS):
        return "shoes"
    if _has_any(text, BOTTOM_WORDS):
        return "bottom"
    return "top"


def suggest(name: str, brand: str = "", rules: dict | None = None) -> dict:
    """대상과 추천 사이즈를 돌려준다.

    반환: {"target": "men|women|kids|unknown", "category": "top|bottom|shoes",
           "size": "L", "assumed": bool}
    assumed=True 는 성별 표기가 없어 남성 기준으로 가정했다는 뜻.
    """
    rules = rules or DEFAULT_RULES
    segment = detect_segment(name, brand)
    category = detect_category(name)
    assumed = segment == "unknown"
    if assumed:
        segment = "men"
    table = rules.get(segment) or DEFAULT_RULES.get(segment) or {}
    sizes = table.get(category) or table.get("top") or []
    if isinstance(sizes, str):
        sizes = [sizes]
    return {
        "target": segment,
        "category": category,
        "size": " / ".join(str(s) for s in sizes) if sizes else "",
        "assumed": assumed,
    }
