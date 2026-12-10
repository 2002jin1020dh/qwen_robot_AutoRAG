"""지시문 20개를 여러 방식으로 풀게 하고 계획 정답률, 검색 적중률, 걸린 시간, 토큰을 잰다. (M3)

방식 = 모델(qwen | claude) : 문서를 주는 법(none | full | autorag | explore)
  none     문서 없이 묻는다
  full     docs/ 전체를 프롬프트에 넣는다
  autorag  AutoRAG 검색 결과만 넣는다 (런타임이 쓰는 방식)
  explore  문서를 주지 않고, 모델이 도구(list_docs, read_doc)로 docs/를 직접 찾아 읽게 한다

실행: python -m eval.run_eval [--methods qwen:autorag,claude:full] [--limit 3]
결과: eval/results/<시각>.jsonl (호출마다 한 줄)과 <시각>.md (요약 표)
정답률은 첫 계획 기준이다. 런타임의 재계획 1회는 넣지 않았다."""
import argparse
import json
import re
import statistics
import time
from datetime import datetime
from pathlib import Path

from src import config, planner, retrieval, validator
from src.knowledge import DOCS, load_cards, load_rules

HERE = Path(__file__).resolve().parent
CONTEXTS = ("none", "full", "autorag", "explore")
LIMITS = {"timeout": 60, "max_retries": 1}  # 붐비는 시간에 응답 없는 호출 하나가 전체를 멈추게 하지 않는다
MAX_TURNS = 12  # explore에서 모델과 주고받는 횟수 상한
EXPLORE_NOTE = ("문서는 주어지지 않았다. list_docs와 read_doc 도구로 docs/에서 필요한 문서를 찾아 읽은 뒤, "
                "계획 JSON 하나만 출력하라. sources에는 읽은 문서 경로를 쓴다.")
TOOLS = [
    {"type": "function", "function": {"name": "list_docs", "description": "docs/ 아래 문서 경로 목록을 돌려준다.",
                                      "parameters": {"type": "object", "properties": {}}}},
    {"type": "function", "function": {"name": "read_doc", "description": "문서 하나의 본문을 돌려준다.",
                                      "parameters": {"type": "object", "properties": {"path": {"type": "string"}},
                                                     "required": ["path"]}}},
]


def load_instructions() -> list[dict]:
    home = {c["기본 자리"]: obj for obj, c in load_cards().items()}
    rows = [json.loads(line) for line in (HERE / "instructions.jsonl").read_text(encoding="utf-8").splitlines() if line]
    for r in rows:
        r.setdefault("slots", dict(sorted(home.items())))  # slots가 없으면 원래 약통이 모두 제자리에 있다
    return rows


def all_docs() -> list[dict]:
    return [{"source": p.relative_to(DOCS).as_posix(), "content": p.read_text(encoding="utf-8"), "score": 0.0}
            for p in sorted(DOCS.rglob("*.md"))]


def moves_of(plan) -> set | None:
    """계획에서 (물체, 칸, 바구니, 잡기) 묶음을 뽑는다. 계획 모양이 아니거나 같은 단계가 겹치면 None."""
    if not isinstance(plan, dict) or not isinstance(plan.get("steps"), list):
        return None
    moves = [(s.get("object"), s.get("from"), s.get("to"), s.get("grasp")) for s in plan["steps"] if isinstance(s, dict)]
    return set(moves) if len(set(moves)) == len(plan["steps"]) else None


def check_instructions(rows: list[dict]) -> None:
    """정답이 문서와 어긋나지 않는지 본다: 말에서 뽑은 사람·시간대와, 규칙 표로 바로 만든 계획이 정답과 같아야 한다."""
    for r in rows:
        cmd = planner.parse_command(r["text"])
        assert (cmd["person"], cmd["time"]) == (r["person"], r["time"]), f"지시문 {r['id']}: 말에서 뽑은 값 {cmd}"
        got = moves_of(planner._mock_plan(cmd, r["slots"], all_docs()))
        assert got == {tuple(m) for m in r["moves"]}, f"지시문 {r['id']}: 규칙 표로 만든 계획 {got}"


def model_of(kind: str) -> dict:
    from openai import OpenAI
    if kind == "qwen":
        return {"client": OpenAI(api_key=config.QWEN_API_KEY, base_url=config.QWEN_BASE_URL, **LIMITS), "model": config.QWEN_PLAN_MODEL,
                "extra": config.QWEN_EXTRA_BODY, "schema_mode": config.QWEN_JSON_MODE == "json_schema"}
    if not (config.EVAL_CLAUDE_API_KEY and config.EVAL_CLAUDE_BASE_URL and config.EVAL_CLAUDE_MODEL):
        raise SystemExit(".env에 EVAL_CLAUDE_API_KEY, EVAL_CLAUDE_BASE_URL, EVAL_CLAUDE_MODEL이 없어서 claude 방식을 돌릴 수 없다")
    return {"client": OpenAI(api_key=config.EVAL_CLAUDE_API_KEY, base_url=config.EVAL_CLAUDE_BASE_URL, **LIMITS),
            "model": config.EVAL_CLAUDE_MODEL, "extra": {}, "schema_mode": False}


