"""AutoRAG 검색. AUTORAG_MODE=lite는 `autorag lite retrieve`를 부르고, mock은 docs/ 문서 전체를 돌려준다.
결과는 [{"source": "rules/house_demo.md", "content": 본문 조각, "score": 점수}]이고 source는 docs/ 기준 경로다."""
import json
import re
import subprocess
from pathlib import Path

from src import config
from src.knowledge import DOCS


def search(query: str, top_k: int = 6) -> list[dict]:
    if config.AUTORAG_MODE == "mock":
        return [{"source": p.relative_to(DOCS).as_posix(), "content": p.read_text(encoding="utf-8"), "score": 0.0}
                for p in sorted(DOCS.rglob("*.md"))]
    if config.AUTORAG_MODE != "lite":
        raise NotImplementedError(f"AUTORAG_MODE={config.AUTORAG_MODE}는 아직 없다. mock이나 lite를 쓴다")
    try:
        out = subprocess.run(["autorag", "lite", "retrieve", query, "--top-k", str(top_k),
                              "--config", config.AUTORAG_CONFIG, "--json"],
                             cwd=config.ROOT, capture_output=True, text=True, timeout=60)
    except FileNotFoundError:
        raise RuntimeError("autorag가 PATH에 없다. conda activate lerobot 뒤에 실행한다") from None
    if out.returncode != 0:
        raise RuntimeError(f"autorag lite retrieve 실패 ({out.returncode}): {out.stderr.strip()[-500:]}")
    return parse_lite(out.stdout)


def parse_lite(stdout: str) -> list[dict]:
    data = json.loads(stdout)
    if not data.get("ok"):
        raise RuntimeError(f"AutoRAG 검색 실패: {stdout[:500]}")
    return [{"source": Path(r["source"]).relative_to(DOCS).as_posix(),
             "content": _strip_index_path(r["content"], r["metadata"].get("minsyncPath")),
             "score": r["score"]} for r in data["results"]]


def _strip_index_path(content: str, path: str | None) -> str:
    """조각 첫 줄에 붙는 색인 경로('files/docs/x.md.md' 또는 'files/docs/x.md.md > 절 제목')를 뗀다. 프롬프트 토큰만 늘린다."""
    first, _, rest = content.partition("\n")
    return rest if path and first.startswith(path) else content


def search_for(person_name: str, time: str) -> tuple[list[str], list[dict]]:
    """규칙 문서를 찾고, 거기 나온 물체 ID로 물체 카드를 한 번 더 찾는다. (검색어 목록, 결과)를 돌려준다.
    한 번만 찾으면 그 시간대에 필요한 카드가 상위에 안 들 때가 있었다 ("A 저녁"에서 해담 카드 누락)."""
    queries = [f"{person_name} {time} 받는 약"]
    hits = search(queries[0])
    named = re.findall(r"obj_[a-z0-9_]+", " ".join(h["content"] for h in hits if h["source"].startswith("rules/")))
    missing = sorted(set(named) - {Path(h["source"]).stem for h in hits})
    if missing:
        queries.append(" ".join(missing))
        hits += search(queries[1], top_k=len(missing) + 2)
    unique = {(h["source"], h["content"]): h for h in hits}  # 두 번째 검색에 규칙 문서가 또 나온다
    return queries, list(unique.values())
