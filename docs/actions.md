# 로봇 동작 목록과 계획 JSON 형식

이 문서는 Qwen 계획기가 쓸 수 있는 로봇 동작과 계획 JSON 형식을 정한다. 계획기는 이 문서에 있는 동작만 쓴다. 검증기는 이 문서의 스키마와 제약으로 계획을 검사하고, 통과하지 못한 계획은 실행하지 않는다.

## 위치 ID

| 종류 | ID | 설명 |
|---|---|---|
| 트레이 칸 | `S1`, `S2`, `S3` (1열 3칸) | 물체의 기본 자리. 칸 하나에 물체 1개만 들어간다. |
| 노란 바구니 | `basket_yellow` | 왼쪽. 물체를 여러 개 넣을 수 있다. |
| 회색 바구니 | `basket_gray` | 오른쪽. 물체를 여러 개 넣을 수 있다. |

- 왼쪽, 오른쪽은 말하는 사람이 로봇을 마주 본 기준이다. 트레이 칸은 로봇 앞으로 한 줄로 놓이고, 로봇에 가까운 칸부터 S1, S2, S3이다. 카메라 화면에서 어느 영역이 어느 칸인지는 빈 칸 기준 사진을 찍을 때 정한다.
- 어느 바구니가 누구 것인지는 집안 규칙 문서에 적는다.
- 로봇은 칸에서 집어 바구니에 놓기만 한다. 바구니 안에서 물체를 집는 동작은 없다. 카메라로는 바구니 안 물체의 위치를 정확히 알 수 없기 때문이다. 다 쓴 물체는 사람이 기본 자리에 돌려놓는다.

## 동작 목록

| 동작 | 계획에 쓸 수 있나 | 하는 일 |
|---|---|---|
| `move` | 쓸 수 있다 | 칸에 있는 물체 하나를 집어 바구니에 놓는다. |
| `home` | 쓸 수 없다 | 팔을 기본 자세로 돌린다. 계획을 다 실행하면 로봇 코드가 알아서 부른다. |
| `stop` | 쓸 수 없다 | 그 자리에서 바로 멈춘다. "멈춰" 같은 정지 명령이 오면 서버가 검색과 계획을 건너뛰고 바로 부른다. |

## move 동작의 인자

| 인자 | 형식 | 뜻 |
|---|---|---|
| `object` | `obj_xxx` | 옮길 물체. `docs/objects/`에 카드가 있는 물체만 쓴다. |
| `from` | `S1`~`S3` | 물체가 지금 있는 칸. |
| `reason` | 문장 하나 | 이렇게 옮기는 이유. 화면에 근거로 보여 준다. |
| `to` | `basket_yellow`, `basket_gray` | 물체를 놓을 바구니. 계획의 `person`이 받는 바구니여야 한다. |
| `grasp` | `grasp_xxx` | 잡기 방식. 물체 카드에 적힌 값을 그대로 쓴다. |
| `sources` | 문서 경로 목록 | 이유의 근거가 된 문서. 예: `rules/house_xxx.md`, `objects/obj_xxx.md` |

move 한 번은 로봇에서 아래 순서로 실행된다. 자세는 모두 리더 암으로 미리 기록해 둔 것이다(`data/poses.yaml`).

1. `from` 칸 위 자세로 간다.
2. 그리퍼를 `grasp`의 벌림 폭으로 연다.
3. `from` 칸의 집기 자세로 내려가 그리퍼를 닫고, 다시 칸 위 자세로 올라간 뒤 기본 자세로 간다. 칸과 바구니 사이는 언제나 높은 기본 자세를 거쳐서, 옮기는 길에 바구니 벽을 건드리지 않는다.
4. `to` 바구니 안에서 그 물체의 자리 위로 가서 그리퍼를 연다. 바구니 안 자리는 꺼낸 칸마다 하나씩 정해져 있다(S1 칸의 물체는 S1 자리). 그래서 한 사람이 물체를 여러 개 받아도, 앞서 받은 물체가 바구니에 남아 있어도 서로 겹치지 않는다. 계획에는 바구니만 쓰고 자리는 쓰지 않는다. 놓은 뒤에는 다시 기본 자세로 올라간다.

