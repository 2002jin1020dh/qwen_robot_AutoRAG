"""손목 카메라로 칸 상태를 읽는다. 팔이 기본 자세(관찰 자세)에 있을 때만 부른다.
real은 빈 칸 기준 사진(data/empty_slots/)과 칸별로 비교하고, 애매한 칸만 Qwen-VL에 묻는다. 깊이는 쓰지 않는다."""
import base64
import json
import re
import time
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np
import yaml

from src import config, logger
from src.config import ROOT
from src.knowledge import load_cards

SLOTS = ("S1", "S2", "S3")
EMPTY_DIR = ROOT / "data" / "empty_slots"  # empty.jpg(빈 트레이 사진), rois.yaml(칸 영역과 판정 기준값)
FRAME_W, FRAME_H = 1280, 720
shared_frame = None  # 다른 프로그램(자세 화면)이 카메라를 이미 열어 두었으면 그 최신 장면을 주는 함수. 카메라 장치는 한 곳에서만 열 수 있다
UNKNOWN = "모르는 물체"  # 칸은 찼는데 그 칸의 원래 약통이 아닐 때. 물체 카드가 없으니 옮기지 않는다
VL_QUESTION = ("두 사진은 약통 트레이의 같은 칸을 위에서 찍은 것이다. 첫째 사진은 칸이 비어 있을 때다. "
               "둘째 사진의 칸에 물체가 놓여 있으면 yes, 첫째 사진처럼 비어 있으면 no. 한 단어로만 답하라.")
IDENTITY_QUESTION = (
    "첫째 그림은 약통 트레이의 견본이다. 칸마다 그 칸의 원래 약통이 놓여 있다. 둘째 그림은 지금 트레이다.\n"
    "두 그림 모두 칸 이름(S1, S2, S3)이 칸 오른쪽에 적혀 있다. S1이 카메라에 가장 가깝고(그림 아래), S3이 가장 멀다(그림 위). "
    "카메라가 비스듬히 내려다봐서 약통의 뚜껑은 그 칸 이름보다 조금 위쪽에 보이고, 뒤 칸 약통의 아랫부분을 가린다.\n"
    "칸마다 원래 약통:\n{cards}\n"
    "물어보는 칸: {slots}. 칸마다 지금 놓인 약통이 그 칸의 원래 약통과 같은지 뚜껑 색, 병 색, 라벨 색으로 판단하라. "
    # 관찰 자세에서 S3 뚜껑이 화면 위로 잘려서, 이 문장이 없으면 원래 약통도 계속 different가 나왔다
    "그림 위 끝에서 잘려 뚜껑이 보이지 않는 약통은 보이는 부분(병 색, 라벨 색)만으로 판단하고, 뚜껑이 안 보인다는 이유로 different라고 하지 않는다. "
    "사람이 다시 놓아서 조금 밀리거나 돌아간 것은 같은 약통이다. 다른 칸의 원래 약통이 옮겨져 와 있거나 처음 보는 약통이면 different다.\n"
    '{{"S1": "same" 또는 "different", ...}} 형식의 JSON 하나로만 답하라. 물어본 칸만 넣는다.')
IDENTITY_MODES = ("off", "vl")  # off: 약통이 있으면 원래 약통으로 본다. vl: Qwen-VL이 원래 약통 사진과 비교한다


def camera_source() -> int | str:
    """CAMERA_SERIAL이 있으면 그 일련번호 카메라의 컬러 영상 장치를 찾는다. /dev/video 번호는 꽂을 때마다 바뀌기 때문이다.
    shortcut: 인터페이스 이름에 RGB가 든 장치를 고른다(RealSense 방식). 다른 카메라는 CAMERA_INDEX를 쓴다."""
    if not config.CAMERA_SERIAL:
        return config.CAMERA_INDEX
    for v in sorted(Path("/sys/class/video4linux").glob("video*")):
        usb = (v / "device").resolve()
        try:
            if ((usb.parent / "serial").read_text().strip() == config.CAMERA_SERIAL and "RGB" in (usb / "interface").read_text()
                    and (v / "index").read_text().strip() == "0"):  # index 1은 영상이 아니라 메타데이터다
                return f"/dev/{v.name}"
        except FileNotFoundError:  # USB가 아닌 영상 장치
            continue
    raise RuntimeError(f"일련번호 {config.CAMERA_SERIAL}인 카메라의 컬러 영상 장치가 없다. USB 연결을 확인한다")


