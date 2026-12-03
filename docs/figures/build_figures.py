"""README에 쓰는 SVG 그림을 data.json의 수치로 만든다.

사용: python3 docs/figures/build_figures.py
표준 라이브러리만 쓴다. 수치는 data.json에만 두고, 여기에는 그리는 방법만 둔다.
그림은 밝은 화면과 어두운 화면(prefers-color-scheme)을 모두 지원한다.
"""
import json
from html import escape
from pathlib import Path

HERE = Path(__file__).resolve().parent
D = json.loads((HERE / "data.json").read_text(encoding="utf-8"))

W = 880
FONT = ('system-ui, -apple-system, "Segoe UI", "Apple SD Gothic Neo", '
        '"Malgun Gothic", "Noto Sans KR", sans-serif')
# 범주 색(고정 순서). 밝은 화면, 어두운 화면 각각 검증한 값이다.
LIGHT = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300"]
DARK = ["#3987e5", "#d95926", "#199e70", "#c98500", "#d55181", "#0ca30c"]
# 색 위에 쓰는 글자색(밝은 화면에서 노랑만 검정)
ON_LIGHT = ["#ffffff", "#ffffff", "#ffffff", "#0b0b0b", "#ffffff", "#ffffff"]

STYLE = """
  .root { --surface:#fcfcfb; --plane:#f4f3ef; --ink:#0b0b0b; --ink2:#52514e; --muted:#898781;
          --grid:#e1e0d9; --axis:#c3c2b7; --border:rgba(11,11,11,0.12);
          %s }
  @media (prefers-color-scheme: dark) {
    .root { --surface:#1a1a19; --plane:#262624; --ink:#f0efec; --ink2:#c3c2b7; --muted:#898781;
            --grid:#2c2c2a; --axis:#383835; --border:rgba(255,255,255,0.14);
            %s }
  }
  text { font-family: %s; fill: var(--ink); }
  .t-title { font-size: 17px; font-weight: 600; }
  .t-sub { font-size: 13px; fill: var(--ink2); }
  .t-lab { font-size: 13px; fill: var(--ink2); }
  .t-val { font-size: 13px; font-weight: 600; }
  .t-muted { font-size: 12px; fill: var(--muted); }
  .t-in { font-size: 12px; font-weight: 600; }
  .t-big { font-size: 34px; font-weight: 700; }
  .t-mid { font-size: 15px; font-weight: 600; }
""" % (
    " ".join(f"--s{i+1}:{c}; --on{i+1}:{o};" for i, (c, o) in enumerate(zip(LIGHT, ON_LIGHT))),
    " ".join(f"--s{i+1}:{c}; --on{i+1}:#ffffff;" for i, c in enumerate(DARK)),
    FONT,
)


def tw(s, size):
    """글자 폭 어림(한글과 전각은 1em, 그 밖은 0.56em)."""
    return sum(size if ord(ch) > 0x2E7F else size * 0.56 for ch in s)


def svg(h, body, title, desc):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {h}" width="{W}" height="{h}" '
            f'role="img" aria-labelledby="t d" class="root">\n'
            f'<title id="t">{escape(title)}</title>\n<desc id="d">{escape(desc)}</desc>\n'
            f'<style>{STYLE}</style>\n'
            f'<rect x="0.5" y="0.5" width="{W-1}" height="{h-1}" rx="10" fill="var(--surface)" stroke="var(--border)"/>\n'
            f'{body}\n</svg>\n')


def T(x, y, s, cls="t-lab", anchor="start", extra=""):
    return f'<text x="{x:.1f}" y="{y:.1f}" class="{cls}" text-anchor="{anchor}" {extra}>{escape(str(s))}</text>'


def header(title, sub):
    return T(28, 38, title, "t-title") + T(28, 60, sub, "t-sub")


