"""자세 기록 화면 (M4). 브라우저에서 손목 카메라를 보면서 리더 암으로 팔로워를 움직이고, 버튼으로 자세를 저장하거나 가 본다.
.env에 ROBOT_MODE=real, ROBOT_PORT, LEADER_PORT가 있어야 한다. 손목 카메라 미리보기(ffplay)는 먼저 닫는다.

python -m scripts.pose_gui                브라우저가 http://127.0.0.1:8765 를 연다
python -m scripts.pose_gui --no-browser   브라우저를 새로 열지 않는다 (열려 있던 페이지가 새로 고친다)

- 켜면 팔은 지금 자세를 유지한다. [리더 따라가기]를 누르면 팔로워가 리더 자세로 천천히 간 뒤 리더를 따라 움직인다.
- [저장]은 지금 보낸 관절값을 data/poses.yaml에 쓴다. [가 보기]는 따라가기를 멈추고 그 자세로 천천히 간다.
- [정지]나 스페이스바는 움직임을 멈추고 그 자리를 유지한다. [끝내기]를 누르면 앉은 자세로 천천히 돌아간 뒤 토크가 꺼진다.
(이 conda 환경의 Tk는 한글 글꼴을 못 써서 창 대신 브라우저 화면으로 만들었다)
"""
import queue
import secrets
import sys
import threading
import time
import webbrowser

import cv2
import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response

from scripts.record_poses import save
from src import config, logger, robot, vision, voice
from src.config import ROOT
from src.knowledge import load_cards
from src.logger import call_line
from src.server import handle

PORT = 8765
WHERE = {"S1": "로봇에 가까운 칸", "S2": "가운데 칸", "S3": "로봇에서 먼 칸"}
SPOT = {"S1": "바구니 안 로봇에 가까운 쪽", "S2": "바구니 가운데", "S3": "바구니 안 로봇에서 먼 쪽"}
BASKET = {"basket_yellow": "노란", "basket_gray": "회색"}


def steps() -> list[dict]:
    """기록할 순서대로 [{"name", "title", "hint"}]. 칸마다 잡기 자세를 먼저 잡고 그대로 들어 올린 자세를 저장하는 순서다."""
    poses, grasps = robot.required()
    obj = {c["기본 자리"]: c["이름"] for c in load_cards().values()}
    out = [{"name": "home", "title": "관찰 자세", "hint": "카메라에 세 칸이 위에서 다 보이게. 트레이는 노란 선 위쪽에"}]
    out += [{"name": g, "title": "그리퍼 벌림", "hint": "약통보다 1cm쯤 넓게 벌린 상태. 그리퍼 값만 저장되고 팔 위치는 상관없음"} for g in grasps]
    for s in vision.SLOTS:
        out += [{"name": f"{s}_grasp", "title": f"{s} 잡기 직전", "hint": f"{WHERE[s]}({obj.get(s, '빈 칸')}). 벌린 손가락이 약통 양옆에 오게"},
                {"name": f"{s}_above", "title": f"{s} 위", "hint": "잡기 직전 자세에서 그대로 위로. 약통 바닥이 칸 벽을 넘는 높이"}]
        # 칸을 하나 하고 나면 바로 그 통의 바구니 자리까지 해서 한 번 옮겨 볼 수 있게 한다
        out += [{"name": f"{b}_{s}_above", "title": f"{BASKET[b]} 바구니 · {s} 통 자리 위",
                 "hint": f"{s} 통을 놓을 자리. {SPOT[s]}. 자리끼리 중심을 7cm쯤 띄워 벌린 손가락이 옆 통에 닿지 않게"}
                for b in BASKET]
    assert {x["name"] for x in out} == set(poses + grasps), "문서에서 뽑은 자세와 화면 목록이 다르다"
    return out


