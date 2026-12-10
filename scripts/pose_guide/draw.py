"""자세 기록 안내 그림을 만든다. 옆에서 본 단순한 그림이다. python -m scripts.pose_guide.draw
만드는 것: 자세마다 한 장(pose_gui 화면에 나온다)과 한눈에 보는 sheet.png"""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

OUT = Path(__file__).parent
F = "/usr/share/fonts/truetype/nanum/NanumSquareB.ttf"
W, H = 640, 510
TABLE = 400                    # 테이블 높이(y)
CM = 9                         # 1cm = 9px
BOT_W, BOT_H = 44 * CM // 10, 85 * CM // 10   # 약통 지름 4.4cm, 높이 8.5cm(S1)
WALL = 5 * CM                  # 칸 벽 높이(그림용 어림값)
TRAY_X = 300                   # 칸 가운데
font = lambda n: ImageFont.truetype(F, n)
GRAY, DARK, BLUE, RED, GREEN = "#9ca3af", "#374151", "#2563eb", "#dc2626", "#16a34a"


def base(title, sub):
    im = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(im)
    d.text((20, 14), title, font=font(26), fill="black")
    d.text((20, 50), sub, font=font(17), fill="#4b5563")
    d.line([(0, TABLE), (W, TABLE)], fill=DARK, width=3)
    return im, d


