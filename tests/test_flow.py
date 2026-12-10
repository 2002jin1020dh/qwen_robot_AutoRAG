"""M2 흐름을 mock으로 끝까지 돌린다: 평가 문항, 검증기 제약 8개, 재계획 1회, 거절, 정지, 되묻기, 검색 파싱."""
import copy
import json

import pytest

from src import config, logger, planner, retrieval, robot, server, validator
from src.knowledge import DOCS

ITEMS = [json.loads(line) for line in (config.ROOT / "eval" / "instructions.jsonl").read_text(encoding="utf-8").splitlines()
         if line.strip()]
STEP = {"action": "move", "object": "obj_iron_solbit", "from": "S1", "reason": "A의 아침 약이다.",
        "to": "basket_yellow", "grasp": "grasp_medium", "sources": ["rules/house_demo.md"]}
GOOD = {"person": "person_a", "steps": [STEP], "message": "드릴게요."}
SLOTS = {"S1": "obj_iron_solbit", "S2": "obj_vitamin_haedam", "S3": "obj_magnesium_malgeum"}
ARGS = dict(person="person_a", time="아침", slots=SLOTS, sources={"rules/house_demo.md"})


@pytest.fixture(autouse=True)
def all_mock(monkeypatch, tmp_path):
    """.env 값과 상관없이 모두 mock으로 돌리고, 로그는 임시 폴더에 쓴다."""
    for k in ("QWEN_MODE", "AUTORAG_MODE", "ROBOT_MODE", "CAMERA_MODE"):
        monkeypatch.setattr(config, k, "mock")
    monkeypatch.setattr(logger, "LOG_DIR", tmp_path)


def _with(**change):
    plan = copy.deepcopy(GOOD)
    plan["steps"][0].update(change)
    return plan


@pytest.mark.parametrize("item", ITEMS, ids=lambda i: i["text"])
def test_eval_items_pass_with_mock_planner(item):
    r = server.handle(item["text"], item.get("slots"))
    assert r["violations"] == []
    assert r["plan"]["person"] == item["person"]
    assert sorted([s["object"], s["from"], s["to"], s["grasp"]] for s in r["plan"]["steps"]) == sorted(item["moves"])


def test_every_step_is_logged(tmp_path):
    server.handle("A인데 아침약 줘")
    steps = [json.loads(line)["step"] for line in next(tmp_path.glob("*.jsonl")).open(encoding="utf-8")]
    assert steps == ["input", "parse", "slots", "retrieval", "plan", "execute"]


def test_good_plan_passes():
    assert validator.check(GOOD, **ARGS) == []


@pytest.mark.parametrize("plan, rule", [
    (_with(action="home"), "[1]"),
    (_with(object="obj_unknown"), "[2]"),
    (_with(**{"from": "S2"}), "[3]"),
    (_with(to="basket_gray"), "[4]"),
    ({**GOOD, "steps": [STEP, STEP]}, "[5]"),
    (_with(grasp="grasp_large"), "[6]"),
    (_with(sources=["objects/obj_iron_solbit.md"]), "[7]"),
    (_with(object="obj_magnesium_malgeum", **{"from": "S3"}), "[8]"),
    ("JSON이 아닌 답", "[1]"),
])
def test_each_constraint_is_caught(plan, rule):
    assert {e[:3] for e in validator.check(plan, **ARGS)} == {rule}


def test_replans_once_with_violations_then_runs(monkeypatch):
    answers, retries = iter([_with(to="basket_gray"), GOOD]), []

    def fake_plan(text, cmd, slots, docs, retry=None):
        retries.append(retry)
        return next(answers), {"model": "fake"}

    monkeypatch.setattr(planner, "plan", fake_plan)
    r = server.handle("A인데 아침약 줘")
    assert r["executed"] and retries[0] is None and retries[1][1][0].startswith("[4]")


def test_refuses_and_does_not_move_after_second_failure(monkeypatch):
    monkeypatch.setattr(planner, "plan", lambda *a: (_with(to="basket_gray"), {"model": "fake"}))
    monkeypatch.setattr(robot, "run", lambda steps: pytest.fail("검증 실패한 계획을 실행했다"))
    r = server.handle("A인데 아침약 줘")
    assert r["message"] == server.REFUSE and r["violations"]


@pytest.mark.parametrize("text, message", [
    ("멈춰!", "멈췄어요."), ("아침약 줘", server.ASK_PERSON), ("A 약 줘", server.ASK_TIME)])
def test_stop_and_clarify_skip_planning(monkeypatch, text, message):
    monkeypatch.setattr(planner, "plan", lambda *a: pytest.fail("계획까지 갔다"))
    assert server.handle(text)["message"] == message


@pytest.mark.parametrize("first_line", ["files/docs/rules/house_demo.md.md", "files/docs/rules/house_demo.md.md > 집안 규칙"])
def test_parse_lite_strips_index_path(first_line):
    out = json.dumps({"ok": True, "results": [{
        "source": str(DOCS / "rules" / "house_demo.md"), "score": 1, "content": f"{first_line}\n## 지켜야 할 것",
        "metadata": {"minsyncPath": "files/docs/rules/house_demo.md.md"}}]})
    assert retrieval.parse_lite(out) == [{"source": "rules/house_demo.md", "content": "## 지켜야 할 것", "score": 1}]


def test_search_for_fetches_cards_named_in_rules(monkeypatch):
    results = iter([
        [{"source": "rules/house_demo.md", "content": "솔빛 `obj_iron_solbit`", "score": 1},
         {"source": "actions.md", "content": "예시 obj_sample_a", "score": 0.5}],
        [{"source": "rules/house_demo.md", "content": "솔빛 `obj_iron_solbit`", "score": 1},
         {"source": "objects/obj_iron_solbit.md", "content": "카드", "score": 0.5}]])
    monkeypatch.setattr(retrieval, "search", lambda q, top_k=6: next(results))
    queries, docs = retrieval.search_for("A", "아침")
    assert queries == ["A 아침 받는 약", "obj_iron_solbit"]
    assert [d["source"] for d in docs] == ["rules/house_demo.md", "actions.md", "objects/obj_iron_solbit.md"]


def test_parse_command_knows_what_people_are_called():
    """집안 규칙 표의 '부르는 말'(할머니, 할아버지)로도 사람을 알아본다. 둘 다 나오면 되묻게 None이다."""
    from src import planner
    assert planner.parse_command("나 할머니야, 아침약 줘")["person"] == "person_a"
    assert planner.parse_command("할아버지 저녁 약 좀 줘")["person"] == "person_b"
    assert planner.parse_command("A인데 아침약 줘")["person"] == "person_a"
    assert planner.parse_command("할머니랑 할아버지 아침약 줘")["person"] is None
