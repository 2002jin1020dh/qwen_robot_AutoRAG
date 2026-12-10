"""docs/의 물체 카드와 집안 규칙이 서로 모순되지 않는지 검사한다 (M1 모순 검수)."""
from src.knowledge import DOCS, load_cards, load_rules
from src.planner import TIMES


def test_cards_are_complete_and_homes_unique():
    cards = load_cards()
    assert cards
    for stem, f in cards.items():
        assert f["ID"] == stem, f"{stem}: 파일 이름과 ID가 다르다"
        assert f["잡기 방식"] in {"grasp_small", "grasp_medium", "grasp_large"}, stem
        assert f["기본 자리"] in {"S1", "S2", "S3"}, stem
    homes = [f["기본 자리"] for f in cards.values()]
    assert len(homes) == len(set(homes)), f"기본 자리가 겹친다: {homes}"


def test_rules_use_known_objects_and_one_owner_each():
    cards = load_cards()
    houses = [p.stem for p in (DOCS / "rules").glob("house_*.md")]
    assert houses
    for house in houses:
        owner = {}
        for pid, p in load_rules(house).items():
            assert p["basket"] in {"basket_yellow", "basket_gray"}, f"{house}: {pid}의 바구니"
            for obj in (o for t in TIMES for o in p[t]):
                assert obj in cards, f"{house}: 카드가 없는 물체 {obj}"
                assert owner.setdefault(obj, pid) == pid, f"{house}: {obj}를 두 사람이 받는다"
        assert owner, f"{house}: 시간대 표를 읽지 못했다"
