"""docs/의 물체 카드와 집안 규칙을 읽는다. 검증기, mock 계획기, 테스트가 같이 쓴다.
규칙 문서 수정, 새 물체 카드 저장, autorag refresh는 M5에서 여기에 더한다."""
import re

from src.config import ROOT

DOCS = ROOT / "docs"
HOUSE = "house_demo"


def load_cards() -> dict[str, dict[str, str]]:
    """{obj_id: {"ID", "이름", "기본 자리", "잡기 방식", ..., "생김새"}}. 카드의 '- 키: 값' 줄과 '## 생김새' 절을 읽는다."""
    cards = {}
    for p in sorted((DOCS / "objects").glob("obj_*.md")):
        text = p.read_text(encoding="utf-8")
        fields = re.findall(r"^- ([^:\n]+): (.+)$", text, re.M)
        cards[p.stem] = {k: v.strip("` ") for k, v in fields}
        if look := re.search(r"^## 생김새\n+(.+?)(?:\n## |\Z)", text, re.M | re.S):
            cards[p.stem]["생김새"] = look[1].strip()
    return cards


def _table(text: str, heading: str) -> list[dict[str, str]]:
    """'## heading' 절의 마크다운 표를 [{머리 칸: 값}]으로 읽는다."""
    section = text.split(f"\n## {heading}\n", 1)[1].split("\n## ", 1)[0]
    rows = [[c.strip() for c in line.strip().strip("|").split("|")]
            for line in section.splitlines() if line.startswith("|")]
    return [dict(zip(rows[0], r)) for r in rows[2:]]  # rows[1]은 |---| 구분 줄


def load_rules(house: str = HOUSE) -> dict[str, dict]:
    """{person_id: {"id", "name": "A", "calls": ["A", "할머니"], "basket": "basket_yellow", "아침": [obj...], "점심": [...], "저녁": [...]}}
    calls는 말에서 그 사람을 알아보는 낱말이다. 이름과, 표의 '부르는 말' 칸(쉼표로 여러 개)에서 읽는다."""
    text = (DOCS / "rules" / f"{house}.md").read_text(encoding="utf-8")
    people = {r["사람"]: {"id": r["ID"].strip("`"), "name": r["사람"],
                         "calls": [r["사람"]] + [c.strip() for c in r.get("부르는 말", "").split(",") if c.strip()],
                         "basket": re.search(r"basket_[a-z0-9_]+", r["바구니"])[0]}
              for r in _table(text, "사람과 바구니")}
    for r in _table(text, "시간대별로 받는 약"):
        people[r.pop("사람")].update({t: re.findall(r"obj_[a-z0-9_]+", v) for t, v in r.items()})
    return {p["id"]: p for p in people.values()}
