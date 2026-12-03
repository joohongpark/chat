"""편집 사건(edit event) 생성 및 자동 대조 — 논문 3.6.2 판정 절차의 1단계.

논문 332번째 문단: "챗봇의 출력에서 수정 항목('고칠 곳'과 '이렇게 써요')을 추출하여
말뭉치의 오류 주석과 자동으로 대조한다. ... 다음으로 연구자가 판정 기준표에 따라
모든 사례의 범주를 최종 확정한다."

이 모듈은 그 중 "자동 대조"까지만 담당한다. 최종 범주 확정은 연구자가 UI에서 수행한다.

핵심 설계:
- 참조 편집(reference edit)의 단위는 형태소 행이 아니라 **어절**이다.
  같은 어절 안의 여러 형태소 주석(예: 거→것, ∅→이, 에요→ㅂ니다)은 하나의 표층 교정
  ("거에요" → "것입니다")을 공동으로 구성하므로 하나의 편집 사건으로 묶는다.
- 교정 형태소 필드값이 문자 그대로 'ADD'인 행은 해당 형태소의 삭제를 뜻한다(말뭉치 표기 방식).
- 챗봇 편집은 같은 번호의 '고칠 곳[k]'과 '이렇게 써요[k]'를 한 쌍으로 추출한다.
"""
from __future__ import annotations

import difflib
import os
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

import pandas as pd

# 말뭉치와 파생 파일 위치. 저장소에는 포함하지 않는다(data/README.md 참조).
DATA_DIR = Path(os.environ.get("CHAT_DATA_DIR", Path(__file__).resolve().parent.parent / "data"))
CORPUS_PATH = DATA_DIR / "말뭉치_2024.parquet.gzip"
FUZZY_THRESHOLD = 0.5

# 자동 후보 분류 코드 (최종 판정이 아니라 연구자 검토 우선순위를 정하는 용도)
CAND_EXACT = "완전일치_후보"
CAND_PARTIAL = "부분일치_후보"
CAND_MISS = "미탐지_후보"
CAND_OVER = "과잉수정_후보"
CAND_REVIEW = "검토필요"

_corpus_cache: pd.DataFrame | None = None


def _load_corpus() -> pd.DataFrame:
    global _corpus_cache
    if _corpus_cache is None:
        _corpus_cache = pd.read_parquet(
            CORPUS_PATH,
            columns=["표본 번호", "문장", "어절 번호", "형태 번호", "원 어절",
                     "원 형태소", "형태 주석", "교정 형태소", "교정 주석", "오류 양상",
                     "오류 층위"],
        )
    return _corpus_cache


def normalize(text: str | None) -> str:
    """비교용 정규화: Unicode NFC + 앞뒤 공백 제거.

    띄어쓰기와 문장부호는 평가 대상이 될 수 있으므로 내부에서 임의로 제거하지 않는다.
    """
    if not text:
        return ""
    return unicodedata.normalize("NFC", text).strip()


_CHOSEONG = list('ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ')
_JUNGSEONG = list('ㅏㅐㅑㅒㅓㅔㅕㅖㅗㅘㅙㅚㅛㅜㅝㅞㅟㅠㅡㅢㅣ')
_JONGSEONG = ['', 'ㄱ', 'ㄲ', 'ㄳ', 'ㄴ', 'ㄵ', 'ㄶ', 'ㄷ', 'ㄹ', 'ㄺ', 'ㄻ', 'ㄼ', 'ㄽ',
              'ㄾ', 'ㄿ', 'ㅀ', 'ㅁ', 'ㅂ', 'ㅄ', 'ㅅ', 'ㅆ', 'ㅇ', 'ㅈ', 'ㅊ', 'ㅋ',
              'ㅌ', 'ㅍ', 'ㅎ']
_JONGSEONG_IDX = {c: i for i, c in enumerate(_JONGSEONG) if c}


def combine_jamo(text: str) -> str:
    """형태소 경계에 남은 단독 자음을 앞 음절의 종성으로 결합한다.

    말뭉치의 교정 형태소는 결합 전 형태로 주석되어 있어(예: '하'+'ㅂ니다'),
    챗봇이 제시하는 표층형('합니다')과 직접 비교되지 않는다. 이 함수는 종성으로
    실현되는 자음만 기계적으로 결합한다.

    음절 사이의 모음 축약은 combine_vowels()가 별도로 처리한다.
    """
    out: list[str] = []
    for ch in text:
        if ch in _JONGSEONG_IDX and out:
            prev = out[-1]
            code = ord(prev) - 0xAC00
            if 0 <= code < 11172 and code % 28 == 0:  # 앞 음절이 받침 없는 한글
                out[-1] = chr(ord(prev) + _JONGSEONG_IDX[ch])
                continue
        out.append(ch)
    return "".join(out)


