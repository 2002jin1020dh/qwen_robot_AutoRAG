"""명령 하나를 처리하는 흐름: 의도 → 칸 확인 → 검색 → 계획 → 검증(실패하면 재계획 1회) → 실행 → 성공 확인(실패하면 재시도 1회).
cli.py와 Agora용 OpenAI 호환 /chat/completions(M6)가 같은 handle()을 쓴다."""
from src import config, planner, retrieval, robot, validator, vision
from src.knowledge import load_cards, load_rules
from src.logger import RunLog

ASK_PERSON = "누구 약인지 같이 말씀해 주세요. 예: 할머니 아침약 줘"
ASK_TIME = "아침, 점심, 저녁 중 언제 약인지 말씀해 주세요."
REFUSE = "계획이 집안 규칙과 맞지 않아서 이번에는 드리지 않을게요. 다시 말씀해 주세요."
STOPPED = "멈췄어요."
FAILED = "꺼내지 못한 약이 있어요: {names}. 약통이 칸에 바로 놓여 있는지 봐 주세요."


def handle(text: str, slots: dict | None = None, on_plan=None) -> dict:
    """{"message": 들려줄 말, "plan", "violations", "executed", "sources"}. slots를 주면 카메라 대신 쓴다(평가용).
    on_plan(말)은 검증을 통과한 계획의 안내 말로, 로봇이 움직이기 직전에 부른다(음성은 이것을 먼저 들려준다)."""
    log = RunLog(text)
    try:
        return _handle(text, slots, log, on_plan)
    except Exception as e:
        log.step("error", error=repr(e))
        raise


def _handle(text: str, slots: dict | None, log: RunLog, on_plan=None) -> dict:
    cmd = planner.parse_command(text)
    log.step("parse", **cmd)
    if cmd["intent"] == "stop":  # 정지는 검색과 계획을 건너뛴다
        log.step("execute", done=[robot.stop()])
        return {"message": STOPPED}
    robot.resume()  # 새 명령이 오면 정지를 푼다. 계획하는 동안 들어온 정지는 남아서 실행을 막는다
    if not cmd["person"] or not cmd["time"]:
        msg = ASK_TIME if cmd["person"] else ASK_PERSON
        log.step("clarify", message=msg)
        return {"message": msg}

    detail = {}
    if not slots:
        if not robot.home():  # 손목 카메라 사진은 관찰 자세에서만 찍는다
            return {"message": STOPPED}
        slots, detail = vision.read_slots()
    log.step("slots", slots=slots, **detail)
    queries, docs = retrieval.search_for(load_rules()[cmd["person"]]["name"], cmd["time"])
    sources = {d["source"] for d in docs}
    log.step("retrieval", queries=queries, hits=[[d["source"], d["score"]] for d in docs])

    retry = None
    for attempt in (1, 2):
        plan, meta = planner.plan(text, cmd, slots, docs, retry)
        violations = validator.check(plan, person=cmd["person"], time=cmd["time"], slots=slots, sources=sources)
        log.step("plan", attempt=attempt, plan=plan, violations=violations, **meta)
        if not violations:
            break
        retry = (plan, violations)
    else:
        log.step("refuse", message=REFUSE)
        return {"message": REFUSE, "plan": plan, "violations": violations, "sources": sorted(sources)}

    if on_plan:
        on_plan(plan["message"])
    done, problem = _execute(plan["steps"], log)
    return {"message": problem or plan["message"], "plan": plan, "violations": [], "executed": done, "sources": sorted(sources)}


def _execute(steps: list[dict], log: RunLog) -> tuple[list[str], str | None]:
    """(실행한 동작, 문제가 있으면 들려줄 말). 실행한 뒤 꺼낸 칸이 비었는지 사진으로 확인하고, 아직 찬 칸의 단계만 1회 다시 한다."""
    done = []
    for attempt in (1, 2):
        done += robot.run(steps)
        log.step("execute", attempt=attempt, done=done)
        if done[-1] == "stop":
            return done, STOPPED
        if config.CAMERA_MODE != "real" or not steps:  # mock 카메라는 로봇이 옮긴 것을 모른다
            return done, None
        after, detail = vision.read_slots()
        steps = [s for s in steps if after[s["from"]]]
        log.step("verify", attempt=attempt, slots=after, failed=[s["object"] for s in steps], **detail)
        if not steps:
            return done, None
    return done, FAILED.format(names=", ".join(load_cards()[s["object"]]["이름"] for s in steps))
