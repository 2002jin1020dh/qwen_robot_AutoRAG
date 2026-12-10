# 집안 규칙: 시연용 집 (house_demo)

이 집에는 A(할머니)와 B(할아버지) 두 사람이 산다. 약은 모두 가상이며 실제 복용법이 아니다.

## 사람과 바구니

| 사람 | ID | 부르는 말 | 바구니 |
|---|---|---|---|
| A | `person_a` | 할머니 | 왼쪽 노란 바구니 `basket_yellow` |
| B | `person_b` | 할아버지 | 오른쪽 회색 바구니 `basket_gray` |

## 시간대별로 받는 약

| 사람 | 아침 | 점심 | 저녁 |
|---|---|---|---|
| A | 철분약 솔빛 `obj_iron_solbit` | 비타민 해담 `obj_vitamin_haedam` | 철분약 솔빛 `obj_iron_solbit`, 비타민 해담 `obj_vitamin_haedam` |
| B | 마그네슘 맑음 `obj_magnesium_malgeum` | 없음 | 마그네슘 맑음 `obj_magnesium_malgeum` |

## 지켜야 할 것

- 다른 사람의 약은 주지 않는다. 다른 사람의 약을 달라고 하면 누구의 약인지 알려 준다.
- 표에서 "없음"인 시간대에 약을 달라고 하면 주지 않고, 그 시간대에는 받을 약이 없다고 알려 준다.