def _decompose(ch: str) -> "tuple[str, str, str] | None":
    code = ord(ch) - 0xAC00
    if not (0 <= code < 11172):
        return None
    return _CHOSEONG[code // 588], _JUNGSEONG[(code % 588) // 28], _JONGSEONG[code % 28]


def _compose(cho: str, jung: str, jong: str = '') -> str:
    return chr(0xAC00 + (_CHOSEONG.index(cho) * 21 + _JUNGSEONG.index(jung)) * 28
               + _JONGSEONG.index(jong))


# (앞 음절 중성, 뒤 음절 중성) -> 축약된 중성. 뒤 음절이 'ㅇ' 초성일 때만 적용한다.
_VOWEL_CONTRACTION = {
    ('ㅏ', 'ㅏ'): 'ㅏ',   # 가 + 았 -> 갔
    ('ㅓ', 'ㅓ'): 'ㅓ',   # 서 + 었 -> 섰
    ('ㅗ', 'ㅏ'): 'ㅘ',   # 오 + 았 -> 왔
    ('ㅜ', 'ㅓ'): 'ㅝ',   # 주 + 었 -> 줬
    ('ㅣ', 'ㅓ'): 'ㅕ',   # 기다리 + 었 -> 기다렸
    ('ㅐ', 'ㅓ'): 'ㅐ',   # 보내 + 었 -> 보냈
    ('ㅔ', 'ㅓ'): 'ㅔ',   # 세 + 었 -> 셌
    ('ㅚ', 'ㅓ'): 'ㅙ',   # 되 + 었 -> 됐
    ('ㅕ', 'ㅓ'): 'ㅕ',   # 켜 + 었 -> 켰
}


# --- 표층 실현에 쓰는 품사 묶음과 불규칙 어간 목록 ---------------------------
# 받침만 보고 일괄 변환하면 규칙 활용을 훼손하므로(입+어 -> 입어, 좋+아 -> 좋아),
# 불규칙 어간은 말뭉치에 실제로 나타난 것만 목록으로 관리한다.

PRED_TAGS = frozenset({"VV", "VA", "VX", "XSV", "XSA", "VCP", "VCN"})
ENDING_TAGS = frozenset({"EP", "EF", "EC", "ETM", "ETN"})

# 홀로 어절을 이룰 수 없는 품사들 — 교정 결과가 이것들뿐이면 어간이 없다는 뜻이다.
_NO_STEM_TAGS = ENDING_TAGS | frozenset({
    "JKS", "JKC", "JKG", "JKO", "JKB", "JKV", "JKQ", "JX", "JC",   # 조사
    "SF", "SP", "SS", "SE", "SO", "SW", "SYMBOL",                  # 부호
})
NOMINAL_TAGS = frozenset({"NNG", "NNP", "NNB", "NR", "NP", "XR", "XSN", "SL", "SN"})

# 르 불규칙 (모르+아요 -> 몰라요). 규칙 어간 '따르, 들르, 치르' 등은 제외해야 한다.
REU_IRREGULAR = frozenset("""
모르 다르 부르 빠르 고르 자르 떠오르 저지르 서투르 오르 게으르 흐르 기르 누르
지르 마르 바르 거르 서두르 찌르 머무르 거스르 조르 배부르 불사르 가르 두르
휘두르 무찌르
""".split())

# ㅂ 불규칙 (춥+어서 -> 추워서). '입, 잡, 뽑, 좁' 등 규칙 어간은 제외해야 한다.
BIEUP_IRREGULAR = frozenset("""
어렵 아름답 새롭 맵 덥 춥 가깝 즐겁 무섭 쉽 귀엽 스럽 고맙 돕 롭 시끄럽 외롭
부끄럽 뜨겁 아쉽 부럽 어둡 눕 차갑 가볍 무겁 더럽 그립 두껍 반갑 답 안타깝
싱겁 부드럽 두렵 놀랍 어지럽 아깝 곱 괴롭 미끄럽 가렵 밉 간지럽 까다롭 해롭
역겹 줍 지겹 우습 쑥스럽 갑작스럽 상스럽 무덥 따갑 매섭 여쭙 안쓰럽 위태롭
번거롭 흥겹 감미롭 매끄럽
""".split())

# ㄷ 불규칙 (듣+으니 -> 들으니). 받+으니처럼 규칙 어간과 묻(묻다)처럼
# 동형 어간이 있어 일괄 적용하면 오교정한다. 현재 말뭉치에서 확인한 어간만 둔다.
DIGEUT_IRREGULAR = frozenset({"듣"})

# ㅎ 불규칙 (어떻+어 -> 어때). '좋, 놓, 넣, 낳, 쌓'은 규칙이므로 제외해야 한다.
HIEUT_IRREGULAR = frozenset("""
그렇 이렇 저렇 어떻 하얗 파랗 빨갛 노랗 누렇 까맣 커다랗 동그랗 조그맣 쪼끄맣
새하얗 새까맣 새카맣
""".split())

_AEO = frozenset({"ㅏ", "ㅓ"})


def _onset(text: str) -> str:
    """뒤 형태소의 첫 자음. 단독 자음이면 그대로, 음절이면 초성."""
    if not text:
        return ""
    if text[0] in _JONGSEONG_IDX:
        return text[0]
    dec = _decompose(text[0])
    return dec[0] if dec else ""


def _aeo_head(text: str):
    """'아/어' 계열 어미인지. 맞으면 첫 음절 분해 결과를 준다."""
    if not text:
        return None
    dec = _decompose(text[0])
    return dec if dec and dec[0] == "ㅇ" and dec[1] in _AEO else None


def _eu_head(text: str):
    """'으' 계열 어미인지."""
    if not text:
        return None
    dec = _decompose(text[0])
    return dec if dec and dec[0] == "ㅇ" and dec[1] == "ㅡ" else None


def _drop_jong(ch: str) -> str:
    cho, jung, _ = _decompose(ch)
    return _compose(cho, jung)


def _harmony(stem: str) -> str:
    """어간의 모음조화. 직전 음절 모음이 ㅏ, ㅗ면 'ㅏ', 아니면 'ㅓ'."""
    if len(stem) > 1:
        prev = _decompose(stem[-2])
        if prev and prev[1] in ("ㅏ", "ㅗ"):
            return "ㅏ"
    return "ㅓ"


def _strip_eu(text: str) -> str:
    """'으면' -> 'ㅁ면'이 아니라 '면', '으니까' -> '니까'. 종성이 있으면 남긴다."""
    _, _, jong = _decompose(text[0])
    return (jong or "") + text[1:]


def _is_ending_like(surface: str, tag: str) -> bool:
    """어미로 볼 수 있는가. 교정 주석이 '0'인 소수 사례를 형태로 보완한다."""
    if tag in ENDING_TAGS:
        return True
    if tag != "0":
        return False
    return (_aeo_head(surface) is not None or _eu_head(surface) is not None
            or _onset(surface) in ("ㄴ", "ㅂ", "ㅅ"))


def _contract_pair(prev_ch: str, next_ch: str) -> "str | None":
    """형태소 경계의 두 음절을 축약한다. 축약 대상이 아니면 None."""
    a, b = _decompose(prev_ch), _decompose(next_ch)
    # 앞 음절에 받침이 없고 뒤 음절이 'ㅇ' 초성일 때만 축약 대상이 된다
    if not (a and b and a[2] == '' and b[0] == 'ㅇ'):
        return None
    if prev_ch == '하' and b[1] in ('ㅏ', 'ㅓ'):  # 하 + 았 -> 했
        return _compose('ㅎ', 'ㅐ', b[2])
    merged = _VOWEL_CONTRACTION.get((a[1], b[1]))
    return _compose(a[0], merged, b[2]) if merged else None


def join_morphemes(parts: "list[tuple[str, str]]") -> str:
    """(형태소, 품사) 목록을 표층형 어절로 결합한다.

    말뭉치의 교정 형태소는 결합 전 형태로 주석되어 있어(예: '준비'+'하'+'았'+'어요'),
    챗봇이 제시하는 표층형('준비했어요')과 직접 비교되지 않는다.

    품사가 필요한 이유는 표면형만으로는 불규칙을 판별할 수 없기 때문이다.
    '춥+어서'는 '추워서'지만 '입+어서'는 '입어서'이고, '살/VV+ㅂ니다'는 '삽니다'지만
    나이를 세는 '살/NNB'에는 적용하면 안 된다.

    적용 순서
      1) 시/EP + 어요/EF -> 세요 (일반 모음 축약보다 먼저)
      2) 이/VCP + 었/EP  -> 선행 체언에 받침이 없을 때만 '였'으로 축약
         이/VCP + 어요/EF -> 선행 체언에 받침이 없으면 '예요'로 실현
      3) 용언 어간 + 어미의 불규칙 활용 (르, ㅡ 탈락, ㅂ, ㄷ, ㄹ, ㅎ)
      4) 남은 경계에서 자음 결합과 모음 축약
      5) 관형사형 어미 뒤 체언은 띄어 쓴다

    목록에 없는 불규칙은 처리하지 않으며, 해당 사례는 부분 일치 후보로 남아
    연구자 판정 대상이 된다.
    """
    surfaces = [p[0] for p in parts]
    tags = [p[1] for p in parts]
    no_contract: set[int] = set()   # 축약을 금지할 위치(앞 형태소 인덱스)

    # 받침 있는 어간 뒤의 관형사형 '-(으)ㄹ'은 말뭉치에서 교정 전 형태를 따라
    # 'ㄹ/ETM'로 남아 있기도 한다. 불규칙 활용을 처리하기 전에 '을'로 복원해야
    # 좋+ㄹ -> 좋을뿐 아니라 춥+ㄹ -> 추울, 어렵+ㄹ -> 어려울도 올바르게 실현된다.
    # 모음이나 ㄹ 받침 뒤에서는 아래의 기존 자음 결합, 중복 방지 규칙을 그대로 쓴다.
    for i in range(len(parts) - 1):
        ls, rs = surfaces[i], surfaces[i + 1]
        lt, rt = tags[i], tags[i + 1]
        last = _decompose(ls[-1]) if ls else None
        if (last and last[2] not in ("", "ㄹ") and lt in PRED_TAGS
                and rt == "ETM" and rs.startswith("ㄹ")):
            surfaces[i + 1] = "을" + rs[1:]

    for i in range(len(parts) - 1):
        ls, rs = surfaces[i], surfaces[i + 1]
        lt, rt = tags[i], tags[i + 1]
        if not ls or not rs:
            continue

        # 1) 시 + 어요 -> 세요
        if lt == "EP" and ls == "시" and rt == "EF" and rs == "어요":
            surfaces[i], surfaces[i + 1] = "세요", ""
            continue

        # 2) 서술격 조사 '이'의 표층 실현. 모음 뒤에서는
        # 친구+이+었 -> 친구였, 거+이+에요 -> 거예요, 언제+이+든지 -> 언제든지가 된다.
        if lt == "VCP" and ls == "이":
            prev_dec = None
            if i and tags[i - 1] in NOMINAL_TAGS and surfaces[i - 1]:
                prev_dec = _decompose(surfaces[i - 1][-1])
            prev_vowel = bool(prev_dec and prev_dec[2] == "")
            if rt == "EP" and rs.startswith("었"):
                if prev_vowel:                         # 친구 + 이었 -> 친구였
                    surfaces[i], surfaces[i + 1] = "였" + rs[1:], ""
                else:                                  # 충동적 + 이었 -> 충동적이었
                    no_contract.add(i)
                continue
            if prev_vowel and rt == "EF" and rs.startswith("에요"):
                surfaces[i], surfaces[i + 1] = "예요" + rs[2:], ""
                continue
            # 말뭉치에서는 '의사+이+어요'처럼 서술격 조사를 삽입하고
            # 종결 어미를 '어요'로 교정한 주석도 '의사예요'로 실현된다.
            if prev_vowel and rt == "EF" and rs.startswith("어요"):
                surfaces[i], surfaces[i + 1] = "예요" + rs[2:], ""
                continue
            if prev_vowel and rt == "EC" and rs.startswith("든지"):
                surfaces[i], surfaces[i + 1] = "", rs
                continue

        if lt not in PRED_TAGS or not _is_ending_like(rs, rt):
            continue

        last = _decompose(ls[-1])
        if not last:
            continue
        aeo, eu = _aeo_head(rs), _eu_head(rs)

        # 3-1) 르 불규칙: 모르 + 아요 -> 몰라요
        if ls in REU_IRREGULAR and aeo:
            base = ls[:-1]
            bdec = _decompose(base[-1])
            if bdec and bdec[2] == "":
                base = base[:-1] + _compose(bdec[0], bdec[1], "ㄹ")
            surfaces[i] = base + _compose("ㄹ", _harmony(ls), aeo[2])
            surfaces[i + 1] = rs[1:]
            continue

        # 3-2) ㅡ 탈락: 크 + 어서 -> 커서 (규칙 '르'도 여기서 처리됨)
        if last[1] == "ㅡ" and last[2] == "" and aeo:
            surfaces[i] = ls[:-1] + _compose(last[0], _harmony(ls), aeo[2])
            surfaces[i + 1] = rs[1:]
            continue

        # 3-3) ㅂ 불규칙: 춥 + 어서 -> 추워서, 새롭 + ㄴ -> 새로운
        if ls in BIEUP_IRREGULAR and last[2] == "ㅂ":
            base = ls[:-1] + _drop_jong(ls[-1])
            vowel = "ㅗ" if ls in ("돕", "곱") else "ㅜ"
            if aeo:
                merged = "ㅘ" if ls in ("돕", "곱") else "ㅝ"
                surfaces[i] = base + _compose("ㅇ", merged, aeo[2])
                surfaces[i + 1] = rs[1:]
                continue
            if _onset(rs) == "ㄴ" or eu:
                surfaces[i] = base + _compose("ㅇ", vowel)
                surfaces[i + 1] = _strip_eu(rs) if eu else rs
                continue

        # 3-4) ㄷ 불규칙: 듣 + 으니 -> 들으니, 듣 + 어 -> 들어
        if ls in DIGEUT_IRREGULAR and last[2] == "ㄷ" and (aeo or eu):
            surfaces[i] = ls[:-1] + _compose(last[0], last[1], "ㄹ")
            continue

        # 3-5) ㄹ 받침 어간 + ㄹ/ETM은 ㄹ을 한 번만 실현한다: 놀 + ㄹ -> 놀
        if last[2] == "ㄹ" and rt == "ETM" and rs.startswith("ㄹ"):
            surfaces[i + 1] = rs[1:]
            continue

        # 3-6) ㄹ 탈락: 만들 + ㄴ -> 만든, 살 + ㅂ니다 -> 삽니다
        if last[2] == "ㄹ" and _onset(rs) in ("ㄴ", "ㅂ", "ㅅ"):
            surfaces[i] = ls[:-1] + _drop_jong(ls[-1])
            continue

        # 3-7) ㅎ 불규칙: 어떻 + 어 -> 어때, 그렇 + ㄴ -> 그런
        if ls in HIEUT_IRREGULAR and last[2] == "ㅎ":
            if aeo:
                jung = "ㅐ" if ls in ("그렇", "이렇", "저렇", "어떻") else \
                    {"ㅏ": "ㅐ", "ㅑ": "ㅒ", "ㅓ": "ㅔ", "ㅕ": "ㅖ"}.get(last[1], last[1])
                surfaces[i] = ls[:-1] + _compose(last[0], jung, aeo[2])
                surfaces[i + 1] = rs[1:]
                continue
            if _onset(rs) == "ㄴ" or eu:
                surfaces[i] = ls[:-1] + _drop_jong(ls[-1])
                surfaces[i + 1] = _strip_eu(rs) if eu else rs
                continue

    # 4) 남은 경계 결합
    out = ""
    prev_i = None
    pending_etm = False
    for i, text in enumerate(surfaces):
        if not text:
            # ㄹ 받침 어간+ㄹ/ETM처럼 어미가 어간에 흡수되어 표층 문자가
            # 남지 않아도, 뒤 체언과의 어절 경계는 유지해야 한다(들+ㄹ+것 -> 들 것).
            if tags[i] == "ETM":
                pending_etm = True
            continue
        if not out:
            out, prev_i = text, i
            pending_etm = False
            continue

        # 5) 관형사형 어미 뒤 체언은 띄어 쓴다. 교정 주석이 한 어절 안에
        # 새 체언을 삽입한 경우에도(다가오+는+차+를) 어절 경계를 복원해야 한다.
        if (tags[i] in {"NNG", "NNP", "NNB", "NR", "NP", "SL", "SN"}
                and ((prev_i is not None and tags[prev_i] == "ETM") or pending_etm)):
            out += " " + text
            prev_i = i
            pending_etm = False
            continue

        blocked = prev_i in no_contract
        head, rest = text[0], text[1:]
        if head in _JONGSEONG_IDX and not blocked:
            dec = _decompose(out[-1])
            if dec and dec[2] == "":
                out = out[:-1] + _compose(dec[0], dec[1], head) + rest
                prev_i = i
                pending_etm = False
                continue
        merged = None if blocked else _contract_pair(out[-1], head)
        out = out[:-1] + merged + rest if merged else out + text
        prev_i = i
        pending_etm = False
    return out


def repair_omitted_deletion_morphemes(
        parts: "list[tuple[str, str]]") -> "list[tuple[str, str]]":
    """교정 뒤에도 남은 잘못된 연결 형태소를 제거한다.

    말뭉치는 올바른 어간을 교정 형태소에 기록하면서도 원문의 잘못된
    연결 형태소를 ``ADD``로 삭제 표시하지 않은 사례가 있다. MCJ에서만
    나타나지 않고 오류 층위가 비어 있거나 MDV인 경우도 있다. 예를 들어
    ``하+아+러``는 ``하+러``, ``하+았+은+다``는 ``하+았+다``로 복원해야 한다.

    이 함수는 일반 재조합 결과가 원어절과 같아 교정이 사라진 경우에만
    호출된다. 복합 어미의 정상 구성을 지우지 않도록 실제 누락 사례에서 확인한
    형태 연속만 제거한다.
    """
    repaired = list(parts)
    changed = True
    while changed:
        changed = False
        for i in range(1, len(repaired) - 1):
            surface, tag = repaired[i]
            prev_tag = repaired[i - 1][1]
            next_tag = repaired[i + 1][1]
            next_surface = repaired[i + 1][0]
            between_predicate_and_ending = (
                prev_tag in PRED_TAGS | {"EP"} and next_tag in ENDING_TAGS)
            redundant_aeo = (
                surface in {"아", "어"}
                and next_surface in {
                    "러", "고", "지만", "거나", "시", "ㅂ니다", "습니다", "ㄴ", "ㄴ다",
                })
            redundant = between_predicate_and_ending and (
                redundant_aeo
                or surface in {"으", "은"}
                or (surface == "ㄴ" and tag in {"ETM", "0"})
                or (surface == "ㄹ" and tag == "ETM" and next_tag in {"EP", "EF"})
                or (surface == "하" and tag in {"XSV", "XSA"})
            )
            # '큽니다+다'처럼 종결 어미 뒤에 중복된 '다'가 삭제 표시 없이
            # 남은 경우도 같은 주석 누락으로 본다.
            redundant = redundant or (
                prev_tag == "EF" and surface == "다" and tag == "0"
                and next_tag in {"SF", "SYMBOL"})
            if redundant:
                del repaired[i]
                changed = True
                break

    # '갈+으'처럼 어절 끝의 관형사형 뒤에 남은 불필요한 '으'.
    if (len(repaired) >= 2 and repaired[-1] == ("으", "0")
            and repaired[-2][1] == "ETM"):
        repaired.pop()
    return repaired


def repair_duplicated_replacement_ending(
        parts: "list[tuple[str, str]]") -> "list[tuple[str, str]]":
    """교체된 복합 어미 뒤에 남은 원래 어미를 제거한다.

    말뭉치에서 ``었→ㄴ다면``으로 교체하면서 뒤의 기존 ``다면``을 삭제 표시하지
    않은 사례는 그대로 이으면 ``된다면다면``이 된다. 일반적인 어미 연쇄를 건드리지
    않도록 실제로 확인한 중복 조합에만 제한한다.
    """
    repaired = list(parts)
    duplicate_pairs = {(('ㄴ다면', 'EC'), ('다면', 'EC'))}
    i = 0
    while i < len(repaired) - 1:
        if (repaired[i], repaired[i + 1]) in duplicate_pairs:
            del repaired[i + 1]
            continue
        i += 1
    return repaired


_ref_index: dict[tuple[int, str], tuple[dict, ...]] | None = None


def _build_reference_index() -> dict[tuple[int, str], tuple[dict, ...]]:
    """말뭉치 전체를 한 번만 순회하여 (표본번호, 문장) -> 참조 편집 인덱스를 만든다.

    문장마다 전체 말뭉치를 필터링하면 문장 수에 비례해 느려지므로, 오류가 주석된
    어절만 모아 한 번에 그룹화한다.
    """
    corpus = _load_corpus()
    err = corpus[corpus["오류 양상"].astype(str) != "0"]
    err_keys = set(zip(err["표본 번호"], err["문장"], err["어절 번호"]))

    # 오류 어절에 속한 모든 형태소 행(오류 없는 행 포함)을 가져와야 교정형을 완성할 수 있다
    key_tuples = list(zip(corpus["표본 번호"], corpus["문장"], corpus["어절 번호"]))
    mask = pd.Series([k in err_keys for k in key_tuples], index=corpus.index)
    target = corpus[mask].sort_values(["표본 번호", "문장", "어절 번호", "형태 번호"])

    index: dict[tuple[int, str], list[dict]] = {}
    for (sample_id, sentence, eojeol_no), group in target.groupby(
            ["표본 번호", "문장", "어절 번호"], sort=False):
        patterns = sorted({
            p.strip()
            for v in group["오류 양상"].astype(str).unique() if v != "0"
            for p in v.split(";") if p.strip()
        })
        levels = sorted({
            p.strip()
            for v in group["오류 층위"].astype(str).unique() if v != "0"
            for p in v.split(";") if p.strip()
        })

        # 표층 실현에 품사가 필요하다. 교정된 형태소는 교정 주석을, 유지되는 형태소는
        # 원래 형태 주석을 쓴다(교정 주석이 '0'이면 형태 주석으로 보완).
        parts: list[tuple[str, str]] = []
        for corr, orig_m, corr_tag, orig_tag in zip(
                group["교정 형태소"], group["원 형태소"],
                group["교정 주석"], group["형태 주석"]):
            if corr == "ADD":
                continue                      # 이 형태소는 삭제
            if corr == "0":
                # 원 형태소가 '0'이고 품사도 '0'이면 자리표시자(삽입 위치 표시)이므로
                # 실제 문자가 아니다. 그대로 이으면 '생막걸리입니다0.'처럼 0이 남는다.
                if str(orig_m) == "0" and str(orig_tag) == "0":
                    continue
                parts.append((str(orig_m), str(orig_tag)))     # 오류 없음, 원형 유지
            else:
                tag = str(corr_tag)
                parts.append((corr, tag if tag != "0" else str(orig_tag)))
        # 교체된 복합 어미 뒤에 남은 원래 어미는 확인된 조합에 한해 먼저 제거한다.
        parts = repair_duplicated_replacement_ending(parts)
        # 정상 재조합까지 보정 규칙이 바꾸지 않게 한다. MCJ의 누락된 삭제 표시는
        # 일반 재조합 결과가 원어절과 똑같아져 교정이 사라질 때만 복구한다.
        original_word = str(group["원 어절"].iloc[0])
        unrepaired_surface = join_morphemes(parts)
        if normalize(unrepaired_surface) == normalize(original_word):
            parts = repair_omitted_deletion_morphemes(parts)
        corrected_surface = join_morphemes(parts)
        # 교정 결과에 어간 없이 조사/어미/부호만 남으면 그 어절은 홀로 성립할 수 없다.
        # 앞 어절에 붙이라는 뜻이거나(예: '주말 전에'의 '전에'->'에' = '주말에'),
        # 주석 실수다(예: '하면'->'면' — '운전을 면'은 어디에 붙여도 비문).
        # 어느 쪽인지는 자동으로 정할 수 없으므로 검토필요로 넘긴다.
        tags = {t for _, t in parts}
        stemless = bool(tags) and tags <= _NO_STEM_TAGS
        index.setdefault((int(sample_id), str(sentence)), []).append({
            "어절_번호": int(eojeol_no),
            "원어절": original_word,
            "교정어절": corrected_surface,             # 표층형(비교, 표시용)
            "교정어절_원주석": "".join(p[0] for p in parts),  # 결합 전 원주석(투명성 확보용)
            "오류양상들": ";".join(patterns),
            "오류층위들": ";".join(levels),
            "어간없음": stemless,
        })
    return {k: tuple(v) for k, v in index.items()}


def build_reference_edits(sample_id: int, sentence: str) -> tuple[dict, ...]:
    """말뭉치 형태소 주석을 어절 단위 참조 편집 사건으로 변환한다."""
    global _ref_index
    if _ref_index is None:
        _ref_index = _build_reference_index()
    return _ref_index.get((int(sample_id), str(sentence)), ())


# 수정값에 남으면 자동 비교가 무의미해지는 흔적(모델이 설명이나 대안을 덧붙인 경우)
_UNPARSEABLE_FIX = re.compile(r"→|->|\\rightarrow|수정 없음")


def _parse_items(section: str) -> "dict[int, str] | None":
    """'[1] 내용' 형태의 항목을 번호별로 추출한다. 번호가 중복되면 None."""
    found = re.findall(r"\[(\d+)\]\s*(.+)", section)
    items: dict[int, str] = {}
    for n, text in found:
        k = int(n)
        if k in items:          # 같은 블록 안에서 번호가 겹치면 신뢰할 수 없다
            return None
        items[k] = text.strip()
    return items


def extract_chatbot_edits(resp: str | None) -> list[dict] | str | None:
    """챗봇 응답에서 같은 번호의 '고칠 곳'/'이렇게 써요'를 짝지어 편집으로 추출.

    모델이 답을 고쳐 쓰면서 출력 블록을 여러 번 낼 때가 있다. 이때 '고칠 곳'과
    '이렇게 써요'를 각각 따로 찾으면 첫 블록의 지적에 마지막 블록의 수정이 붙어
    엉뚱한 쌍이 만들어진다. 따라서 1) -> 2) -> 3)이 이어지는 **완전한 블록**만
    수집하고 그중 마지막 것을 최종 답으로 본다.

    반환: 편집 리스트 / None(빈 응답=시스템 실패) / "PARSE_FAIL"(형식 인식 불가)
    """
    if not resp or not resp.strip():
        return None
    if "고칠 곳이 없습니다" in resp:
        return []

    blocks = list(re.finditer(
        r"고칠 곳\s*\n(?P<targets>.*?)\n\s*2\).*?이렇게(?:\s*써)?요\s*\n(?P<fixes>.*?)\n\s*3\)",
        resp, re.S))
    if not blocks:
        return "PARSE_FAIL"

    last = blocks[-1]
    targets = _parse_items(last.group("targets"))
    fixes = _parse_items(last.group("fixes"))
    if not targets or fixes is None:
        return "PARSE_FAIL"
    # 지적과 수정의 번호 집합이 어긋나면 짝지을 수 없다
    if set(targets) != set(fixes):
        return "PARSE_FAIL"

    edits = []
    for k in sorted(targets):
        target = targets[k]
        fix = fixes[k]
        if not fix or _UNPARSEABLE_FIX.search(fix):
            # 수정값이 비었거나 화살표, 대안 설명이 섞였으면 기계 비교 대상이 아니다
            return "PARSE_FAIL"
        if normalize(target) == normalize(fix):
            # 모델이 오류 위치를 번호로 적고도 수정안에는 같은 문자열을 반복하는 경우가 있다.
            # 실제 변경이 없으므로 참조 편집과 대응시키거나 과잉 수정으로 세지 않는다.
            continue
        edits.append({
            "번호": k,
            "고칠곳": target,
            "이렇게써요": fix,
        })
    return edits


def position_matches(chatbot_target: str, ref_word: str) -> bool:
    """챗봇이 지적한 위치가 참조 오류 어절과 대응하는지 판정.

    참조 어절에는 문장 끝 부호가 붙어 있는 경우가 많은 반면(예: '있다.') 챗봇은 부호 없이
    지적하므로(예: '시간 있다'), 부호를 정리한 뒤 포함 관계를 본다. 이를 생략하면 실제로는
    탐지한 오류가 미탐지로 잘못 집계된다.
    """
    return position_score(chatbot_target, ref_word) > 0.0


def position_score(chatbot_target: str, ref_word: str) -> float:
    """위치 대응의 확신도. 0이면 대응 없음, 클수록 강한 대응.

    포함 관계가 성립하면 1.0을 주고, 그렇지 않으면 문자열 유사도를 쓴다.
    한 챗봇 지적에 여러 참조 어절이 걸릴 때 어느 쪽에 배정할지 정하는 데 사용한다.
    """
    a, b = strip_surface_noise(chatbot_target), strip_surface_noise(ref_word)
    if not a or not b:
        return 0.0
    if b in a or a in b:
        return 1.0
    ratio = difflib.SequenceMatcher(None, a, b).ratio()
    return ratio if ratio >= FUZZY_THRESHOLD else 0.0


def position_score_at_word(chatbot_target: str, ref_word: str,
                           sentence: str, ref_word_no: int) -> float:
    """반복된 같은 어절을 문장 안의 실제 위치로 구분한 대응 점수.

    챗봇이 인용한 구간이 원문에서 어절 연속으로 한 번만 나타나면 그 구간에
    포함된 참조 어절만 대응시킨다. 예를 들어 문장에 `등`이 두 번 있어도
    `물건이나 카페 등`은 두 번째 `등`만 포함한다. 인용 구간이 원문에 없거나
    여러 번 나타나 위치를 확정할 수 없으면 기존 문자열 점수로 돌아간다.

    챗봇이 `겨울을 있어요`에서 조사부터 `을 있어요`라고 인용하는 경우처럼
    인용 구간이 어절 중간에서 시작해도, 원문에서 한 번만 나타나고 참조 어절의
    실제 문자 범위와 겹치면 같은 위치로 본다.
    """
    base = position_score(chatbot_target, ref_word)

    # 정확한 문자 구간이 원문에서 한 번만 나타나면 어절 단위 토큰 비교보다
    # 우선한다. 조사나 어미만 떼어 다음 어절과 함께 인용한 출력도 이 단계에서
    # 원래 어절에 연결되며, 다른 위치의 유사 어절은 연결되지 않는다.
    raw_sentence = str(sentence)
    raw_target = str(chatbot_target).strip()
    word_spans = list(re.finditer(r"\S+", raw_sentence))
    if raw_target and 1 <= int(ref_word_no) <= len(word_spans):
        starts = [m.start() for m in re.finditer(re.escape(raw_target), raw_sentence)]
        if len(starts) == 1:
            target_start = starts[0]
            target_end = target_start + len(raw_target)
            word_span = word_spans[int(ref_word_no) - 1].span()
            return 1.0 if target_start < word_span[1] and target_end > word_span[0] else 0.0

    if base <= 0.0:
        return 0.0

    sentence_tokens = [strip_surface_noise(x) for x in str(sentence).split()]
    target_tokens = [strip_surface_noise(x) for x in str(chatbot_target).split()]
    if not sentence_tokens or not target_tokens or any(not x for x in target_tokens):
        return base

    width = len(target_tokens)
    starts = [
        i for i in range(len(sentence_tokens) - width + 1)
        if sentence_tokens[i:i + width] == target_tokens
    ]
    if len(starts) != 1:
        return base
    start = starts[0] + 1                    # 어절 번호는 1부터 시작
    end = start + width - 1
    return base if start <= int(ref_word_no) <= end else 0.0


_TRAILING_PUNCT = ".!?…·,;:'\"’”)]}"
_LEADING_PUNCT = "'\"‘“([{"


def strip_surface_noise(text: str) -> str:
    """비교용 표기 정리: 띄어쓰기 제거 + 앞뒤 인용부호와 문장부호 제거.

    논문 332번째 문단의 "띄어쓰기나 문장 부호와 같은 표기 차이를 정리한 수정 표현이
    참조 교정과 동일하면 완전 일치 후보로 분류한다"는 절차를 구현한 것이다.
    문장 중간의 부호는 제거하지 않는다.

    앞쪽 부호도 제거하는 이유는 인용문 첫 어절에 여는 따옴표가 붙어 있어(예: '"다음')
    챗봇의 지적('다음 시간이')과 대응되지 않는 사례가 있기 때문이다. 학습자가 잘못 쓴
    문자일 수 있는 부호(예: '¿')나 익명화 표시('<name>')는 제거 대상에 넣지 않는다.
    """
    return normalize(text).replace(" ", "").strip(_LEADING_PUNCT).rstrip(_TRAILING_PUNCT)


def correction_matches(chatbot_fix: str, ref_correction: str) -> bool:
    """수정 표현이 참조 교정과 동일한지(표기 정리 수준의 차이만 허용)."""
    a, b = normalize(chatbot_fix), normalize(ref_correction)
    if not a or not b:
        return False
    if a == b:
        return True
    return strip_surface_noise(a) == strip_surface_noise(b)


def minimal_edit(before: str, after: str) -> "tuple[str, str]":
    """바뀌지 않은 앞뒤를 떼고 실제로 달라진 부분만 남긴다.

    예) ('생일은', '생일에는')             -> ('은', '에는')
        ('내년 제 생일은', '내년 제 생일에는') -> ('은', '에는')
    """
    a, b = strip_surface_noise(before), strip_surface_noise(after)
    start = 0
    while start < len(a) and start < len(b) and a[start] == b[start]:
        start += 1
    end = 0
    while (end < len(a) - start and end < len(b) - start
           and a[len(a) - 1 - end] == b[len(b) - 1 - end]):
        end += 1
    return a[start:len(a) - end], b[start:len(b) - end]


def same_minimal_edit(chatbot_target: str, chatbot_fix: str,
                      ref_word: str, ref_correction: str) -> bool:
    """챗봇과 참조가 실질적으로 같은 수정을 했는지 판정한다.

    챗봇이 인용한 범위와 말뭉치의 어절 경계가 달라도(예: 참조는 '개을'->'개를',
    챗봇은 '두 개을'->'두 개를') 실제 변경분이 같으면 같은 수정으로 본다.
    표 3-7의 완전 일치 기준과 논문 332번째 문단의 대조 절차를 구현한 것이다.

    챗봇이 인용 범위 안에서 참조가 요구하지 않은 부분까지 함께 바꾼 경우에는
    변경분이 서로 달라져 완전 일치가 되지 않는다(예: 참조 '우리'->'우리는',
    챗봇 '우리 멋있는'->'우리는 멋진').
    """
    if not chatbot_target or not chatbot_fix or not ref_word or ref_correction is None:
        return False
    bot_edit = minimal_edit(chatbot_target, chatbot_fix)
    ref_edit = minimal_edit(ref_word, ref_correction)
    if bot_edit == ("", "") or ref_edit == ("", ""):
        return False  # 실제 변경이 없으면 비교할 것이 없다
    return bot_edit == ref_edit


def applies_multiple_reference_edits_exactly(
        chatbot_target: str, chatbot_fix: str, refs: "list[dict]") -> bool:
    """한 챗봇 인용 구간이 둘 이상의 참조 편집을 모두 그대로 반영했는지 확인한다.

    예를 들어 ``어머니에 되었다면→어머니가 된다면``은 어절 단위로는
    ``어머니에→어머니가``와 ``되었다면→된다면`` 두 사건이다. 각 사건만 떼어
    챗봇의 넓은 수정과 비교하면 수정분이 달라 보이지만, 두 참조 교정을 인용 구간에
    함께 적용한 결과는 챗봇 수정과 정확히 같다.

    원어절이 인용 구간에 정확히 한 번 나타나는 비중첩 편집만 적용한다.
    """
    target = normalize(chatbot_target)
    if not target:
        return False
    replacements: list[tuple[int, int, str]] = []
    for ref in refs:
        source = normalize(ref.get("원어절", ""))
        dest = normalize(ref.get("교정어절", ""))
        if not source or source == dest or target.count(source) != 1:
            continue
        start = target.find(source)
        replacements.append((start, start + len(source), dest))
    if len(replacements) < 2:
        return False
    ordered = sorted(replacements)
    if any(left[1] > right[0] for left, right in zip(ordered, ordered[1:])):
        return False
    rebuilt = target
    for start, end, dest in reversed(ordered):
        rebuilt = rebuilt[:start] + dest + rebuilt[end:]
    return correction_matches(rebuilt, chatbot_fix)


ALT_HONORIFIC_REASON = "대체 위치 수정: 같은 높임법 불일치를 문장 안의 다른 위치에서 해결함"
ALT_TARGET_REASON = (
    "대체 위치 수정: 참조 교정과 같은 목표형을 제시했지만 "
    "원문의 다른 위치를 수정 대상으로 잘못 지정함"
)
MULTI_EDIT_REASON = (
    "복수 위치 대체 수정: 하나의 참조 오류를 다른 문장 구조로 고치려고 "
    "둘 이상의 위치를 수정했으나 적용 결과에 추가 수정이 필요함"
)

# 자동 위치 대응으로는 하나의 사건으로 보기 어려워 수동 검토에서 확정한
# 복수 편집 연결. 원응답이 정확히 같을 때만 적용되므로 다른 표본에 일반화되지
# 않는다. 키는 (표본 번호, 문장, 참조 어절 번호)이다.
MULTI_EDIT_LINK_OVERRIDES = {
    (2223, "한국에 재미있는 생활이 있어요.", 3): (
        ("한국에", "한국 생활은"),
        ("생활이 있어요", "재미있어요"),
    ),
}

# 더 넓은 수정 항목에 이미 포함된 같은 교정을 짧은 범위로 반복한 원응답.
# 수동 검토로 독립 편집이 아님을 확정한 항목만 적시하여 일반적인 부분
# 문자열 수정을 임의로 버리지 않는다.
DUPLICATE_BOT_EDIT_OMISSIONS = {
    (12833, "반보에는 한강 옆에 있습니다.", "반보", "반포"),
}


def _plain_declarative_ending(text: str) -> bool:
    """문장 끝의 해라체 평서형을 보수적으로 식별한다."""
    clean = strip_surface_noise(text)
    return bool(re.search(r"(?:다|한다)$", clean))


def _polite_ending(text: str) -> bool:
    """문장 끝의 해요체·하십시오체를 보수적으로 식별한다."""
    clean = strip_surface_noise(text)
    return bool(re.search(r"(?:요|습니다|ㅂ니다|겠습니다|습니까|ㅂ니까)$", clean))


def is_alternate_honorific_repair(ref: dict, chatbot_edit: dict) -> bool:
    """말뭉치와 챗봇이 같은 높임법 불일치를 서로 다른 위치에서 고쳤는지 본다.

    현재 자료에서 기계적으로 확정 가능한 유형만 좁게 잡는다. 말뭉치는 SH 오류인
    문두의 높임 1인칭 대명사('저는/제가')를 비높임형 '나는'으로 바꾸고, 챗봇은
    그 대신 같은 문장의 해라체 종결어미를 높임 종결어미로 바꾼 경우다. 이 둘은
    독립된 미탐지와 과잉 수정이 아니라 하나의 문체 일치 문제에 대한 대안 교정이다.
    """
    levels = {x.strip() for x in str(ref.get("오류층위들", "")).split(";") if x.strip()}
    return (
        "SH" in levels
        and strip_surface_noise(ref.get("원어절", "")) in {"저는", "제가"}
        and strip_surface_noise(ref.get("교정어절", "")) == "나는"
        and _plain_declarative_ending(chatbot_edit.get("고칠곳", ""))
        and _polite_ending(chatbot_edit.get("이렇게써요", ""))
    )


_unlabeled_index: "dict[tuple[int, str], frozenset] | None" = None


def _build_unlabeled_index() -> "dict[tuple[int, str], frozenset]":
    """말뭉치가 교정했으나 오류 양상이 주석되지 않은 어절의 인덱스.

    말뭉치에는 교정 형태소가 부여되어 있으면서 오류 양상은 '0'인 어절이 있다
    (예: '친구하고' -> '친구와', '좋아해요' -> '좋아합니다'). 대부분 문체 조정이며
    오류 교정이 아니므로 참조 편집에서 제외하는 것이 논문의 모집단 정의와 일치한다.

    다만 챗봇이 이런 어절을 고치면 참조에 대응이 없어 과잉 수정으로 집계되는데,
    말뭉치 주석자도 손을 댄 자리이므로 연구자가 그 사실을 알고 판정해야 한다.
    이 인덱스는 그 표시를 붙이는 데만 쓰이며 분모를 바꾸지 않는다.
    """
    corpus = _load_corpus()
    work = corpus[["표본 번호", "문장", "어절 번호", "원 어절"]].copy()
    work["오류있음"] = corpus["오류 양상"].astype(str).ne("0")
    work["교정있음"] = corpus["교정 형태소"].astype(str).ne("0")
    grouped = work.groupby(["표본 번호", "문장", "어절 번호"], sort=False).agg(
        원어절=("원 어절", "first"), 오류있음=("오류있음", "any"), 교정있음=("교정있음", "any"),
    ).reset_index()
    target = grouped[(~grouped["오류있음"]) & (grouped["교정있음"])]

    index: dict[tuple[int, str], set] = {}
    for sample_id, sentence, word in zip(target["표본 번호"], target["문장"], target["원어절"]):
        index.setdefault((int(sample_id), str(sentence)), set()).add(str(word))
    return {k: frozenset(v) for k, v in index.items()}


def unlabeled_corrections(sample_id: int, sentence: str) -> frozenset:
    global _unlabeled_index
    if _unlabeled_index is None:
        _unlabeled_index = _build_unlabeled_index()
    return _unlabeled_index.get((int(sample_id), str(sentence)), frozenset())


def build_edit_cases(sample_id: int, sentence: str, raw_response: str | None) -> list[dict]:
    """한 (문장, 조건) 응답에 대해 판정 단위(개별 오류 사례) 목록을 만든다.

    참조 편집과 챗봇 편집을 1:1로 대응시키고, 대응되지 않은 쪽은
    미탐지(참조만 있음) 또는 과잉수정(챗봇만 있음) 후보로 남긴다.
    """
    refs = list(build_reference_edits(sample_id, sentence))
    bot = extract_chatbot_edits(raw_response)

    # 시스템 실패/파싱 실패: 참조 편집을 전부 검토필요로 올린다(임의로 미탐지 처리하지 않음)
    if bot is None or bot == "PARSE_FAIL":
        reason = "빈 응답(시스템 실패)" if bot is None else "출력 형식 파싱 실패"
        return [{
            "어절_번호": r["어절_번호"], "원어절": r["원어절"], "교정어절": r["교정어절"],
            "교정어절_원주석": r["교정어절_원주석"],
            "오류양상들": r["오류양상들"], "챗봇_고칠곳": None, "챗봇_이렇게써요": None,
            "auto_candidate": CAND_REVIEW, "auto_reason": reason, "similarity": None,
        } for r in refs]

    used_bot: set[int] = set()
    cases: list[dict] = []

    # 위치가 실제 참조 어절과 대응하는 챗봇 지적은 대체 위치 수정에 빼앗기면 안 된다.
    # 아래 특례는 어떤 참조와도 위치 대응하지 않는 지적에만 적용한다.
    position_matched_bot = {
        i for i, b in enumerate(bot)
        if any(position_score_at_word(
            b["고칠곳"], r["원어절"], sentence, r["어절_번호"]) > 0.0 for r in refs)
    }

    for r in refs:
        # 말뭉치가 오류로 표시했으나 교정 결과가 원어절과 같은 주석이 있다(예: '예뻔' -> '예뻔').
        # 이런 참조는 무엇을 고쳐야 맞는지 정할 수 없으므로 자동 판정 대상에서 빼고
        # 연구자에게 넘긴다. 같은 위치를 고친 챗봇 제안이 하나뿐이면 검토 자료로 연결해
        # 별도 과잉 수정 행이 되지 않게 한다. 미탐지나 과잉 수정으로 세면 챗봇을 부당하게
        # 감점할 수 있기 때문이다.
        if r["교정어절"] and normalize(r["원어절"]) == normalize(r["교정어절"]):
            same_place = [
                (i, b) for i, b in enumerate(bot)
                if i not in used_bot and position_score_at_word(
                    b["고칠곳"], r["원어절"], sentence, r["어절_번호"]) > 0.0
            ]
            linked = same_place[0] if len(same_place) == 1 else None
            if linked:
                used_bot.add(linked[0])
            cases.append({
                "어절_번호": r["어절_번호"], "원어절": r["원어절"], "교정어절": r["교정어절"],
                "교정어절_원주석": r["교정어절_원주석"], "오류양상들": r["오류양상들"],
                "챗봇_고칠곳": linked[1]["고칠곳"] if linked else None,
                "챗봇_이렇게써요": linked[1]["이렇게써요"] if linked else None,
                "auto_candidate": CAND_REVIEW,
                "auto_reason": (
                    "말뭉치가 오류로 표시했으나 교정 결과가 원어절과 동일함(주석 이상), "
                    "같은 위치의 챗봇 교정을 검토 자료로 연결함"
                    if linked else
                    "말뭉치가 오류로 표시했으나 교정 결과가 원어절과 동일함(주석 이상)"
                ),
                "similarity": None,
            })
            continue

        # 수동 검토에서 하나의 대체 교정 시도로 확정한 복수 편집은
        # 참조 사건 하나에 연결하고, 각 편집이 별도 과잉 수정으로 남지 않게 한다.
        override = MULTI_EDIT_LINK_OVERRIDES.get(
            (int(sample_id), str(sentence), int(r["어절_번호"])))
        if override:
            override_indices: list[int] = []
            for source, target in override:
                matches = [
                    i for i, b in enumerate(bot)
                    if i not in used_bot
                    and normalize(b.get("고칠곳", "")) == normalize(source)
                    and normalize(b.get("이렇게써요", "")) == normalize(target)
                ]
                if len(matches) != 1:
                    override_indices = []
                    break
                override_indices.append(matches[0])
            if len(override_indices) == len(override) and len(set(override_indices)) == len(override):
                used_bot.update(override_indices)
                cases.append({
                    "어절_번호": r["어절_번호"], "원어절": r["원어절"],
                    "교정어절": r["교정어절"],
                    "교정어절_원주석": r["교정어절_원주석"],
                    "오류양상들": r["오류양상들"],
                    "챗봇_고칠곳": " / ".join(x[0] for x in override),
                    "챗봇_이렇게써요": " / ".join(x[1] for x in override),
                    "auto_candidate": CAND_PARTIAL,
                    "auto_reason": MULTI_EDIT_REASON,
                    "similarity": None,
                })
                continue

        # 점수가 가장 높은 지적에 배정한다. 이미 다른 참조에 배정된 지적도 배제하지 않고
        # 감점만 하는데, 챗봇이 인접한 두 오류를 한 항목으로 함께 지적하는 경우가 있기
        # 때문이다(예: '빌딩가 큰과' -> '큰 빌딩이'). 선착순으로 배정하면 이때 나머지
        # 참조 오류가 미탐지로 잘못 집계된다.
        best_i, best_edit, best_score = None, None, 0.0
        for i, b in enumerate(bot):
            score = position_score_at_word(
                b["고칠곳"], r["원어절"], sentence, r["어절_번호"])
            if score <= 0.0:
                continue
            if i in used_bot:
                # 재사용은 한 지적이 여러 오류를 실제로 포괄할 때만 인정한다.
                # 문자열 유사도(퍼지)로만 걸린 대응은 서로 다른 위치를 잇는 경우가
                # 많아 재사용 대상에서 제외한다.
                if score < 1.0:
                    continue
                score -= 0.5
            if score > best_score:
                best_i, best_edit, best_score = i, b, score

        alternate_honorific = False
        alternate_target_location = False
        if best_edit is None:
            alternate_matches = [
                (i, b) for i, b in enumerate(bot)
                if i not in used_bot and i not in position_matched_bot
                and is_alternate_honorific_repair(r, b)
            ]
            # 후보가 하나일 때만 연결한다. 여러 종결어미를 동시에 높임형으로 고친 문장은
            # 어느 편집이 대응하는지 자동으로 정하지 않고 기존 미탐지/과잉 후보로 남긴다.
            if len(alternate_matches) == 1:
                best_i, best_edit = alternate_matches[0]
                best_score = 0.0
                alternate_honorific = True

        if best_edit is None:
            target_matches = [
                (i, b) for i, b in enumerate(bot)
                if i not in used_bot and i not in position_matched_bot
                and normalize(b.get("이렇게써요", "")) == normalize(r.get("교정어절", ""))
                # 같은 목표형을 갖는 참조가 여럿이면 어느 사건인지 자동으로
                # 정하지 않는다.
                and sum(
                    normalize(x.get("교정어절", ""))
                    == normalize(b.get("이렇게써요", ""))
                    for x in refs
                ) == 1
            ]
            if len(target_matches) == 1:
                best_i, best_edit = target_matches[0]
                best_score = 0.0
                alternate_target_location = True

        if best_edit is None:
            if r.get("어간없음"):
                cand = CAND_REVIEW
                reason = ("챗봇 지적 없음. 참조 교정 결과에 어간이 없어(조사/어미만 남음) "
                          "앞 어절과 결합하는 주석이거나 주석 결함일 수 있음 — 개별 검토 필요")
            else:
                cand = CAND_MISS
                reason = "참조 오류 어절에 대응하는 챗봇 지적이 없음"
            cases.append({
                "어절_번호": r["어절_번호"], "원어절": r["원어절"], "교정어절": r["교정어절"],
                "교정어절_원주석": r["교정어절_원주석"],
                "오류양상들": r["오류양상들"], "챗봇_고칠곳": None, "챗봇_이렇게써요": None,
                "auto_candidate": cand,
                "auto_reason": reason,
                "similarity": None,
            })
            continue

        used_bot.add(best_i)
        fix = best_edit["이렇게써요"]
        sim = difflib.SequenceMatcher(None, normalize(fix), normalize(r["교정어절"])).ratio()
        if alternate_honorific:
            cand = CAND_PARTIAL
            reason = ALT_HONORIFIC_REASON
        elif alternate_target_location:
            # 목표형은 맞지만 잘못된 원문 구간을 대체하면 문장에 오류가 남므로
            # 완전일치가 아니라 불완전 수정 검토 대상이다.
            cand = CAND_PARTIAL
            reason = ALT_TARGET_REASON
        elif r.get("어간없음"):
            # 참조 교정이 홀로 성립할 수 없는 형태(조사/어미만 남음)라 자동 비교가 무의미하다.
            # 챗봇의 제안은 보이게 남겨 연구자가 판단할 수 있게 한다.
            cand = CAND_REVIEW
            reason = ("참조 교정 결과에 어간이 없음(조사/어미만 남음) — 앞 어절과 결합하는 "
                      "주석이거나 주석 결함일 수 있어 개별 검토 필요")
        elif applies_multiple_reference_edits_exactly(
                best_edit["고칠곳"], fix, refs):
            cand = CAND_EXACT
            reason = "위치 대응, 한 인용 범위 안의 복수 참조 교정을 모두 동일하게 반영"
        elif correction_matches(fix, r["교정어절"]):
            cand, reason = CAND_EXACT, "위치 대응, 수정 표현이 참조 교정과 동일"
        elif same_minimal_edit(best_edit["고칠곳"], fix, r["원어절"], r["교정어절"]):
            bot_from, bot_to = minimal_edit(best_edit["고칠곳"], fix)
            cand = CAND_EXACT
            reason = (f"위치 대응, 인용 범위는 다르나 실제 수정분이 참조 교정과 동일"
                      f"('{bot_from or '∅'}' → '{bot_to or '∅'}')")
        else:
            cand, reason = CAND_PARTIAL, "위치는 대응하나 수정 표현이 참조 교정과 다름"
        cases.append({
            "어절_번호": r["어절_번호"], "원어절": r["원어절"], "교정어절": r["교정어절"],
            "교정어절_원주석": r["교정어절_원주석"],
            "오류양상들": r["오류양상들"],
            "챗봇_고칠곳": best_edit["고칠곳"], "챗봇_이렇게써요": fix,
            "auto_candidate": cand, "auto_reason": reason, "similarity": round(sim, 3),
        })

    # 어떤 참조 편집과도 대응하지 않은 챗봇 지적 = 과잉수정 후보 (표 3-7 불일치 세부유형)
    unlabeled = unlabeled_corrections(sample_id, sentence)
    for i, b in enumerate(bot):
        if i in used_bot:
            continue
        if (int(sample_id), str(sentence), b["고칠곳"], b["이렇게써요"]) \
                in DUPLICATE_BOT_EDIT_OMISSIONS:
            continue
        reason = "참조 오류가 주석되지 않은 부분을 수정 대상으로 지적함"
        hits = [w for w in unlabeled if position_score(b["고칠곳"], w) > 0.0]
        # 한 지적이 미주석 교정 어절을 여럿 포함할 때 set 순회 순서에 따라 설명이
        # 달라지지 않게, 챗봇 인용문에서 먼저 나온 어절을 대표로 표시한다.
        target = strip_surface_noise(b["고칠곳"])
        hit = min(
            hits,
            key=lambda w: (
                target.find(strip_surface_noise(w))
                if strip_surface_noise(w) in target else len(target),
                -len(strip_surface_noise(w)),
                str(w),
            ),
            default=None,
        )
        if hit:
            reason += (f" (다만 말뭉치도 '{hit}'을(를) 교정하였으며 오류 양상만 미표기임 "
                       f"— 과잉 수정으로 단정하지 말 것)")
        cases.append({
            "어절_번호": None, "원어절": None, "교정어절": None, "교정어절_원주석": None,
            "오류양상들": None,
            "챗봇_고칠곳": b["고칠곳"], "챗봇_이렇게써요": b["이렇게써요"],
            "auto_candidate": CAND_OVER,
            "auto_reason": reason,
            "similarity": None,
        })

    return cases