class Controller:
    """로봇 스레드. 화면과는 jobs 큐로만 주고받는다. 따라가지 않을 때도 지금 명령을 계속 보내 자세를 유지한다."""

    def __init__(self, leader):
        self.leader = leader
        self.jobs = queue.Queue()
        self.following = False
        self.running = True
        self.state = "멈춤 (자세 유지)"
        self.last = robot.send({})
        self.measured, self.ticks = {}, 0
        self.busy = False  # 자세로 가는 중. 이때는 저장과 가 보기를 막는다
        self.result = None  # 마지막 명령의 결과 (말, 계획, 위반, 걸린 시간)

    def loop(self):
        while self.running:
            t = time.perf_counter()
            self.tick()
            time.sleep(max(0.0, 1 / robot.HZ - (time.perf_counter() - t)))

    def tick(self):
        try:
            if not self.jobs.empty():
                self._do(*self.jobs.get())
            self.last = robot.send(self.leader.get_action() if self.following else {})
            self.ticks += 1
            if self.ticks % 10 == 0:  # 실제 위치는 1초에 5번만 읽는다
                self.measured = robot.observe()
        except Exception as e:  # 오류가 나면 따라가기를 멈추고 화면에 보인다
            self.following = False
            self.state = f"오류: {e}"
            print(self.state, flush=True)

    def _do(self, kind: str, name: str | None = None):
        if kind == "save":
            save(name, self.last)
            self.state = f"{name} 저장함"
            return
        self.following, self.busy = False, True
        robot.resume()
        try:
            self._move(kind, name)
        finally:
            self.busy = False

    def _move(self, kind: str, name: str | None):
        if kind == "follow":
            if self.leader is None:
                self.state = "리더 암이 연결되지 않아 따라가기를 할 수 없습니다 (자세 유지)"
                return
            self.state = "리더 자세로 천천히 가는 중... 리더를 움직이지 마세요"
            self.following = robot.move_to(self.leader.get_action())
            self.state = "리더를 따라가는 중" if self.following else "멈춤 (자세 유지)"
        elif kind == "grip":  # 그 자리에서 그리퍼만 벌리거나 닫는다
            p = robot.load_poses()
            target = {robot.GRIPPER: robot.CLOSED if name == "close" else p["grasps"]["grasp_medium"]}
            self.state = "그리퍼 닫는 중..." if name == "close" else "그리퍼 벌리는 중..."
            self.state = ("그리퍼 닫음" if name == "close" else "그리퍼 벌림") + " (자세 유지)" if robot.move_to(target) else "멈춤 (자세 유지)"
        elif kind == "pick":  # 실제 명령 때와 같은 순서로 한 번 집어 옮긴다
            slot, basket = name.split(":")
            card = next(c for c in load_cards().values() if c["기본 자리"] == slot)
            self.state = f"집기 시험 중... {slot} → {basket}"
            # 실제 명령처럼 관찰 자세에서 출발한다. 앉은 자세에서 칸으로 바로 가면 트레이를 쓸고 지나갈 수 있다
            done = robot.run([{"object": card["ID"], "from": slot, "to": basket, "grasp": card["잡기 방식"]}]) if robot.home() else ["stop"]
            self.state = "집기 시험 끝 (관찰 자세)" if done[-1] == "home" else "멈춤 (자세 유지)"
        elif kind == "rest":  # 전원을 끌 때 앉는 자세: 모든 관절 0도, 그리퍼 닫힘
            self.state = "앉은 자세로 가는 중..."
            self.state = "앉은 자세 (자세 유지, 이제 전원을 꺼도 됨)" if robot.move_to(dict.fromkeys(robot._last, 0.0)) else "멈춤 (자세 유지)"
        elif kind == "snap":  # 기준 사진: 빈 트레이(name 없음), 원래 약통이 제자리에 놓인 트레이(name="full"). 관찰 자세에서 찍는다
            self.state = "관찰 자세로 가는 중... " + ("트레이는 비워 두세요" if name is None else "약통 3개를 제자리에 두세요")
            if not robot.home():
                self.state = "멈춤 (자세 유지)"
                return
            vision.EMPTY_DIR.mkdir(parents=True, exist_ok=True)
            cv2.imwrite(str(vision.EMPTY_DIR / ("empty.jpg" if name is None else "full.jpg")), vision.latest())
            self.state = ("빈 트레이" if name is None else "원래 약통") + " 사진 저장함 (관찰 자세 유지)"
        elif kind == "go":
            p = robot.load_poses()
            target = p["poses"][name] if name in p["poses"] else {robot.GRIPPER: p["grasps"][name]}
            self.state = f"{name}(으)로 가는 중..."
            self.state = f"{name}에 왔음 (자세 유지)" if robot.move_to(target) else "멈춤 (자세 유지)"

    def command(self, text: str, on_plan=None):
        """말 한마디로 전체 흐름(검색 → Qwen 계획 → 검증 → 실행)을 돈다. CLI와 같은 server.handle을 부른다.
        따로 도는 스레드에서 부른다. Qwen을 기다리는 동안에도 로봇 스레드가 자세 유지 명령을 계속 보낸다."""
        self.following = False
        self.state = f"명령 처리 중: {text}"
        t = time.perf_counter()
        try:
            r = handle(text, on_plan=on_plan)
            plan = r.get("plan") or {}
            self.result = {"text": text, "message": r["message"], "seconds": round(time.perf_counter() - t, 1),
                           "steps": plan.get("steps", []), "violations": r.get("violations", []),
                           "executed": r.get("executed", []), "sources": r.get("sources", [])}
            self.state = f"명령 끝: {r['message']}"
        except Exception as e:  # Qwen이나 검색 오류도 화면에 보인다
            self.result = {"text": text, "message": f"오류: {e}", "seconds": round(time.perf_counter() - t, 1)}
            self.state = f"오류: {e}"
        finally:
            print(f"명령: {text} → {self.state}", flush=True)
            self.busy = False

    def stop(self):
        """화면 스레드에서 바로 부른다. 가는 중이면 다음 주기에 멈춘다."""
        self.following = False
        robot.stop()
        self.state = "멈춤 (자세 유지)"


