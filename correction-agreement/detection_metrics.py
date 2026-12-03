"""오류 위치 탐지 자동 지표 (Recall/Precision/F1).

챗봇 응답의 "1) 고칠 곳" 항목과 말뭉치 오류 주석 어절을 대조해 TP/FP/FN을 계산한다.
"1)고칠 곳" 정형 포맷이 있는 조건(챗봇 rag/standalone)에만 적용 가능 — 범용 조건(자유 서술형)에는 적용하지 않는다.

주의: 이 지표는 "오류 위치를 찾았는가"만 측정한다. 찾은 위치의 "수정 표현이 정답과 같은가"는
측정하지 않는다(이건 표 3-7 완전일치/부분일치/불일치 판정의 몫).
"""
from __future__ import annotations

import os
import difflib
import re
from functools import lru_cache
from pathlib import Path

import pandas as pd

DATA_DIR = Path(os.environ.get("CHAT_DATA_DIR", Path(__file__).resolve().parent.parent / "data"))
CORPUS_PATH = DATA_DIR / "말뭉치_2024.parquet.gzip"
FUZZY_THRESHOLD = 0.5

_corpus_cache: pd.DataFrame | None = None


def _load_corpus() -> pd.DataFrame:
    global _corpus_cache
    if _corpus_cache is None:
        _corpus_cache = pd.read_parquet(CORPUS_PATH, columns=["표본 번호", "문장", "원 어절", "오류 양상"])
    return _corpus_cache


def extract_bullet_items(resp: "str | None") -> "list[str] | None | str":
    """'1) 고칠 곳' 섹션의 [1], [2] 항목 텍스트를 뽑는다.

    반환: 정상 리스트 / None(빈 응답=시스템 실패) / "PARSE_FAIL"(포맷 인식 불가)
    """
    if not resp:
        return None
    if "고칠 곳이 없습니다" in resp:
        return []
    m = re.search(r"고칠 곳\s*\n(.*?)\n\s*2\)", resp, re.S)
    if not m:
        return "PARSE_FAIL"
    block = m.group(1)
    items = re.findall(r"\[\d+\]\s*(.+)", block)
    return [i.strip() for i in items]


@lru_cache(maxsize=4096)
def gold_error_words(sample_id: int, sentence: str) -> tuple[str, ...]:
    corpus = _load_corpus()
    sub = corpus[(corpus["표본 번호"] == sample_id) & (corpus["문장"] == sentence)]
    err = sub[sub["오류 양상"].astype(str) != "0"]
    return tuple(sorted(err["원 어절"].unique().tolist()))


def is_match(bullet_text: str, gold_words: "tuple[str, ...] | list[str]") -> bool:
    for gw in gold_words:
        if gw in bullet_text or bullet_text in gw:
            return True
    norm_bullet = bullet_text.replace(" ", "")
    for gw in gold_words:
        norm_gw = gw.replace(" ", "")
        if norm_gw in norm_bullet or norm_bullet in norm_gw:
            return True
    best_ratio = max((difflib.SequenceMatcher(None, bullet_text, gw).ratio() for gw in gold_words), default=0.0)
    return best_ratio >= FUZZY_THRESHOLD


def compute_detection_metrics(rows: "list[dict]") -> dict:
    """rows: [{"표본_번호":..., "문장":..., "raw_response":...}, ...]"""
    tp = fp = fn = 0
    system_failures = 0
    parse_failures = 0
    total = len(rows)

    for r in rows:
        items = extract_bullet_items(r["raw_response"])
        gold = gold_error_words(r["표본_번호"], r["문장"])
        if items is None:
            system_failures += 1
            continue
        if items == "PARSE_FAIL":
            parse_failures += 1
            continue

        matched_gold = set()
        for item in items:
            hit = None
            for gw in gold:
                if gw in matched_gold:
                    continue
                if is_match(item, [gw]):
                    hit = gw
                    break
            if hit:
                tp += 1
                matched_gold.add(hit)
            else:
                fp += 1
        fn += len(set(gold) - matched_gold)

    precision = tp / (tp + fp) if (tp + fp) else None
    recall = tp / (tp + fn) if (tp + fn) else None
    f1 = (2 * precision * recall / (precision + recall)) if precision and recall and (precision + recall) else None

    return {
        "total_rows": total,
        "system_failures": system_failures,
        "parse_failures": parse_failures,
        "tp": tp, "fp": fp, "fn": fn,
        "precision": round(precision, 4) if precision is not None else None,
        "recall": round(recall, 4) if recall is not None else None,
        "f1": round(f1, 4) if f1 is not None else None,
    }
