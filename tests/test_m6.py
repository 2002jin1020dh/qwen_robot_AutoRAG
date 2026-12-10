"""M6 음성: Agora가 부르는 /chat/completions. 실제 Agora, ngrok, 로봇 없이 가짜 Controller로 본다."""
import json
import threading
import time

import pytest
from fastapi.testclient import TestClient

from src import config, voice
from src.server import ASK_PERSON, FAILED, STOPPED

KEY = "test-key"
PLAN = "A님 아침약을 노란 바구니에 넣어 드릴게요."


class FakeCtl:
    """pose_gui.Controller처럼 busy, stop(), command(text, on_plan), result를 가진다."""

    def __init__(self, plan=None, end=None, delay=0.0, after=0.0, moves=True):
        self.busy, self.result, self.stopped, self.texts, self.moves = False, None, 0, [], moves
        self.plan, self.end, self.delay, self.after = plan, end, delay, after

    def stop(self):
        self.stopped += 1

    def command(self, text, on_plan=None):
        self.texts.append(text)
        time.sleep(self.delay)  # 칸 확인, 검색, Qwen 계획
        if self.plan:
            on_plan(self.plan)
            time.sleep(self.after)  # 로봇 실행
        self.result = {"message": self.end, "steps": [{"from": "S1"}] if self.plan and self.moves else []}
        self.busy = False


@pytest.fixture
def said(monkeypatch):
    monkeypatch.setattr(config, "LLM_SERVER_API_KEY", KEY)
    monkeypatch.setattr(config, "AGORA_MODE", "mock")
    out = []
    monkeypatch.setattr(voice.agent, "say", out.append)
    voice.talk.clear()
    voice._pending.update(text=None, t=0.0)
    return out


def ask(ctl, text, stream=True, key=KEY):
    client = TestClient(voice.make_public_app(ctl))
    r = client.post("/chat/completions", json={"model": "x", "stream": stream, "messages": [
        {"role": "system", "content": "무시"}, {"role": "user", "content": text}]},
        headers={"Authorization": f"Bearer {key}"} if key else {})
    if r.status_code != 200 or not stream:
        return r
    lines = [l.removeprefix("data: ") for l in r.text.split("\n\n") if l]
    assert lines[-1] == "[DONE]"
    chunks = [json.loads(l) for l in lines[:-1]]
    assert chunks[0]["choices"][0]["delta"]["role"] == "assistant" and chunks[-1]["choices"][0]["finish_reason"] == "stop"
    return "".join(c["choices"][0]["delta"].get("content", "") for c in chunks).strip()


def wait_for(cond, timeout=2.0):
    end = time.time() + timeout
    while not cond() and time.time() < end:
        time.sleep(0.02)
    return cond()


def test_needs_key(said, monkeypatch):
    assert ask(FakeCtl(), "A인데 아침약 줘", key=None).status_code == 401
    assert ask(FakeCtl(), "A인데 아침약 줘", key="wrong").status_code == 401
    monkeypatch.setattr(config, "LLM_SERVER_API_KEY", "")  # 키를 안 정했으면 아무도 못 부른다
    assert ask(FakeCtl(), "A인데 아침약 줘", key="").status_code == 401


def test_stop_skips_qwen_even_while_busy(said):
    ctl = FakeCtl()
    ctl.busy = True
    assert ask(ctl, "멈춰!") == STOPPED
    assert ctl.stopped == 1 and ctl.texts == []


def test_busy_refuses_new_command(said):
    ctl = FakeCtl()
    ctl.busy = True
    assert ask(ctl, "B야 저녁약") == voice.BUSY and ctl.texts == []


def test_quick_answer_without_filler(said):
    """되묻기처럼 바로 끝나는 대답은 '잠깐 확인해볼게요' 없이 그 말만 한다."""
    ctl = FakeCtl(end=ASK_PERSON)
    assert ask(ctl, "아침약 줘") == ASK_PERSON
    assert not ctl.busy and said == []


def test_plan_first_then_done_by_agent(said):
    """계획 안내는 이 요청으로 답하고, 로봇이 다 옮긴 뒤의 말은 에이전트가 따로 한다."""
    ctl = FakeCtl(plan=PLAN, end=PLAN, after=0.2)
    assert ask(ctl, "에이인데 아침약 줘") == PLAN
    assert ctl.texts == ["A인데 아침약 줘"]
    assert wait_for(lambda: said == [voice.DONE]) and not ctl.busy