class Camera:
    """손목 카메라를 따로 읽어 최신 장면을 JPEG로 들고 있는다."""

    def __init__(self):
        self.jpeg, self.clean, self.frame, self.error, self.running = None, None, None, None, True
        self.thread = threading.Thread(target=self._loop, daemon=True)
        self.thread.start()

    def close(self):
        """카메라를 놓는다. 읽는 중에 프로그램이 꺼지면 OpenCV가 프로세스를 죽여서 로봇 정리가 건너뛰어진다."""
        self.running = False
        self.thread.join(timeout=2)

    def _loop(self):
        cap = cv2.VideoCapture(vision.camera_source())
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
        while self.running:
            ok, f = cap.read()
            if not ok:
                self.error = "카메라를 열 수 없습니다. 미리보기(ffplay) 창이 켜져 있으면 닫고 다시 켜 주세요."
                break
            self.frame = f  # 원래 크기 장면. 칸 판정과 기준 사진은 이것을 쓴다
            f = cv2.resize(f, (960, 540))
            self.clean = cv2.imencode(".jpg", f, [cv2.IMWRITE_JPEG_QUALITY, 80])[1].tobytes()  # 근거 화면용(안내선 없음)
            cv2.line(f, (0, 360), (960, 360), (0, 220, 255), 2)  # 트레이를 이 선 위쪽(화면 위 2/3)에 두면 손가락에 안 가린다
            self.jpeg = cv2.imencode(".jpg", f, [cv2.IMWRITE_JPEG_QUALITY, 80])[1].tobytes()
        cap.release()