def tray(d, x=TRAY_X):
    w = BOT_W + 30
    d.line([(x - w // 2, TABLE - WALL), (x - w // 2, TABLE)], fill=GRAY, width=4)
    d.line([(x + w // 2, TABLE - WALL), (x + w // 2, TABLE)], fill=GRAY, width=4)
    d.text((x + w // 2 + 6, TABLE - WALL - 4), "칸 벽", font=font(15), fill=GRAY)


def bottle(d, x, bottom, ghost=False, cap="#f9a8d4"):
    box = [x - BOT_W // 2, bottom - BOT_H, x + BOT_W // 2, bottom]
    if ghost:
        for y in range(box[1], box[3], 8):  # 점선 상자: 쥐었을 때 약통이 있을 자리
            d.line([(box[0], y), (box[0], y + 4)], fill=BLUE, width=2)
            d.line([(box[2], y), (box[2], y + 4)], fill=BLUE, width=2)
        d.line([(box[0], box[3]), (box[2], box[3])], fill=BLUE, width=2)
        return
    d.rectangle(box, fill="#1f2937")
    d.rectangle([box[0] - 2, box[1] - 10, box[2] + 2, box[1]], fill=cap)


def gripper(d, x, tip_y, gap, camera=True, arm_from=(40, 90)):
    """손가락 끝이 tip_y에 오는 그리퍼. gap은 손가락 사이(px)."""
    top = tip_y - 60
    d.line([arm_from, (x, top - 30)], fill="#d1d5db", width=16)  # 팔(어림)
    d.rectangle([x - 34, top - 30, x + 34, top], fill=DARK)
    for sx in (-1, 1):
        fx = x + sx * (gap // 2 + 5)
        d.rectangle([fx - 5, top, fx + 5, tip_y], fill="#111827")
    if camera:
        d.rectangle([x - 70, top - 44, x - 30, top - 22], fill="#6b7280")
        d.text((x - 70, top - 66), "카메라", font=font(13), fill="#6b7280")


def arrow(d, a, b, color=BLUE, text=None):
    d.line([a, b], fill=color, width=4)
    import math
    ang = math.atan2(b[1] - a[1], b[0] - a[0])
    for s in (2.6, -2.6):
        d.line([b, (b[0] + 14 * math.cos(ang + s), b[1] + 14 * math.sin(ang + s))], fill=color, width=4)
    if text:
        d.text((max(a[0], b[0]) + 10, (a[1] + b[1]) // 2 - 10), text, font=font(16), fill=color)


def note(d, lines, color=DARK):
    for i, t in enumerate(lines):
        d.text((20, TABLE + 14 + i * 24), t, font=font(17), fill=color)


def home():
    im, d = base("1. 관찰 자세  home", "약통을 잡지 않는다. 카메라로 세 칸을 내려다보는 자세")
    tray(d)
    bottle(d, TRAY_X, TABLE)
    gripper(d, 200, 200, 70, arm_from=(30, 110))
    d.polygon([(150, 160), (TRAY_X - 80, TABLE - 5), (TRAY_X + 160, TABLE - 5)], outline=GREEN, width=2)
    d.text((340, 230), "카메라가 보는 범위", font=font(15), fill=GREEN)
    note(d, ["· 화면 왼쪽 카메라 영상에 세 칸이 다 보이면 저장",
             "· 트레이는 노란 선보다 위쪽에 오게"])
    return im


def grasp_open():
    im, d = base("2. 그리퍼 벌림  grasp_medium", "그리퍼 값만 저장한다. 팔은 어디 있어도 된다")
    bottle(d, TRAY_X, TABLE)
    gripper(d, TRAY_X, TABLE - BOT_H + 30, BOT_W + 18, camera=False, arm_from=(60, 80))
    arrow(d, (TRAY_X - BOT_W // 2 - 14, 250), (TRAY_X - BOT_W // 2 - 50, 250), text=None)
    arrow(d, (TRAY_X + BOT_W // 2 + 14, 250), (TRAY_X + BOT_W // 2 + 50, 250), text=None)
    d.text((TRAY_X + 70, 236), "양쪽에 0.5~1cm 여유", font=font(16), fill=BLUE)
    note(d, ["· 팔로워 손가락 사이가 약통보다 1~2cm 넓게 벌린다",
             "· 너무 넓으면 옆 칸 벽에 손가락이 부딪힌다"])
    return im


def slot_grasp():
    im, d = base("3. S1 잡기 직전  S1_grasp", "그리퍼를 벌린 채로 손가락이 약통 양옆에 온 자세. 닫지 않는다")
    tray(d)
    bottle(d, TRAY_X, TABLE)
    gripper(d, TRAY_X, TABLE - WALL - 6, BOT_W + 18)
    d.text((TRAY_X + 70, TABLE - BOT_H + 10), "← 닫으면 바로 쥐어지는 위치", font=font(16), fill=BLUE)
    note(d, ["· 손가락 끝이 칸 벽보다 조금 위, 약통 몸통 양옆",
             "· 위에서 수직으로 내려온 모양 (손목이 기울지 않게)",
             "· 그리퍼는 벌린 채로 저장 (닫는 건 로봇이 실행할 때 한다)"])
    return im


def slot_above():
    im, d = base("4. S1 위  S1_above", "3번에서 손목 각도는 그대로, 팔만 수직으로 올린 자세. 잡지 않는다")
    tray(d)
    bottle(d, TRAY_X, TABLE)
    lift = WALL + BOT_H // 2 + 30
    tip = TABLE - WALL - 6 - lift
    gripper(d, TRAY_X, tip, BOT_W + 18)
    bottle(d, TRAY_X, TABLE - lift, ghost=True)
    d.line([(TRAY_X - 90, TABLE - WALL), (TRAY_X + 120, TABLE - WALL)], fill=RED, width=1)
    arrow(d, (TRAY_X + 110, TABLE - WALL - 8), (TRAY_X + 110, TABLE - lift + 8), color=RED, text="약통 바닥이 벽보다 위")
    note(d, ["· 파란 점선: 실행할 때 약통을 쥐고 올라온 모습",
             "   (기록할 때 약통은 칸에 그대로 둔다)",
             "· 약통 바닥이 칸 벽을 넘는 높이 = 3번에서 약 8~10cm 위",
             "· 로봇은 이 자세를 내려가기 전과 잡은 뒤에 두 번 지난다"], color=DARK)
    return im


def basket_above(color="#f59e0b", label="노란", name="basket_yellow_above", num=5):
    im, d = base(f"{num}. {label} 바구니 위  {name}", "약통을 놓을 자리. 여기서 그리퍼를 벌리면 약통이 떨어진다")
    bx, rim = TRAY_X, TABLE - 9 * CM
    d.rectangle([bx - 90, rim, bx + 90, TABLE], outline=color, width=5)
    tip = rim - 30
    gripper(d, bx, tip, BOT_W + 18)
    bottle(d, bx, tip + 25, ghost=True)
    note(d, ["· 바구니 가운데 위. 파란 점선(쥐고 있을 약통) 바닥이 테두리보다 위",
             "· 너무 높으면 떨어질 때 튕겨 나간다. 테두리 위 2~3cm 정도"])
    return im


def sequence():
    im, d = base("로봇이 실제로 하는 순서", "기록한 자세를 이 순서로 지난다 (약통 하나)")
    steps = [("관찰 자세", "사진"), ("S1 위", "벌림"), ("S1 잡기 직전", "닫음 = 쥠"), ("S1 위", "들어 올림"),
             ("관찰 자세", "높이 지나감"), ("바구니 자리", "벌림 = 놓음"), ("관찰 자세", "확인 사진")]
    for i, (a, b) in enumerate(steps):
        y = 92 + i * 44
        d.rounded_rectangle([40, y, 300, y + 34], 8, outline=BLUE, width=2)
        d.text((52, y + 8), f"{i + 1}. {a}", font=font(18), fill="black")
        d.text((320, y + 8), b, font=font(18), fill=GREEN if "쥠" in b or "놓음" in b else "#4b5563")
        if i < len(steps) - 1:
            d.line([(170, y + 34), (170, y + 44)], fill=BLUE, width=3)
    d.text((40, 405), "S2, S3, 회색 바구니도 같은 방법으로 기록한다", font=font(17), fill=DARK)
    return im


PANELS = {"home": home, "grasp_medium": grasp_open, "S1_grasp": slot_grasp, "S1_above": slot_above,
          "basket_yellow_above": basket_above}


def main():
    ims = {n: f() for n, f in PANELS.items()}
    ims["basket_gray_above"] = basket_above("#9ca3af", "회색", "basket_gray_above", 10)
    for n, im in ims.items():
        im.save(OUT / f"{n}.png")
    order = ["home", "grasp_medium", "S1_grasp", "S1_above", "basket_yellow_above"]
    sheet = Image.new("RGB", (W * 3, H * 2 + 10), "#e5e7eb")
    for i, im in enumerate([ims[n] for n in order] + [sequence()]):
        sheet.paste(im, ((i % 3) * W, (i // 3) * (H + 10)))
    sheet.save(OUT / "sheet.png")
    print("저장:", OUT)


if __name__ == "__main__":
    main()
