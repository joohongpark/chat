"""후보문장_챗봇결과.md에서 429로 실패한 항목만 재실행 (무료 티어 분당 5회 준수: 15초 간격)."""
import json
import os
import re
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
APP_DIR = HERE.parent / "app"
sys.path.insert(0, str(APP_DIR))
import rag  # noqa: E402
from google import genai  # noqa: E402
from google.genai import types as genai_types  # noqa: E402

client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
prompt_cfg = json.loads((APP_DIR / "프롬프트.json").read_text(encoding="utf-8"))
system_msg = prompt_cfg["messages"][0]["content"]
user_template = prompt_cfg["messages"][1]["content"]
decoding = prompt_cfg.get("decoding", {})

RESULT = Path(os.environ.get("RESULT_MD", HERE / "후보문장_챗봇결과.md"))
text = RESULT.read_text(encoding="utf-8")
sections = re.split(r"(?=^## )", text, flags=re.M)

def call(sentence):
    rag_examples = rag.get_rag_examples(sentence)
    msg = (user_template.replace("{{learner_text}}", sentence)
           .replace("{{rag_examples}}", rag_examples).replace("{{task_topic}}", "(없음)"))
    for attempt in range(3):
        try:
            resp = client.models.generate_content(
                model="gemini-2.5-flash", contents=msg,
                config=genai_types.GenerateContentConfig(
                    system_instruction=system_msg,
                    temperature=decoding.get("temperature", 0.2),
                    top_p=decoding.get("top_p", 0.9),
                    max_output_tokens=decoding.get("max_tokens", 4096)))
            return resp.text.strip()
        except Exception as e:
            if "429" in str(e) and attempt < 2:
                print("  429 — 40초 대기 후 재시도"); time.sleep(40); continue
            return f"(오류: {e})"

fixed = 0
for i, sec in enumerate(sections):
    if not sec.startswith("## ") or "(오류:" not in sec:
        continue
    m = re.match(r"## (\d+)\. (.+)", sec.splitlines()[0])
    no, sentence = m.group(1), m.group(2).strip()
    print(f"[재실행 {no}] {sentence[:30]}")
    fb = call(sentence)
    sec = re.sub(r"```.*?```", "```\n" + fb + "\n```", sec, flags=re.S)
    sections[i] = sec
    fixed += 1
    time.sleep(15)

RESULT.write_text("".join(sections), encoding="utf-8")
print(f"재실행 {fixed}건 완료, 저장: {RESULT}")
