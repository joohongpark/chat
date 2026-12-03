# docs: 방법론 결정의 근거와 기록

코드만으로는 알 수 없는 "왜 이렇게 했는가"를 적은 문서다. 논문의 문장을 옮긴 것이 아니라, 개발과 분석 과정에서 남긴 작업 기록을 추려 다시 쓴 것이다.

| 문서 | 내용 |
|---|---|
| [retrieval-design.md](retrieval-design.md) | 왜 학습자 말뭉치를 썼는지, 검색 방식의 시행착오, 하지 않은 임베딩 파인튜닝 |
| [evaluation-design.md](evaluation-design.md) | 교정 일치도를 무엇으로, 어떤 지표로 볼지 정한 과정 |
| [judgment-decisions.md](judgment-decisions.md) | 자동 대조 규칙과 판정 기준을 고친 일을 날짜순으로 적은 기록 |
| [operations-log.md](operations-log.md) | 실험 플랫폼을 운영하며 겪은 장애와 대응 |
| [history-map.md](history-map.md) | 공개 전에 다시 쓴 커밋 이력의 신구 해시 대응표 |
| [figures/](figures/) | README의 그림과 그것을 만드는 스크립트, 수치 파일 |

## 문서를 읽을 때

- 수치의 기준은 논문 본심 제출본(2026-11-25)이다. 기록 문서에는 그 시점의 중간 수치가 나오며, 최종 수치와 다를 수 있는 곳에는 그렇다고 적었다.
- 인용된 말뭉치 문장은 규칙을 설명하기 위한 짧은 예시다.
- 학습자와 전문가의 응답, 개인을 알아볼 수 있는 내용은 싣지 않았다.