def test_slow_plan_gives_filler_then_later(said, monkeypatch):
    monkeypatch.setattr(voice, "QUICK", 0.05)
    monkeypatch.setattr(voice, "WAIT", 0.1)
    ctl = FakeCtl(plan=PLAN, end=PLAN, delay=0.4)
    assert ask(ctl, "A인데 아침약 줘") == f"{voice.FILLER} {voice.LATER}"
    assert wait_for(lambda: said == [f"{PLAN} {voice.DONE}"])


def test_filler_then_plan(said, monkeypatch):
    monkeypatch.setattr(voice, "QUICK", 0.05)
    ctl = FakeCtl(plan=PLAN, end=PLAN, delay=0.2, after=0.1)
    assert ask(ctl, "A인데 아침약 줘") == f"{voice.FILLER} {PLAN}"
    assert wait_for(lambda: said == [voice.DONE])


def test_failure_and_stop_after_plan(said):
    fail = FAILED.format(names="아침 혈압약 A")
    ask(FakeCtl(plan=PLAN, end=fail, after=0.1), "A인데 아침약 줘")
    assert wait_for(lambda: said == [fail])
    said.clear()
    ctl = FakeCtl(plan=PLAN, end=STOPPED, after=0.1)  # 멈춰라고 한 사람에게는 이미 '멈췄어요'라고 답했다
    ask(ctl, "A인데 아침약 줘")
    assert wait_for(lambda: not ctl.busy) and time.sleep(0.05) is None and said == []


def test_error_is_spoken_plainly(said):
    ctl = FakeCtl(end="오류: Qwen 403")
    assert ask(ctl, "A인데 아침약 줘") == voice.ERROR


def test_non_stream_reply(said):
    r = ask(FakeCtl(end=ASK_PERSON), "아침약 줘", stream=False)
    assert r.status_code == 200 and r.json()["choices"][0]["message"]["content"] == ASK_PERSON


def test_turn_never_loses_the_end():
    """스트림이 계획을 가져가기 전에 결과까지 나오면, 스트림이 끝까지의 말을 한 번에 가져간다."""
    t = voice.Turn()
    t.set_plan(PLAN)
    assert t.finish(PLAN, moved=True) is None  # 스트림이 아직 기다리는 중이니 에이전트는 말하지 않는다
    assert t.take(0.01, give_up=True) == f"{PLAN} {voice.DONE}"


def test_normalize_names():
    assert voice.normalize("에이인데 아침약 줘") == "A인데 아침약 줘"
    assert voice.normalize("비 저녁약 줘") == "B 저녁약 줘"
    assert voice.normalize("비타민 줘") == "비타민 줘"
    assert voice.normalize("에이비씨") == "에이비씨"


def test_gui_voice_routes(monkeypatch):
    """음성 페이지는 자세 화면과 같은 토큰을 쓰고, mock에서는 시작을 거절하고 이유를 보인다."""
    from scripts import pose_gui
    monkeypatch.setattr(config, "AGORA_MODE", "mock")
    ctl = pose_gui.Controller.__new__(pose_gui.Controller)
    ctl.state, ctl.busy, ctl.last = "멈춤", False, {}

    class Cam:
        error = jpeg = frame = None
    client = TestClient(pose_gui.make_app(ctl, Cam(), lambda: None))
    page = client.get("/voice").text
    token = page.split('const TOKEN = "')[1].split('"')[0]
    assert len(token) > 20 and 'integrity="sha384-' in page
    assert client.post("/voice/start").status_code == 403  # 토큰 없는 요청
    r = client.post("/voice/start", headers={"X-Token": token})
    assert r.status_code == 502 and "AGORA_MODE" in r.json()["error"]
    assert client.get("/voice/state").json()["mode"] == "mock"


def test_no_done_when_nothing_moved(said):
    """빈 계획(줄 약이 없음, 모르는 약통만 있음)은 안내가 전부다. '다 넣었어요'라고 하지 않는다."""
    msg = "B님, 마그네슘 맑음이 트레이에 없어요."
    ctl = FakeCtl(plan=msg, end=msg, after=0.1, moves=False)
    assert ask(ctl, "B인데 아침약 줘") == msg
    assert wait_for(lambda: not ctl.busy) and time.sleep(0.05) is None and said == []


def test_answer_after_a_question_is_joined(said):
    """'나 B야'로 되물음에 답한 뒤 '저녁 약 줘'라고 하면 앞말과 합쳐서 B의 저녁약으로 본다."""
    from src.server import ASK_TIME
    ctl = FakeCtl(end=ASK_PERSON)
    ask(ctl, "나 지금 집에 가고 있으니까 약 준비해 줘")
    ctl.end = ASK_TIME
    ask(ctl, "나 B야, B.")
    ctl.end = PLAN
    ask(ctl, "저녁 약 준비해 줘.")
    assert ctl.texts[-1] == "나 지금 집에 가고 있으니까 약 준비해 줘 나 B야, B. 저녁 약 준비해 줘."
    ask(ctl, "A인데 아침약 줘")  # 다 갖춘 말 뒤에는 새로 시작한다
    assert ctl.texts[-1] == "A인데 아침약 줘"