def segmented(spec, title, sub, bracket=None):
    """하나의 전체를 부분으로 나눈 막대(높이 28px). 좁은 조각의 값은 범례에 적는다."""
    x0, y0, bw, bh, gap = 28, 104 if bracket else 84, W - 56, 28, 2
    total, unit = spec["total"], spec.get("unit", "건")
    out, x, inside = [header(title, sub)], x0, []
    usable = bw - gap * (len(spec["parts"]) - 1)
    for i, p in enumerate(spec["parts"]):
        w = usable * p["n"] / total
        out.append(f'<rect x="{x:.1f}" y="{y0}" width="{w:.1f}" height="{bh}" rx="4" fill="var(--s{i+1})"/>')
        lab = p["pct"]
        fits = tw(lab, 12) + 14 <= w
        inside.append(fits)
        if fits:
            out.append(T(x + 8, y0 + 18.5, lab, "t-in", extra=f'style="fill:var(--on{i+1})"'))
        p["_x"], p["_w"] = x, w
        x += w + gap
    if bracket:
        xa = spec["parts"][0]["_x"]
        xb = spec["parts"][bracket["span"] - 1]["_x"] + spec["parts"][bracket["span"] - 1]["_w"]
        yb = y0 - 10
        out.append(f'<path d="M{xa:.1f} {yb+5} V{yb} H{xb:.1f} V{yb+5}" fill="none" stroke="var(--axis)" stroke-width="1.5"/>')
        out.append(T((xa + xb) / 2, yb - 7, bracket["label"], "t-val", "middle"))
    # 범례: 막대 순서대로, 막대 안에 못 쓴 비율은 여기에 적는다
    lx, ly = x0, y0 + bh + 30
    for i, p in enumerate(spec["parts"]):
        txt = f'{p["name"]}  {p["n"]:,}{unit}' + ("" if inside[i] else f' ({p["pct"]})')
        need = 12 + 8 + tw(txt, 13) + 26
        if lx + need > W - 20:
            lx, ly = x0, ly + 24
        out.append(f'<rect x="{lx}" y="{ly-11}" width="12" height="12" rx="3" fill="var(--s{i+1})"/>')
        out.append(T(lx + 20, ly, txt, "t-lab"))
        lx += need
    out.append(T(x0, ly + 30, f'전체 {total:,}{unit}. 출처: 학위논문 {spec["source"]}', "t-muted"))
    return out, ly + 48


def fig_agreement():
    a = D["agreement"]
    body, h = segmented(a, "교정 일치도: 분석 대상 오류의 판정 분포",
                        "챗봇의 수정을 말뭉치의 참조 교정과 대조한 결과 (연구 문제 1)",
                        {"span": 2, "label": a["primary"]["label"]})
    desc = ", ".join(f'{p["name"]} {p["n"]}건 {p["pct"]}' for p in a["parts"])
    return svg(h, "\n".join(body), "교정 일치도 판정 분포", f'분석 대상 오류 {a["total"]}건. {desc}.')


def fig_reflection():
    r = D["reflection"]
    body, h = segmented(r, "피드백 반영: 학습자가 피드백 항목을 다시 쓴 글에 반영한 양상",
                        "완주 학습자 24명 가운데 피드백을 받은 23명의 피드백 항목 (연구 문제 3-1)")
    desc = ", ".join(f'{p["name"]} {p["n"]}개 {p["pct"]}' for p in r["parts"])
    return svg(h, "\n".join(body), "피드백 반영 행동 분포", f'피드백 항목 {r["total"]}개. {desc}.')


def scale_axis(x0, x1, y_top, y_bot, lo=1, hi=5):
    out = []
    for v in range(lo, hi + 1):
        x = x0 + (x1 - x0) * (v - lo) / (hi - lo)
        out.append(f'<line x1="{x:.1f}" y1="{y_top}" x2="{x:.1f}" y2="{y_bot}" stroke="var(--grid)" stroke-width="1"/>')
        out.append(T(x, y_bot + 18, v, "t-muted", "middle"))
    return out


