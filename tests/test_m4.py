"""M4를 실물 없이 확인한다: 속도 상한, 정지, 집기 순서, 빠진 자세, 칸 판정, 성공 확인과 재시도 1회."""
import json
import os

import cv2
import numpy as np
import pytest
import yaml

from src import config, logger, planner, robot, server, vision

JOINTS = [f"{j}.pos" for j in ("shoulder_pan", "shoulder_lift", "elbow_flex", "wrist_flex", "wrist_yaw", "wrist_roll")]
STEP = {"action": "move", "object": "obj_iron_solbit", "from": "S1", "reason": "A의 아침 약이다.",
        "to": "basket_yellow", "grasp": "grasp_medium", "sources": ["rules/house_demo.md"]}
FULL = {"S1": "obj_iron_solbit", "S2": "obj_vitamin_haedam", "S3": "obj_magnesium_malgeum"}
ROIS = {"S1": [20, 50, 160, 200], "S2": [220, 50, 160, 200], "S3": [420, 50, 160, 200]}


def pose(v: float) -> dict:
    return dict.fromkeys(JOINTS, float(v))


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    """.env 값과 상관없이 모두 mock으로 두고, 로그·자세·기준 사진은 임시 폴더를 쓴다. 기다리는 시간은 없앤다."""
    for k in ("QWEN_MODE", "AUTORAG_MODE", "ROBOT_MODE", "CAMERA_MODE"):
        monkeypatch.setattr(config, k, "mock")
    monkeypatch.setattr(config, "ROBOT_MAX_SPEED_DEG_S", 18.0)
    monkeypatch.setattr(logger, "LOG_DIR", tmp_path)
    monkeypatch.setattr(robot, "POSES_FILE", tmp_path / "poses.yaml")
    monkeypatch.setattr(vision, "EMPTY_DIR", tmp_path)
    monkeypatch.setattr(robot.time, "sleep", lambda s: None)
    robot.resume()


class FakeArm:
    def __init__(self):
        self.sent = []

    def get_observation(self):
        return dict(self.sent[-1]) if self.sent else {}

    def send_action(self, action):
        self.sent.append(dict(action))
        return dict(action)


@pytest.fixture
def arm(monkeypatch):
    """연결된 척하는 팔. 궤적 계산은 실제 드라이버 함수를 쓴다."""
    pytest.importorskip("lerobot_robot_dual_rebot")
    fake = FakeArm()
    monkeypatch.setattr(config, "ROBOT_MODE", "real")
    monkeypatch.setattr(robot, "_arm", fake)
    monkeypatch.setattr(robot, "_last", {**pose(0), robot.GRIPPER: 0.0})
    return fake


def write_poses(skip=()):
    poses = {n: pose(i) for i, n in enumerate(robot.required()[0]) if n not in skip}
    robot.POSES_FILE.write_text(yaml.safe_dump({"poses": poses, "grasps": {"grasp_medium": -120.0}}), encoding="utf-8")
    return poses


# ── 로봇 ──────────────────────────────────────────────

def test_required_names_come_from_docs():
    assert robot.required() == (
        ["home", "S1_above", "S1_grasp", "S2_above", "S2_grasp", "S3_above", "S3_grasp",
         "basket_gray_S1_above", "basket_gray_S2_above", "basket_gray_S3_above",
         "basket_yellow_S1_above", "basket_yellow_S2_above", "basket_yellow_S3_above"],
        ["grasp_medium"])


def test_move_stays_under_speed_cap_and_reaches_target(arm):
    start = dict(robot._last)
    target = {**pose(0), "shoulder_pan.pos": 90.0, "elbow_flex.pos": -40.0}
    assert robot.move_to(target)
    path = [start] + arm.sent
    fastest = max(abs(b[k] - a[k]) for a, b in zip(path, path[1:]) for k in JOINTS) * robot.HZ
    assert 17 < fastest <= 18.0 * 1.001
    assert all(arm.sent[-1][k] == v for k, v in target.items())
    assert all(len(a) == 7 for a in arm.sent)  # 움직이지 않는 관절과 그리퍼도 매번 다시 보낸다