그래서 기록할 자세는 기본 자세 1개, 칸마다 2개(위, 집기), 바구니마다 칸 수만큼(자리 위)이다. 기본 자세는 손목 카메라가 트레이 3칸을 내려다보는 관찰 자세다. 칸 3개, 바구니 2개이므로 1 + 6 + 6 = 13개다.

## 잡기 방식

모든 잡기 방식은 위에서 수직으로 내려가 평행 그리퍼로 잡는다. 잡기 방식끼리 다른 것은 그리퍼를 벌리는 폭뿐이다. 닫는 힘은 모두 같은 값을 쓴다. 그리퍼는 최대 약 100mm까지 벌어진다.

| ID | 잡는 부분의 폭 | 예 |
|---|---|---|
| `grasp_small` | 3cm 미만 | 작은 병 |
| `grasp_medium` | 3cm 이상 5cm 미만 | 보통 약통 (지금 약통 3개는 모두 이것) |
| `grasp_large` | 5cm 이상 8cm 이하 | 큰 통 |

- 실제 벌림 폭과 닫는 힘은 로봇을 연결한 뒤(M4) 실물로 시험해서 `data/poses.yaml`에 적는다.
- 폭의 경계값은 실제 물체를 잰 뒤 고칠 수 있다. 고치면 물체 카드의 잡기 방식도 같이 확인한다.
- 폭이 8cm보다 넓은 물체는 잡을 수 없으므로 물체 카드를 만들지 않는다.

## 계획이 지켜야 할 제약

검증기가 아래 항목을 모두 검사한다. 하나라도 어기면 계획 전체를 실행하지 않는다.

1. 계획 JSON이 이 문서의 스키마에 맞아야 한다.
2. `object`는 `docs/objects/`에 카드가 있는 물체여야 한다. 카드가 없는 물체는 계획에 넣지 않는다. 그런 물체가 보이면 서버가 사용자에게 무엇인지 묻는다.
3. `from`은 `object`가 지금 실제로 있는 칸이어야 한다.
4. `person`은 요청에서 알아낸 사람이어야 하고, `to`는 집안 규칙 문서에 적힌 그 사람의 바구니여야 한다.
5. 같은 물체를 두 번 옮기지 않는다.
6. `grasp`는 물체 카드에 적힌 잡기 방식과 같아야 한다.
7. `sources`는 이번 검색에서 받은 문서 안에서만 고른다.
8. 집안 규칙에 따라 `person`이 그 시간대에 받는 물체만 옮긴다.

줄 것이 없거나 규칙 때문에 줄 수 없으면 `steps`를 빈 목록으로 두고, 이유를 `message`에 쓴다.

## 계획 JSON 형식

| 필드 | 형식 | 뜻 |
|---|---|---|
| `person` | `person_a`, `person_b` | 물체를 받는 사람. 보통 말한 사람이다. |
| `steps` | move 단계 목록 (0~10개) | 적힌 순서대로 실행한다. |
| `message` | 한두 문장 | 사용자에게 음성으로 들려줄 안내. |

단계 하나의 필드는 `action`, `object`, `from`, `reason`, `to`, `grasp`, `sources` 순서로 쓴다. 놓을 곳을 정하기 전에 이유부터 쓰게 하려고 `reason`을 `to`보다 앞에 두었다.

## 계획 예시

아래 예시에 나오는 물체와 규칙은 형식을 보여 주기 위한 것이다. 실제 물체 카드나 집안 규칙이 아니다.

### 예시 1: 한 사람에게 두 개 주기

상황: `person_a`가 요청했다. S1에 `obj_sample_a`, S2에 `obj_sample_b`가 있다.

```json
{
  "person": "person_a",
  "steps": [
    {
      "action": "move",
      "object": "obj_sample_a",
      "from": "S1",
      "reason": "예시 규칙 1에 따라 person_a에게 준다.",
      "to": "basket_yellow",
      "grasp": "grasp_medium",
      "sources": ["rules/house_sample.md", "objects/obj_sample_a.md"]
    },
    {
      "action": "move",
      "object": "obj_sample_b",
      "from": "S2",
      "reason": "예시 규칙 2에 따라 person_a에게 준다.",
      "to": "basket_yellow",
      "grasp": "grasp_small",
      "sources": ["rules/house_sample.md", "objects/obj_sample_b.md"]
    }
  ],
  "message": "예시 물체 A와 B를 바구니에 넣어 드릴게요."
}
```

