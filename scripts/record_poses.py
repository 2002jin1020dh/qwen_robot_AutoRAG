"""리더 암으로 팔로워를 움직이며 칸·바구니 자세와 잡기 방식별 그리퍼 벌림 값을 data/poses.yaml에 기록한다 (M4).
.env에 ROBOT_MODE=real, ROBOT_PORT, LEADER_PORT가 있어야 한다. 끝내면 팔이 앉은 자세로 천천히 돌아가고 토크가 꺼진다.

python -m scripts.record_poses                       텔레옵. 이름을 치고 Enter를 누르면 지금 자세를 저장한다 (q: 끝)
python -m scripts.record_poses --replay home S1_above S1_grasp
                                                     저장한 자세로 차례로 천천히 가 본다. Enter를 누를 때마다 한 자세씩 간다
"""
import argparse
import queue
import sys
import threading
import time

import yaml

from src import config, robot

HEADER = ("# 칸·바구니 자세(팔 관절 6개, 도)와 잡기 방식별 그리퍼 벌림 값. scripts/record_poses.py가 쓴다.\n"
          "# 관측한 각도가 아니라 보낸 명령을 저장한다. 같은 명령을 다시 보내면 팔이 같은 만큼 처져서 같은 자리에 간다.\n")


def save(name: str, action: dict):
    poses, grasps = robot.required()
    data = robot.load_poses()
    if name in poses:
        data["poses"][name] = {k: round(v, 2) for k, v in action.items() if k != robot.GRIPPER}
    elif name in grasps:
        data["grasps"][name] = round(action[robot.GRIPPER], 2)
    else:
        print(f"모르는 이름: {name}. 쓸 수 있는 이름: {' '.join(poses + grasps)}")
        return
    robot.POSES_FILE.write_text(HEADER + yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")
    left = [n for n in poses if n not in data["poses"]] + [g for g in grasps if g not in data["grasps"]]
    print(f"저장: {name}. 남은 것: {' '.join(left) or '없음'}")


def teleop():
    from lerobot_robot_dual_rebot.teleoperators.so102_b601_leader import SO102B601Leader, SO102B601LeaderConfig
    leader = SO102B601Leader(SO102B601LeaderConfig(port=config.LEADER_PORT, id=config.LEADER_ID))
    leader.connect()
    poses, grasps = robot.required()
    print("리더를 잡고 움직이지 마세요. 팔로워가 리더 자세로 천천히 갑니다.")
    robot.move_to(leader.get_action())
    print(f"이제 리더를 따라 움직입니다. 자세 이름: {' '.join(poses)}\n"
          f"잡기 방식({' '.join(grasps)})은 그 약통을 잡기 직전만큼 그리퍼를 벌린 채로 이름을 칩니다. q: 끝")
    lines = queue.Queue()
    threading.Thread(target=lambda: [lines.put(line.strip()) for line in sys.stdin], daemon=True).start()
    while True:
        t = time.perf_counter()
        sent = robot.send(leader.get_action())
        if not lines.empty():
            name = lines.get()
            if name == "q":
                break
            if name:
                save(name, sent)
        time.sleep(max(0.0, 1 / robot.HZ - (time.perf_counter() - t)))
    leader.disconnect()


def replay(names: list[str]):
    p = robot.load_poses()
    if missing := [n for n in names if n not in p["poses"] and n not in p["grasps"]]:
        raise SystemExit(f"data/poses.yaml에 없는 이름: {' '.join(missing)}")
    for name in names:
        target = p["poses"][name] if name in p["poses"] else {robot.GRIPPER: p["grasps"][name]}
        input(f"Enter를 누르면 {name}(으)로 갑니다 (Ctrl+C: 그만두고 앉은 자세로) ")
        robot.move_to(target)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--replay", nargs="+", metavar="이름", help="저장한 자세나 잡기 방식 이름")
    args = ap.parse_args()
    replay(args.replay) if args.replay else teleop()
    print("끝냅니다. 팔이 앉은 자세로 천천히 돌아간 뒤 토크가 꺼집니다. 다 앉을 때까지 전원을 끄지 마세요.")