def fig_expert():
    e = D["expert"]
    x0, x1, y0, step = 300, W - 70, 96, 44
    rows = e["rows"]
    y_bot = y0 + step * len(rows) - 14
    out = [header("전문가 검토: 영역별 평균", "한국어 교원 4명이 피드백 사례 6개를 5점 척도로 평가 (연구 문제 2)")]
    out += scale_axis(x0, x1, y0 - 18, y_bot)
    for i, r in enumerate(rows):
        y = y0 + step * i
        x = x0 + (x1 - x0) * (r["mean"] - 1) / 4
        out.append(T(x0 - 18, y + 1, r["name"], "t-lab", "end"))
        out.append(T(x0 - 18, y + 17, f'{r["items"]}문항', "t-muted", "end"))
        out.append(f'<line x1="{x0}" y1="{y+4}" x2="{x:.1f}" y2="{y+4}" stroke="var(--s1)" stroke-width="4" stroke-linecap="round"/>')
        out.append(f'<circle cx="{x:.1f}" cy="{y+4}" r="7" fill="var(--s1)" stroke="var(--surface)" stroke-width="2"/>')
        out.append(T(x + 14, y + 9, f'{r["mean"]:.2f}', "t-val"))
    out.append(T(28, y_bot + 46, f'눈금은 척도 범위 1~5점. 출처: 학위논문 {e["source"]}', "t-muted"))
    desc = ", ".join(f'{r["name"]} {r["mean"]:.2f}' for r in rows)
    return svg(y_bot + 64, "\n".join(out), "전문가 검토 영역별 평균", desc)


def fig_efficacy():
    e = D["efficacy"]
    x0, x1, y0, step = 300, W - 70, 124, 44
    rows = e["rows"]
    y_bot = y0 + step * len(rows) - 14
    out = [header("쓰기 효능감: 활동 전후 평균", "완주 학습자 24명, 5점 척도, 단일집단 사전 사후 설계 (연구 문제 3-2)")]
    # 범례
    out.append(f'<circle cx="{x0+7}" cy="84" r="6" fill="var(--surface)" stroke="var(--s1)" stroke-width="2"/>')
    out.append(T(x0 + 20, 88.5, "활동 전", "t-lab"))
    out.append(f'<circle cx="{x0+97}" cy="84" r="7" fill="var(--s1)"/>')
    out.append(T(x0 + 110, 88.5, "활동 후", "t-lab"))
    out += scale_axis(x0, x1, y0 - 18, y_bot)
    for i, r in enumerate(rows):
        y = y0 + step * i + 4
        xa = x0 + (x1 - x0) * (r["pre"] - 1) / 4
        xb = x0 + (x1 - x0) * (r["post"] - 1) / 4
        cls = "t-val" if i == 0 else "t-lab"
        out.append(T(x0 - 18, y + 5, r["name"], cls, "end"))
        out.append(f'<line x1="{xa:.1f}" y1="{y}" x2="{xb:.1f}" y2="{y}" stroke="var(--s1)" stroke-width="2" opacity="0.55"/>')
        out.append(f'<circle cx="{xa:.1f}" cy="{y}" r="6" fill="var(--surface)" stroke="var(--s1)" stroke-width="2"/>')
        out.append(f'<circle cx="{xb:.1f}" cy="{y}" r="7" fill="var(--s1)" stroke="var(--surface)" stroke-width="2"/>')
        out.append(T(xa - 13, y + 5, f'{r["pre"]:.2f}', "t-lab", "end"))
        out.append(T(xb + 14, y + 5, f'{r["post"]:.2f}', "t-val"))
    out.append(T(28, y_bot + 46, "비교집단이 없으므로 챗봇의 효과로 단정하지 않는다. "
                 f'눈금은 척도 범위 1~5점. 출처: 학위논문 {e["source"]}', "t-muted"))
    desc = ", ".join(f'{r["name"]} 사전 {r["pre"]:.2f} 사후 {r["post"]:.2f}' for r in rows)
    return svg(y_bot + 64, "\n".join(out), "쓰기 효능감 활동 전후 평균", desc)


def box(x, y, w, h, fill="var(--plane)", stroke="var(--border)", rx=8):
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="{fill}" stroke="{stroke}"/>'


