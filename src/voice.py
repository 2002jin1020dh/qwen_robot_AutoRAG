"""음성 (M6). Agora 대화형 AI의 LLM 자리에 우리 서버를 넣는다.

마이크(브라우저) → Agora 클라우드(STT ko-KR, TTS MiniMax) → 공개 주소(ngrok) → :8766 /chat/completions → server.handle → 로봇

- 판단은 전부 Qwen(server.handle)이 한다. Agora 쪽 LLM은 쓰지 않는다.
- 정지 말은 Qwen을 거치지 않고 바로 멈춘다. 로봇이 움직이는 중에도 받는다.
- 로봇은 요청과 따로 움직인다. 이 요청으로는 계획 안내까지만 답하고, 다 옮긴 결과는 Agora say로 에이전트가 먼저 말한다.
  사용자가 말을 끊으면 Agora가 요청을 끊는데, 그래도 로봇이 반쯤 집은 채로 서지 않게 하기 위해서다.
- 공개 포트(8766)에는 /chat/completions 하나만 있고 LLM_SERVER_API_KEY가 있어야 한다. 로봇 버튼이 있는 화면(8765)은 공개하지 않는다.
에이전트 시작 부분은 ~/로키드안경/agent.py(맥북 agent/server/src 사본)에서 한국어 설정만 가져왔다.
"""
import asyncio
import atexit
import json
import random
import re
import secrets
import shutil
import subprocess
import threading
import time
import uuid
from collections import deque
from pathlib import Path

import httpx
from fastapi import FastAPI, Header
from fastapi.responses import JSONResponse, StreamingResponse

from src import config, planner
from src.config import ROOT
from src.server import STOPPED

PUBLIC_PORT = 8766
MODEL = "qwen-robot"  # Agora가 요청에 그대로 실어 보내는 이름일 뿐이다. 실제 모델은 .env의 Qwen 설정
QUICK = 1.0  # 이 안에 답이 나오면(되묻기, 거절) "잠깐 확인해볼게요" 없이 바로 답한다
WAIT = 25.0  # 계획 안내를 기다리는 최대 시간. 넘으면 끝나고 알려 준다고 말하고 요청을 닫는다
GREETING = "안녕하세요. 누구 약을 언제 드릴지 말씀해 주세요."
FILLER = "잠깐 확인해볼게요."
LATER = "조금 걸리네요. 끝나면 알려 드릴게요."
BUSY = "지금 다른 약을 챙기는 중이에요. 멈추려면 멈춰라고 말씀해 주세요."
DONE = "다 넣었어요."
ERROR = "문제가 생겨서 지금은 못 드려요. 화면을 확인해 주세요."
FAILURE = "잠시 문제가 생겼어요. 다시 말씀해 주세요."  # Agora가 우리 서버에 닿지 못할 때 대신 말한다
ACK = "네."  # "응", "알겠어" 같은 맞장구에는 로봇을 부르지 않고 짧게 답한다
PENDING_S = 60.0  # 되물은 뒤 이 시간 안에 온 말만 앞말과 합친다

talk = deque(maxlen=40)  # 음성 화면 자막: {"who": "user" | "robot", "text", "t"}


def _note(who: str, text: str) -> str:
    talk.append({"who": who, "text": text, "t": time.time()})
    print(f"[음성] {'사람' if who == 'user' else '로봇'}: {text}", flush=True)
    return text


def normalize(text: str) -> str:
    """한국어 음성 인식은 사람 이름 A, B를 '에이', '비'로 적는다. 낱말로 쓰인 것만 바꾼다('비타민'은 그대로).
    shortcut: 이름이 A, B일 때만 맞다. 집안 규칙에 다른 이름이 생기면 규칙 문서에 '부르는 말'을 두고 거기서 읽는다."""
    after = r"(?=\s|[,.?!]|인데|이야|야|가|는|한테|님|꺼|거|$)"
    text = re.sub(rf"(?<![가-힣A-Za-z])에이{after}", "A", text)
    return re.sub(rf"(?<![가-힣A-Za-z])비{after}", "B", text)


