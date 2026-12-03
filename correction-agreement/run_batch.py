"""교정 일치도 분석용 배치 실행기.

results.db의 pending 행을 순서대로 처리한다. 이어서 실행 가능(resumable) —
이미 처리된(표본_번호, 문장, 조건) 조합은 시드 단계에서 UNIQUE 제약으로 걸러지고,
status='pending'인 행만 대상으로 하므로 중간에 죽었다 다시 실행해도 안전하다.

사용법:
    (set -a; source ~/.env; set +a; exec python3 run_batch.py --limit 20)

--limit: 이번 실행에서 처리할 최대 건수 (파일럿용). 생략하면 남은 pending 전부 처리.
--max-cost: 누적 예상 비용(달러)이 이 값을 넘으면 중단 (기본 150).
"""
import argparse
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "chatbot" / "app"))
sys.path.insert(0, str(HERE))

import db  # noqa: E402
import rag  # noqa: E402  (OpenSearch + 임베딩 초기화 — korean_test_0807 사용)

from google import genai  # noqa: E402
from google.genai import types as genai_types  # noqa: E402

# 모델별 단가 ($/1M 토큰). thinking 토큰도 출력 단가로 과금됨.
PRICE_TABLE = {
    "gemini-2.5-flash": (0.30, 2.50),
    "gemini-3.5-flash": (1.50, 9.00),
    "gemini-3.1-flash-lite": (0.25, 1.50),
    "gemma-4-31b-it": (0.0, 0.0),  # 무료 계층만 제공, 유료 단가 미공개
}

# prompt_version -> 프롬프트 파일 경로. v1.4는 프로덕션과 동일 파일(읽기만 함).
PROMPT_FILES = {
    "v1.4": HERE.parent / "chatbot" / "app" / "프롬프트.json",
    "v1.5": HERE / "prompt_v1.5.json",
    "v1.6": HERE / "prompt_v1.6.json",
    "generic": HERE / "prompt_generic.json",
}
_prompt_cache: dict = {}


def load_prompt(prompt_version: str) -> dict:
    if prompt_version not in _prompt_cache:
        path = PROMPT_FILES[prompt_version]
        _prompt_cache[prompt_version] = json.loads(path.read_text(encoding="utf-8"))
    return _prompt_cache[prompt_version]


def build_user_message(text: str, condition: str, user_template: str) -> tuple[str, str]:
    """반환: (user_message, rag_examples) — rag_examples는 standalone이면 빈 문자열."""
    if condition == "rag":
        rag_examples = rag.get_rag_examples(text)
    else:  # standalone: 유사 사례 검색 자체를 하지 않음
        rag_examples = ""
    user_message = (
        user_template
        .replace("{{learner_text}}", text)
        .replace("{{rag_examples}}", rag_examples)
    )
    return user_message, rag_examples