def read_doc(path: str) -> str:
    p = (DOCS / str(path).removeprefix("docs/")).resolve()
    if DOCS.resolve() not in p.parents or not p.is_file():  # 모델이 준 경로라서 docs/ 밖은 읽지 않는다
        return "오류: docs/ 안의 문서 경로가 아니다. list_docs로 경로를 확인한다."
    return p.read_text(encoding="utf-8")


def to_plan(content: str | None):
    """답에서 마지막 JSON 객체를 꺼낸다. 설명 글이나 예시 JSON을 앞에 붙이는 답이 있어서다(qwen:explore 14번). 없으면 받은 그대로 돌려준다."""
    text, dec, found, i = content or "", json.JSONDecoder(), None, 0
    while (i := text.find("{", i)) != -1:
        try:
            found, i = dec.raw_decode(text, i)
        except json.JSONDecodeError:
            i += 1
    return content if found is None else found


def solve(m: dict, context: str, r: dict) -> dict:
    """지시문 하나를 한 방식으로 푼다. 걸린 시간은 검색(ms_search)과 모델(ms_model)로 나눠 잰다."""
    cmd = {"intent": "fetch", "person": r["person"], "time": r["time"]}
    t0 = time.perf_counter()
    docs = {"none": list, "full": all_docs, "explore": list,
            "autorag": lambda: retrieval.search_for(load_rules()[r["person"]]["name"], r["time"])[1]}[context]()
    ms_search = round((time.perf_counter() - t0) * 1000)
    sources = {d["source"] for d in docs}

    explore = context == "explore"
    schema_mode = m["schema_mode"] and not explore  # 도구와 JSON Schema 모드를 같이 못 쓰는 제공자가 있어 explore는 프롬프트로 알려 준다
    system = (planner.ROOT / "prompts" / "planner_system.md").read_text(encoding="utf-8")
    if not schema_mode:
        system += "\n\n## 출력 JSON 스키마\n\n" + json.dumps(planner.load_plan_schema(), ensure_ascii=False)
    user = planner._user_prompt(r["text"], cmd, r["slots"], docs)
    messages = [{"role": "system", "content": system}, {"role": "user", "content": user + ("\n\n" + EXPLORE_NOTE if explore else "")}]
    kwargs = {"model": m["model"], "temperature": 0, "extra_body": m["extra"]}
    if schema_mode:
        kwargs["response_format"] = planner.response_format()
    if explore:
        kwargs["tools"] = TOOLS

    usage = {"turns": 0, "prompt_tokens": 0, "completion_tokens": 0, "cost": 0.0}
    t1 = time.perf_counter()
    for _ in range(MAX_TURNS):
        resp = m["client"].chat.completions.create(messages=messages, **kwargs)
        msg = resp.choices[0].message
        usage["turns"] += 1
        usage["prompt_tokens"] += resp.usage.prompt_tokens
        usage["completion_tokens"] += resp.usage.completion_tokens
        usage["cost"] += getattr(resp.usage, "cost", None) or 0.0  # 비용을 알려 주는 제공자만 (OpenRouter)
        if not msg.tool_calls:
            break
        messages.append(msg)
        for call in msg.tool_calls:
            if call.function.name == "list_docs":
                out = "\n".join(d["source"] for d in all_docs())
            else:
                path = json.loads(call.function.arguments or "{}").get("path", "")
                out = read_doc(path)
                if not out.startswith("오류"):
                    sources.add(str(path).removeprefix("docs/"))
            messages.append({"role": "tool", "tool_call_id": call.id, "content": out})
    ms_model = round((time.perf_counter() - t1) * 1000)

    plan = to_plan(msg.content)
    violations = validator.check(plan, person=r["person"], time=r["time"], slots=r["slots"], sources=sources)
    return {"correct": moves_of(plan) == {tuple(x) for x in r["moves"]}, "valid": not violations,
            "hit": set(r["docs"]) <= sources, "ms_search": ms_search, "ms_model": ms_model, "ms_total": ms_search + ms_model,
            **usage, "sources": sorted(sources), "plan": plan, "violations": violations}