def capture() -> np.ndarray:
    """컬러 사진 한 장(BGR, 1280×720)."""
    if config.CAMERA_MODE != "real":
        raise RuntimeError("CAMERA_MODE=real일 때만 카메라를 연다")
    if shared_frame is not None:
        return latest()
    source = camera_source()
    cap = cv2.VideoCapture(source)
    try:
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
        for _ in range(15):  # 자동 노출이 자리 잡을 때까지 앞 장면은 버린다
            ok, frame = cap.read()
    finally:
        cap.release()
    if not ok:
        raise RuntimeError(f"카메라 {source}에서 영상을 읽지 못했다. .env의 CAMERA_SERIAL이나 CAMERA_INDEX를 확인한다")
    return frame


def latest() -> np.ndarray:
    """자세 화면이 열어 둔 카메라의 최신 장면. 팔이 멈춘 뒤의 장면을 받으려고 조금 기다린다."""
    time.sleep(0.3)
    frame = shared_frame() if shared_frame else None
    if frame is None:
        raise RuntimeError("카메라 장면이 아직 없다. 카메라 연결을 확인한다")
    return frame.copy()


def load_settings() -> dict:
    """data/empty_slots/rois.yaml: {"rois": {칸: [x, y, w, h]}, 칸이 찼는지 기준 "empty_below", "full_above",
    원래 약통인지 보는 방법 "identity"(off | vl)}. 없으면 빈 dict."""
    f = EMPTY_DIR / "rois.yaml"
    return (yaml.safe_load(f.read_text(encoding="utf-8")) if f.exists() else None) or {}


def update_settings(**changes):
    """rois.yaml의 일부 값만 바꾼다. 다시 찍거나 칸을 다시 그려도 사람이 정한 기준값은 지우지 않는다."""
    EMPTY_DIR.mkdir(parents=True, exist_ok=True)
    data = {"rois": None, "empty_below": None, "full_above": None, "identity": "off", **load_settings(), **changes}
    for old in ("same_below", "other_above"):  # 픽셀 비교로 같은 약통을 가르던 기준. 약통을 다시 놓으면 값이 겹쳐서 버렸다
        data.pop(old, None)
    (EMPTY_DIR / "rois.yaml").write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True), encoding="utf-8")


def slot_diffs(frame: np.ndarray, empty: np.ndarray, rois: dict) -> dict[str, float]:
    """칸마다 빈 칸 기준 사진과 다른 정도(0~255). 방 밝기가 달라진 것은 빼려고 칸 평균을 0으로 맞춘 뒤 비교한다."""
    def prep(img, roi):
        x, y, w, h = roi
        g = cv2.GaussianBlur(cv2.cvtColor(img[y:y + h, x:x + w], cv2.COLOR_BGR2GRAY), (9, 9), 0).astype(np.float32)
        return g - g.mean()
    return {s: round(float(np.abs(prep(frame, r) - prep(empty, r)).mean()), 2) for s, r in rois.items()}


SHIFT_MAX = 40  # align이 찾는 밀림의 최대 크기(픽셀)


