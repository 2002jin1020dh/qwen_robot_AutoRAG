"""텍스트로 명령을 넣어 전체 흐름을 돌리는 개발용 입구. 단계마다 logs/에 기록된다.

python -m src.cli                          대화형 (Ctrl+D로 끝)
python -m src.cli --once "A인데 아침약 줘"   한 번만
"""
import argparse

from src import config, logger
from src.server import handle


def show(r: dict):
    print("말:", r["message"])
    if "executed" in r:
        for s in r["plan"]["steps"]:
            print(f"  {s['from']} {s['object']} → {s['to']} ({s['grasp']}) | {s['reason']} | 근거 {', '.join(s['sources'])}")
    for v in r.get("violations", []):
        print("  위반:", v)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--once", help="이 문장 하나만 처리하고 끝낸다")
    args = ap.parse_args()
    print(f"[모드] QWEN={config.QWEN_MODE} AUTORAG={config.AUTORAG_MODE} ROBOT={config.ROBOT_MODE} CAMERA={config.CAMERA_MODE}")
    logger.echo_calls()  # Qwen과 AutoRAG를 부를 때마다 한 줄씩 보여 준다
    if args.once:
        show(handle(args.once))
        return
    while True:
        try:
            text = input("> ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if text:
            show(handle(text))


if __name__ == "__main__":
    main()