def summarize(rows: list[dict], methods: list[str]) -> str:
    lines = ["| 방식 | 계획 정답 | 검증 통과 | 검색 적중 | 명령당 시간 (중앙값) | 그중 검색 | 모델 왕복 | 입력 토큰 | 출력 토큰 | 비용 합계 |",
             "|---|---|---|---|---|---|---|---|---|---|"]
    for name in methods:
        rs = [r for r in rows if r["method"] == name]
        ok = [r for r in rs if "error" not in r]
        if not ok:
            lines.append(f"| {name} | 전부 오류 ({len(rs)}건) | | | | | | | | |")
            continue
        n = len(rs)
        mean = lambda k: statistics.mean(r[k] for r in ok)  # noqa: E731
        finds = name.split(":")[1] in ("autorag", "explore")  # none과 full은 찾는 단계가 없다
        cost = sum(r["cost"] for r in ok)
        lines.append(
            f"| {name} | {sum(r['correct'] for r in ok)}/{n} | {sum(r['valid'] for r in ok)}/{n} | "
            f"{f'{sum(r['hit'] for r in ok)}/{n}' if finds else '해당 없음'} | "
            f"{statistics.median(r['ms_total'] for r in ok) / 1000:.1f}초 | {statistics.median(r['ms_search'] for r in ok) / 1000:.1f}초 | "
            f"{mean('turns'):.1f} | {mean('prompt_tokens'):.0f} | {mean('completion_tokens'):.0f} | "
            f"{f'${cost:.3f}' if cost else '제공자가 알려 주지 않음'} |")
    return "\n".join(lines)


def report(paths: list[str]) -> None:
    last, models = {}, {}
    for p in paths:
        for line in Path(p).read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            last[row["method"], row["id"]] = row
            models[row["method"].split(":")[0]] = row["model"]
    rows = list(last.values())
    table = summarize(rows, list(dict.fromkeys(r["method"] for r in rows)))
    text = (f"# 평가 결과 (합침)\n\n지시문 {len({r['id'] for r in rows})}개. 모델: {', '.join(f'{k}={v}' for k, v in models.items())}\n"
            f"합친 파일: {', '.join(Path(p).name for p in paths)}\n\n{table}\n")
    (HERE / "results" / "summary.md").write_text(text, encoding="utf-8")
    print(text)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--methods", default="qwen:none,qwen:full,qwen:autorag,qwen:explore")
    ap.add_argument("--limit", type=int, default=0, help="앞에서 몇 개만 돌린다 (시험용)")
    ap.add_argument("--ids", default="", help="이 번호의 지시문만 돌린다 (오류가 난 건을 다시 잴 때). 예: 16,17")
    ap.add_argument("--report", nargs="+", metavar="JSONL",
                    help="결과 파일 여러 개를 합쳐 표만 다시 만든다. 같은 방식·지시문이 겹치면 뒤 파일의 것을 쓴다")
    args = ap.parse_args()
    if args.report:
        return report(args.report)
    methods = args.methods.split(",")
    for name in methods:
        kind, _, context = name.partition(":")
        if kind not in ("qwen", "claude") or context not in CONTEXTS:
            raise SystemExit(f"모르는 방식: {name}")
    rows = load_instructions()
    check_instructions(rows)
    rows = rows[:args.limit or None]
    if args.ids:
        rows = [r for r in rows if str(r["id"]) in args.ids.split(",")]

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    out = HERE / "results" / f"{stamp}.jsonl"
    out.parent.mkdir(exist_ok=True)
    results, models = [], {}
    with out.open("w", encoding="utf-8") as f:
        for name in methods:
            kind, _, context = name.partition(":")
            m = models.setdefault(kind, model_of(kind))
            for r in rows:
                for attempt in (1, 2, 3):
                    try:
                        res = solve(m, context, r)
                    except Exception as e:  # 한 건이 실패해도 나머지는 잰다
                        res = {"error": repr(e)[:300], "correct": False}
                        if "429" in res["error"] and attempt < 3:  # 분당 호출 한도는 쉬었다가 처음부터 다시 잰다
                            time.sleep(40)
                            continue
                    break
                res = {"method": name, "model": m["model"], "id": r["id"], **res}
                results.append(res)
                f.write(json.dumps(res, ensure_ascii=False) + "\n")
                f.flush()
                print(name, r["id"], "오류 " + res["error"] if "error" in res else
                      f"{'정답' if res['correct'] else '오답'} {res['ms_total'] / 1000:.1f}초 왕복 {res['turns']} 입력 {res['prompt_tokens']}")
    table = summarize(results, methods)
    models_line = ", ".join(f"{k}={m['model']}" for k, m in models.items())
    out.with_suffix(".md").write_text(f"# 평가 결과 {stamp}\n\n지시문 {len(rows)}개. 모델: {models_line}\n\n{table}\n", encoding="utf-8")
    print("\n" + table + f"\n\n저장: {out}")


if __name__ == "__main__":
    main()
