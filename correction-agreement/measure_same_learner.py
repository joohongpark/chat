"""검색된 유사 사례가 같은 학습자(같은 표본)에게서 왔는지 측정한다.

논문 [P316]은 검증용 문장과 그 참조 교정을 RAG 인덱스에서 제외했으나, 같은 학습자가 쓴
다른 문장은 인덱스에 남아 있다. 같은 학습자는 같은 오류를 반복하는 경향이 있으므로
(예: 표본 159의 학습자는 '노래'를 계속 '노리'로 씀), 검색 결과가 사실상 힌트로
작동할 수 있다.

이 스크립트는 두 가지를 측정한다.
  1. 검색된 사례 중 같은 표본에서 온 비율
  2. 같은 표본 사례가 검색된 문장과 그렇지 않은 문장에서 조건 A의 탐지 성능이 다른지
     (다르다면 Recall 개선의 일부가 같은 학습자 힌트에서 왔다는 뜻이다)
"""
import re
import sqlite3
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import edit_events as E  # noqa: E402
import detection_metrics as DM  # noqa: E402

MODEL = "gemma-4-31b-it"
PROMPT = "v1.4"


def main() -> None:
    t0 = time.time()
    corpus = E._load_corpus()
    # 문장 -> 그 문장이 속한 표본 번호 집합
    sent2samples: dict = {}
    for sid, sent in zip(corpus["표본 번호"], corpus["문장"]):
        sent2samples.setdefault(str(sent), set()).add(int(sid))
    print(f"문장 인덱스 준비 {time.time() - t0:.0f}초 ({len(sent2samples):,}개 고유 문장)", flush=True)

    conn = sqlite3.connect(HERE / "results.db")
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        "SELECT 표본_번호, 문장, rag_examples, raw_response FROM calls "
        "WHERE model=? AND 조건='rag' AND prompt_version=? AND status='success'",
        (MODEL, PROMPT)).fetchall()

    pat = re.compile(r'문장:\s*"(.*?)"')
    n_ex = n_same = 0
    with_same, without_same = [], []
    no_hit = 0

    for r in rows:
        found = pat.findall(r["rag_examples"] or "")
        if not found:
            no_hit += 1
        same_here = False
        for s in found:
            n_ex += 1
            if r["표본_번호"] in sent2samples.get(s, set()):
                n_same += 1
                same_here = True
        rec = {"표본_번호": r["표본_번호"], "문장": r["문장"], "raw_response": r["raw_response"]}
        (with_same if same_here else without_same).append(rec)

    print(f"\n=== 1. 검색 사례의 출처 ===")
    print(f"  응답 {len(rows):,}건, 검색된 사례 {n_ex:,}건")
    print(f"  검색 결과가 없던 응답: {no_hit:,}건")
    print(f"  같은 표본(같은 학습자)에서 온 사례: {n_same:,}건 ({n_same / n_ex * 100:.1f}%)")
    print(f"  같은 표본 사례를 하나라도 받은 문장: {len(with_same):,}건"
          f" ({len(with_same) / len(rows) * 100:.1f}%)")

    print(f"\n=== 2. 같은 표본 사례 수신 여부별 조건 A의 탐지 성능 ===")
    for label, group in [("같은 표본 사례를 받음", with_same),
                         ("받지 않음", without_same)]:
        if not group:
            continue
        m = DM.compute_detection_metrics(group)
        print(f"  {label} (n={len(group):,})")
        print(f"    Precision {m['precision']:.3f}  Recall {m['recall']:.3f}  F1 {m['f1']:.3f}")

    print(f"\n총 소요 {time.time() - t0:.0f}초")
    conn.close()


if __name__ == "__main__":
    main()