def fig_overview():
    a, e, r, f = D["agreement"], D["expert"], D["reflection"], D["efficacy"]
    out = []
    # 위: 챗봇
    out.append(box(28, 24, W - 56, 76))
    out.append(T(W / 2, 56, "쓰기 피드백 챗봇", "t-title", "middle"))
    out.append(T(W / 2, 80, "학습자 오류 말뭉치의 교정 사례를 검색해 근거로 삼고, 문장마다 핵심 오류를 두 개까지 고쳐 준다",
                 "t-sub", "middle"))
    cw, gap, y = (W - 56 - 32) / 3, 16, 148
    cards = [
        ("연구 문제 1", "교정 일치도", f'오류 {a["total"]:,}건을 참조 교정과 대조',
         a["parts"][0]["pct"], "참조 교정과 완전 일치", "표현 선택 차이를 더하면 69.17%"),
        ("연구 문제 2", "전문가 검토", "한국어 교원 4명, 피드백 사례 6개",
         f'{e["rows"][1]["mean"]:.2f}', "초급 학습자 이해 가능성 (5점)",
         f'문법적 적절성 {e["rows"][0]["mean"]:.2f}, 교육적 활용 {e["rows"][2]["mean"]:.2f}'),
        ("연구 문제 3", "학습자 쓰기 활동", f'완주 24명, 피드백 항목 {r["total"]}개',
         r["parts"][0]["pct"], "수정안대로 고친 항목",
         f'쓰기 효능감 {f["rows"][0]["pre"]:.2f} → {f["rows"][0]["post"]:.2f}'),
    ]
    for i, (rq, name, how, big, biglab, second) in enumerate(cards):
        x = 28 + i * (cw + gap)
        cx = x + cw / 2
        out.append(f'<path d="M{cx:.1f} 100 V{y-10}" stroke="var(--axis)" stroke-width="1.5" fill="none"/>')
        out.append(f'<path d="M{cx-5:.1f} {y-11} L{cx:.1f} {y-3} L{cx+5:.1f} {y-11} Z" fill="var(--axis)"/>')
        out.append(box(x, y, cw, 196, fill="var(--surface)"))
        out.append(f'<rect x="{x+18}" y="{y+18}" width="4" height="34" rx="2" fill="var(--s{i+1})"/>')
        out.append(T(x + 32, y + 31, rq, "t-muted"))
        out.append(T(x + 32, y + 50, name, "t-mid"))
        out.append(T(x + 18, y + 80, how, "t-sub"))
        out.append(T(x + 18, y + 128, big, "t-big"))
        out.append(T(x + 18, y + 150, biglab, "t-lab"))
        out.append(f'<line x1="{x+18}" y1="{y+164}" x2="{x+cw-18}" y2="{y+164}" stroke="var(--grid)"/>')
        out.append(T(x + 18, y + 183, second, "t-lab"))
    desc = ("챗봇 하나를 세 가지 자료로 검토했다. 교정 일치도 완전 일치 48.31%, "
            "전문가 검토 이해 가능성 4.25, 학습자의 수정안 반영 69.2%와 효능감 2.97에서 3.85.")
    return svg(y + 196 + 24, "\n".join(out), "연구 한 장 요약", desc)


