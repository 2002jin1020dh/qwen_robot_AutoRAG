""".env를 읽어 설정값을 모듈 전역으로 둔다. 키, base URL, 모델 이름은 코드에 쓰지 않는다."""
import json
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

QWEN_API_KEY = os.getenv("QWEN_API_KEY", "")
QWEN_BASE_URL = os.getenv("QWEN_BASE_URL", "")
QWEN_PLAN_MODEL = os.getenv("QWEN_PLAN_MODEL", "")
QWEN_FLASH_MODEL = os.getenv("QWEN_FLASH_MODEL", "")
QWEN_VL_MODEL = os.getenv("QWEN_VL_MODEL", "")
QWEN_JSON_MODE = os.getenv("QWEN_JSON_MODE", "json_schema")
# thinking을 끄는 인자. 제공자마다 다르다. 안 끄면 계획 한 번에 20초 넘게 걸린다 (측정값)
QWEN_EXTRA_BODY = json.loads(os.getenv("QWEN_EXTRA_BODY", '{"enable_thinking": false}'))
# logs/에 기록된 Qwen 토큰 합이 이 값을 넘으면 Qwen을 더 부르지 않는다 (비용 상한)
QWEN_TOKEN_BUDGET = int(os.getenv("QWEN_TOKEN_BUDGET", "2000000"))
AUTORAG_CONFIG = os.getenv("AUTORAG_CONFIG", "./autorag.json")

# 실물 연결은 real을 명시했을 때만 한다.
ROBOT_MODE = os.getenv("ROBOT_MODE", "mock")
CAMERA_MODE = os.getenv("CAMERA_MODE", "mock")
QWEN_MODE = os.getenv("QWEN_MODE", "real")
AGORA_MODE = os.getenv("AGORA_MODE", "mock")
AUTORAG_MODE = os.getenv("AUTORAG_MODE", "mock")

CAMERA_INDEX = int(os.getenv("CAMERA_INDEX", "0"))
# 손목 카메라(RealSense)의 USB 일련번호. 있으면 CAMERA_INDEX 대신 이 카메라의 컬러 영상을 쓴다
CAMERA_SERIAL = os.getenv("CAMERA_SERIAL", "")

# 로봇 (M4). 포트는 /dev/serial/by-id/ 경로를 쓴다
ROBOT_PORT = os.getenv("ROBOT_PORT", "")
ROBOT_ID = os.getenv("ROBOT_ID", "follower")
LEADER_PORT = os.getenv("LEADER_PORT", "")
LEADER_ID = os.getenv("LEADER_ID", "leader")
# 자세 사이를 이동할 때 팔 관절 최고 속도(°/s)
ROBOT_MAX_SPEED_DEG_S = float(os.getenv("ROBOT_MAX_SPEED_DEG_S", "18"))

# Agora 음성 (M6). Agora 클라우드가 LLM_SERVER_API_KEY를 들고 우리 /chat/completions를 부른다
AGORA_APP_ID = os.getenv("AGORA_APP_ID", "")
AGORA_APP_CERTIFICATE = os.getenv("AGORA_APP_CERTIFICATE", "")
LLM_SERVER_API_KEY = os.getenv("LLM_SERVER_API_KEY", "")
# 비워 두면 음성을 켤 때 ngrok을 띄우고 그 주소를 쓴다
PUBLIC_BASE_URL = os.getenv("PUBLIC_BASE_URL", "")

# 평가(eval/run_eval.py)에서만 쓰는 비교용 Claude. 런타임은 Qwen만 쓴다. 비워 두면 Claude 방식은 건너뛴다
EVAL_CLAUDE_API_KEY = os.getenv("EVAL_CLAUDE_API_KEY", "")
EVAL_CLAUDE_BASE_URL = os.getenv("EVAL_CLAUDE_BASE_URL", "")
EVAL_CLAUDE_MODEL = os.getenv("EVAL_CLAUDE_MODEL", "")