def make_app(ctl, cam, on_quit) -> FastAPI:
    app = FastAPI()
    token = secrets.token_urlsafe(32)  # 이 화면을 연 페이지만 로봇을 움직이게 한다

    @app.middleware("http")
    async def same_page_only(request: Request, call_next):
        """브라우저에 열린 다른 사이트가 이 주소로 요청을 보내 로봇을 움직이지 못하게 막는다.
        Host를 확인해 DNS 리바인딩을 막고, 움직이는 요청은 페이지에 심은 토큰을 사용자 헤더로 받아야 한다(다른 사이트는 이 헤더를 못 붙인다)."""
        if request.headers.get("host") not in (f"127.0.0.1:{PORT}", f"localhost:{PORT}", "testserver"):
            return JSONResponse({"ok": False}, status_code=403)
        if request.method == "POST" and not secrets.compare_digest(request.headers.get("x-token", ""), token):
            return JSONResponse({"ok": False, "reload": True}, status_code=403)
        return await call_next(request)

    @app.get("/")
    def index():  # 요청마다 읽어서, 화면만 고쳤을 때는 프로그램을 다시 켜지 않고 새로 고침만 하면 된다
        return HTMLResponse((ROOT / "scripts" / "pose_gui.html").read_text(encoding="utf-8").replace("__TOKEN__", token))

    @app.get("/state")
    def state():
        p = robot.load_poses()
        return {"session": token, "state": ctl.state, "following": ctl.following, "busy": ctl.busy, "camera_error": cam.error,
                "result": ctl.result, "modes": f"Qwen {config.QWEN_MODE} · 검색 {config.AUTORAG_MODE} · 카메라 {config.CAMERA_MODE}",
                "joints": {k.removesuffix(".pos"): round(v, 1) for k, v in ctl.last.items()},
                "measured": {k.removesuffix(".pos"): round(v, 1) for k, v in ctl.measured.items()},
                "steps": [{**x, "saved": x["name"] in p["poses"] or x["name"] in p["grasps"]} for x in steps()]}

    @app.post("/job/{kind}")
    def job(kind: str, name: str | None = None):
        poses, grasps = robot.required()
        baskets = {p["basket"] for p in robot.load_rules().values()}
        ok = {"follow": name is None, "rest": name is None, "snap": name in (None, "full"), "save": name in poses + grasps, "go": name in poses + grasps,
              "grip": name in ("open", "close"),
              "pick": name in [f"{s}:{b}" for s in vision.SLOTS for b in baskets]}
        if not ok.get(kind):
            return JSONResponse({"ok": False}, status_code=400)
        ctl.jobs.put((kind, name) if name else (kind,))
        print(f"작업 받음: {kind} {name or ''}", flush=True)
        return {"ok": True}

    @app.post("/command")
    def command(text: str):
        text = text.strip()
        if not 0 < len(text) <= 200:
            return JSONResponse({"ok": False}, status_code=400)
        if ctl.busy:  # 앞 명령이나 동작이 끝나기 전에는 받지 않는다
            return JSONResponse({"ok": False, "busy": True}, status_code=409)
        ctl.busy = True  # 스레드가 뜨기 전에 두 번 눌려도 하나만 받는다
        threading.Thread(target=ctl.command, args=(text,), daemon=True).start()
        print(f"명령 받음: {text}", flush=True)
        return {"ok": True}

    @app.get("/calib")
    def calib():
        """칸 판정 기준 패널: 저장된 기준과, 지금 장면이 빈 트레이 사진과 칸마다 얼마나 다른지."""
        ref, f, full = vision.load_settings(), vision.EMPTY_DIR / "empty.jpg", vision.EMPTY_DIR / "full.jpg"
        diffs = shift = None
        if ref.get("rois") and cam.frame is not None and f.exists():
            empty = cv2.imread(str(f))
            frame, shift = vision.align(cam.frame, empty, ref["rois"])  # 실제 명령 때와 같은 값을 보여 준다
            diffs = vision.slot_diffs(frame, empty, ref["rois"])
        return {"has_empty": f.exists(), "rois": ref.get("rois"), "empty_below": ref.get("empty_below"),
                "full_above": ref.get("full_above"), "diffs": diffs, "shift": shift, "at_home": at_home(),
                "has_full": full.exists(), "identity": ref.get("identity", "off"), "frame": [vision.FRAME_W, vision.FRAME_H]}

    def at_home() -> bool:  # 칸 판정 값은 관찰 자세에서 찍은 사진 기준이라 그 자세에서만 맞다
        home = robot.load_poses()["poses"].get("home", {})
        return bool(home) and all(abs(ctl.last.get(k, 1e9) - v) < 1 for k, v in home.items())

    @app.post("/calib/rois")
    async def calib_rois(request: Request):
        rois = await request.json()
        ok = isinstance(rois, dict) and set(rois) == set(vision.SLOTS) and all(
            isinstance(r, list) and len(r) == 4 and all(isinstance(v, int) for v in r)
            and r[0] >= 0 and r[1] >= 0 and r[2] >= 20 and r[3] >= 20
            and r[0] + r[2] <= vision.FRAME_W and r[1] + r[3] <= vision.FRAME_H for r in rois.values())
        if not ok:  # 칸 셋이 모두 화면 안에 있어야 한다
            return JSONResponse({"ok": False}, status_code=400)
        vision.update_settings(rois={s: rois[s] for s in vision.SLOTS})
        print(f"칸 영역 저장: {rois}", flush=True)
        return {"ok": True}

    @app.post("/calib/thresholds")
    def calib_thresholds(empty_below: float, full_above: float):
        if not 0 <= empty_below < full_above <= 255:
            return JSONResponse({"ok": False}, status_code=400)
        vision.update_settings(empty_below=empty_below, full_above=full_above)
        print(f"판정 기준 저장: empty_below={empty_below} full_above={full_above}", flush=True)
        return {"ok": True}

    @app.post("/calib/identity")
    def calib_identity(mode: str):
        """원래 약통 확인 켜기(vl)/끄기(off). 시험해 보고 믿을 만할 때 켠다."""
        if mode not in vision.IDENTITY_MODES:
            return JSONResponse({"ok": False}, status_code=400)
        vision.update_settings(identity=mode)
        print(f"원래 약통 확인: {mode}", flush=True)
        return {"ok": True}

    @app.post("/calib/identity_test")
    def calib_identity_test():
        """지금 장면으로 세 칸을 Qwen-VL에 물어본다(켜기 전 시험). 로봇은 움직이지 않는다."""
        ref, full = vision.load_settings(), vision.EMPTY_DIR / "full.jpg"
        if not (ref.get("rois") and full.exists() and cam.frame is not None):
            return JSONResponse({"ok": False, "error": "칸 영역과 원래 약통 사진(6단계)이 있어야 합니다"}, status_code=409)
        if not at_home():
            return JSONResponse({"ok": False, "error": "관찰 자세에서만 맞습니다. [관찰 자세로 가기]를 먼저 누르세요"}, status_code=409)
        t = time.perf_counter()
        try:
            frame = cam.frame.copy()
            if (vision.EMPTY_DIR / "empty.jpg").exists():
                frame = vision.align(frame, cv2.imread(str(vision.EMPTY_DIR / "empty.jpg")), ref["rois"])[0]
            same, tokens, answer, shot = vision.check_identity(frame, cv2.imread(str(full)), ref["rois"], list(vision.SLOTS))
        except Exception as e:  # Qwen 오류도 화면에 보인다
            return JSONResponse({"ok": False, "error": f"Qwen-VL 오류: {e}"}, status_code=502)
        print(f"원래 약통 시험 {shot}: {same} ({answer})", flush=True)
        return {"ok": True, "same": same, "seconds": round(time.perf_counter() - t, 1), "tokens": tokens, "answer": answer, "shot": shot}

    @app.post("/calib/identity_mark")
    def calib_identity_mark(shot: str, correct: bool):
        """시험 결과가 실제와 맞았는지 사람이 누른 것을 logs/identity/의 그 기록에 붙인다."""
        if not vision.mark_shot(shot, correct):
            return JSONResponse({"ok": False}, status_code=404)
        print(f"원래 약통 시험 {shot}: {'맞음' if correct else '틀림'}", flush=True)
        return {"ok": True}

    @app.post("/stop")
    def stop():
        ctl.stop()
        return {"ok": True}

    @app.post("/quit")
    def quit_():
        on_quit()
        return {"ok": True}

    @app.get("/voice")
    def voice_page():  # 음성 대화 화면. 같은 토큰을 쓴다
        return HTMLResponse((ROOT / "scripts" / "voice.html").read_text(encoding="utf-8").replace("__TOKEN__", token))

    live = {"run_id": None, "steps": {}}  # 지금(또는 마지막) 명령의 단계 기록. 같은 단계가 두 번이면(재계획, 재시도) 뒤의 것

    def on_step(rec):
        if rec["run_id"] != live["run_id"]:
            live.update(run_id=rec["run_id"], steps={})
        live["steps"][rec["step"]] = rec
        if line := call_line(rec, live["steps"]):
            print(line, flush=True)
    logger.listeners.append(on_step)

    @app.get("/voice/state")
    def voice_state():
        """음성·근거 화면이 0.7초마다 읽는다: 대화, 단계 기록, 칸 영역, 이름표."""
        ref = vision.load_settings()
        return {"talk": list(voice.talk), "on": voice.agent.session is not None, "mode": config.AGORA_MODE,
                "state": ctl.state, "busy": ctl.busy, "live": live, "at_home": at_home(), "rois": ref.get("rois"),
                "frame": [vision.FRAME_W, vision.FRAME_H], "identity": ref.get("identity", "off"),
                "rules": robot.load_rules(),  # 근거 표시: 사람마다 바구니와 시간대별 약(집안 규칙 문서의 표)
                "objects": {oid: c["이름"] for oid, c in load_cards().items()},
                "baskets": {p["basket"]: BASKET.get(p["basket"], p["basket"]) + " 바구니" for p in robot.load_rules().values()}}

    @app.post("/voice/start")
    async def voice_start():
        try:
            return await voice.agent.start()
        except Exception as e:  # ngrok, Agora 실패는 화면에 이유를 보인다
            print(f"[음성] 시작 실패: {e}", flush=True)
            return JSONResponse({"ok": False, "error": str(e)}, status_code=502)

    @app.post("/voice/stop")
    async def voice_stop():
        await voice.agent.stop()
        return {"ok": True}

    @app.get("/guide/{name}.png")
    def guide(name: str):
        """자세 안내 그림. S2, S3 칸은 S1 그림을, 바구니 자리는 바구니 그림을 같이 쓴다 (scripts/pose_guide/draw.py가 만든다)."""
        f = ROOT / "scripts" / "pose_guide" / f"{name.replace('S2', 'S1').replace('S3', 'S1').replace('_S1_above', '_above')}.png"
        return FileResponse(f) if f.parent == ROOT / "scripts" / "pose_guide" and f.exists() else Response(status_code=404)

    @app.get("/frame.jpg")
    def frame(clean: bool = False):
        """최신 장면 한 장. 페이지가 다 받으면 다음 장을 부른다. 연속 스트림은 페이지를 다시 열면 끊긴 채 남아서 쓰지 않는다.
        clean=1이면 안내선 없는 장면(근거 화면)."""
        jpeg = cam.clean if clean else cam.jpeg
        if jpeg is None:
            return Response(status_code=204)
        return Response(jpeg, media_type="image/jpeg", headers={"Cache-Control": "no-store"})

    return app


