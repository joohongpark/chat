"""교육적 오류 유형(조사, 어미, 어휘)별로 조건 A와 B의 자동 후보 분포를 비교한다.

저자의 설계 의도는 "초급 학습자가 전형적으로 틀리는 패턴이나 헷갈리는 단어를 말뭉치에서
찾아 대응시키는 것"이었다. 이를 확인하려면 오류 양상(대치, 누락, 첨가, 오형태)만이 아니라
**무엇이 틀렸는가**, 즉 조사인지 어미인지 어휘인지로 나누어 보아야 한다.

말뭉치의 `오류 위치`가 품사 기반 코드를 담고 있어 이 구분이 가능하다.
  F로 시작하고 P로 끝나는 코드 = 조사류 (FAP 부사격, FOP 목적격, FNP 주격, FXP 보조사)
  F로 시작하고 E로 끝나는 코드 = 어미류 (FED 연결, FFE 종결, FPE 선어말, FAE 전성)
  C로 시작하는 코드 = 어휘류 (CNNG 일반명사, CVV 동사, CVA 형용사, CMAG 부사)
"""
import sqlite3
import sys
import time
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import edit_events as E  # noqa: E402

MODEL = "gemma-4-31b-it"
PROMPT = "v1.4"


def categorize(codes: set) -> str:
    """오류 위치 코드 집합을 교육적 오류 유형으로 묶는다."""
    has_particle = any(c.startswith("F") and c.endswith("P") for c in codes)
    has_ending = any(c.startswith("F") and c.endswith("E") for c in codes)
    has_lexical = any(c.startswith("C") for c in codes)
    labels = []
    if has_particle:
        labels.append("조사")
    if has_ending:
        labels.append("어미")
    if has_lexical:
        labels.append("어휘")
    if not labels:
        return "기타"
    return "+".join(labels) if len(labels) > 1 else labels[0]


def main() -> None:
    t0 = time.time()
    # _load_corpus()는 대조에 필요한 컬럼만 읽으므로 오류 위치는 따로 읽는다
    import pandas as pd
    corpus_pos = pd.read_parquet(
        E.CORPUS_PATH, columns=["표본 번호", "문장", "어절 번호", "오류 위치"])
    corpus_pos["오류 위치"] = corpus_pos["오류 위치"].astype(str)
    corpus_pos = corpus_pos[corpus_pos["오류 위치"] != "0"]

    # (표본번호, 문장, 어절번호) -> 오류 위치 코드 집합
    pos_map: dict = defaultdict(set)
    for sid, sent, eo, code in zip(corpus_pos["표본 번호"], corpus_pos["문장"],
                                    corpus_pos["어절 번호"], corpus_pos["오류 위치"]):
        for c in str(code).split(";"):
            if c and c != "0":
                pos_map[(int(sid), str(sent), int(eo))].add(c)
    print(f"오류 위치 인덱스 준비 {time.time() - t0:.0f}초", flush=True)

    conn = sqlite3.connect(f"file:{HERE / 'results.db'}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row

    # 두 조건 모두 있는 참조 편집만 (짝비교)
    rows = conn.execute(
        "SELECT 조건, 표본_번호, 문장, 어절_번호, auto_candidate FROM edit_cases "
        "WHERE model=? AND prompt_version=? AND 어절_번호 IS NOT NULL",
        (MODEL, PROMPT)).fetchall()

    by_key: dict = defaultdict(dict)
    for r in rows:
        key = (r["표본_번호"], r["문장"], r["어절_번호"])
        by_key[key][r["조건"]] = r["auto_candidate"]
    paired = {k: v for k, v in by_key.items() if "rag" in v and "standalone" in v}
    print(f"짝지어진 참조 편집 {len(paired):,}건\n")

    stat: dict = defaultdict(lambda: {"n": 0, "a_exact": 0, "b_exact": 0,
                                       "a_found": 0, "b_found": 0})
    for key, conds in paired.items():
        cat = categorize(pos_map.get(key, set()))
        s = stat[cat]
        s["n"] += 1
        for cond, prefix in [("rag", "a"), ("standalone", "b")]:
            cand = conds[cond]
            if cand == E.CAND_EXACT:
                s[f"{prefix}_exact"] += 1
            if cand in (E.CAND_EXACT, E.CAND_PARTIAL):
                s[f"{prefix}_found"] += 1

    print("=== 교육적 오류 유형별 조건 A와 B 비교 (짝지어진 참조 편집) ===\n")
    print(f"{'유형':10}{'N':>7}  {'완전일치 A':>10}{'B':>8}{'차이':>8}   "
          f"{'위치대응 A':>10}{'B':>8}{'차이':>8}")
    order = sorted(stat, key=lambda k: -stat[k]["n"])
    for cat in order:
        s = stat[cat]
        n = s["n"]
        ae, be = s["a_exact"] / n * 100, s["b_exact"] / n * 100
        af, bf = s["a_found"] / n * 100, s["b_found"] / n * 100
        print(f"{cat:10}{n:7,}  {ae:9.1f}%{be:7.1f}%{ae - be:+7.1f}%p   "
              f"{af:9.1f}%{bf:7.1f}%{af - bf:+7.1f}%p")

    total = sum(s["n"] for s in stat.values())
    ae = sum(s["a_exact"] for s in stat.values()) / total * 100
    be = sum(s["b_exact"] for s in stat.values()) / total * 100
    af = sum(s["a_found"] for s in stat.values()) / total * 100
    bf = sum(s["b_found"] for s in stat.values()) / total * 100
    print(f"{'전체':10}{total:7,}  {ae:9.1f}%{be:7.1f}%{ae - be:+7.1f}%p   "
          f"{af:9.1f}%{bf:7.1f}%{af - bf:+7.1f}%p")
    print(f"\n총 소요 {time.time() - t0:.0f}초")
    conn.close()


if __name__ == "__main__":
    main()
