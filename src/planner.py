"""말에서 사람과 시간대를 뽑고, Qwen으로 계획 JSON을 만든다. QWEN_MODE=mock이면 규칙 표로 바로 계획한다."""
import json
import re
import time as clock
from functools import cache

from src import config, logger
from src.config import ROOT
from src.knowledge import HOUSE, load_cards, load_rules

TIMES = ("아침", "점심", "저녁")
STOP_WORDS = ("멈춰", "정지", "그만", "스톱", "stop")


def load_plan_schema() -> dict:
    """docs/actions.md의 '계획 JSON 스키마' 절에 있는 JSON을 읽는다. 문서와 코드가 같은 스키마를 쓰게 하려고 복사하지 않는다."""
    text = (ROOT / "docs" / "actions.md").read_text(encoding="utf-8")
    m = re.search(r"^## 계획 JSON 스키마$.*?^```json\n(.*?)^```", text, re.S | re.M)
    if not m:
        raise ValueError("docs/actions.md에서 '## 계획 JSON 스키마' 절의 json 블록을 찾지 못했다")
    return json.loads(m.group(1))


def response_format() -> dict:
    if config.QWEN_JSON_MODE == "json_schema":
        return {"type": "json_schema", "json_schema": {"name": "robot_plan", "strict": True, "schema": load_plan_schema()}}
    return {"type": "json_object"}


def parse_command(text: str) -> dict:
    """{"intent": "stop" | "fetch", "person": person_id 또는 None, "time": "아침" 같은 시간대 또는 None}
    shortcut: 키워드로만 뽑는다. 규칙 변경 같은 다른 의도는 M5에서 Qwen 분류를 더한다."""
    if any(w in text.lower() for w in STOP_WORDS):
        return {"intent": "stop", "person": None, "time": None}
    # 이름이 영문 한 글자(A, B)라서 영문 단어 안에 든 글자는 이름으로 보지 않는다. '할머니' 같은 부르는 말도 같은 식으로 찾는다
    found = [pid for pid, p in load_rules().items()
             if any(re.search(rf"(?<![A-Za-z]){re.escape(c)}(?![A-Za-z])", text, re.I) for c in p["calls"])]
    times = [t for t in TIMES if t in text]
    return {"intent": "fetch", "person": found[0] if len(found) == 1 else None,
            "time": times[0] if len(times) == 1 else None}


def plan(text: str, cmd: dict, slots: dict, docs: list[dict], retry=None) -> tuple[object, dict]:
    """(계획, 기록용 정보)를 돌려준다. 계획은 dict이고, 답이 JSON이 아니면 받은 문자열 그대로다(검증기가 잡는다).
    retry=(이전 계획, 위반 목록)이면 그 내용을 대화에 붙여 한 번 더 계획한다."""
    if config.QWEN_MODE == "mock":
        return _mock_plan(cmd, slots, docs), {"model": "mock"}
    messages = [{"role": "system", "content": _system_prompt()},
                {"role": "user", "content": _user_prompt(text, cmd, slots, docs)}]
    if retry:
        prev, violations = retry
        messages += [{"role": "assistant", "content": prev if isinstance(prev, str) else json.dumps(prev, ensure_ascii=False)},
                     {"role": "user", "content": retry_prompt(violations)}]
    return _call_qwen(messages)


def retry_prompt(violations: list[str]) -> str:
    """검증에 실패한 계획을 Qwen에게 돌려보낼 때 붙이는 말 (재계획 1회).
    위반 문장은 '[제약 번호] n단계 물체: 내용' 형식이다 (src/validator.py)."""
    # TODO(사용자): 임시 문장이다. 무엇을 다시 알려 주면 두 번째에 맞힐지 정해서 고친다.
    return "검증에서 아래 문제가 나왔다. 고쳐서 계획 JSON을 다시 내라.\n" + "\n".join(f"- {v}" for v in violations)


@cache
def _client():
    from openai import OpenAI  # mock만 쓰는 테스트에서는 불러오지 않는다
    return OpenAI(api_key=config.QWEN_API_KEY, base_url=config.QWEN_BASE_URL)


def _call_qwen(messages: list[dict]) -> tuple[object, dict]:
    if (used := logger.used_tokens()) >= config.QWEN_TOKEN_BUDGET:
        raise RuntimeError(f"Qwen 토큰 예산을 다 썼다 ({used} / {config.QWEN_TOKEN_BUDGET}). .env의 QWEN_TOKEN_BUDGET을 확인한다")
    t = clock.perf_counter()
    r = _client().chat.completions.create(
        model=config.QWEN_PLAN_MODEL, messages=messages, response_format=response_format(), temperature=0,
        extra_body=config.QWEN_EXTRA_BODY)
    meta = {"model": config.QWEN_PLAN_MODEL, "ms": round((clock.perf_counter() - t) * 1000),
            "tokens": r.usage.total_tokens, "prompt_tokens": r.usage.prompt_tokens}
    content = r.choices[0].message.content
    try:
        return json.loads(content), meta
    except json.JSONDecodeError:
        return content, meta


def _system_prompt() -> str:
    s = (ROOT / "prompts" / "planner_system.md").read_text(encoding="utf-8")
    if config.QWEN_JSON_MODE != "json_schema":  # json_object 모드는 스키마를 프롬프트로만 알 수 있다
        s += "\n\n## 출력 JSON 스키마\n\n" + json.dumps(load_plan_schema(), ensure_ascii=False)
    return s


def _user_prompt(text: str, cmd: dict, slots: dict, docs: list[dict]) -> str:
    slot_text = ", ".join(f"{s}={o or '비어 있음'}" for s, o in slots.items())
    doc_text = "\n\n".join(f"### 문서 {d['source']}\n\n{d['content']}" for d in docs) or "(없음)"
    return (f"요청: {text}\n말한 사람: {cmd['person']}\n시간대: {cmd['time']}\n지금 트레이 칸: {slot_text}\n\n"
            f"## 검색 문서\n\n{doc_text}")


def _mock_plan(cmd: dict, slots: dict, docs: list[dict]) -> dict:
    """정답을 아는 계획기. 규칙 표와 카드로 바로 계획한다. Qwen 없이 흐름 전체를 시험하고, 평가 정답이 문서와 맞는지 확인하는 데 쓴다."""
    cards, me = load_cards(), load_rules()[cmd["person"]]
    where = {o: s for s, o in slots.items() if o}
    got = {d["source"] for d in docs}
    steps, missing = [], []
    for obj in me[cmd["time"]]:
        if obj not in where:
            missing.append(cards[obj]["이름"])
            continue
        steps.append({"action": "move", "object": obj, "from": where[obj],
                      "reason": f"집안 규칙에서 {me['name']}의 {cmd['time']} 약이다.", "to": me["basket"],
                      "grasp": cards[obj]["잡기 방식"],
                      "sources": [p for p in (f"rules/{HOUSE}.md", f"objects/{obj}.md") if p in got]})
    names = ", ".join(cards[s["object"]]["이름"] for s in steps)
    message = f"바구니에 {names} 넣어 드릴게요." if steps else f"{cmd['time']}에 드릴 약이 없어요."
    if missing:
        message += f" 트레이에 없는 약: {', '.join(missing)}."
    return {"person": cmd["person"], "steps": steps, "message": message}
