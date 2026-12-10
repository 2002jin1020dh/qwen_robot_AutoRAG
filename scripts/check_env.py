"""M0 환경 점검. 키나 base URL을 바꾼 뒤에는 이것부터 돌린다.

사용: python -m scripts.check_env [--camera]
  --camera  Qwen-VL 점검에 단색 그림 대신 실제 카메라 사진을 쓴다.
순서: .env → Qwen(목록, 대화, 계획 스키마, VL) → Node·AutoRAG → LeRobot
"""
import base64
import json
import shutil
import subprocess
import sys
import time
from importlib.metadata import version

from openai import OpenAI

from src import config
from src.planner import load_plan_schema, response_format


def run(name, fn):
    start = time.time()
    try:
        detail = fn()
    except Exception as e:  # 점검용이라 어떤 실패든 보여 주고 다음 항목으로 넘어간다
        print(f"[실패] {name}: {type(e).__name__}: {e}")
        return False
    print(f"[통과] {name} ({time.time() - start:.1f}초) {detail or ''}")
    return True


def check_env_values():
    keys = ["QWEN_API_KEY", "QWEN_BASE_URL", "QWEN_PLAN_MODEL", "QWEN_FLASH_MODEL", "QWEN_VL_MODEL"]
    missing = [k for k in keys if not getattr(config, k)]
    if missing:
        raise RuntimeError(".env에 값이 없음: " + ", ".join(missing))


def check_models(client):
    ids = {m.id for m in client.models.list()}
    absent = [m for m in (config.QWEN_PLAN_MODEL, config.QWEN_FLASH_MODEL, config.QWEN_VL_MODEL) if m not in ids]
    if absent:
        hint = sorted(i for i in ids if any(w in i for w in ("plus", "flash", "max", "vl")))
        raise RuntimeError(f"목록에 없는 모델 {absent}. 후보: {hint}")
    return f"모델 {len(ids)}개"


def check_chat(client):
    r = client.chat.completions.create(
        model=config.QWEN_FLASH_MODEL, messages=[{"role": "user", "content": "'안녕'이라고만 답해."}],
        extra_body=config.QWEN_EXTRA_BODY)
    return f"답 {r.choices[0].message.content!r}, 토큰 {r.usage.total_tokens}"


def check_plan(client):
    import jsonschema

    schema = load_plan_schema()
    r = client.chat.completions.create(
        model=config.QWEN_PLAN_MODEL,
        messages=[
            # json_object 모드는 프롬프트에 'JSON'이라는 말이 있어야 한다
            {"role": "system", "content": "너는 로봇 계획기다. 계획을 JSON으로 답한다. 스키마: "
             + json.dumps(schema, ensure_ascii=False)},
            {"role": "user", "content": "person_a에게 S1에 있는 obj_sample_a(잡기 방식 grasp_medium)를 basket_yellow로 줘. "
             "근거 문서는 rules/house_sample.md야."},
        ],
        response_format=response_format(),
        extra_body=config.QWEN_EXTRA_BODY,
    )
    plan = json.loads(r.choices[0].message.content)
    jsonschema.validate(plan, schema)
    return f"{config.QWEN_JSON_MODE} 모드, 단계 {len(plan['steps'])}개, 토큰 {r.usage.total_tokens}"


def check_vl(client, use_camera):
    import cv2
    import numpy as np

    if use_camera:
        from src.vision import camera_source
        source = camera_source()  # CAMERA_SERIAL이 있으면 그 카메라의 컬러 영상
        cap = cv2.VideoCapture(source)
        ok, img = cap.read()
        cap.release()
        if not ok:
            raise RuntimeError(f"카메라 {source}에서 사진을 읽지 못함")
        question = "이 사진에 무엇이 보이는지 한 문장으로 말해."
    else:
        img = np.zeros((64, 64, 3), np.uint8)
        img[:] = (0, 0, 255)  # OpenCV는 BGR 순서라 빨강
        question = "이 그림은 무슨 색이야? 한 단어로 답해."
    jpg = cv2.imencode(".jpg", img)[1].tobytes()
    url = "data:image/jpeg;base64," + base64.b64encode(jpg).decode()
    r = client.chat.completions.create(model=config.QWEN_VL_MODEL, messages=[{"role": "user", "content": [
        {"type": "image_url", "image_url": {"url": url}}, {"type": "text", "text": question}]}])
    return f"답 {r.choices[0].message.content!r}"


def sh(*cmd):
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    if p.returncode != 0:
        raise RuntimeError(f"{' '.join(cmd)} 종료 코드 {p.returncode}: {(p.stdout + p.stderr).strip()[-500:]}")
    return p.stdout.strip()


def check_node():
    v = sh("node", "--version")
    if int(v.lstrip("v").split(".")[0]) < 24 and not shutil.which("bun"):
        raise RuntimeError(f"Node {v}. AutoRAG에는 Node 24 이상이나 Bun 1.2 이상이 필요")
    return v


def check_autorag():
    v = sh("autorag", "--version")
    if config.AUTORAG_MODE == "agent":
        sh("autorag", "health", "--json")  # Qwen 모델 연결과 실제 응답까지 확인
    elif config.AUTORAG_MODE == "lite":
        sh("autorag", "lite", "status", "--json")
    return f"{v}, AUTORAG_MODE={config.AUTORAG_MODE}"


def check_lerobot():
    # 기체 설정은 gawbi/single_rebot_lerobot README를 따른다
    pkgs = ("lerobot", "motorbridge", "lerobot_robot_dual_rebot", "lerobot_robot_rebot_home")
    return ", ".join(f"{p} {version(p)}" for p in pkgs)


def main():
    results = [run(".env 값", check_env_values)]
    if results[0]:
        client = OpenAI(api_key=config.QWEN_API_KEY, base_url=config.QWEN_BASE_URL, timeout=60)
        results += [
            run("Qwen 모델 목록", lambda: check_models(client)),
            run("Qwen 대화 (FLASH)", lambda: check_chat(client)),
            run("Qwen 계획 스키마 (PLAN)", lambda: check_plan(client)),
            run("Qwen-VL", lambda: check_vl(client, "--camera" in sys.argv)),
        ]
    else:
        # 값이 비면 OpenAI SDK가 api.openai.com으로 보내므로 아예 부르지 않는다
        print("[건너뜀] Qwen 점검: .env를 먼저 채운다")
        results.append(False)
    results += [
        run("Node.js", check_node),
        run("AutoRAG", check_autorag),
        run("LeRobot reBot", check_lerobot),
    ]
    print(f"\n{sum(results)}/{len(results)} 통과")
    sys.exit(0 if all(results) else 1)


if __name__ == "__main__":
    main()