### 예시 2: 다른 사람에게 하나 주기

상황: `person_b`가 요청했다. S3에 `obj_sample_c`가 있다.

```json
{
  "person": "person_b",
  "steps": [
    {
      "action": "move",
      "object": "obj_sample_c",
      "from": "S3",
      "reason": "예시 규칙 3에 따라 person_b에게 준다.",
      "to": "basket_gray",
      "grasp": "grasp_large",
      "sources": ["rules/house_sample.md"]
    }
  ],
  "message": "예시 물체 C를 바구니에 넣어 드릴게요."
}
```

### 예시 3: 줄 것이 없을 때

상황: 예시 규칙에 따르면 `person_b`가 지금 받을 물체가 없다.

```json
{
  "person": "person_b",
  "steps": [],
  "message": "지금은 드릴 것이 없어요."
}
```

## 계획 JSON 스키마

Qwen을 부를 때 `response_format`에 `{"type": "json_schema", "json_schema": {"name": "robot_plan", "strict": true, "schema": 아래 스키마}}`를 넣는다. `src/planner.py`는 이 절의 JSON을 그대로 읽어서 쓰므로, 스키마를 고칠 때는 여기만 고친다.

- Qwen JSON Schema 모드에서 아래 키워드를 쓰면 400 오류가 난다. 이 스키마에는 쓰지 않는다(`tests/test_actions_schema.py`가 검사한다). `uniqueItems`, `contains`, `minContains`, `maxContains`, `additionalItems`, `multipleOf`, `patternProperties`, `propertyNames`
- JSON Schema 모드는 일부 모델만 지원하고, thinking 모드에서는 쓸 수 없다. 리전에 따라 아직 지원하지 않는 곳도 있다. 못 쓰는 환경이면 `.env`의 `QWEN_JSON_MODE`를 `json_object`로 바꾸고, 검증기가 같은 스키마로 검사한다.

```json
{
  "type": "object",
  "properties": {
    "person": {
      "type": "string",
      "description": "물체를 받는 사람.",
      "enum": ["person_a", "person_b"]
    },
    "steps": {
      "type": "array",
      "description": "적힌 순서대로 실행할 move 단계. 줄 것이 없으면 빈 목록.",
      "maxItems": 10,
      "items": { "$ref": "#/$defs/move" }
    },
    "message": {
      "type": "string",
      "description": "사용자에게 음성으로 들려줄 한두 문장.",
      "minLength": 1,
      "maxLength": 150
    }
  },
  "required": ["person", "steps", "message"],
  "additionalProperties": false,
  "$defs": {
    "move": {
      "type": "object",
      "properties": {
        "action": { "const": "move" },
        "object": {
          "type": "string",
          "description": "옮길 물체 ID. 물체 카드가 있는 물체만.",
          "pattern": "^obj_[a-z0-9_]+$"
        },
        "from": {
          "type": "string",
          "description": "물체가 지금 있는 칸.",
          "enum": ["S1", "S2", "S3"]
        },
        "reason": {
          "type": "string",
          "description": "이렇게 옮기는 이유 한 문장.",
          "minLength": 1,
          "maxLength": 150
        },
        "to": {
          "type": "string",
          "description": "person이 받는 바구니.",
          "enum": ["basket_yellow", "basket_gray"]
        },
        "grasp": {
          "type": "string",
          "description": "물체 카드에 적힌 잡기 방식.",
          "enum": ["grasp_small", "grasp_medium", "grasp_large"]
        },
        "sources": {
          "type": "array",
          "description": "이유의 근거가 된 문서 경로. 이번 검색에서 받은 문서만.",
          "minItems": 1,
          "maxItems": 5,
          "items": {
            "type": "string",
            "pattern": "^(actions\\.md|objects/obj_[a-z0-9_]+\\.md|rules/house_[a-z0-9_]+\\.md)$"
          }
        }
      },
      "required": ["action", "object", "from", "reason", "to", "grasp", "sources"],
      "additionalProperties": false
    }
  }
}
```