def fig_feedback():
    fx = D["feedback_example"]
    out = [header("챗봇 피드백의 형식", "문법 용어 없이 네 단계로 제시한다. 아래는 말뭉치 문장에 대한 실제 응답이다")]
    # 학습자 문장
    out.append(T(28, 100, "학습자가 쓴 문장", "t-muted"))
    out.append(box(28, 110, 300, 54))
    out.append(T(46, 143, fx["input"], "t-mid"))
    # 화살표
    out.append('<path d="M340 137 H372" stroke="var(--axis)" stroke-width="1.5" fill="none"/>')
    out.append('<path d="M371 132 L380 137 L371 142 Z" fill="var(--axis)"/>')
    # 피드백 카드
    x, y, w = 392, 92, W - 392 - 28
    steps = [("1", "고칠 곳", [f'[{i+1}] {it["where"]}' for i, it in enumerate(fx["items"])]),
             ("2", "이렇게 써요", [f'[{i+1}] {it["fix"]}' for i, it in enumerate(fx["items"])]),
             ("3", "예시", [f'[{i+1}] {it["example"]}' for i, it in enumerate(fx["items"])]),
             ("4", "다시 써요", [fx["rewrite"]])]
    hh = sum(34 + 22 * len(s[2]) for s in steps) + 18
    out.append(box(x, y, w, hh, fill="var(--surface)"))
    cy = y + 30
    for num, name, lines in steps:
        out.append(f'<circle cx="{x+28}" cy="{cy-5}" r="11" fill="var(--s1)"/>')
        out.append(T(x + 28, cy - 0.5, num, "t-in", "middle", 'style="fill:#ffffff"'))
        out.append(T(x + 48, cy, name, "t-val"))
        for ln in lines:
            cy += 22
            out.append(T(x + 48, cy, ln, "t-lab", extra='style="fill:var(--ink)"'))
        cy += 34
    out.append(T(28, y + hh + 28, f'출처: {fx["source"]}', "t-muted"))
    return svg(y + hh + 46, "\n".join(out), "챗봇 피드백의 형식",
               f'입력 문장 {fx["input"]}에 대해 고칠 곳, 이렇게 써요, 예시, 다시 써요의 네 단계로 응답한다.')


def fig_minimal_edit():
    out = [header("최소 편집 비교", "챗봇이 인용한 범위가 참조 교정의 어절 경계와 달라도 실제로 바뀐 부분이 같으면 완전 일치로 본다")]
    rows = [("참조 교정 (말뭉치)", "", "생일", "은", "에는"), ("챗봇의 수정", "내년 제 ", "생일", "은", "에는")]
    y = 108
    for name, pre, stem, a, b in rows:
        out.append(T(28, y + 5, name, "t-lab"))
        def pair(x, same, diff, color):
            # 한 text 안에서 tspan으로 이어 써서 글자 폭 어림에 기대지 않는다
            return (f'<text x="{x}" y="{y+5}" class="t-mid" xml:space="preserve">'
                    f'<tspan style="fill:var(--muted)">{escape(same)}</tspan>'
                    f'<tspan style="fill:var(--ink)" text-decoration="underline" '
                    f'font-weight="700">{escape(diff)}</tspan></text>'
                    f'<rect x="{x-14}" y="{y-4}" width="5" height="5" rx="1" fill="{color}"/>')
        out.append(pair(214, pre + stem, a, "var(--s2)"))
        x = 420
        out.append(f'<path d="M{x-56} {y} H{x-30}" stroke="var(--axis)" stroke-width="1.5" fill="none"/>')
        out.append(f'<path d="M{x-31} {y-5} L{x-22} {y} L{x-31} {y+5} Z" fill="var(--axis)"/>')
        out.append(pair(x, pre + stem, b, "var(--s1)"))
        out.append(T(640, y + 5, f'바뀐 부분: {a} → {b}', "t-val"))
        y += 44
    out.append(f'<line x1="28" y1="{y-10}" x2="{W-28}" y2="{y-10}" stroke="var(--grid)"/>')
    out.append(T(28, y + 16, "앞뒤의 같은 부분(회색)을 떼고 남은 변경분이 같으므로 두 수정은 같은 것으로 판정한다.", "t-lab"))
    return svg(y + 38, "\n".join(out), "최소 편집 비교의 예",
               "참조 교정 생일은에서 생일에는, 챗봇 수정 내년 제 생일은에서 내년 제 생일에는. 바뀐 부분이 은에서 에는으로 같다.")


FIGS = {
    "overview.svg": fig_overview,
    "feedback-example.svg": fig_feedback,
    "result-agreement.svg": fig_agreement,
    "result-expert.svg": fig_expert,
    "result-reflection.svg": fig_reflection,
    "result-efficacy.svg": fig_efficacy,
    "minimal-edit.svg": fig_minimal_edit,
}

if __name__ == "__main__":
    for name, fn in FIGS.items():
        (HERE / name).write_text(fn(), encoding="utf-8")
        print("wrote", name)
