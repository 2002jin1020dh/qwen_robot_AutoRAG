"""docs/actions.md의 스키마와 예시가 서로 맞는지, Qwen이 거부하는 키워드가 없는지 검사한다."""
import json
import re

import jsonschema

from src.config import ROOT
from src.planner import load_plan_schema

# Qwen JSON Schema 모드에서 400 오류가 나는 키워드
UNSUPPORTED = {"uniqueItems", "contains", "minContains", "maxContains", "additionalItems",
               "multipleOf", "patternProperties", "propertyNames"}


def _keys(node):
    if isinstance(node, dict):
        for k, v in node.items():
            yield k
            yield from _keys(v)
    elif isinstance(node, list):
        for v in node:
            yield from _keys(v)


def test_schema_is_valid_and_qwen_compatible():
    schema = load_plan_schema()
    jsonschema.Draft202012Validator.check_schema(schema)
    assert not UNSUPPORTED & set(_keys(schema))


def test_examples_match_schema():
    text = (ROOT / "docs" / "actions.md").read_text(encoding="utf-8")
    section = text.split("\n## 계획 예시\n", 1)[1].split("\n## ", 1)[0]
    examples = [json.loads(b) for b in re.findall(r"```json\n(.*?)```", section, re.S)]
    assert len(examples) == 3
    schema = load_plan_schema()
    for ex in examples:
        jsonschema.validate(ex, schema)


def test_schema_rejects_unknown_places():
    schema = load_plan_schema()
    # 칸(S2)은 이제 놓는 곳이 아니다
    for to in ("basket_green", "S2"):
        bad = {"person": "person_a", "steps": [{"action": "move", "object": "obj_a", "from": "S1", "reason": "x",
                          "to": to, "grasp": "grasp_medium", "sources": ["rules/house_a.md"]}],
               "message": "x"}
        try:
            jsonschema.validate(bad, schema)
        except jsonschema.ValidationError:
            continue
        raise AssertionError(f"없는 위치({to})를 통과시켰다")