def align(frame: np.ndarray, empty: np.ndarray, rois: dict) -> tuple[np.ndarray, list[int]]:
    """지금 화면을 빈 트레이 사진에 맞춰 밀어 준다. (맞춘 화면, [가로, 세로로 밀려 있던 픽셀])
    관찰 자세는 어디서 왔느냐에 따라 조금씩 다르게 멈춘다. 대회 현장에서 집기 자세에 다녀온 뒤 화면이
    세로로 19픽셀 밀려, 비어 있는 S3이 뒤 칸을 가린 S2 뚜껑 때문에 1.6이 아니라 11로 읽혔다.
    트레이 앞면(S1 칸 바로 아래의 구멍 무늬. 약통에 가리지 않는다)을 빈 트레이 사진에서 떼어 지금 화면에서 찾는다.
    무늬가 없거나 못 찾으면(일치도 0.5 미만) 그대로 둔다."""
    x, y, w, h = rois["S1"]
    x0, y0, x1, y1 = max(x - 25, 0), y + h + 10, min(x + w + 25, FRAME_W), min(y + h + 70, FRAME_H)
    gray = lambda img: cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    if y1 - y0 < 20 or frame.shape != empty.shape:
        return frame, [0, 0]
    patch = gray(empty)[y0:y1, x0:x1]
    if patch.std() < 2:  # 무늬가 없으면 어디에나 맞는다
        return frame, [0, 0]
    ax, ay = max(x0 - SHIFT_MAX, 0), max(y0 - SHIFT_MAX, 0)
    area = gray(frame)[ay:min(y1 + SHIFT_MAX, FRAME_H), ax:min(x1 + SHIFT_MAX, FRAME_W)]
    _, score, _, (mx, my) = cv2.minMaxLoc(cv2.matchTemplate(area, patch, cv2.TM_CCOEFF_NORMED))
    dx, dy = ax + mx - x0, ay + my - y0
    if not np.isfinite(score) or score < 0.5 or (dx, dy) == (0, 0):
        return frame, [0, 0]
    moved = cv2.warpAffine(frame, np.float32([[1, 0, -dx], [0, 1, -dy]]), (frame.shape[1], frame.shape[0]), borderMode=cv2.BORDER_REPLICATE)
    return moved, [int(dx), int(dy)]


def load_full_reference() -> np.ndarray:
    """원래 약통 3개가 제자리에 놓인 기준 사진. 칸의 약통이 원래 약통인지 볼 때 쓴다."""
    f = EMPTY_DIR / "full.jpg"
    if not f.exists():
        raise RuntimeError("원래 약통 기준 사진이 없다. 자세 화면의 [칸 판정 맞추기] 6단계에서 찍는다")
    return cv2.imread(str(f))


def load_reference() -> tuple[np.ndarray, dict]:
    """(빈 트레이 사진, {"rois": {칸: [x, y, w, h]}, "empty_below": 값, "full_above": 값})"""
    if not (EMPTY_DIR / "rois.yaml").exists():
        raise RuntimeError("빈 칸 기준이 없다. 자세 화면(python -m scripts.pose_gui)의 [칸 판정 기준]에서 빈 트레이를 찍고 칸을 그린다")
    return cv2.imread(str(EMPTY_DIR / "empty.jpg")), yaml.safe_load((EMPTY_DIR / "rois.yaml").read_text(encoding="utf-8"))