def user_text(body: dict) -> str:
    """OpenAI 형식 요청에서 마지막 사용자 말. content는 문자열이거나 [{"type": "text", "text"}] 목록이다."""
    for m in reversed(body.get("messages") or []):
        if isinstance(m, dict) and m.get("role") == "user":
            c = m.get("content")
            if isinstance(c, list):
                c = " ".join(p.get("text", "") for p in c if isinstance(p, dict))
            return normalize(str(c or "").strip())[:300]
    return ""


class Turn:
    """명령 하나의 대답 자리. 대답 요청(스트림)과 명령 스레드가 함께 본다. 누가 무엇을 말할지는 잠금 안에서 정한다."""

    def __init__(self):
        self.cv = threading.Condition()
        self.plan = self.end = None
        self.moved = False  # 실제로 옮긴 단계가 있었나
        self.taken = None  # 스트림이 들려준 것: "plan" | "end"
        self.gave_up = False  # 스트림이 기다리다 LATER로 끝났다

    def set_plan(self, message: str):
        with self.cv:
            self.plan = message
            self.cv.notify_all()

    def take(self, timeout: float, give_up: bool) -> str | None:
        """스트림 쪽. 결과가 이미 나왔으면 끝까지의 말을, 계획만 나왔으면 계획 안내를 가져간다. 아무것도 없으면 None."""
        with self.cv:
            self.cv.wait_for(lambda: self.plan is not None or self.end is not None, timeout)
            if self.end is not None:
                self.taken = "end"
                return _whole(self.plan, self.end, self.moved)
            if self.plan is not None:
                self.taken = "plan"
                return self.plan
            self.gave_up = give_up
            return None

    def finish(self, end: str, moved: bool) -> str | None:
        """명령 스레드 쪽. 결과를 놓고, 스트림이 이미 닫혀서 에이전트가 따로 말해야 할 것을 돌려준다."""
        with self.cv:
            self.end, self.moved = end, moved
            self.cv.notify_all()
            if self.taken == "plan":
                return _after(self.plan, end, moved)
            return _whole(self.plan, end, moved) if self.gave_up else None  # 아직 기다리는 스트림은 스스로 가져간다


def _after(plan: str, end: str, moved: bool) -> str | None:
    """계획 안내를 들려준 뒤에 더 할 말. 멈췄으면 이미 '멈췄어요'라고 답했고, 옮긴 게 없으면(빈 계획) 안내가 전부다."""
    if end == STOPPED:
        return None
    if end != plan:  # 실행 중 문제(못 꺼낸 약)
        return end
    return DONE if moved else None


def _whole(plan: str | None, end: str, moved: bool = False) -> str:
    if plan is None or end == STOPPED:
        return end
    after = _after(plan, end, moved)
    return f"{plan} {after}" if after else plan


def reply(ctl, text: str):
    """한 턴의 대답을 말 조각으로 내놓는 생성기. ctl은 자세 화면의 Controller(busy, stop(), command(), result)."""
    _note("user", text)
    if planner.parse_command(text)["intent"] == "stop":  # 키워드로만 본다. Qwen을 부르지 않는다
        ctl.stop()
        yield _note("robot", STOPPED)
        return
    if ctl.busy:
        yield _note("robot", BUSY)
        return
    text, ack = _with_pending(text)
    if ack:
        yield _note("robot", ACK)
        return
    ctl.busy = True  # 스레드가 뜨기 전에 두 번째 말이 와도 하나만 받는다
    turn = Turn()
    threading.Thread(target=_run, args=(ctl, text, turn), daemon=True).start()
    msg = turn.take(QUICK, give_up=False)
    if msg is None:
        yield _note("robot", FILLER)
        msg = turn.take(WAIT, give_up=True) or LATER
    yield _note("robot", msg)


_pending = {"text": None, "t": 0.0}  # 되물은 말. 이어서 온 대답과 합친다("나 B야" 다음에 "저녁약 줘")