def test_stop_halts_mid_move_and_blocks_the_next_run(arm):
    def send_then_stop(action):
        arm.sent.append(action)
        if len(arm.sent) == 5:
            robot.stop()
        return dict(action)
    arm.send_action = send_then_stop
    assert robot.move_to({"shoulder_pan.pos": 90.0}) is False
    assert robot.run([STEP]) == ["stop"]
    assert len(arm.sent) == 5 and arm.sent[-1]["shoulder_pan.pos"] < 1  # 멈춘 뒤로는 아무것도 보내지 않았다


def test_run_follows_documented_pick_sequence(monkeypatch):
    poses, g, went = write_poses(), robot.GRIPPER, []
    monkeypatch.setattr(config, "ROBOT_MODE", "real")
    monkeypatch.setattr(robot, "move_to", lambda t: went.append(t) or True)
    assert robot.run([STEP]) == ["move obj_iron_solbit S1→basket_yellow grasp_medium", "home"]
    assert went == [poses["S1_above"], {g: -120.0}, poses["S1_grasp"], {g: 0.0}, poses["S1_above"], poses["home"],
                    poses["basket_yellow_S1_above"], {g: -120.0}, poses["home"], poses["home"]]  # 마지막 home은 이미 와 있어 바로 끝난다
    assert all(set(t) == {g} or t in poses.values() for t in went)  # 녹화한 자세만 지난다


def test_two_bottles_to_one_basket_use_different_spots(monkeypatch):
    """A 저녁처럼 한 바구니에 두 통을 놓으면 통마다 자리가 달라 겹치지 않는다."""
    poses, went = write_poses(), []
    monkeypatch.setattr(config, "ROBOT_MODE", "real")
    monkeypatch.setattr(robot, "move_to", lambda t: went.append(t) or True)
    second = {**STEP, "object": "obj_vitamin_haedam", "from": "S2"}
    assert robot.run([STEP, second])[-1] == "home"
    drops = [went[6], went[15]]  # move마다 목표 9개 중 일곱째(색인 6)가 바구니 자리
    assert went[5] == went[8] == went[14] == poses["home"]  # 칸과 바구니 사이는 관찰 자세를 거친다
    assert drops == [poses["basket_yellow_S1_above"], poses["basket_yellow_S2_above"]] and drops[0] != drops[1]


def test_missing_pose_is_reported_before_any_motion(monkeypatch):
    write_poses(skip=["basket_yellow_S1_above"])
    went = []
    monkeypatch.setattr(config, "ROBOT_MODE", "real")
    monkeypatch.setattr(robot, "move_to", lambda t: went.append(t) or True)
    with pytest.raises(RuntimeError, match="basket_yellow_S1_above"):
        robot.run([STEP])
    assert went == []


def test_no_hardware_connection_in_mock_mode():
    with pytest.raises(RuntimeError, match="ROBOT_MODE=real"):
        robot.send({})
    with pytest.raises(RuntimeError, match="CAMERA_MODE=real"):
        vision.capture()


# ── 카메라 ────────────────────────────────────────────