def read_slots() -> tuple[dict[str, str | None], dict]:
    """({칸: 놓인 물체 ID, UNKNOWN 또는 None}, 로그에 남길 정보). mock은 모든 칸에 원래 약통이 있다고 본다.
    1) 빈 트레이 사진과 비교해 칸이 찼는지 본다. 애매한 칸만 Qwen-VL에 묻는다.
    2) identity가 vl이면 찬 칸을 원래 약통 사진과 함께 Qwen-VL에 한 번에 보여 주고 그 칸의 원래 약통인지 묻는다
    (다 먹은 약통은 사람이 기본 자리에 돌려놓는다). 픽셀 비교는 약통을 다시 놓기만 해도 값이 튀어서 쓰지 않는다."""
    home = {c["기본 자리"]: obj for obj, c in load_cards().items()}
    if config.CAMERA_MODE == "mock":
        return {s: home.get(s) for s in SLOTS}, {}
    empty, ref = load_reference()
    lo, hi = ref.get("empty_below"), ref.get("full_above")
    if lo is None or hi is None:
        raise RuntimeError("칸 판정 기준값이 없다. 자세 화면의 [칸 판정 기준]에서 빈 칸과 찬 칸의 차이 값을 보고 기준 두 개를 정한다")
    frame, shift = align(capture(), empty, ref["rois"])
    crop = lambda img, s: img[ref["rois"][s][1]:ref["rois"][s][1] + ref["rois"][s][3], ref["rois"][s][0]:ref["rois"][s][0] + ref["rois"][s][2]]
    diffs = slot_diffs(frame, empty, ref["rois"])
    out, asked, tokens = {}, [], 0
    for s in SLOTS:
        d = diffs[s]
        if lo < d < hi:  # 애매한 칸만 Qwen-VL에 묻는다. 못 알아들으면 찼다고 본다
            full, used = _ask_vl(crop(empty, s), crop(frame, s), VL_QUESTION, lean_yes=True)
            asked.append(s)
            tokens += used
        else:
            full = d >= hi
        out[s] = home.get(s) if full else None
    detail = {"diffs": diffs, "shift": shift, "asked_vl": asked, "identity": ref.get("identity", "off")}
    filled = [s for s in SLOTS if out[s]]
    if detail["identity"] == "vl" and filled:
        same, used, answer, shot = check_identity(frame, load_full_reference(), ref["rois"], filled, source="run")
        out.update({s: UNKNOWN for s in filled if not same[s]})
        detail.update(same=same, identity_answer=answer, identity_shot=shot)
        tokens += used
    return out, {**detail, "tokens": tokens}