def test_old_question_is_forgotten(said, monkeypatch):
    ctl = FakeCtl(end=ASK_PERSON)
    ask(ctl, "저녁 약 줘")
    monkeypatch.setattr(voice, "PENDING_S", 0.0)
    ask(ctl, "B인데 아침약 줘")
    assert ctl.texts[-1] == "B인데 아침약 줘"


def test_acknowledgement_does_not_call_the_robot(said):
    ctl = FakeCtl(end=ASK_PERSON)
    for t in ("응.", "알겠어.", "네, 고마워"):
        assert ask(ctl, t) == voice.ACK
    assert ctl.texts == []


def test_evidence_screen_follows_the_steps_of_the_current_command(monkeypatch, tmp_path):
    """근거 화면은 handle()이 남기는 단계 기록을 그대로 받아 보인다. 새 명령이 오면 앞 명령의 단계는 지운다."""
    from scripts import pose_gui
    from src import logger, vision as vis
    monkeypatch.setattr(logger, "LOG_DIR", tmp_path)
    monkeypatch.setattr(vis, "EMPTY_DIR", tmp_path)
    monkeypatch.setattr(logger, "listeners", [])
    ctl = pose_gui.Controller.__new__(pose_gui.Controller)
    ctl.state, ctl.busy, ctl.last = "멈춤", True, {}

    class Cam:
        error = jpeg = clean = frame = None
    client = TestClient(pose_gui.make_app(ctl, Cam(), lambda: None))
    first = logger.RunLog("A인데 아침약 줘")
    first.step("parse", intent="fetch", person="person_a", time="아침")
    first.step("slots", slots={"S1": "obj_iron_solbit", "S2": None, "S3": vis.UNKNOWN})
    s = client.get("/voice/state").json()
    assert set(s["live"]["steps"]) == {"input", "parse", "slots"} and s["rules"]["person_a"]["name"] == "A"
    assert s["objects"]["obj_iron_solbit"] and s["baskets"]["basket_yellow"] == "노란 바구니"
    logger.RunLog("B인데 저녁약 줘")
    assert set(client.get("/voice/state").json()["live"]["steps"]) == {"input"}
    assert client.get("/frame.jpg?clean=1").status_code == 204  # 카메라 장면이 아직 없다


def test_call_line_shows_qwen_and_autorag_calls(monkeypatch):
    """영상에서 실제 호출이 보이도록 터미널에 찍는 줄. 모의 검색은 AutoRAG 호출이라고 적지 않는다."""
    from scripts.pose_gui import call_line
    from src import config
    monkeypatch.setattr(config, "AUTORAG_MODE", "mock")
    assert call_line({"step": "retrieval", "t_ms": 1, "queries": ["q"], "hits": [["a.md", 0]]}, {}).startswith("[검색 모의] 'q' → a.md")
    monkeypatch.setattr(config, "AUTORAG_MODE", "lite")
    steps = {"parse": {"t_ms": 0}, "slots": {"t_ms": 3000}}
    r = {"step": "retrieval", "t_ms": 4500, "queries": ["A 아침 받는 약"], "hits": [["rules/house_demo.md", 1.0], ["rules/house_demo.md", 0.9], ["objects/obj_iron_solbit.md", 0.5]]}
    assert call_line(r, steps) == "[AutoRAG] autorag lite retrieve 'A 아침 받는 약' → rules/house_demo.md, objects/obj_iron_solbit.md (1.5초)"
    p = {"step": "plan", "t_ms": 7000, "model": "qwen3.7-plus", "ms": 2300, "tokens": 2257, "violations": [],
         "plan": {"steps": [{"object": "obj_iron_solbit", "from": "S1", "to": "basket_yellow"}]}}
    assert call_line(p, steps) == "[Qwen] qwen3.7-plus 계획 → obj_iron_solbit S1→basket_yellow | 검증 통과 (2.3초, 2257토큰)"
    assert call_line({"step": "plan", "t_ms": 1, "model": "mock"} | {"plan": "JSON 아님", "violations": ["x"]}, steps).endswith("검증 위반 1건 (0.0초, 0토큰)")
    assert call_line({"step": "parse", "t_ms": 0}, {}) is None
