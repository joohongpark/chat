"""전문가 검토 설문 사례 후보 40건을 챗봇 파이프라인으로 일괄 실행.

사용법 (챗봇 서버를 띄울 때 쓰는 파이썬 환경에서):
    GEMINI_API_KEY="키" python scripts/batch_run_40.py

출력: 후보문장_챗봇결과.md (문장 / 정답 교정 / 챗봇 피드백)
"""
import json
import os
import re
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
APP_DIR = HERE.parent / "app"
sys.path.insert(0, str(APP_DIR))

import rag  # noqa: E402  (OpenSearch + 임베딩 초기화)

from google import genai  # noqa: E402
from google.genai import types as genai_types  # noqa: E402

API_KEY = os.environ.get("GEMINI_API_KEY")
if not API_KEY:
    sys.exit("GEMINI_API_KEY 환경변수를 설정하세요.")
client = genai.Client(api_key=API_KEY)

prompt_cfg = json.loads((APP_DIR / "프롬프트.json").read_text(encoding="utf-8"))
system_msg = prompt_cfg["messages"][0]["content"]
user_template = prompt_cfg["messages"][1]["content"]
decoding = prompt_cfg.get("decoding", {})

# 후보 문장 표(마크다운). 말뭉치 문장이 들어 있어 저장소에는 포함하지 않는다.
CANDIDATES_MD = Path(os.environ.get("CANDIDATES_MD", HERE / "case_candidates.md"))

rows = []
for line in CANDIDATES_MD.read_text(encoding="utf-8").splitlines():
    m = re.match(r"\|\s*(\d+)\s*\|([^|]+)\|([^|]+)\|([^|]+)\|([^|]+)\|([^|]+)\|([^|]+)\|([^|]+)\|", line)
    if m:
        rows.append({
            "no": m.group(1).strip(), "문장": m.group(2).strip(), "등급": m.group(3).strip(),
            "양상": m.group(5).strip(), "오류어절": m.group(7).strip(), "교정": m.group(8).strip(),
        })
print(f"후보 {len(rows)}건 로드")

out_lines = ["# 사례 후보 40건 — 챗봇 실행 결과", "",
             f"- 모델: {prompt_cfg['name']} v{prompt_cfg['version']} / gemini-2.5-flash / temperature {decoding.get('temperature')}",
             "- 각 문장은 독립 실행(대화 이력 없음), RAG 유사 사례 포함", ""]

for i, row in enumerate(rows, 1):
    text = row["문장"]
    rag_examples = rag.get_rag_examples(text)
    user_message = (user_template
                    .replace("{{learner_text}}", text)
                    .replace("{{rag_examples}}", rag_examples)
                    .replace("{{task_topic}}", "(없음)"))
    try:
        resp = client.models.generate_content(
            model="gemini-2.5-flash",
            contents=user_message,
            config=genai_types.GenerateContentConfig(
                system_instruction=system_msg,
                temperature=decoding.get("temperature", 0.2),
                top_p=decoding.get("top_p", 0.9),
                max_output_tokens=decoding.get("max_tokens", 4096),
            ),
        )
        feedback = resp.text
    except Exception as e:
        feedback = f"(오류: {e})"
    out_lines += [f"## {i}. {text}", "",
                  f"- 등급: {row['등급']} / 오류 양상: {row['양상']} / 오류 어절: {row['오류어절']} / 정답 교정: {row['교정']}", "",
                  "```", feedback.strip(), "```", ""]
    print(f"[{i}/{len(rows)}] 완료")
    time.sleep(1.5)

out = Path(os.environ.get("RESULT_MD", HERE / "후보문장_챗봇결과.md"))
out.write_text("\n".join(out_lines), encoding="utf-8")
print("저장:", out)
