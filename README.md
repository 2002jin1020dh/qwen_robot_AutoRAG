# 큐웬 로봇

**규칙 문서 한 줄을 고치면, 다시 학습하지 않아도 행동이 바뀌는 가정 돌봄 로봇팔.**

<p align="center">
  <img src="docs/demo_1.gif" alt="Qwen Robot demo" width="100%">
  <br>
  <sub>장면 1 · 할머니의 아침 약 (실제 촬영, 2.5배속). 오른쪽 아래는 이 촬영 때 서비스가 남긴 Qwen·AutoRAG 호출 기록이다.</sub>
</p>

> 🎬 **데모 영상 (YouTube, 2분 41초)**: [TODO_YOUTUBE_LINK](https://youtu.be/lP3iSZy_QkQ)

## 한눈에 보기

| | |
|---|---|
| **누구를 위한 것** | 여러 가족이 서로 다른 약을 다른 시간에 챙겨 먹는 집. 특히 약을 직접 찾아 꺼내기 번거로운 어르신과, 복약 규칙을 챙기는 보호자 |
| **무엇을 하나** | "나 할머니야, 아침약 줘"라고 말하면, 말한 사람과 시간대에 맞는 약통을 트레이에서 꺼내 그 사람의 바구니에 넣는다 |
| **어떻게** | 누가 언제 어떤 약을 받는지는 **집안 규칙 문서**에 있다. 명령마다 **AutoRAG Agent**가 그 문서를 찾고, **Qwen**이 찾은 문서만 근거로 계획을 세우고, **코드**가 계획을 규칙과 대조한 뒤에만 로봇이 움직인다 |
| **결과** | 지시문 20개 × 3회: Qwen + AutoRAG **58/60 정답**, 문서 전체를 넣을 때보다 **입력 토큰 절반**, 모델이 직접 문서를 뒤질 때보다 **7.5배 빠름**. 잘못 옮기려 한 계획 **8건은 모두 실행 전에 차단** |
| **대회 제공 API** | Qwen API(`qwen3.7-plus`: 계획·사진 확인), AutoRAG Agent 2.16.4(명령마다 규칙 검색). 런타임 판단은 전부 Qwen이 한다 |

## 해결하려는 문제

**약은 사람마다, 시간대마다 다르고, 자주 바뀐다.** 한 집에 사는 할머니와 할아버지만 해도 챙기는 약과 먹는 시간이 다르다. 약이 바뀌거나 시간이 달라지는 일도 잦다.

- **사람에게 맡기면**: 누구 약인지, 지금 먹을 약인지 헷갈리기 쉽다. 알림 앱은 시간을 알려 줄 뿐 약을 꺼내 주지 않는다.
- **로봇이 행동을 학습하게 하면**: 규칙이 바뀔 때마다 데이터를 다시 모으고 다시 학습해야 한다. 집마다 규칙이 다르니 집마다 따로 해야 한다.
- **규칙을 프롬프트에 통째로 넣으면**: 문서가 늘수록 토큰과 응답 시간이 늘고, 관계없는 내용이 섞여 판단이 흐려진다. 그리고 모델이 틀리면 로봇이 그대로 움직인다.

**큐웬 로봇의 접근**

1. 규칙은 사람이 읽고 고칠 수 있는 **문서**로 둔다. 약이 바뀌면 문서 한 줄을 고치고 색인을 갱신하면 끝이다. 모델도 코드도 그대로다.
2. 명령마다 **필요한 규칙만 찾아서** 모델에 준다 (AutoRAG Agent).
3. 모델이 틀려도 **움직이기 전에 코드가 막는다.** 다른 사람의 약, 다른 시간대의 약, 칸에 없는 약통, 검색되지 않은 문서를 근거로 댄 계획은 실행되지 않는다.

> 시연용 약은 모두 가상이며 실제 복용법이 아니다 (`docs/rules/house_demo.md`).

## 데모 영상에서 보이는 것

| 시간 | 장면 | 보이는 것 |
|---|---|---|
| 0:19~1:00 | 할머니의 아침 약 | 음성 명령 → Qwen 사진 확인 → AutoRAG 규칙 검색 → Qwen 계획 → 코드 검증 → 로봇이 노란 바구니에 철분약을 넣음 |
| 1:00~1:39 | 퇴근길 할아버지의 저녁 약 | 같은 로봇이 다른 사람에게 다른 약을 다른 바구니에 준비 |
| 1:39~2:02 | 규칙 한 줄 고치기 | 규칙 문서 한 줄 수정 → 색인 갱신 → 같은 명령에 다른 약을 계획. 다시 학습한 것은 없음 |
| 2:02~2:23 | 비교 결과 | 아래 비교 실험의 핵심 숫자 |

**영상에 대해 미리 밝혀 둘 점**

- 로봇 장면은 실제 촬영이다. 화면의 "지금 하는 일"과 "실제 호출 기록" 패널은 그 촬영 때 서비스가 `logs/`에 남긴 기록(시각, 음성 인식 결과, 검색어와 찾은 문서, 모델, 걸린 시간, 토큰 수)을 그대로 옮겨 그린 것이다. Qwen에 보낸 트레이 사진도 그 실행의 실제 사진이다.
- 로봇이 움직이는 구간은 빠르게 돌렸고, 배속은 화면에 표시했다.
- "규칙 한 줄 고치기" 장면은 Qwen과 AutoRAG를 실제로 호출했고, 로봇과 카메라는 모의 모드로 돌렸다. 화면에도 그렇게 적었다.
- 도입 그림은 AI로 생성했고 "연출 이미지"라고 표시했다. 해설 음성은 Qwen 음성 모델(Qwen Audio TTS)로 만들었다.

## 시스템 구성

```mermaid
flowchart LR
    V["🎙️ 음성<br/>Agora STT"] --> S["우리 서버<br/>의도·사람·시간대"]
    S -->|"멈춰"| STOP["즉시 정지"]
    S --> C["📷 칸 확인<br/>손목 카메라 + Qwen-VL"]
    C --> R["🔎 AutoRAG Agent<br/>규칙·물체 카드 검색"]
    R --> P["🧠 Qwen 계획<br/>JSON Schema"]
    P --> CHK{"✅ 코드 검증<br/>제약 8개"}
    CHK -->|"위반"| P
    CHK -->|"통과"| ROB["🦾 reBot B601<br/>약통 이동"]
    ROB --> OK["📷 꺼낸 칸 비었는지 확인"]
    S -.-> T["🔊 Agora TTS"]
```

1. **음성**: Agora가 말을 글로 바꿔 우리 서버에 보낸다. "멈춰"는 검색과 계획을 건너뛰고 바로 정지한다.
2. **칸 확인**: 손목 카메라 사진을 빈 트레이 사진과 비교해 칸마다 약통이 있는지 본다. 관찰 자세가 올 때마다 조금씩 다르게 멈추므로, 트레이 앞면 무늬로 화면을 기준 사진에 맞춘 뒤 비교한다. 약통이 있으면 Qwen에 견본 사진과 나란히 보여 주고 그 칸의 원래 약통이 맞는지 묻는다. 아니면 "모르는 물체"로 두고 건드리지 않는다.
3. **검색**: AutoRAG가 `docs/`에서 그 사람과 시간대의 규칙을 찾고, 규칙에 나온 약통의 물체 카드를 한 번 더 찾는다.
4. **계획**: Qwen이 찾은 문서만 근거로 계획 JSON을 만든다(JSON Schema 모드). 단계마다 근거로 쓴 문서 경로를 적는다.
5. **검증**: 코드가 제약 8개를 검사한다. 다른 사람의 약, 다른 시간대의 약, 칸에 없는 물체, 검색 결과에 없는 문서를 근거로 댄 계획은 통과하지 못한다. 어기면 위반 내용을 붙여 한 번 다시 계획하게 하고, 그래도 어기면 실행하지 않는다.
6. **실행과 확인**: 기록해 둔 자세로 약통을 옮긴 뒤, 꺼낸 칸이 비었는지 사진으로 확인한다. 실패하면 한 번 다시 하고, 그래도 안 되면 말로 알린다.
7. **근거 화면**: 단계별 진행, 계획, 근거 문서를 화면에 보여 준다. 모든 단계는 `logs/`에 JSONL로 남는다.

### 왜 이렇게 구성했나

| 결정 | 이유 (측정값) |
|---|---|
| 규칙을 학습 대신 **문서 + 검색**으로 | 규칙이 바뀌어도 문서 한 줄과 색인 갱신으로 끝난다. 문서 없이 Qwen만 쓰면 20문제 중 5개만 맞혔다(그것도 모두 "줄 약이 없다"가 정답인 문제) |
| 문서 전체 대신 **AutoRAG가 찾은 조각만** | 정답 54/60 → 58/60, 입력 토큰 4,489 → 2,257 |
| 모델이 직접 뒤지는 방식 대신 **AutoRAG 검색** | 명령당 42.5초 → 5.7초, 모델 왕복 5.7회 → 1회. 말로 부리는 로봇은 몇 초 안에 반응해야 한다 |
| 런타임 검색은 **AutoRAG Lite**, 본 검색은 비실시간 용도 | Lite 검색은 약 1.5초, 본 검색(`autorag search`)은 47~61초가 걸렸다 |
| 사진 확인에 **plus** 사용 | 뚜껑이 잘린 셋째 칸 장면에서 `qwen3.7-flash`는 3/10, `qwen3.7-plus`는 10/10을 알아봤다 |
| 계획 뒤에 **코드 검증** | 측정 중 Qwen이 낸 잘못된 계획 8건이 모두 검증에서 걸렸다. 위반하면 1회 재계획, 그래도 위반하면 움직이지 않는다 |

## 대회 제공 API를 쓰는 곳

### Qwen API (대회 제공 주소와 키)

| 모델 | 쓰는 곳 |
|---|---|
| `qwen3.7-plus` | 계획. 검색된 규칙과 물체 카드를 근거로 어느 칸의 약통을 어느 바구니에 줄지 JSON으로 만든다 (`src/planner.py`) |
| `qwen3.7-plus` (이미지 입력) | 칸에 놓인 약통이 원래 약통인지 견본 사진과 비교한다 (`src/vision.py`) |
| `qwen3.7-plus`, `qwen3.8-flash` | AutoRAG 본 검색의 검색 모델과 판단 모델로 연결해 보았다 (아래 "AutoRAG 본 검색을 Qwen으로 돌려 본 결과"). 런타임 기본값은 아니다 |
| Agora AresSTT (ko-KR) | 음성 인식 |
| Agora MiniMax speech-2.8-turbo | 음성 합성 |
| Claude Sonnet 5.5 | 비교 실험의 비교 대상으로만 썼다. 런타임에는 쓰지 않는다 |

- 런타임의 판단은 전부 Qwen이 한다. Claude는 비교 실험에서만 썼다.
- 명령마다 터미널과 화면에 `[Qwen-VL]`, `[Qwen]` 호출 줄이 찍힌다. 어느 모델이 몇 초, 몇 토큰으로 답했는지 보인다. 데모 영상의 "실제 호출 기록" 패널이 이 기록이다.
- 로봇은 Seeed reBot Arm B601-DM을 LeRobot으로 제어하고, 학습된 정책 없이 리더 암으로 기록한 자세 사이를 움직인다.

### AutoRAG Agent 2.16.4 (`@autorag/librarian`)

AutoRAG 1.x가 아니라 AutoRAG Agent CLI(`autorag`, 2.16.4)를 쓴다. 서비스가 명령마다 직접 호출한다.

- **색인**: `docs/`의 집안 규칙, 물체 카드, 로봇 동작 목록을 AutoRAG Agent가 색인한다 (`autorag lite refresh --config ./autorag.json`).
- **검색 (명령마다 호출)**: `src/retrieval.py`가 `autorag lite retrieve`를 부른다. 먼저 사람과 시간대로 규칙을 찾고, 규칙에 나온 물체 ID로 카드를 한 번 더 찾는다. 호출마다 `[AutoRAG]` 줄(검색어, 찾은 문서, 걸린 시간)이 찍히고, 데모 영상의 호출 기록 패널에도 나온다.
- **근거 제한**: 계획의 각 단계는 AutoRAG 검색 결과에 있는 문서만 근거로 댈 수 있다(검증 제약 7번). 그 문서 경로를 화면에 보여 준다.
- **규칙 변경**: 규칙 문서를 고치고 색인을 갱신하면 다음 명령부터 행동이 바뀐다.
- **본 검색**: 모델이 검색을 계획하고 읽고 출처를 달아 답하는 `autorag search`도 Qwen만으로 연결해 돌렸다. 아래에 결과가 있다.

## 결과: AutoRAG + Qwen과 다른 방식 비교

같은 지시문 20개를 일곱 가지 방식으로 풀게 했다. 모델은 Qwen(`qwen3.7-plus`)과 Claude(Sonnet 5.5)이고, 문서를 주는 방법은 네 가지다. Qwen의 "문서 전체"와 "AutoRAG" 방식은 세 번씩(60건), 나머지는 한 번씩(20건) 쟀다.

| 모델 | 문서를 주는 방법 | 계획 정답 | 명령당 시간 | 모델 왕복 | 입력 토큰 | 20건 비용 |
|---|---|---|---|---|---|---|
| Qwen | 주지 않음 | 5/20 | 2.5초 | 1 | 653 | $0.004 |
| Qwen | 문서 전체를 프롬프트에 | 54/60 | 4.9초 | 1 | 4,489 | $0.023 |
| **Qwen** | **AutoRAG가 찾은 것만 (이 로봇의 방식)** | **58/60** | **5.7초** | **1** | **2,257** | **$0.013** |
| Qwen | 모델이 도구로 직접 찾아 읽기 | 19/20 | 42.5초 | 5.7 | 16,428 | $0.092 |
| Claude | 문서 전체를 프롬프트에 | 20/20 | 4.3초 | 1 | 8,359 | $0.388 |
| Claude | AutoRAG가 찾은 것만 | 20/20 | 5.2초 | 1 | 4,578 | $0.233 |
| Claude | 모델이 도구로 직접 찾아 읽기 | 20/20 | 8.9초 | 3.0 | 14,532 | $0.678 |

- **Qwen은 AutoRAG가 찾은 것만 넣었을 때 더 많이 맞혔고, 입력 토큰은 절반이었다.** 세 번 재서 문서 전체 방식은 17, 19, 18개를, AutoRAG 방식은 20, 19, 19개를 맞혔다(54/60 대 58/60). 표본이 작아서 이 차이를 단정하지는 않는다. 시간은 AutoRAG 쪽이 검색에 드는 1.5초만큼 더 걸렸다.
- **Qwen의 실수는 트레이 상태가 평소와 다른 문제에 몰려 있었다.** 칸이 비었거나 모르는 약통이 놓인 8문제에서만 틀렸다(문서 전체 18/24, AutoRAG 22/24). 약통이 모두 제자리에 있는 12문제는 두 방식 모두 세 번 다 맞혔다(36/36).
- **약통을 잘못 옮기려 한 계획은 모두 검증에서 걸렸다.** 세 번의 측정에서 Qwen이 그런 계획을 8건 냈고, 하나도 검증을 통과하지 못했다. 비었거나 다른 물체가 놓인 칸에서 약통을 꺼내려 한 6건은 제약 3번에, 없는 철분약 대신 비타민을 주려 한 2건은 제약 8번에 걸렸다. 런타임에서는 이때 한 번 다시 계획하게 하고, 그래도 틀리면 움직이지 않는다.
- **모델이 직접 찾아 읽는 방식보다 AutoRAG가 빠르고 싸다.** Qwen 기준으로 시간은 7.5배(42.5초 → 5.7초), 입력 토큰은 7.3배(16,428 → 2,257) 차이가 났다. 직접 찾는 방식은 폴더 목록을 보고 문서를 하나씩 여는 왕복이 평균 5.7번 필요했다. Claude에서도 AutoRAG를 쓰면 직접 찾을 때보다 비용이 3분의 1이었다.
- **Qwen + AutoRAG는 Claude보다 훨씬 싸다.** 20건 비용이 $0.013으로, Claude + AutoRAG($0.233)의 약 18분의 1, Claude + 문서 전체($0.388)의 약 31분의 1이다. 정답은 Claude가 20/20, Qwen + AutoRAG가 58/60이었고, Qwen이 틀린 2건은 위에 적은 대로 검증에서 걸렸다.
- **문서 없이는 풀 수 없다.** 문서를 주지 않은 Qwen이 맞힌 5건은 모두 "줄 약이 없다"가 정답인 문제였다. 무엇을 줄지 알아야 하는 15건은 하나도 맞히지 못했다.

읽을 때 알아 둘 점이 있다.

- temperature는 0이지만 측정할 때마다 답이 조금씩 달랐다. 그래서 핵심인 두 방식은 세 번 쟀다. 시간은 중앙값이고, 대회장에서 여러 팀이 함께 쓰는 Qwen 주소로 쟀다. 호출당 2초에서 30초까지 흔들렸으므로 Qwen의 시간은 한가한 때보다 길게 나왔을 수 있다.
- 정답은 첫 계획 기준이다. 런타임의 재계획 1회는 넣지 않았다.
- 지시문은 사람을 A, B로 부른다. 측정한 뒤 규칙 문서의 사람 표에 '부르는 말' 칸(할머니, 할아버지)을 더했다. 그 밖의 문서 내용은 측정 때와 같다.
- Claude 비용은 OpenRouter가 실제로 청구한 값이다. Qwen은 대회 주소가 비용을 알려 주지 않아서, 잰 토큰 수에 OpenRouter의 같은 모델 공시 단가(입력 $0.22, 출력 $0.88 / 100만 토큰)를 곱해 환산했다.
- 입력 토큰은 모델마다 세는 방식이 달라서 모델끼리는 비용으로 비교해야 한다. 같은 모델 안에서는 토큰으로 비교해도 된다.
- 문서가 5개(13KB)뿐이라 AutoRAG는 거의 모든 문서에서 조각을 가져왔다. 토큰이 준 것은 긴 동작 목록 문서에서 필요한 조각만 가져왔기 때문이다. 그래서 검색 적중률(20/20)은 이 크기에서는 변별력이 없어 표에서 뺐다. 문서가 늘면 차이가 더 벌어질 것으로 보지만, 그건 재지 않았다.
- "모델이 도구로 직접 찾아 읽기"는 문서를 주지 않고 `list_docs`, `read_doc` 도구만 준 방식이다. 이 방식에서 Qwen이 틀린 1건은 계획 JSON을 내지 않고 말로 끝낸 경우다.

지시문과 정답은 `eval/instructions.jsonl`, 채점 코드는 `eval/run_eval.py`, 호출마다의 기록과 합친 표는 `eval/results/`에 있다. 다시 재는 방법은 아래 "평가 다시 돌리기"에 있다.

## AutoRAG 본 검색을 Qwen으로 돌려 본 결과

런타임은 모델 없이 찾기만 하는 AutoRAG Lite를 쓴다. 대회 현장에서는 AutoRAG의 본 검색(`autorag search`: 모델이 검색을 계획하고, 읽고, 출처를 달아 답한다)도 Qwen만으로 돌려 보았다.

- **설정**: 검색 모델은 `qwen3.7-plus`, 판단 모델(Jev)은 `"backend": "sllm"`으로 두고 `qwen3.8-flash`가 맡게 했다. AutoRAG 모델 목록의 `qwen-token-plan` 항목에 대회 주소(`baseUrl`)와 키 환경변수 이름(`apiKeyEnv`)만 바꿔 넣었다. 검색할 때는 `--fast-thinking off --final-thinking off`를 붙였다. Qwen은 thinking을 끄지 않으면 간단한 질문에도 `qwen3.8-flash`가 21초 걸렸다(끄면 0.9초).
- **결과**: "A가 아침에 받는 약은 무엇이고 어느 바구니에 넣나?"에 "철분약 솔빛이며 왼쪽 노란 바구니에 넣는다 [1]"이라고 답했고, 출처로 `rules/house_demo.md` 1~22행을 달았다.
- **시간**: 세 번 돌려 두 번 성공했고 47초, 61초가 걸렸다. 한 번은 판단 모델 응답 실패로 끝났다(종료 코드 3). 여러 팀이 같은 주소를 쓰던 시간이었다. `autorag health`의 모델 점검은 10초 제한에 걸려 통과하지 못했지만 검색 자체는 돌았다.
- **쓸수록 좋아지는 부분**: 본 검색을 한 번 하자 랭커 학습 기록이 1건 쌓였고(`autorag ltr status`의 `logged search runs: 1`), 검색 메모리에 "이 질문의 근거는 이 문서였다"가 남았다. 랭커 학습(`autorag ltr train`)은 쓸 수 있는 기록이 300건 이상 있어야 시작한다. 대회 시간 안에는 채울 수 없어서 학습까지는 하지 못했다.
- **결론**: 말로 부리는 로봇은 몇 초 안에 답해야 하므로 런타임 검색은 Lite(1.5초)로 두었다. 본 검색은 사람이 규칙 문서에 직접 물어볼 때처럼 급하지 않은 곳에 맞는다.

## 한계와 다음 단계

- **말로 규칙 바꾸기**: 지금은 규칙 문서를 고치고 `autorag lite refresh --config ./autorag.json`을 실행해야 한다. 말에서 바꿀 내용을 뽑아 문서를 고치는 기능은 만들지 않았다.
- **모르는 약통을 물어서 등록하기**: 지금은 모르는 약통이 놓인 칸을 건드리지 않고 말로 알리기만 한다.
- **가장 먼 칸의 뚜껑**: 관찰 자세에서 셋째 칸 약통의 뚜껑이 화면 밖으로 잘린다. `qwen3.7-flash`는 같은 장면 10번 중 3번만 원래 약통으로 알아봤고, `qwen3.7-plus`는 10번 모두 알아봤다. 그래서 사진 확인은 plus를 쓴다.
- **실물 성공률**: 실제 로봇으로 지시문을 반복해 성공률을 재는 일은 하지 못했다. 위 표는 계획까지의 결과다.

## 폴더 구조

```
docs/          # AutoRAG가 색인하는 지식: 집안 규칙, 물체 카드, 동작 목록, 데모 GIF
prompts/       # Qwen 계획기 시스템 프롬프트
src/           # 서버, 음성, 카메라, 검색, 계획, 검증, 로봇 제어
eval/          # 지시문 20개, 채점 코드, 측정 기록
scripts/       # 자세 기록, 칸 보정, 환경 점검 도구
hardware/      # 손목 카메라(D435) 마운트 STEP/STL
tests/         # 하드웨어 없이 도는 테스트
plan/          # 데모 대본과 현장 체크리스트
```

## 설치와 환경 점검

Ubuntu 24.04, x86_64 기준이다. 아래 순서대로 설치하고 마지막에 `python -m scripts.check_env` 하나로 확인한다. 대회 키로 바꾼 뒤에도 같은 스크립트를 다시 돌린다.

### 1. Python 환경과 LeRobot

로봇 제어 코드가 LeRobot을 직접 불러야 하므로, 기체 설정에 쓰는 conda 환경 `lerobot`을 그대로 쓴다. LeRobot(0.6.2 편집 설치, 커밋 `8c920c42`), 팔로워 `rebot_b601_home_follower`, 리더 `so102_b601_leader` 설치와 보정은 [gawbi/single_rebot_lerobot](https://github.com/gawbi/single_rebot_lerobot) README를 따른다. LeRobot을 main 브랜치로 새로 설치하지 않는다. 그 저장소의 패치가 이 버전을 기준으로 만들어졌다.

```bash
conda activate lerobot
# AutoRAG용 Node 24 이상. 시스템 Node(v22)는 건드리지 않는다.
# 미리 확인해 보니 새 패키지 5개와 openssl 패치 업데이트만 생긴다.
conda install -y -c conda-forge "nodejs>=24"
```

ROS 2를 source한 셸에서는 pytest가 ROS 플러그인을 불러와 실패한다. pytest 앞에 `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1`을 붙인다.

### 2. 프로젝트 의존성

```bash
pip install -r requirements.txt
cp .env.example .env   # Qwen 키, base URL, 모델 이름을 채운다
```

모델 이름을 모르면 `.env`에 키와 base URL만 넣고 4번 점검을 먼저 돌린다. 설치 뒤에도 LeRobot이 그대로인지 4번 점검의 마지막 항목으로 확인한다. "Qwen 모델 목록" 항목이 쓸 수 있는 모델 후보를 보여 준다.

### 3. AutoRAG Agent

```bash
npm install -g @autorag/librarian    # lerobot 환경의 Node로 설치된다 (2.16.4 확인)
autorag --version
mkdir -p ~/.autorag                  # 없으면 setup이 setup.lock을 못 만들고 멈춘다
autorag init --config ./autorag.json --search-paths ./docs --workspace .
```

**MinSync는 직접 빌드한다.** AutoRAG는 색인·검색 엔진 MinSync 없이는 돌지 않는다(설정으로 끌 수 없다). 그런데 자동 설치가 받는 공식 파일은 GLIBC 2.43을 요구해서 Ubuntu 24.04(GLIBC 2.39)에서는 `write EPIPE`로 실패한다. lerobot 환경과 분리된 conda 환경에서 AutoRAG가 요구하는 버전(0.7.9)을 빌드해 작업 폴더의 `.autorag/bin/`에 넣는다. 코어 4개로 약 13분 걸렸다.

```bash
conda create -y -n autorag-build -c conda-forge rust libprotobuf
E=~/miniforge3/envs/autorag-build
PATH=$E/bin:/usr/bin:/bin PROTOC=$E/bin/protoc CARGO_BUILD_JOBS=4 \
  taskset -c 0,2,4,6 $E/bin/cargo install minsync --version 0.7.9 --locked --root $E
mkdir -p .autorag/bin && install -m 755 $E/bin/minsync .autorag/bin/minsync
.autorag/bin/minsync --version       # minsync 0.7.9
```

`autorag.json`에 아래 항목을 넣는다. base URL과 모델 ID는 `.env` 값을 그대로 쓰고, 키는 환경변수 이름(`QWEN_API_KEY`)만 적는다. 환경마다 값이 다르므로 이 파일은 커밋하지 않는다(`.gitignore`).

```json
{
  "model": {
    "provider": "qwen-token-plan",
    "id": "QWEN_PLAN_MODEL 값",
    "baseUrl": "QWEN_BASE_URL 값",
    "apiKeyEnv": "QWEN_API_KEY"
  },
  "jev": {
    "backend": "sllm",
    "sllm": { "model": { "provider": "qwen-token-plan", "id": "QWEN_FLASH_MODEL 값", "baseUrl": "QWEN_BASE_URL 값", "apiKeyEnv": "QWEN_API_KEY" } }
  },
  "queryDecomposition": false,
  "minSync": { "enabled": true, "autoInstall": true },
  "jikji": { "enabled": false }
}
```

- `model`: AutoRAG 모델 목록(`autorag models list`)에 있는 `qwen-token-plan` 항목을 쓰고 주소와 키 이름만 바꾼다. 대회 주소에서 이 설정으로 본 검색이 돌았다(위 "AutoRAG 본 검색을 Qwen으로 돌려 본 결과").
- `jikji`: 문서 탐색 준비 도구인데 설치에 Rust 빌드가 또 필요하고, 검색에는 쓰이지 않아서 끈다.
- `jev`: AutoRAG는 판단 모델(Jev)을 끌 수 없다. `backend: "sllm"`으로 두면 Jev 서버 대신 위 Qwen 모델이 판단까지 맡는다.
- `queryDecomposition: false`: 질문 나누기도 검색 모델(Qwen)이 하게 한다. 기본값은 OpenRouter 모델이다.

```bash
set -a; source .env; set +a      # autorag가 QWEN_API_KEY를 읽게 한다
autorag setup                    # MinSync와 임베딩 준비 상태. 막힌 항목은 안내대로 조치
autorag refresh                  # docs/ 색인. 모델 없이 돈다
autorag health --json            # Qwen 연결과 실제 응답 확인
autorag search "잡기 방식은 몇 가지인가요?" --fast-thinking off --final-thinking off --json   # thinking을 끄지 않으면 수십 초가 더 걸린다
autorag lite retrieve "잡기 방식은 몇 가지인가요?" --top-k 5 --json   # 모델 없이 검색만 (Lite)
```

- 지금 색인은 단어 기반(sparse)만 쓴다. 의미 기반(dense) 임베딩은 `inl serve` 데몬이 따로 있어야 해서 켜지 않았다. 질문 5개("잡기 방식은 몇 가지인가요?", "A는 아침에 무슨 약을 받나요?", "해담은 어느 칸에 있어?", "흰 통에 파란 뚜껑 약통", "B한테 점심약 줘")로 시험했을 때 모두 정답 문서가 1위였다. 20문항 평가에서도 검색 적중률이 20/20이라 dense는 켜지 않았다.
- `fsearch: binary-missing`은 파일 이름 검색 도구가 없다는 뜻이다. 검색 결과에는 영향이 없다.
- `autorag health`가 Qwen 연결에서 계속 실패하면 `.env`의 `AUTORAG_MODE`를 `lite`로 두고, 검색은 Lite로 하고 판단은 우리 서버의 Qwen이 한다.

### 4. 점검 순서

```bash
python -m scripts.check_env            # Qwen VL은 단색 그림으로 확인
python -m scripts.check_env --camera   # 카메라 사진으로 확인
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python -m pytest tests -q
```

`check_env`는 아래 순서로 확인하고, 실패한 항목은 이유를 보여 준다.

| 순서 | 항목 | 실패하면 |
|---|---|---|
| 1 | `.env` 값 | 비어 있으면 Qwen 점검은 건너뛴다. |
| 2 | Qwen 모델 목록 | 모델 ID가 목록에 없으면 후보를 보여 준다. 그중에서 골라 `.env`를 고친다. |
| 3 | Qwen 대화 (FLASH) | 키, base URL, 리전이 맞는지 본다. |
| 4 | Qwen 계획 스키마 (PLAN) | `docs/actions.md` 스키마로 JSON Schema 모드를 실제로 호출한다. 400 오류면 모델이 Schema 모드를 지원하는지 확인하고, 안 되면 `QWEN_JSON_MODE=json_object`로 바꾼다. |
| 5 | Qwen-VL | VL 모델 ID와 이미지 입력 확인. |
| 6 | Node.js | 24 이상인지 확인한다. 아니면 1번의 conda 설치를 다시 확인한다. |
| 7 | AutoRAG | `AUTORAG_MODE`가 `agent`면 `autorag health`, `lite`면 `autorag lite status`까지 확인한다. |
| 8 | LeRobot reBot | `lerobot`, `motorbridge`, `lerobot_robot_dual_rebot`, `lerobot_robot_rebot_home` 설치 확인. |

Qwen을 먼저 보는 이유가 있다. 키의 리전에 따라 JSON Schema 모드를 쓸 수 있는지가 갈리고, 그 결과에 따라 계획기 구현이 달라진다. 문서 기준으로 JSON Schema 모드는 qwen4-max, Qwen3.7-Plus, Qwen3.7/3.8-Flash 계열 등 일부 모델만 지원하고, 싱가포르 리전은 아직 지원하지 않는다.

### 5. 로봇 연결 확인 (기체를 연결했을 때)

포트 확인, 보정(`calib_web.py`), 텔레옵은 [gawbi/single_rebot_lerobot](https://github.com/gawbi/single_rebot_lerobot) README 순서대로 한다. 이 프로젝트에서 따로 챙길 것은 아래와 같다.

- `ls /dev/serial/by-id/`로 찾은 경로를 `.env`의 `ROBOT_PORT`, `LEADER_PORT`에 넣는다.
- `--robot.max_relative_target`은 쓰지 않는다. MIT 모드에서 힘까지 묶여 wrist_flex가 내려가지 않는다. 이동 속도 상한은 `robot.py`가 자세 사이를 `ROBOT_MAX_SPEED_DEG_S` 이하로 나눠 보내는 방식으로 건다.
- 손목 카메라(RealSense D435)는 USB 일련번호를 `.env`의 `CAMERA_SERIAL`에 넣는다. 일련번호는 `ls /dev/v4l/by-id/`에 나온 이름 끝의 숫자다. D435는 영상 장치가 여러 개로 잡히고 `/dev/video` 번호가 꽂을 때마다 바뀌어서, 코드가 일련번호로 컬러 영상 장치를 찾는다(`src/vision.py`의 `camera_source`). USB 3 포트에 꽂는다. 마운트는 `hardware/d435_wrist_mount/`에 있다.

## 텍스트로 전체 흐름 돌려 보기

로봇, 카메라, 음성 없이 문장 하나로 의도 → 칸 확인 → 검색 → 계획 → 검증 → 실행을 돌린다. 단계마다 `logs/날짜.jsonl`에 한 줄씩 남는다.

```bash
conda activate lerobot && cd qwen_robot_AutoRAG
QWEN_MODE=mock AUTORAG_MODE=lite python -m src.cli --once "A인데 아침약 줘"
python -m src.cli          # 대화형. .env의 모드 값을 그대로 쓴다
```

- 명령마다 `[AutoRAG]`, `[Qwen]` 호출 줄이 찍힌다. 어떤 검색어로 무엇을 찾았고, 어느 모델이 몇 초, 몇 토큰으로 계획했는지 보인다. 모의 검색일 때는 `[검색 모의]`로 찍힌다.
- `QWEN_MODE=mock`은 규칙 표에서 바로 정답 계획을 만든다. Qwen 없이 흐름과 평가 정답을 확인할 때 쓴다.
- 검색어는 말 그대로가 아니라 "A 아침 받는 약"처럼 다시 만들고, 규칙에 나온 물체의 카드가 결과에 없으면 물체 ID로 한 번 더 찾는다(`src/retrieval.py`).
- 검증기(`src/validator.py`)가 `docs/actions.md`의 제약 8개를 검사한다. 어기면 위반 문장을 붙여 Qwen에게 한 번 더 계획하게 하고, 그래도 어기면 실행하지 않는다.
- Qwen 토큰은 `logs/`에 기록된 합이 `.env`의 `QWEN_TOKEN_BUDGET`을 넘으면 더 부르지 않는다.

## 로봇과 카메라 붙이기

집기와 놓기는 학습한 정책이 아니라, 리더 암으로 기록한 자세 사이를 관절 보간으로 움직이는 방식이다(`src/robot.py`). 팔 관절 최고 속도는 `.env`의 `ROBOT_MAX_SPEED_DEG_S`(기본 18°/s)를 넘지 않는다. 실물에는 `ROBOT_MODE=real`, `CAMERA_MODE=real`일 때만 연결한다.

### 0. 시작 전에: 그리퍼 영점 확인

그리퍼 모터 영점이 가끔 풀린다(닫힌 그리퍼가 0이 아니라 +359도쯤으로 읽히고, 닫으라고 해도 닫히지 않는다). 원인은 아직 모르고, 전원을 껐다 켜도 유지되는 것은 확인했다. 연결할 때 이 값을 검사해서 풀려 있으면 움직이기 전에 멈춘다. 팔이 앉은 자세이고 자세 화면이 꺼진 상태에서:

```bash
python -m scripts.grip_zero          # 닫힌 그리퍼가 0 근처로 읽히는지 본다
python -m scripts.grip_zero --zero   # 아니면 그리퍼를 손으로 끝까지 닫아 두고 실행한다. 그 자리를 0으로 저장한다
```

### 1. 자세 기록 (팔로워와 리더를 연결하고)

```bash
conda activate lerobot && cd qwen_robot_AutoRAG
ROBOT_MODE=real python -m scripts.record_poses
```

- 시작하면 팔로워가 리더의 지금 자세로 천천히 간다. 그동안 리더를 움직이지 않는다. 그 뒤로는 리더를 그대로 따라 움직인다.
- 팔을 원하는 자세에 두고 이름을 친 뒤 Enter를 누르면 `data/poses.yaml`에 저장된다. 같은 이름을 다시 치면 덮어쓴다.
- 자세는 13개다: `home`, `S1_above`, `S1_grasp`, `S2_above`, `S2_grasp`, `S3_above`, `S3_grasp`, 바구니마다 `basket_xxx_S1_above`, `basket_xxx_S2_above`, `basket_xxx_S3_above`.
  - `home`은 손목 카메라로 트레이 3칸이 한 화면에 들어오는 관찰 자세다.
  - `Sn_grasp`는 그리퍼를 벌린 채 손가락이 약통 양옆에 온 자세, `Sn_above`는 거기서 손목 방향을 그대로 두고 약통 높이보다 위로 올린 자세다.
  - `basket_xxx_Sn_above`는 Sn 칸에서 꺼낸 약통을 놓는 바구니 안 자리 위 자세다. 약통마다 자리가 달라서 한 사람이 여러 통을 받아도 겹치지 않는다. 자리끼리 중심을 7cm쯤 띄운다.
- 잡기 방식은 물체 카드에 적힌 것만 기록한다(지금은 `grasp_medium` 하나). 그 약통을 잡기 직전만큼 그리퍼를 벌린 채로 이름을 친다. 닫는 값은 기록하지 않는다. 닫을 때는 끝까지 닫으라고 명령하고, 쥐는 힘은 드라이버가 제한한다.
- `q`를 치면 끝난다. 팔이 앉은 자세로 천천히 돌아간 뒤 토크가 꺼진다.

### 2. 약통 없이 천천히 가 보기

```bash
ROBOT_MODE=real python -m scripts.record_poses --replay home S1_above S1_grasp S1_above basket_yellow_S1_above home
```

Enter를 누를 때마다 한 자세씩 간다. Ctrl+C를 누르면 그만두고 앉은 자세로 돌아간다. 처음에는 아래 세 가지를 본다.

1. Enter를 기다리는 동안(명령을 보내지 않는 동안) 팔이 자세를 그대로 유지하는가. 처음 볼 때는 팔 아래에 손을 받치고 본다.
2. 자세 사이를 지나는 길이 트레이나 바구니에 닿지 않는가. 닿으면 `_above` 자세를 더 높게 다시 기록한다.
3. 전원을 껐다 켠 뒤에도 같은 자세가 같은 자리로 가는가.

### 3. 실제로 집어 보기 (카메라 없이)

```bash
ROBOT_MODE=real CAMERA_MODE=mock QWEN_MODE=mock AUTORAG_MODE=mock python -m src.cli --once "A인데 아침약 줘"
```

카메라가 mock이면 모든 칸이 차 있다고 보고, 성공 확인은 하지 않는다. 움직이는 순서는 `docs/actions.md`의 "move 한 번" 순서와 같다.

### 4. 손목 카메라로 칸 확인 (마운트를 단 뒤)

1. 카메라 화면을 보면서 관찰 자세를 다시 잡는다. 이 환경의 OpenCV는 창을 띄우지 못하므로 미리보기는 `ffplay`로 본다. 카메라는 한 번에 한 프로그램만 쓸 수 있으니 다 보면 닫는다.

   ```bash
   ffplay -f v4l2 -video_size 1280x720 "$(CAMERA_MODE=real python -c 'from src import vision; print(vision.camera_source())')"
   ```

   그 상태에서 `python -m scripts.record_poses`로 `home`을 다시 기록한다. 카메라를 달면 손목 둘레가 달라지므로 다른 자세가 여전히 안 닿는지도 2번처럼 다시 본다.
2. 트레이를 비우고 기준 사진을 찍는다. 뜨는 창에서 S1, S2, S3 순서로 칸을 마우스로 끌어 고른다.

   ```bash
   ROBOT_MODE=real CAMERA_MODE=real python -m scripts.capture_empty
   ```

3. 칸이 비었을 때와 약통이 있을 때, 조명을 바꿔 가며 차이 값을 여러 번 본다.

   ```bash
   ROBOT_MODE=real CAMERA_MODE=real python -m scripts.capture_empty --check
   ```

   본 값으로 `data/empty_slots/rois.yaml`의 기준값 두 개를 정해 넣는다. 차이가 `empty_below` 이하면 빈 칸, `full_above` 이상이면 찬 칸이고, 그 사이는 Qwen-VL에 빈 칸 사진과 나란히 보여 주고 묻는다. 기준값이 비어 있으면 칸을 읽지 않고 오류를 낸다.
4. `.env`에서 `ROBOT_MODE=real`, `CAMERA_MODE=real`로 두고 `python -m src.cli`로 전체를 돌린다. 실행한 뒤 꺼낸 칸이 아직 차 있으면 그 단계만 한 번 다시 하고, 그래도 차 있으면 못 꺼낸 약 이름을 말한다.

## 화면과 음성으로 돌리기

자세 기록, 칸 보정, 전체 흐름 실행, 음성 대화를 브라우저 화면 하나에서 한다. 로봇은 한 번에 한 프로그램만 잡을 수 있으므로 다른 로봇 프로그램은 끄고 켠다.

```bash
conda activate lerobot && cd qwen_robot_AutoRAG
ROBOT_MODE=real CAMERA_MODE=real AGORA_MODE=real python -m scripts.pose_gui
```

- 브라우저에 자세·보정 화면(`http://127.0.0.1:8765`)이 열린다. 켜면 팔은 지금 자세를 유지한다. [리더 따라가기]를 누르면 팔로워가 리더 자세로 천천히 간 뒤 리더를 따라 움직인다.
- **칸 판정 맞추기** 패널을 위에서부터 차례로 한다. 조명이나 자리가 바뀌면 다시 한다.

  | 단계 | 하는 일 |
  |---|---|
  | 1 | 트레이를 비우고 빈 트레이 사진 찍기 |
  | 2 | 카메라 화면에서 칸 위치 그리기 |
  | 3, 4 | 빈 칸일 때와 약통을 놓았을 때 숫자 기록 |
  | 5 | 빈 칸과 찬 칸을 가르는 판정 기준 정하기 |
  | 6 | 원래 약통 3개를 놓고 견본 사진 찍기 |
  | 7 | 약통을 바꿔 놓으며 Qwen 사진 확인 시험. 보낸 사진과 답은 `logs/identity/`에 남는다 |
  | 8 | 원래 약통 확인 켜기 |

- **음성 대화**: 화면 위의 [음성 대화 →]로 들어가 [음성 시작]을 누른다. 왼쪽에 카메라와 칸 상태, 오른쪽에 지금 하는 단계와 계획·근거 문서가 보인다. `.env`에 `AGORA_APP_ID`, `AGORA_APP_CERTIFICATE`, `LLM_SERVER_API_KEY`가 있어야 하고, Agora 클라우드가 우리 서버를 부를 수 있게 `ngrok`이 설치되어 있어야 한다(`PUBLIC_BASE_URL`을 비워 두면 음성을 켤 때 ngrok을 띄운다).
- 공개 주소로는 `/chat/completions` 하나만 열리고 `LLM_SERVER_API_KEY`가 있어야 불린다. 자세·보정 화면은 이 컴퓨터에서만 열린다.
- 명령마다 터미널에 `[Qwen-VL]`, `[AutoRAG]`, `[Qwen]` 호출 줄이 찍힌다. 어떤 검색어로 무엇을 찾았고, 어느 모델이 몇 초, 몇 토큰으로 계획했는지 한 줄씩 보인다.
- 리더 암이 연결되지 않아도 켜진다. 이때는 [리더 따라가기]만 쓸 수 없다.
- 끝낼 때는 화면의 [끝내기]를 누른다. 팔이 앉은 자세로 천천히 돌아간 뒤 토크가 꺼진다.
- 앉은 자세인데 관절 값이 0° 근처가 아니면 영점이 풀린 것이다. 그 관절을 앉은 자세 방향으로 맞춰 두고 `python -m scripts.grip_zero --zero --joint 관절이름`을 실행한다.

## 평가 다시 돌리기

```bash
python -m eval.run_eval                                          # Qwen 네 방식 (문서 없이 / 문서 전체 / AutoRAG / 직접 찾기)
python -m eval.run_eval --methods claude:full,claude:autorag,claude:explore   # 비교용 Claude. .env의 EVAL_CLAUDE_* 세 값이 있어야 한다
python -m eval.run_eval --methods qwen:autorag --limit 3         # 앞의 3개만 시험
python -m eval.run_eval --methods claude:explore --ids 16,17     # 호출 한도 오류가 난 번호만 다시
python -m eval.run_eval --report eval/results/*.jsonl            # 여러 번의 결과를 표 하나로 합친다 (같은 방식·번호는 뒤 파일이 이긴다)
```

- 시작할 때 지시문 20개의 정답이 규칙 문서와 맞는지 먼저 검사한다. 규칙 표로 바로 만든 계획과 정답이 다르면 멈춘다.
- 호출마다 방식, 정답 여부, 검증 위반, 읽은 문서, 걸린 시간, 토큰, 낸 계획을 `eval/results/`에 남긴다.
- 위 표는 `qwen-run1`(Qwen 1회), `qwen-run2`와 `qwen-run3`(Qwen의 문서 전체·AutoRAG 2, 3회), `claude-run1`과 `claude-explore-retry`(Claude), `qwen-run1-rescored`로 만들었다. 세 번 잰 두 방식의 정답 수는 세 파일을 더한 값이고, 시간은 60건의 중앙값이다. `rescored`는 설명 글 뒤에 계획을 낸 답 1건(`qwen:explore` 14번)을 모델을 다시 부르지 않고 같은 출력으로 다시 채점한 줄이다.