def _with_pending(text: str) -> tuple[str, bool]:
    """(handle에 넘길 말, 맞장구라서 그냥 넘길지). 되물은 지 PENDING_S초 안에 온 말은 앞말 뒤에 붙인다.
    사람도 시간대도 '약'도 없는 말("응", "알겠어")은 되물은 게 없으면 맞장구로 보고 로봇을 부르지 않는다."""
    pending = _pending["text"] if time.time() - _pending["t"] < PENDING_S else None
    merged = f"{pending} {text}" if pending else text
    cmd = planner.parse_command(merged)
    if not pending and not cmd["person"] and not cmd["time"] and "약" not in text:
        return text, True
    complete = cmd["person"] and cmd["time"]
    _pending.update(text=None if complete else merged, t=time.time())  # 아직 모자라면 handle이 다시 묻는다
    return merged, False


def _run(ctl, text: str, turn: Turn):
    ctl.command(text, on_plan=turn.set_plan)  # 오류도 result에 남기고 busy를 푼다
    end = ctl.result["message"]
    later = turn.finish(ERROR if end.startswith("오류:") else end, moved=bool(ctl.result.get("steps")))
    if later:
        agent.say(_note("robot", later))


def _sse(pieces, cid: str):
    def chunk(delta: dict, finish=None) -> str:
        data = {"id": cid, "object": "chat.completion.chunk", "created": int(time.time()), "model": MODEL,
                "choices": [{"index": 0, "delta": delta, "finish_reason": finish}]}
        return f"data: {json.dumps(data, ensure_ascii=False)}\n\n"

    yield chunk({"role": "assistant", "content": ""})
    for p in pieces:
        yield chunk({"content": p + " "})
    yield chunk({}, "stop")
    yield "data: [DONE]\n\n"


def make_public_app(ctl) -> FastAPI:
    """ngrok으로 공개하는 앱. Agora 클라우드만 부른다."""
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    @app.post("/chat/completions")
    def chat(body: dict, authorization: str = Header("")):  # 동기 함수: 대답을 기다리는 동안 서버 루프를 막지 않는다
        key = config.LLM_SERVER_API_KEY.encode()
        if not key or not secrets.compare_digest(authorization.encode(), b"Bearer " + key):
            return JSONResponse({"error": "unauthorized"}, status_code=401)
        text = user_text(body)
        if not text:
            return JSONResponse({"error": "no user message"}, status_code=400)
        cid = f"chatcmpl-{uuid.uuid4().hex}"
        if body.get("stream"):
            return StreamingResponse(_sse(reply(ctl, text), cid), media_type="text/event-stream")
        content = " ".join(reply(ctl, text))
        return {"id": cid, "object": "chat.completion", "created": int(time.time()), "model": MODEL,
                "choices": [{"index": 0, "message": {"role": "assistant", "content": content}, "finish_reason": "stop"}]}

    return app


_ngrok = None


def public_url() -> str:
    """Agora가 부를 공개 주소. PUBLIC_BASE_URL이 없으면 ngrok http 8766을 띄우고 그 주소를 읽는다."""
    global _ngrok
    if config.PUBLIC_BASE_URL:
        return config.PUBLIC_BASE_URL.rstrip("/")
    exe = shutil.which("ngrok") or str(Path.home() / ".local" / "bin" / "ngrok")
    if _ngrok is None or _ngrok.poll() is not None:
        (ROOT / "logs").mkdir(exist_ok=True)
        log = open(ROOT / "logs" / "ngrok.log", "w")
        _ngrok = subprocess.Popen([exe, "http", str(PUBLIC_PORT), "--log", "stdout"], stdout=log, stderr=subprocess.STDOUT)
        atexit.register(_ngrok.terminate)
    for _ in range(40):
        try:  # 4040은 ngrok 로컬 API. 다른 ngrok(로키드 서버)이 떠 있으면 그쪽 터널이 보이므로 포트로 골라낸다
            for t in httpx.get("http://127.0.0.1:4040/api/tunnels", timeout=1).json()["tunnels"]:
                if t["public_url"].startswith("https://") and t["config"]["addr"].endswith(f":{PUBLIC_PORT}"):
                    return t["public_url"]
        except (httpx.HTTPError, KeyError, ValueError):
            pass
        if _ngrok.poll() is not None:
            raise RuntimeError("ngrok이 꺼졌습니다. logs/ngrok.log에 ERR_NGROK_334가 있으면 다른 기기나 로키드 서버가 같은 주소를 쓰는 중입니다")
        time.sleep(0.5)
    raise RuntimeError("ngrok 주소를 20초 안에 받지 못했습니다. logs/ngrok.log를 확인하세요")