def tray_view(img: np.ndarray, rois: dict) -> np.ndarray:
    """원래 약통인지 볼 때 보내는 그림: 세 칸과 그 위로 솟은 약통까지 트레이 전체를 자르고 칸 오른쪽에 이름표를 붙인다.
    칸마다 따로 자르면 비스듬한 카메라 때문에 뚜껑은 잘리고 앞 칸 뚜껑이 끼어들어서(시험 12번) 전체를 보낸다."""
    out = img.copy()
    for s, (x, y, w, h) in rois.items():
        cv2.rectangle(out, (x + w + 6, y + h // 2 - 16), (x + w + 52, y + h // 2 + 14), (255, 255, 255), -1)
        cv2.putText(out, s, (x + w + 10, y + h // 2 + 8), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 0, 220), 2)
    xs = [r[0] for r in rois.values()] + [r[0] + r[2] + 60 for r in rois.values()]
    ys = [r[1] for r in rois.values()] + [r[1] + r[3] for r in rois.values()]
    x0, x1 = max(0, min(xs) - 80), min(img.shape[1], max(xs) + 20)
    y0, y1 = max(0, min(ys) - 90), min(img.shape[0], max(ys) + 30)
    return out[y0:y1, x0:x1]


def check_identity(frame: np.ndarray, known: np.ndarray, rois: dict, slots: list[str],
                   source: str = "test") -> tuple[dict[str, bool], int, str, str | None]:
    """({칸: 원래 약통인가}, 쓴 토큰 수, Qwen-VL의 답 원문, 기록 번호). 견본 트레이와 지금 트레이 사진 두 장을 물체 카드의 생김새와 함께 한 번에 묻는다.
    답에 없거나 'same'이 아닌 칸은 원래 약통이 아니라고 본다(다른 약을 주는 것보다 안 주는 게 낫다).
    보낸 사진과 답은 logs/identity/에 남긴다(source: test는 보정 패널 시험, run은 실제 명령). 나중에 맞았는지 붙여 정답률을 센다."""
    if config.QWEN_MODE == "mock":
        return dict.fromkeys(slots, True), 0, "mock", None
    t = time.perf_counter()
    from src import planner
    home = {c["기본 자리"]: c for c in load_cards().values()}
    cards = "\n".join(f"- {s}: {home[s]['이름']}. {home[s].get('생김새', '')}" for s in SLOTS if s in home)
    views = [tray_view(img, rois) for img in (known, frame)]
    images = [{"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(
        cv2.imencode(".jpg", v)[1].tobytes()).decode()}} for v in views]
    question = IDENTITY_QUESTION.format(cards=cards, slots=", ".join(slots))
    r = planner._client().chat.completions.create(
        model=config.QWEN_VL_MODEL, temperature=0, extra_body=config.QWEN_EXTRA_BODY,
        messages=[{"role": "user", "content": images + [{"type": "text", "text": question}]}])
    answer = r.choices[0].message.content.strip()
    try:
        parsed = json.loads(answer[answer.index("{"):answer.rindex("}") + 1])
    except ValueError:  # JSON이 아니면 모두 모르는 약통으로 본다
        parsed = {}
    same = {s: str(parsed.get(s, "")).strip().lower() == "same" for s in slots}
    shot = _save_shot(views, {"source": source, "slots": slots, "same": same, "answer": answer, "tokens": r.usage.total_tokens,
                              "seconds": round(time.perf_counter() - t, 1), "model": config.QWEN_VL_MODEL, "correct": None})
    return same, r.usage.total_tokens, answer, shot


SHOT_ID = re.compile(r"^\d{8}-\d{6}-\d{3}$")


def _save_shot(views: list[np.ndarray], record: dict) -> str:
    """[견본 | 지금] 사진(.jpg)과 답(.json)을 logs/identity/<번호>에 남기고 번호를 돌려준다."""
    shot = datetime.now().strftime("%Y%m%d-%H%M%S-%f")[:-3]
    d = logger.LOG_DIR / "identity"
    d.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(d / f"{shot}.jpg"), np.hstack([views[0], np.full((views[0].shape[0], 10, 3), 255, np.uint8), views[1]]))
    (d / f"{shot}.json").write_text(json.dumps({"shot": shot, **record}, ensure_ascii=False, indent=1), encoding="utf-8")
    return shot


def mark_shot(shot: str, correct: bool) -> bool:
    """사람이 본 결과(맞음/틀림)를 기록에 붙인다. 없는 번호면 False."""
    f = logger.LOG_DIR / "identity" / f"{shot}.json"
    if not SHOT_ID.match(shot) or not f.exists():  # 번호 모양만 받는다(경로를 못 넘기게)
        return False
    rec = json.loads(f.read_text(encoding="utf-8"))
    f.write_text(json.dumps({**rec, "correct": correct}, ensure_ascii=False, indent=1), encoding="utf-8")
    return True


def _ask_vl(ref: np.ndarray, now: np.ndarray, question: str, lean_yes: bool) -> tuple[bool, int]:
    """애매한 칸을 빈 칸 기준 사진과 나란히 보여 주고 묻는다. (답이 yes인가, 쓴 토큰 수)
    위에서 보면 약통은 그냥 원이라서 한 장만 주면 알아보지 못한다. 그래서 기준 사진과 비교하게 한다.
    답이 분명하지 않거나 Qwen을 못 쓰면 lean_yes 쪽으로 본다(칸이 찼는지는 yes: 못 꺼냈는데 성공이라고 말하지 않게)."""
    if config.QWEN_MODE == "mock":
        return lean_yes, 0
    from src import planner
    images = [{"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(
        cv2.imencode(".jpg", img)[1].tobytes()).decode()}} for img in (ref, now)]
    r = planner._client().chat.completions.create(
        model=config.QWEN_VL_MODEL, temperature=0, extra_body=config.QWEN_EXTRA_BODY,
        messages=[{"role": "user", "content": images + [{"type": "text", "text": question}]}])
    answer = r.choices[0].message.content.strip().lower()
    return (not answer.startswith("no")) if lean_yes else answer.startswith("yes"), r.usage.total_tokens
