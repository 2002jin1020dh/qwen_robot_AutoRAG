"""모든 단계를 logs/에 JSONL로 남긴다. 명령 하나가 run_id 하나다. 평가와 실패 분석에 쓴다."""
import json
import time
import uuid
from datetime import datetime

from src import config
from src.config import ROOT

LOG_DIR = ROOT / "logs"
listeners = []  # 단계 기록을 받아 보는 함수들(근거 표시 화면). 화면 오류가 기록을 막지 않는다


class RunLog:
    def __init__(self, text: str):
        self.run_id = uuid.uuid4().hex[:8]
        self.t0 = time.perf_counter()
        self.step("input", text=text)

    def step(self, name: str, **data):
        """한 단계를 한 줄로 쓴다. t_ms는 명령을 받은 뒤 지난 시간이다."""
        rec = {"ts": datetime.now().isoformat(timespec="milliseconds"), "run_id": self.run_id, "step": name,
               "t_ms": round((time.perf_counter() - self.t0) * 1000), **data}
        LOG_DIR.mkdir(exist_ok=True)
        with (LOG_DIR / f"{datetime.now():%Y-%m-%d}.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        for listen in listeners:
            try:
                listen(rec)
            except Exception as e:
                print(f"단계 표시 오류: {e!r}", flush=True)


def used_tokens() -> int:
    """logs/에 남은 Qwen 토큰 합.
    shortcut: 로그를 지우면 0부터 다시 센다. 실제 청구액은 콘솔의 Budgets로 본다."""
    return sum(json.loads(line).get("tokens", 0)
               for p in LOG_DIR.glob("*.jsonl") for line in p.open(encoding="utf-8"))


def call_line(rec: dict, steps: dict) -> str | None:
    """Qwen과 AutoRAG를 부른 단계를 터미널에 한 줄로 보여 준다(영상에서 실제 호출이 보이게). 걸린 시간은 바로 앞 단계와의 차이다."""
    prev = {"slots": "parse", "retrieval": "slots", "plan": "retrieval"}.get(rec["step"])
    sec = (rec["t_ms"] - steps[prev]["t_ms"]) / 1000 if prev in steps else None
    took = f"{sec:.1f}초" if sec is not None else ""
    if rec["step"] == "slots" and rec.get("identity_shot"):
        same = ", ".join(f"{k} {'같음' if v else '다름'}" for k, v in rec.get("same", {}).items())
        return f"[Qwen-VL] {config.QWEN_VL_MODEL} 원래 약통 확인 → {same} (칸 확인 {took}, {rec.get('tokens', 0)}토큰)"
    if rec["step"] == "retrieval":
        docs = list(dict.fromkeys(h[0] for h in rec.get("hits", [])))
        how = "[AutoRAG] autorag lite retrieve" if config.AUTORAG_MODE == "lite" else "[검색 모의]"  # 모의 모드는 AutoRAG를 부르지 않는다
        return f"{how} {' / '.join(repr(q) for q in rec.get('queries', []))} → {', '.join(docs)} ({took})"
    if rec["step"] == "plan" and "model" in rec:
        plan = rec.get("plan")
        steps_ = [f"{x['object']} {x['from']}→{x['to']}" for x in plan.get("steps", [])] if isinstance(plan, dict) else []
        verdict = "검증 통과" if not rec.get("violations") else f"검증 위반 {len(rec['violations'])}건"
        return f"[Qwen] {rec['model']} 계획 → {', '.join(steps_) or '옮길 것 없음'} | {verdict} ({rec.get('ms', 0) / 1000:.1f}초, {rec.get('tokens', 0)}토큰)"
    return None


def echo_calls():
    """명령을 처리하는 동안 Qwen과 AutoRAG 호출을 터미널에 한 줄씩 찍게 한다 (텍스트 CLI가 쓴다)."""
    seen = {}

    def on_step(rec):
        if rec["step"] == "input":
            seen.clear()
        seen[rec["step"]] = rec
        if line := call_line(rec, seen):
            print(line, flush=True)
    listeners.append(on_step)