class Agent:
    """Agora 대화 에이전트 하나. 화면(8765)의 [음성 시작]이 켜고 [음성 끝]이 끈다."""

    def __init__(self):
        self.session = self.loop = None

    async def start(self) -> dict:
        """에이전트를 켜고, 브라우저가 같은 채널에 들어갈 값을 돌려준다."""
        if config.AGORA_MODE != "real":
            raise RuntimeError("AGORA_MODE=mock 입니다. AGORA_MODE=real로 켜야 음성이 됩니다")
        if not (config.AGORA_APP_ID and config.AGORA_APP_CERTIFICATE and config.LLM_SERVER_API_KEY):
            raise RuntimeError(".env에 AGORA_APP_ID, AGORA_APP_CERTIFICATE, LLM_SERVER_API_KEY가 있어야 합니다")
        from agora_agent import Area, AsyncAgora
        from agora_agent.agentkit import Agent as AgoraAgent
        from agora_agent.agentkit.token import generate_client_token
        from agora_agent.agentkit.vendors import AresSTT, MiniMaxTTS, OpenAI

        await self.stop()
        url = await asyncio.to_thread(public_url)
        channel = f"qwen-{int(time.time())}-{random.randint(1000, 9999)}"
        uid, agent_uid = random.randint(1000, 9999999), random.randint(10000000, 99999999)
        agent = AgoraAgent(
            client=AsyncAgora(area=Area.AP, app_id=config.AGORA_APP_ID, app_certificate=config.AGORA_APP_CERTIFICATE),
            greeting=GREETING, failure_message=FAILURE, max_history=10,
            turn_detection={  # 로키드에서 맞춘 한국어 값. 한국어는 의미 기반 말 끝 판정이 없어 VAD만 쓴다
                "language": "ko-KR",
                "config": {"speech_threshold": 0.5,
                           "start_of_speech": {"mode": "vad", "vad_config": {"interrupt_duration_ms": 160, "prefix_padding_ms": 300}},
                           "end_of_speech": {"mode": "vad", "vad_config": {"silence_duration_ms": 480}}}},
        )
        llm = OpenAI(api_key=config.LLM_SERVER_API_KEY, base_url=f"{url}/chat/completions", model=MODEL,
                     greeting_message=GREETING, failure_message=FAILURE)
        agent = (agent.with_stt(AresSTT(keywords=["아침", "점심", "저녁", "약", "멈춰", "에이", "비", "할머니", "할아버지"]))
                 .with_llm(llm).with_tts(MiniMaxTTS(model="speech-2.8-turbo", voice_id="Korean_SweetGirl")))
        session = agent.create_async_session(channel=channel, agent_uid=str(agent_uid), remote_uids=[str(uid)],
                                             idle_timeout=30, expires_in=3600)
        await session.start()
        self.session, self.loop = session, asyncio.get_running_loop()
        _note("robot", GREETING)
        return {"app_id": config.AGORA_APP_ID, "channel": channel, "uid": uid,
                "token": generate_client_token(config.AGORA_APP_ID, config.AGORA_APP_CERTIFICATE, channel, uid)}

    async def stop(self):
        session, self.session = self.session, None
        if session:
            try:
                await session.stop()
            except Exception as e:  # 이미 Agora 쪽에서 끝난 대화(idle_timeout)면 실패해도 된다
                print(f"[음성] 에이전트 끄기 실패: {e}", flush=True)

    def say(self, text: str):
        """명령 스레드에서 부른다. 켜진 대화가 없으면(mock, 꺼짐) 화면 자막에만 남는다."""
        if self.session is None:
            return
        fut = asyncio.run_coroutine_threadsafe(self.session.say(text, priority="APPEND"), self.loop)
        fut.add_done_callback(lambda f: f.exception() and print(f"[음성] 말하기 실패: {f.exception()}", flush=True))


agent = Agent()