def call_once(client, text: str, condition: str, model: str, prompt_version: str):
    cfg = load_prompt(prompt_version)
    messages = cfg["messages"]
    # 범용 조건처럼 system 메시지가 없는(user 메시지 하나뿐인) 프롬프트도 지원
    if len(messages) == 1 and messages[0]["role"] == "user":
        system_msg = None
        user_template = messages[0]["content"]
    else:
        system_msg = messages[0]["content"]
        user_template = messages[1]["content"]
    decoding = cfg.get("decoding", {})

    user_message, rag_examples = build_user_message(text, condition, user_template)

    config_kwargs = {}
    if system_msg is not None:
        config_kwargs["system_instruction"] = system_msg
    # decoding에 명시된 값만 넘긴다 — 없으면 Gemini 기본값(temperature=1.0 등)이 적용되게 둔다.
    if "temperature" in decoding:
        config_kwargs["temperature"] = decoding["temperature"]
    if "top_p" in decoding:
        config_kwargs["top_p"] = decoding["top_p"]
    if "max_tokens" in decoding:
        config_kwargs["max_output_tokens"] = decoding["max_tokens"]

    # gemma-4-31b-it은 단순 프롬프트에서도 thinking 토큰이 max_output_tokens를 거의 다 잡아먹어
    # 빈 응답이 나오는 문제가 확인됨(thinking_budget은 이 모델에서 미지원, thinking_level=MINIMAL로 해결).
    if model == "gemma-4-31b-it":
        config_kwargs["thinking_config"] = genai_types.ThinkingConfig(
            thinking_level=genai_types.ThinkingLevel.MINIMAL
        )

    # 요청이 멈춰서 배치 전체가 걸리는 걸 막기 위한 타임아웃(60초) — 504/high-demand 시 빠르게 실패시켜
    # 상위의 429/재시도 로직이 다음 시도로 넘어갈 수 있게 한다.
    config_kwargs["http_options"] = genai_types.HttpOptions(timeout=60000)

    resp = client.models.generate_content(
        model=model,
        contents=user_message,
        config=genai_types.GenerateContentConfig(**config_kwargs) if config_kwargs else None,
    )
    return resp, rag_examples, decoding.get("temperature")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--max-cost", type=float, default=150.0)
    parser.add_argument("--model", type=str, default=None, help="지정 시 해당 모델의 pending 행만 처리")
    parser.add_argument("--prompt-version", type=str, default=None, help="지정 시 해당 프롬프트 버전의 pending 행만 처리")
    parser.add_argument("--condition", type=str, default=None, choices=["rag", "standalone"], help="지정 시 해당 조건의 pending 행만 처리")
    parser.add_argument("--sample-ids", type=str, default=None, help="쉼표로 구분된 표본_번호 목록, 지정 시 이것만 처리")
    args = parser.parse_args()

    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        sys.exit("GEMINI_API_KEY 환경변수가 없습니다.")
    client = genai.Client(api_key=api_key)

    db.init_db()
    sample_ids = [int(x) for x in args.sample_ids.split(",")] if args.sample_ids else None
    pending = db.get_pending(limit=args.limit, model=args.model, prompt_version=args.prompt_version,
                              condition=args.condition, 표본_번호=sample_ids)
    print(f"처리 대상: {len(pending):,}건")

    cumulative_cost = 0.0
    success_n, fail_n = 0, 0
    consecutive_fail = 0

    for i, row in enumerate(pending, 1):
        if cumulative_cost >= args.max_cost:
            print(f"[중단] 누적 예상 비용 ${cumulative_cost:.2f}이 한도 ${args.max_cost}를 넘었습니다.")
            break

        db.mark_requested(row["id"], requested_at=datetime.now(timezone.utc).isoformat())

        model = row["model"]
        prompt_version = row["prompt_version"]
        price_in, price_out = PRICE_TABLE.get(model, PRICE_TABLE["gemini-2.5-flash"])

        for attempt in range(3):
            try:
                resp, rag_examples, temperature = call_once(client, row["문장"], row["조건"], model, prompt_version)
                um = resp.usage_metadata
                prompt_t = um.prompt_token_count or 0
                cand_t = um.candidates_token_count or 0
                think_t = um.thoughts_token_count or 0
                cost = (prompt_t * price_in + (cand_t + think_t) * price_out) / 1_000_000
                cumulative_cost += cost

                db.mark_success(
                    row["id"], temperature=temperature,
                    raw_response=resp.text, rag_examples=rag_examples,
                    prompt_tokens=prompt_t, candidates_tokens=cand_t,
                    thinking_tokens=think_t, responded_at=datetime.now(timezone.utc).isoformat(),
                )
                success_n += 1
                consecutive_fail = 0
                print(f"[{i}/{len(pending)}] OK model={model} prompt={prompt_version} 조건={row['조건']} "
                      f"문장={row['문장'][:20]}... (누적비용 ${cumulative_cost:.4f})")
                break
            except Exception as e:
                msg = str(e)
                if "429" in msg and attempt < 2:
                    print(f"  429 — 20초 대기 후 재시도 ({attempt + 1}/3)")
                    time.sleep(20)
                    continue
                db.mark_failed(row["id"], error_message=msg[:500],
                                responded_at=datetime.now(timezone.utc).isoformat())
                fail_n += 1
                consecutive_fail += 1
                print(f"[{i}/{len(pending)}] FAIL 조건={row['조건']}: {msg[:150]}")
                break

        if consecutive_fail >= 5:
            print("[중단] 연속 5회 실패 — API 쪽 문제일 수 있어 중단합니다.")
            break

        time.sleep(0.5)

    print(f"완료: 성공 {success_n:,} / 실패 {fail_n:,} / 누적 예상 비용 ${cumulative_cost:.4f}")


if __name__ == "__main__":
    main()
