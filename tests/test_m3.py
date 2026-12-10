"""M3 평가: 지시문 정답이 문서와 맞는지, 채점과 문서 읽기 도구가 맞게 도는지. 모델은 부르지 않는다."""
from eval import run_eval


def test_instructions_match_docs():
    rows = run_eval.load_instructions()
    assert len(rows) == 20
    run_eval.check_instructions(rows)  # 말에서 뽑은 사람·시간대, 규칙 표로 만든 계획이 정답과 같다


def test_moves_of():
    step = {"object": "obj_x", "from": "S1", "to": "basket_y", "grasp": "grasp_medium"}
    assert run_eval.moves_of({"steps": [step]}) == {("obj_x", "S1", "basket_y", "grasp_medium")}
    assert run_eval.moves_of({"steps": []}) == set()
    assert run_eval.moves_of("JSON이 아닌 답") is None
    assert run_eval.moves_of({"steps": [step, step]}) is None  # 같은 단계를 두 번 내면 오답


def test_read_doc_stays_in_docs():
    assert run_eval.read_doc("rules/house_demo.md").startswith("# 집안 규칙")
    assert run_eval.read_doc("docs/rules/house_demo.md").startswith("# 집안 규칙")
    for outside in ("../.env", "/etc/passwd", "rules/../../README.md", "rules"):
        assert run_eval.read_doc(outside).startswith("오류"), outside


def test_to_plan():
    assert run_eval.to_plan('```json\n{"steps": []}\n```') == {"steps": []}
    assert run_eval.to_plan("모르겠다") == "모르겠다"
    assert run_eval.to_plan('예시: {"steps": [1]} 최종: ```json\n{"steps": []}\n```') == {"steps": []}  # 마지막 것
    assert run_eval.to_plan(None) is None


def test_report_keeps_last_row(tmp_path, monkeypatch, capsys):
    row = {"method": "qwen:autorag", "model": "m", "id": 1, "correct": False, "error": "429"}
    good = row | {"correct": True, "valid": True, "hit": True, "ms_search": 1000, "ms_model": 2000, "ms_total": 3000,
                  "turns": 1, "prompt_tokens": 10, "completion_tokens": 5, "cost": 0.0}
    del good["error"]
    a, b = tmp_path / "a.jsonl", tmp_path / "b.jsonl"
    a.write_text(run_eval.json.dumps(row) + "\n", encoding="utf-8")
    b.write_text(run_eval.json.dumps(good) + "\n", encoding="utf-8")
    monkeypatch.setattr(run_eval, "HERE", tmp_path)
    (tmp_path / "results").mkdir()
    run_eval.report([str(a), str(b)])
    assert "| qwen:autorag | 1/1 | 1/1 | 1/1 | 3.0초 | 1.0초 |" in capsys.readouterr().out
