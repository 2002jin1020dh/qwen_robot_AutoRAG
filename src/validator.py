"""계획 검증. docs/actions.md '계획이 지켜야 할 제약' 8개를 검사해 어긴 내용을 문장 목록으로 돌려준다.
빈 목록이면 통과다. 문장 앞의 [n]은 제약 번호다. 통과하지 못한 계획은 실행하지 않는다."""
from jsonschema import Draft202012Validator

from src.knowledge import load_cards, load_rules
from src.planner import load_plan_schema


def check(plan, *, person: str, time: str, slots: dict, sources: set[str]) -> list[str]:
    """person, time은 말에서 뽑은 값, slots는 카메라로 본 칸 상태, sources는 이번 검색에서 받은 문서 경로다."""
    errs = [f"[1] 스키마 {'/'.join(map(str, e.absolute_path)) or '전체'}: {e.message}"
            for e in Draft202012Validator(load_plan_schema()).iter_errors(plan)]
    if errs:
        return errs  # 형식이 틀리면 아래 검사를 할 수 없다
    cards, me = load_cards(), load_rules()[person]
    if plan["person"] != person:
        errs.append(f"[4] person={plan['person']}, 요청한 사람={person}")
    seen = set()
    for i, s in enumerate(plan["steps"], 1):
        obj = s["object"]
        at = f"{i}단계 {obj}"
        if obj not in cards:
            errs.append(f"[2] {at}: docs/objects/에 카드가 없다")
            continue
        if slots.get(s["from"]) != obj:
            errs.append(f"[3] {at}: from={s['from']}, 그 칸에 있는 물체={slots.get(s['from']) or '없음'}")
        if s["to"] != me["basket"]:
            errs.append(f"[4] {at}: to={s['to']}, {person}의 바구니={me['basket']}")
        if obj in seen:
            errs.append(f"[5] {at}: 같은 물체를 또 옮긴다")
        seen.add(obj)
        if s["grasp"] != cards[obj]["잡기 방식"]:
            errs.append(f"[6] {at}: grasp={s['grasp']}, 카드의 잡기 방식={cards[obj]['잡기 방식']}")
        if extra := sorted(set(s["sources"]) - sources):
            errs.append(f"[7] {at}: 이번 검색 결과에 없는 문서 {extra}")
        if obj not in me[time]:
            errs.append(f"[8] {at}: {person}의 {time} 약이 아니다. {person}의 {time} 약={', '.join(me[time]) or '없음'}")
    return errs