def tray(bottles: dict | None = None, brightness: int = 0, seed: int = 0, dark: tuple = ()) -> np.ndarray:
    """회색 트레이 사진. bottles는 {칸: 밝은 원의 반지름}. dark에 든 칸은 뚜껑 색이 다른 약통(어두운 원)이다."""
    img = 120 + np.random.default_rng(seed).integers(0, 6, (300, 600, 3))
    img = np.clip(img + brightness, 0, 255).astype(np.uint8)
    for s, r in (bottles or {}).items():
        x, y, w, h = ROIS[s]
        cv2.circle(img, (x + w // 2, y + h // 2), r, (30, 30, 30) if s in dark else (240, 240, 240), -1)
    return img


ALL = {"S1": 50, "S2": 50, "S3": 50}


def write_reference(tmp_path, **thresholds):
    """빈 트레이, 원래 약통 사진과 사람이 정한 기준값."""
    cv2.imwrite(str(tmp_path / "empty.jpg"), tray())
    cv2.imwrite(str(tmp_path / "full.jpg"), tray(ALL))
    (tmp_path / "rois.yaml").write_text(yaml.safe_dump({"rois": ROIS, "empty_below": 2.0, "full_above": 20.0, **thresholds}))


def test_slot_diff_sees_a_bottle_but_not_a_brightness_change():
    d = vision.slot_diffs(tray({"S2": 50}, brightness=40, seed=1), tray(), ROIS)
    assert d["S2"] > 20 and max(d["S1"], d["S3"]) < 2


def test_read_slots_asks_vl_only_for_the_unsure_slot(monkeypatch, tmp_path):
    write_reference(tmp_path)
    monkeypatch.setattr(config, "CAMERA_MODE", "real")
    monkeypatch.setattr(vision, "capture", lambda: tray({"S2": 50, "S3": 18}, seed=1))
    asked = []
    monkeypatch.setattr(vision, "_ask_vl", lambda ref, now, q, lean_yes: (asked.append(now.shape[:2]) or False, 7))
    slots, detail = vision.read_slots()
    assert slots == {"S1": None, "S2": "obj_vitamin_haedam", "S3": None}
    assert detail["asked_vl"] == ["S3"] and detail["tokens"] == 7 and asked == [(200, 160)]


def test_read_slots_needs_thresholds_chosen_by_a_person(monkeypatch, tmp_path):
    cv2.imwrite(str(tmp_path / "empty.jpg"), tray())
    (tmp_path / "rois.yaml").write_text(yaml.safe_dump({"rois": ROIS, "empty_below": None, "full_above": None}))
    monkeypatch.setattr(config, "CAMERA_MODE", "real")
    with pytest.raises(RuntimeError, match="기준값"):
        vision.read_slots()


@pytest.mark.skipif(not os.environ.get("DISPLAY"), reason="화면이 있어야 한다")
def test_pick_rois_takes_three_drags_in_slot_order(monkeypatch):
    import tkinter as tk

    from scripts import capture_empty

    class HiddenTk(tk.Tk):
        """창을 화면 밖에 띄우고, 마우스로 끈 것처럼 이벤트를 보낸다. (숨긴 창은 마우스 이벤트를 받지 못한다)"""
        def __init__(self):
            super().__init__()
            self.overrideredirect(True)
            self.geometry("+30000+30000")
            self.after(200, self.drag)
            self.after(5000, self.destroy)  # 이벤트가 안 먹어도 테스트가 멈춰 있지 않게 한다

        def drag(self):
            canvas = self.winfo_children()[0]
            for x0, y0, x1, y1 in ([180, 250, 20, 50], [220, 50, 380, 250], [300, 100, 303, 102], [420, 50, 580, 250]):
                canvas.event_generate("<ButtonPress-1>", x=x0, y=y0)
                canvas.event_generate("<ButtonRelease-1>", x=x1, y=y1)

    monkeypatch.setattr(tk, "Tk", HiddenTk)
    assert capture_empty.pick_rois(tray()) == ROIS  # 거꾸로 끌어도 같고, 잘못 누른 작은 상자는 버린다


# ── 성공 확인 ─────────────────────────────────────────

def camera_sees(monkeypatch, *after_each_run):
    """실행 전에는 모든 칸이 차 있고, 실행할 때마다 after_each_run을 차례로 본다. 실행한 물체 목록을 돌려준다."""
    reads = iter([FULL, *after_each_run])
    runs = []
    monkeypatch.setattr(config, "CAMERA_MODE", "real")
    monkeypatch.setattr(vision, "read_slots", lambda: (next(reads), {}))
    monkeypatch.setattr(robot, "run", lambda steps: runs.append([s["object"] for s in steps]) or ["home"])
    return runs


def logged(tmp_path, step):
    return [r for r in map(json.loads, next(tmp_path.glob("*.jsonl")).open(encoding="utf-8")) if r["step"] == step]


def test_retries_only_the_step_whose_slot_is_still_full(monkeypatch, tmp_path):
    runs = camera_sees(monkeypatch, {**FULL, "S2": None}, {**FULL, "S1": None, "S2": None})
    r = server.handle("A 저녁약 좀 줄래?")
    assert sorted(runs[0]) == ["obj_iron_solbit", "obj_vitamin_haedam"] and runs[1] == ["obj_iron_solbit"]
    assert r["message"] == r["plan"]["message"]
    assert [v["failed"] for v in logged(tmp_path, "verify")] == [["obj_iron_solbit"], []]


def test_says_what_failed_after_one_retry(monkeypatch):
    runs = camera_sees(monkeypatch, FULL, FULL)
    r = server.handle("A인데 아침약 줘")
    assert len(runs) == 2 and r["message"].startswith("꺼내지 못한 약이 있어요")


def test_stop_during_planning_blocks_the_run_until_next_command(monkeypatch):
    plan = planner.plan
    monkeypatch.setattr(planner, "plan", lambda *a, **k: (robot.stop(), plan(*a, **k))[1])
    r = server.handle("A인데 아침약 줘")
    assert r["message"] == "멈췄어요." and r["executed"] == ["stop"]
    monkeypatch.setattr(planner, "plan", plan)
    assert server.handle("A인데 아침약 줘")["executed"][-1] == "home"


# ── 자세 기록 GUI ─────────────────────────────────────

def test_gui_controller_follow_save_go_stop(arm):
    from scripts.pose_gui import Controller

    class Leader:
        action = {**pose(30), robot.GRIPPER: -100.0}

        def get_action(self):
            return dict(self.action)

    leader = Leader()
    ctl = Controller(leader)
    ctl.tick()
    assert arm.sent[-1] == {**pose(0), robot.GRIPPER: 0.0}  # 켜자마자는 지금 자세를 유지한다
    ctl.jobs.put(("follow",))
    ctl.tick()
    assert ctl.following and arm.sent[-1] == leader.action  # 천천히 리더 자세로 간 뒤 따라간다
    ctl.jobs.put(("save", "home"))
    ctl.jobs.put(("save", "grasp_medium"))
    ctl.tick()
    ctl.tick()
    saved = robot.load_poses()
    assert saved["poses"]["home"] == pose(30) and saved["grasps"]["grasp_medium"] == -100.0
    leader.action = {**pose(-20), robot.GRIPPER: 0.0}
    ctl.jobs.put(("go", "home"))
    ctl.tick()
    assert not ctl.busy and not ctl.following and arm.sent[-1][JOINTS[0]] == 30.0  # 리더가 움직여도 저장한 자세로 간다
    ctl.jobs.put(("grip", "close"))
    ctl.tick()
    assert arm.sent[-1][robot.GRIPPER] == robot.CLOSED and arm.sent[-1][JOINTS[0]] == 30.0  # 그리퍼만 닫는다
    ctl.jobs.put(("rest", None))
    ctl.tick()
    assert all(v == 0.0 for v in arm.sent[-1].values()) and not ctl.busy  # 앉은 자세는 전부 0도
    went = []
    real_run = robot.run
    robot.run = lambda steps: went.append(steps) or ["home"]
    real_home, robot.home = robot.home, lambda: went.append("home") or True
    try:
        ctl.jobs.put(("pick", "S2:basket_gray"))
        ctl.tick()
    finally:
        robot.run, robot.home = real_run, real_home
    assert went == ["home", [{"object": "obj_vitamin_haedam", "from": "S2", "to": "basket_gray", "grasp": "grasp_medium"}]]
    assert ctl.state.startswith("집기 시험 끝") and not ctl.busy
    ctl.stop()
    n = len(arm.sent)
    ctl.tick()
    assert len(arm.sent) == n + 1 and arm.sent[-1] == arm.sent[-2]  # 멈춰도 그 자리를 유지하는 명령은 계속 보낸다


def test_gui_page_lists_every_pose_and_queues_jobs():
    from fastapi.testclient import TestClient

    from scripts import pose_gui

    class Ctl:
        state, following, last, measured, busy = "리더를 따라가는 중", True, {**pose(0), robot.GRIPPER: 0.0}, {}, False
        result, commands = None, []

        def command(self, text):
            self.commands.append(text)
        jobs, stopped = __import__("queue").Queue(), 0

        def stop(self):
            self.stopped += 1

    class Cam:
        error, jpeg, frame = None, None, None

    ctl = Ctl()
    client = TestClient(pose_gui.make_app(ctl, Cam(), lambda: None))
    page = client.get("/").text
    assert "리더 따라가기" in page
    s = client.get("/state").json()
    assert f'const TOKEN = "{s["session"]}"' in page
    assert s["busy"] is False  # 리더를 따라가는 중에도 저장할 수 있어야 한다
    assert all(client.get(f"/guide/{x['name']}.png").status_code == 200 for x in s["steps"])  # 모든 자세에 안내 그림이 있다
    assert client.get("/guide/..%2F..%2Fsrc%2Fconfig.png").status_code == 404
    assert client.post("/job/go?name=home").status_code == 403  # 토큰 없는 요청(다른 사이트)은 막는다
    assert client.post("/stop", headers={"X-Token": "x"}).status_code == 403
    assert client.get("/state", headers={"host": "evil.example:8765"}).status_code == 403
    assert ctl.jobs.empty() and ctl.stopped == 0
    client.headers["X-Token"] = s["session"]
    poses, grasps = robot.required()
    assert sorted(x["name"] for x in s["steps"]) == sorted(poses + grasps) and not any(x["saved"] for x in s["steps"])
    assert [x["name"] for x in s["steps"][:5]] == ["home", "grasp_medium", "S1_grasp", "S1_above", "basket_yellow_S1_above"]
    assert client.get("/guide/basket_gray_S3_above.png").status_code == 200  # 바구니 자리는 바구니 그림을 같이 쓴다
    assert client.post("/job/go?name=../../etc").status_code == 400  # 모르는 이름은 받지 않는다
    assert client.post("/job/pick?name=S9:basket_yellow").status_code == 400
    assert client.post("/job/pick?name=S1:basket_yellow").status_code == 200  # 맞는 이름은 받는다
    assert client.post("/job/rest").status_code == 200 and client.post("/job/grip?name=close").status_code == 200
    while not ctl.jobs.empty():
        ctl.jobs.get()
    assert client.post("/command?text=%20").status_code == 400 and client.post(f"/command?text={'가' * 201}").status_code == 400
    assert client.post("/command?text=A인데 저녁약 줘").status_code == 200 and ctl.busy
    assert client.post("/command?text=B야 아침약").status_code == 409  # 앞 명령이 끝나기 전에는 받지 않는다
    ctl.busy = False
    client.post("/job/save?name=home")
    client.post("/job/follow")
    client.post("/stop")
    assert [ctl.jobs.get(), ctl.jobs.get()] == [("save", "home"), ("follow",)] and ctl.stopped == 1


def test_gui_command_runs_full_flow_and_keeps_result(monkeypatch):
    """화면의 명령 입력은 CLI와 같은 server.handle을 부르고, 결과를 화면에 남긴 뒤 busy를 푼다."""
    from scripts import pose_gui

    ctl = pose_gui.Controller.__new__(pose_gui.Controller)
    ctl.following, ctl.busy, ctl.result, ctl.state = True, True, None, ""
    plan = {"steps": [{**STEP, "reason": "아침약", "sources": ["rules/house_demo.md"]}], "message": "드릴게요"}
    monkeypatch.setattr(pose_gui, "handle", lambda text, on_plan=None: {"message": "드릴게요", "plan": plan, "violations": [], "executed": ["move", "home"], "sources": []})
    ctl.command("A인데 아침약 줘")
    assert ctl.result["message"] == "드릴게요" and ctl.result["steps"] == plan["steps"] and not ctl.busy and not ctl.following

    def boom(text, on_plan=None):
        raise RuntimeError("Qwen 403")
    monkeypatch.setattr(pose_gui, "handle", boom)
    ctl.busy = True
    ctl.command("A인데 아침약 줘")
    assert ctl.state == "오류: Qwen 403" and not ctl.busy  # 오류가 나도 다음 명령을 받을 수 있다


def test_connect_refuses_when_gripper_zero_is_lost(monkeypatch):
    """전원을 껐다 켜서 그리퍼 영점이 풀리면(닫힘이 +359도) 움직이기 전에 멈추고 앉은 자세로 돌려놓는다."""
    import sys
    import types
    calls = []

    class Arm:
        def __init__(self, cfg): pass
        def connect(self): calls.append("connect")
        def disconnect(self): calls.append("disconnect")
        def get_observation(self): return {**pose(0), robot.GRIPPER: 359.5}

    monkeypatch.setitem(sys.modules, "lerobot_robot_rebot_home",
                        types.SimpleNamespace(RebotB601HomeFollower=Arm, RebotB601HomeFollowerConfig=lambda **kw: kw))
    monkeypatch.setattr(config, "ROBOT_MODE", "real")
    monkeypatch.setattr(robot, "_arm", None)
    with pytest.raises(RuntimeError, match="scripts.grip_zero"):
        robot._connect()
    assert calls == ["connect", "disconnect"] and robot._arm is None


def test_calibration_panel_saves_rois_and_thresholds_and_keeps_them(monkeypatch, tmp_path):
    """칸 영역과 판정 기준은 화면에서 정한다. 잘못된 값은 받지 않고, 칸을 다시 그려도 사람이 정한 기준값은 남는다."""
    from fastapi.testclient import TestClient

    from scripts import pose_gui

    class Ctl:
        state, following, busy, result, last, measured = "", False, False, None, {}, {}
        jobs = __import__("queue").Queue()

    class Cam:
        error, jpeg, frame = None, None, tray({"S2": 60})

    client = TestClient(pose_gui.make_app(Ctl(), Cam(), lambda: None))
    client.headers["X-Token"] = client.get("/state").json()["session"]
    assert client.get("/calib").json()["diffs"] is None  # 기준 사진이 없으면 값도 없다
    cv2.imwrite(str(tmp_path / "empty.jpg"), tray())
    assert client.post("/calib/rois", json={"S1": [0, 0, 100, 100]}).status_code == 400  # 셋 다 있어야 한다
    assert client.post("/calib/rois", json={**ROIS, "S3": [1200, 0, 200, 100]}).status_code == 400  # 화면 밖
    assert client.post("/calib/rois", json=ROIS).status_code == 200
    assert client.post("/calib/thresholds?empty_below=20&full_above=5").status_code == 400
    assert client.post("/calib/thresholds?empty_below=2&full_above=20").status_code == 200
    assert client.post("/calib/identity?mode=maybe").status_code == 400
    assert client.post("/calib/identity?mode=vl").status_code == 200
    assert client.post("/calib/rois", json=ROIS).status_code == 200  # 다시 그려도
    c = client.get("/calib").json()
    assert (c["empty_below"], c["full_above"], c["identity"]) == (2.0, 20.0, "vl")  # 기준값은 남는다
    assert c["diffs"]["S2"] > 20 > c["diffs"]["S1"]  # 약통을 놓은 칸만 크게 다르다


def test_snap_saves_empty_tray_at_observation_pose_and_flow_uses_gui_camera(monkeypatch, tmp_path):
    from scripts import pose_gui

    went = []
    monkeypatch.setattr(robot, "home", lambda: went.append("home") or True)
    monkeypatch.setattr(vision, "shared_frame", lambda: tray())
    monkeypatch.setattr(vision.time, "sleep", lambda s: None)
    ctl = pose_gui.Controller.__new__(pose_gui.Controller)
    ctl.state = ""
    ctl._move("snap", None)
    assert went == ["home"] and (tmp_path / "empty.jpg").exists()  # 관찰 자세로 간 뒤 찍는다
    monkeypatch.setattr(config, "CAMERA_MODE", "real")
    assert vision.capture().shape == tray().shape  # 전체 흐름도 화면이 연 카메라 장면을 쓴다(장치를 다시 열지 않는다)


def test_identity_off_trusts_any_bottle(monkeypatch, tmp_path):
    """끄면(처음 설계) 약통이 있기만 하면 원래 약통으로 본다. Qwen-VL을 부르지 않는다."""
    write_reference(tmp_path)
    monkeypatch.setattr(config, "CAMERA_MODE", "real")
    monkeypatch.setattr(vision, "capture", lambda: tray(ALL, seed=1, dark=("S1",)))
    monkeypatch.setattr(vision, "check_identity", lambda *a: pytest.fail("꺼져 있으면 묻지 않는다"))
    slots, detail = vision.read_slots()
    assert slots == {"S1": "obj_iron_solbit", "S2": "obj_vitamin_haedam", "S3": "obj_magnesium_malgeum"} and detail["identity"] == "off"


def test_identity_vl_asks_once_for_filled_slots_only(monkeypatch, tmp_path):
    """켜면 약통이 있는 칸만 한 번에 묻고, 'same'이라고 하지 않은 칸은 모르는 물체로 본다."""
    write_reference(tmp_path, identity="vl")
    monkeypatch.setattr(config, "CAMERA_MODE", "real")
    monkeypatch.setattr(vision, "capture", lambda: tray({"S1": 50, "S2": 50}, seed=1))
    calls = []
    monkeypatch.setattr(vision, "check_identity", lambda frame, known, rois, slots, source: (
        calls.append((slots, source)) or ({"S1": False, "S2": True}, 9, '{"S1": "different", "S2": "same"}', "x")))
    slots, detail = vision.read_slots()
    assert calls == [(["S1", "S2"], "run")]
    assert slots == {"S1": vision.UNKNOWN, "S2": "obj_vitamin_haedam", "S3": None} and detail["tokens"] == 9


def test_check_identity_reads_json_and_leans_unknown(monkeypatch, tmp_path):
    """답의 JSON에서 칸마다 'same'만 원래 약통으로 본다. JSON이 아니거나 빠진 칸은 모르는 약통이다."""
    answers = iter(['답: {"S1": "same", "S2": "different"}', "잘 모르겠습니다"])

    class Resp:
        def __init__(self, text):
            self.choices = [type("C", (), {"message": type("M", (), {"content": text})})]
            self.usage = type("U", (), {"total_tokens": 11})

    sent = []

    class Client:
        class chat:
            class completions:
                @staticmethod
                def create(**kw):
                    sent.append(kw["messages"][0]["content"])
                    return Resp(next(answers))

    from src import planner
    monkeypatch.setattr(config, "QWEN_MODE", "real")
    monkeypatch.setattr(planner, "_client", lambda: Client)
    img = tray(ALL)
    same, tokens, _, shot = vision.check_identity(img, img, ROIS, ["S1", "S2", "S3"])
    assert same == {"S1": True, "S2": False, "S3": False} and tokens == 11
    rec = json.loads((tmp_path / "identity" / f"{shot}.json").read_text())  # 보낸 사진과 답을 남긴다
    assert (tmp_path / "identity" / f"{shot}.jpg").exists() and rec["source"] == "test" and rec["correct"] is None
    assert vision.mark_shot(shot, False) and json.loads((tmp_path / "identity" / f"{shot}.json").read_text())["correct"] is False
    assert not vision.mark_shot("../../etc/passwd", True) and not vision.mark_shot("20261209-000000-000", True)
    assert [c["type"] for c in sent[0]] == ["image_url", "image_url", "text"]  # 견본 트레이와 지금 트레이, 한 번에
    assert "철분약 솔빛" in sent[0][2]["text"] and "분홍" in sent[0][2]["text"]  # 물체 카드의 생김새를 같이 준다
    assert vision.check_identity(img, img, ROIS, ["S1"])[0] == {"S1": False}
    monkeypatch.setattr(config, "QWEN_MODE", "mock")
    assert vision.check_identity(img, img, ROIS, ["S1"])[0] == {"S1": True}


def test_tray_view_keeps_all_slots_and_stays_in_frame():
    img = tray(ALL)
    v = vision.tray_view(img, ROIS)
    assert 0 < v.shape[0] <= img.shape[0] and 0 < v.shape[1] <= img.shape[1]
    assert (img == tray(ALL)).all()  # 이름표는 사본에만 그린다


def test_unknown_bottle_is_never_moved(monkeypatch):
    """S1에 모르는 약통이 있으면 A의 아침약(철분약)을 옮기는 계획은 검증에서 막힌다."""
    from src import validator
    slots = {"S1": vision.UNKNOWN, "S2": "obj_vitamin_haedam", "S3": "obj_magnesium_malgeum"}
    plan = {"person": "person_a", "message": "드릴게요", "steps": [{**STEP, "sources": ["rules/house_demo.md"]}]}
    errs = validator.check(plan, person="person_a", time="아침", slots=slots, sources={"rules/house_demo.md"})
    assert any(e.startswith("[3]") and "모르는 물체" in e for e in errs)
