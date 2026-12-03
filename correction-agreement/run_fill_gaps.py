"""4개 모델의 공통 문장 집합(합집합)을 맞추기 위한 부족분 실행.

표본_번호만으로 필터링하면 같은 문서의 다른 문장까지 같이 걸리므로,
여기서는 정확히 (표본_번호, 문장) 쌍이 일치하는 pending 행만 골라서 처리한다.
"""
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import db  # noqa: E402
import run_batch  # noqa: E402

from google import genai  # noqa: E402


def main():
    conn = db.get_connection()
    rows = conn.execute(
        "SELECT model, 표본_번호, 문장 FROM calls WHERE 조건='rag' AND prompt_version='v1.4' AND status='success'"
    ).fetchall()
    by_model = {}
    for r in rows:
        by_model.setdefault(r["model"], set()).add((r["표본_번호"], r["문장"]))
    union = set()
    for s in by_model.values():
        union |= s

    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        sys.exit("GEMINI_API_KEY 환경변수가 없습니다.")
    client = genai.Client(api_key=api_key)

    total_success, total_fail = 0, 0
    for model in by_model:
        missing = union - by_model[model]
        if not missing:
            print(f"{model}: 부족분 없음")
            continue
        pending = conn.execute(
            "SELECT * FROM calls WHERE status='pending' AND model=? AND 조건='rag' AND prompt_version='v1.4'",
            (model,),
        ).fetchall()
        target_rows = [r for r in pending if (r["표본_번호"], r["문장"]) in missing]
        print(f"\n=== {model}: {len(target_rows)}건 처리 ===")

        price_in, price_out = run_batch.PRICE_TABLE.get(model, (0.30, 2.50))
        cumulative_cost = 0.0
        consecutive_fail = 0

        for i, row in enumerate(target_rows, 1):
            db.mark_requested(row["id"], requested_at=datetime.now(timezone.utc).isoformat())
            for attempt in range(3):
                try:
                    resp, rag_examples, temperature = run_batch.call_once(
                        client, row["문장"], row["조건"], model, row["prompt_version"]
                    )
                    um = resp.usage_metadata
                    prompt_t = um.prompt_token_count or 0
                    cand_t = um.candidates_token_count or 0
                    think_t = um.thoughts_token_count or 0
                    cost = (prompt_t * price_in + (cand_t + think_t) * price_out) / 1_000_000
                    cumulative_cost += cost
                    db.mark_success(
                        row["id"], temperature=temperature, raw_response=resp.text, rag_examples=rag_examples,
                        prompt_tokens=prompt_t, candidates_tokens=cand_t, thinking_tokens=think_t,
                        responded_at=datetime.now(timezone.utc).isoformat(),
                    )
                    total_success += 1
                    consecutive_fail = 0
                    print(f"[{i}/{len(target_rows)}] OK {model} 문장={row['문장'][:20]}... (누적 ${cumulative_cost:.4f})")
                    break
                except Exception as e:
                    msg = str(e)
                    if "429" in msg and attempt < 2:
                        print(f"  429 — 20초 대기 후 재시도 ({attempt + 1}/3)")
                        time.sleep(20)
                        continue
                    db.mark_failed(row["id"], error_message=msg[:500], responded_at=datetime.now(timezone.utc).isoformat())
                    total_fail += 1
                    consecutive_fail += 1
                    print(f"[{i}/{len(target_rows)}] FAIL {model}: {msg[:150]}")
                    break
            if consecutive_fail >= 5:
                print(f"[중단] {model} 연속 5회 실패 — 다음 모델로 넘어갑니다.")
                break
            time.sleep(0.5)

    conn.close()
    print(f"\n전체 완료: 성공 {total_success} / 실패 {total_fail}")


if __name__ == "__main__":
    main()
