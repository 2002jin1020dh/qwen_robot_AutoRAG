"""빈 트레이 기준 사진을 찍고 칸 영역을 정한다 (M4). 트레이를 비우고 돌린다. .env에 CAMERA_MODE=real이 있어야 한다.
ROBOT_MODE=real이면 팔이 먼저 기본 자세(관찰 자세)로 간다. mock이면 팔을 손으로 관찰 자세에 둔 것으로 본다.

python -m scripts.capture_empty           사진을 찍고, 뜨는 창에서 S1, S2, S3 순서로 칸을 마우스로 끌어 고른다
python -m scripts.capture_empty --check   지금 사진이 기준 사진과 칸마다 얼마나 다른지 보여 준다 (판정 기준값을 정할 때 쓴다)
"""
import argparse
import base64
import tkinter as tk

import cv2
import yaml

from src import robot, vision


def pick_rois(frame) -> dict[str, list[int]]:
    """창에서 칸을 SLOTS 순서로 끌어서 고른다. 다 고르면 창이 닫힌다. (이 환경의 OpenCV는 창을 띄우지 못해 tkinter를 쓴다)"""
    root = tk.Tk()
    img = tk.PhotoImage(data=base64.b64encode(cv2.imencode(".png", frame)[1].tobytes()))
    canvas = tk.Canvas(root, width=img.width(), height=img.height(), cursor="crosshair")
    canvas.pack()
    canvas.create_image(0, 0, image=img, anchor="nw")
    rois, start = {}, [0, 0]

    def ask():
        root.title(f"{vision.SLOTS[len(rois)]} 칸을 마우스로 끌어서 고르세요 (약통이 놓이는 바닥만, 칸 벽은 빼고)")

    def release(e):
        x, y, w, h = min(start[0], e.x), min(start[1], e.y), abs(e.x - start[0]), abs(e.y - start[1])
        if w < 10 or h < 10:  # 잘못 누른 것은 무시한다
            return
        slot = vision.SLOTS[len(rois)]
        rois[slot] = [x, y, w, h]
        canvas.create_rectangle(x, y, x + w, y + h, outline="yellow", width=2)
        canvas.create_text(x + 6, y + 6, text=slot, anchor="nw", fill="yellow")
        root.after(700, root.destroy) if len(rois) == len(vision.SLOTS) else ask()

    canvas.bind("<ButtonPress-1>", lambda e: start.__setitem__(slice(None), [e.x, e.y]))
    canvas.bind("<ButtonRelease-1>", release)
    ask()
    root.mainloop()
    return rois


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true", help="기준 사진과의 칸별 차이 값만 본다")
    args = ap.parse_args()
    robot.home()
    frame = vision.capture()
    if args.check:
        empty, ref = vision.load_reference()
        print("칸별 차이 값 (0에 가까우면 빈 칸과 같다):", vision.slot_diffs(frame, empty, ref["rois"]))
        print(f"지금 기준값: empty_below={ref.get('empty_below')} full_above={ref.get('full_above')}")
    else:
        rois = pick_rois(frame)
        if len(rois) < len(vision.SLOTS):
            raise SystemExit("칸을 다 고르지 않아서 저장하지 않았다")
        old = yaml.safe_load((vision.EMPTY_DIR / "rois.yaml").read_text(encoding="utf-8")) if (vision.EMPTY_DIR / "rois.yaml").exists() else {}
        vision.EMPTY_DIR.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(vision.EMPTY_DIR / "empty.jpg"), frame)
        # 기준값은 사람이 실제 차이 값을 보고 정한다. 다시 찍어도 정해 둔 값은 지우지 않는다
        (vision.EMPTY_DIR / "rois.yaml").write_text(yaml.safe_dump(
            {"rois": rois, "empty_below": old.get("empty_below"), "full_above": old.get("full_above")}, sort_keys=False), encoding="utf-8")
        print(f"저장: {vision.EMPTY_DIR}/empty.jpg, rois.yaml. 이어서 --check로 칸이 비었을 때와 찼을 때의 값을 본다")
