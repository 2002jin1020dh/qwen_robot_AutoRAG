"""그리퍼 모터 영점만 다시 잡는다. 그리퍼가 안 닫히거나 연결할 때 "영점이 풀렸다"가 나오면 쓴다.
그리퍼 모터 영점이 가끔 풀린다(닫힘이 0이 아니라 +359도쯤으로 읽힌다). 원인은 아직 모른다. 전원을 껐다 켜도 유지되는 것은 확인했다.
팔은 앉은 자세에서, 자세 화면(pose_gui)은 끈 채로 한다. 토크를 끄므로 그리퍼를 손으로 움직일 수 있다.

python -m scripts.grip_zero          지금 그리퍼 값을 5초 동안 보여 준다 (닫혀 있는데 0 근처가 아니면 영점이 풀린 것)
python -m scripts.grip_zero --zero   그리퍼를 손으로 끝까지 닫아 두면, 값이 3초 동안 멈출 때 그 자리를 0(닫힘)으로 저장하고 다시 읽어 확인한다
python -m scripts.grip_zero --zero --joint wrist_roll
                                     다른 관절의 영점을 잡는다. 그 관절을 앉은 자세의 방향으로 손으로 맞춰 두고 실행한다
                                     (현장에서 wrist_roll이 앉은 자세인데 +178.5도로 읽힌 적이 있다)
"""
import math
import sys
import time

from src import config


def main():
    from lerobot_robot_rebot_home import RebotB601HomeFollower, RebotB601HomeFollowerConfig
    # 홈 복귀를 끈다. 영점이 풀린 채로 앉은 자세(그리퍼 0)를 명령하면 그리퍼가 엉뚱한 쪽으로 간다
    arm = RebotB601HomeFollower(RebotB601HomeFollowerConfig(port=config.ROBOT_PORT, motor_family="dm", id=config.ROBOT_ID,
                                                            is_home_return_enabled=False))
    arm.connect()
    arm.disable_torque()
    joint = sys.argv[sys.argv.index("--joint") + 1] if "--joint" in sys.argv else "gripper"
    if joint not in arm.motors:
        raise SystemExit(f"모르는 관절: {joint}. 쓸 수 있는 이름: {' '.join(arm.motors)}")
    grip = lambda: math.degrees(arm._read_feedback()[joint].pos)
    try:
        if "--zero" not in sys.argv:
            for _ in range(10):
                print(f"{joint} {grip():+7.1f}°", flush=True)
                time.sleep(0.5)
            return
        hist, t0 = [], time.time()
        while time.time() - t0 < 30:
            hist = (hist + [grip()])[-15:]
            if len(hist) == 15 and max(hist) - min(hist) < 0.5:
                break
            time.sleep(0.2)
        else:
            raise SystemExit(f"30초 안에 값이 멈추지 않아 저장하지 않았다 (마지막 {hist[-1]:+.1f}°)")
        print(f"멈춘 값 {hist[-1]:+.1f}° → 이 자리를 0으로 저장", flush=True)
        arm.motors[joint].set_zero_position()
        time.sleep(0.3)
        print(f"저장 뒤 {joint} {grip():+.1f}° (0 근처면 성공)", flush=True)
    finally:
        arm.disconnect()


if __name__ == "__main__":
    main()
