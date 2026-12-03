"""파서 검증용 무작위 표본을 추출한다(사람이 손으로 채점할 수 있는 형태).

자동 대조의 각 단계를 추적할 수 있도록 다음을 함께 싣는다.
  - 말뭉치 원본 형태소 주석 행
  - 재구성한 참조 편집(결합 전 원주석과 결합 후 표층형 모두)
  - 챗봇 원문 응답
  - 파서가 추출한 편집
  - 자동 후보와 사유

사용법:
    python sample_for_audit.py [표본수] [시드] > audit_sample.md
"""
import random
import sqlite3
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import edit_events as E  # noqa: E402

N = int(sys.argv[1]) if len(sys.argv) > 1 else 30
SEED = int(sys.argv[2]) if len(sys.argv) > 2 else 20260813
MODEL = "gemma-4-31b-it"
PROMPT = "v1.4"


def main() -> None:
    conn = sqlite3.connect(HERE / "results.db")
    conn.row_factory = sqlite3.Row
    corpus = E._load_corpus()

    rows = conn.execute(
        "SELECT id, 표본_번호, 문장, 조건, raw_response FROM calls "
        "WHERE model=? AND prompt_version=? AND status='success' ORDER BY id",
        (MODEL, PROMPT)).fetchall()
    random.seed(SEED)
    picked = random.sample(rows, min(N, len(rows)))

    print(f"# 자동 대조 파서 검증 표본 {len(picked)}건\n")
    print(f"모델 {MODEL} / 프롬프트 {PROMPT} / 무작위 시드 {SEED}\n")
    print("각 사례에 대해 자동 후보가 타당한지, 다른 후보로 분류되어야 하는지 판단해 주십시오.\n")
    print("판정 범주: 완전일치 / 부분일치(표현 선택 차이, 불완전 수정) / "
          "불일치(미탐지, 과잉 수정, 부적절 수정)\n")
    print("---\n")

    for i, r in enumerate(picked, 1):
        cases = E.build_edit_cases(r["표본_번호"], r["문장"], r["raw_response"])
        bot = E.extract_chatbot_edits(r["raw_response"])

        print(f"## 사례 {i} — 표본 {r['표본_번호']}, 조건 {r['조건']}\n")
        print(f"**입력 문장**: `{r['문장']}`\n")

        # 말뭉치 원본 주석
        g = corpus[(corpus["표본 번호"] == r["표본_번호"]) & (corpus["문장"] == r["문장"])]
        g = g.sort_values(["어절 번호", "형태 번호"])
        print("**말뭉치 원본 주석**\n")
        print("| 어절 | 원어절 | 원형태소 | 교정형태소 | 오류양상 |")
        print("|---|---|---|---|---|")
        for _, x in g.iterrows():
            print(f"| {x['어절 번호']} | {x['원 어절']} | {x['원 형태소']} | "
                  f"{x['교정 형태소']} | {x['오류 양상']} |")
        print()

        # 재구성한 참조 편집
        refs = E.build_reference_edits(r["표본_번호"], r["문장"])
        print("**재구성한 참조 편집**\n")
        if refs:
            for e in refs:
                same = e["교정어절_원주석"] == e["교정어절"]
                extra = "" if same else f"  (결합 전 원주석: `{e['교정어절_원주석']}`)"
                target = e["교정어절"] if e["교정어절"] != "" else "(어절 전체 삭제)"
                print(f"- `{e['원어절']}` -> `{target}`  [{e['오류양상들']}]{extra}")
        else:
            print("- (없음)")
        print()

        # 챗봇 응답과 파싱 결과
        print("**챗봇 원문 응답**\n")
        print("```")
        print(r["raw_response"].strip())
        print("```\n")
        print("**파서가 추출한 편집**\n")
        if isinstance(bot, list):
            for b in bot:
                print(f"- [{b['번호']}] `{b['고칠곳']}` -> `{b['이렇게써요']}`")
        else:
            print(f"- {bot}")
        print()

        # 자동 후보
        print("**자동 대조 결과**\n")
        print("| 참조 원어절 | 참조 교정 | 챗봇 지적 | 챗봇 수정 | 자동 후보 | 사유 |")
        print("|---|---|---|---|---|---|")
        for c in cases:
            print(f"| {c['원어절'] or '-'} | {c['교정어절'] if c['교정어절'] is not None else '-'} "
                  f"| {c['챗봇_고칠곳'] or '-'} | {c['챗봇_이렇게써요'] or '-'} "
                  f"| **{c['auto_candidate']}** | {c['auto_reason']} |")
        print("\n---\n")

    conn.close()


if __name__ == "__main__":
    main()