def main():
    import os
    os.environ["PATH"] = f"{os.path.dirname(sys.executable)}:{os.environ['PATH']}"  # 검색이 부르는 autorag가 이 환경에 있다
    if config.ROBOT_MODE != "real":
        raise SystemExit("ROBOT_MODE=real python -m scripts.pose_gui 로 실행한다")
    from lerobot_robot_dual_rebot.teleoperators.so102_b601_leader import SO102B601Leader, SO102B601LeaderConfig
    leader = SO102B601Leader(SO102B601LeaderConfig(port=config.LEADER_PORT, id=config.LEADER_ID))
    try:
        leader.connect()
    except Exception as e:  # 리더 없이도 자세 이동, 보정, 음성은 된다. [리더 따라가기]만 안 된다
        print(f"리더 암 연결 실패, 리더 없이 시작합니다: {str(e).strip().splitlines()[0]}", flush=True)
        leader = None
    ctl = Controller(leader)
    worker = threading.Thread(target=ctl.loop, daemon=True)
    worker.start()
    server = uvicorn.Server(uvicorn.Config(None, host="127.0.0.1", port=PORT, log_level="warning"))

    def quit_():
        ctl.stop()
        server.should_exit = True

    cam = Camera()
    vision.shared_frame = lambda: cam.frame  # 전체 흐름(칸 확인, 성공 확인)도 이 카메라 장면을 쓴다
    server.config.app = make_app(ctl, cam, quit_)
    # Agora가 부르는 /chat/completions만 따로 띄운다. 이 포트만 ngrok으로 공개하고 로봇 버튼이 있는 8765는 공개하지 않는다
    public = uvicorn.Server(uvicorn.Config(voice.make_public_app(ctl), host="127.0.0.1", port=voice.PUBLIC_PORT, log_level="warning"))
    threading.Thread(target=public.run, daemon=True).start()
    if "--no-browser" not in sys.argv:  # 다시 켤 때는 열려 있던 페이지가 알아서 새로 고친다
        threading.Timer(1.5, webbrowser.open, [f"http://127.0.0.1:{PORT}"]).start()
    print(f"브라우저에서 http://127.0.0.1:{PORT} 를 엽니다. 끝낼 때는 화면의 [끝내기]나 여기서 Ctrl+C")
    try:
        server.run()
    finally:
        ctl.stop()
        ctl.running = False
        worker.join(timeout=2)
        print("끝냅니다. 팔이 앉은 자세로 천천히 돌아간 뒤 토크가 꺼집니다. 다 앉을 때까지 전원을 끄지 마세요.")
        robot.disconnect()  # 로봇 정리를 가장 먼저 한다
        cam.close()
        if leader is not None:
            leader.disconnect()
        print("다 끝났습니다.")


if __name__ == "__main__":
    main()
