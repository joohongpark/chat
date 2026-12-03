"""분석 대상 문장의 말뭉치 참조 교정과 원문 문맥을 미리 계산해 캐시로 저장한다.

말뭉치 전체(260만 행)를 순회해 인덱스를 만드는 데 100초 이상 걸리므로, 서버가 요청마다
이를 수행하지 않도록 분석 대상 3,186문장에 대해서만 미리 뽑아 둔다.

문맥을 함께 담는 이유는, 말뭉치의 참조 교정이 학습자가 쓴 글 전체를 보고 이루어진 판단인
반면 챗봇은 문장 하나만 보고 교정하기 때문이다. 두 결과가 갈릴 때 어느 쪽이 타당한지
판단하려면 같은 표본의 앞뒤 문장을 함께 봐야 한다.

사용법:
    python build_reference_cache.py
"""
import json
import sys
import time
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import edit_events as E  # noqa: E402

OUT_PATH = HERE / "reference_cache.json"
MAX_CONTEXT = 20  # 한 표본의 문장이 아주 많은 경우를 대비한 상한


def main() -> None:
    t0 = time.time()
    targets = pd.read_parquet(HERE / "input_sample.parquet")
    keys = {(int(r["표본 번호"]), str(r["문장"])) for _, r in targets.iterrows()}
    sample_ids = {k[0] for k in keys}
    print(f"분석 대상 {len(keys):,}문장 / 표본 {len(sample_ids):,}개", flush=True)

    # 1) 참조 편집
    E._build_reference_index()
    print(f"참조 편집 인덱스 준비 {time.time() - t0:.0f}초", flush=True)

    # 2) 표본별 문장 목록(등장 순서 유지) — 원문 문맥
    corpus = E._load_corpus()
    sub = corpus[corpus["표본 번호"].isin(sample_ids)][["표본 번호", "문장"]]
    context: dict[int, list] = {}
    for sid, sent in zip(sub["표본 번호"], sub["문장"]):
        lst = context.setdefault(int(sid), [])
        if not lst or lst[-1] != sent:      # 연속 중복(형태소 행 반복) 제거
            if sent not in lst:
                lst.append(str(sent))
    print(f"문맥 수집 완료 {time.time() - t0:.0f}초", flush=True)

    cache = {}
    for sample_id, sentence in keys:
        edits = E.build_reference_edits(sample_id, sentence)
        sentences = context.get(sample_id, [])[:MAX_CONTEXT]
        cache[f"{sample_id}|{sentence}"] = {
            "edits": [
                {
                    "어절_번호": e["어절_번호"],
                    "원어절": e["원어절"],
                    "교정어절": e["교정어절"],
                    "교정어절_원주석": e["교정어절_원주석"],
                    "오류양상들": e["오류양상들"],
                }
                for e in edits
            ],
            "context": sentences,
        }

    OUT_PATH.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
    n_edits = sum(len(v["edits"]) for v in cache.values())
    print(f"\n저장: {OUT_PATH}")
    print(f"  문장 {len(cache):,}개 / 참조 편집 {n_edits:,}건")
    print(f"  파일 크기 {OUT_PATH.stat().st_size / 1024 / 1024:.1f} MB")
    print(f"  총 소요 {time.time() - t0:.0f}초")


if __name__ == "__main__":
    main()
