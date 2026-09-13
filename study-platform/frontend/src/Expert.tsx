import { useEffect, useMemo, useState } from "react";
import { api, post } from "./lib";
import { Button, Card, ChoiceRow, Spinner, ErrorNote } from "./ui";

/** 전문가 검토 설문 (한국어 전용, 익명).
 * 단계: 접속 코드 → 안내+동의 → 배경 → 안내 원칙 → 사례 1~6 → 서술형+부록 → 완료.
 * 응답은 localStorage에 자동 저장되어 새로고침해도 유지된다. */

const DRAFT_KEY = "expert_draft";
const STEP_KEY = "expert_step";

export default function Expert() {
  const [content, setContent] = useState<any>(null);
  const [needCode, setNeedCode] = useState(false);
  const [code, setCode] = useState(() => localStorage.getItem("expert_code") ?? "");
  const [verified, setVerified] = useState(false);
  const [step, setStep] = useState(() => Number(localStorage.getItem(STEP_KEY) ?? 0));
  const [answers, setAnswers] = useState<Record<string, any>>(() => {
    try { return JSON.parse(localStorage.getItem(DRAFT_KEY) ?? "{}"); } catch { return {}; }
  });
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);
  const [screenedOut, setScreenedOut] = useState(false);
  const [declined, setDeclined] = useState(false);

  useEffect(() => {
    api("/api/expert/content").then((r) => {
      setContent(r.content);
      setNeedCode(r.need_code);
      if (!r.need_code) setVerified(true);
      else if (localStorage.getItem("expert_code")) {
        post("/api/expert/verify", { code: localStorage.getItem("expert_code") })
          .then(() => setVerified(true))
          .catch(() => localStorage.removeItem("expert_code"));
      }
    }).catch((e) => setErr(e.message));
  }, []);

  useEffect(() => {
    localStorage.setItem(DRAFT_KEY, JSON.stringify(answers));
  }, [answers]);
  useEffect(() => {
    localStorage.setItem(STEP_KEY, String(step));
    window.scrollTo(0, 0);
  }, [step]);

  const set = (k: string, v: any) => setAnswers((p) => ({ ...p, [k]: v }));

  // 단계 정의: 0 안내+동의, 1 배경, 2 원칙, 3~8 사례 1~6, 9 서술형+부록
  const TOTAL_STEPS = 10;

  const caseIds = useMemo(() => {
    if (!content) return [];
    return [...content.ga_items.map((i: any) => i.id), ...content.uc_items.map((i: any) => i.id)];
  }, [content]);

  const caseComplete = (no: number) =>
    caseIds.every((id) => answers[`c${no}_${id}`] != null);

  if (err && !content) return <div className="mx-auto max-w-2xl p-6"><ErrorNote msg={err} /></div>;
  if (!content) return <Spinner />;

  const verifyCode = async () => {
    setErr("");
    setBusy(true);
    try {
      await post("/api/expert/verify", { code });
      localStorage.setItem("expert_code", code);
      setVerified(true);
    } catch (e: any) {
      setErr(e.message);
    } finally {
      setBusy(false);
    }
  };

  const submit = async () => {
    setErr("");
    setBusy(true);
    try {
      await post("/api/expert/submit", { code: localStorage.getItem("expert_code") ?? "", answers: { ...answers, consent: true } });
      localStorage.removeItem(DRAFT_KEY);
      localStorage.removeItem(STEP_KEY);
      setDone(true);
    } catch (e: any) {
      setErr(e.message);
    } finally {
      setBusy(false);
    }
  };

  const likert = (key: string) => (
    <div className="mt-2 grid grid-cols-5 gap-1">
      {content.likert_labels.map((label: string, i: number) => {
        const value = 5 - i; // 매우 그렇다=5 … 전혀 그렇지 않다=1
        const selected = answers[key] === value;
        return (
          <button key={i} type="button" onClick={() => set(key, value)}
            className={
              "rounded-lg border px-1 py-2 text-[12px] leading-tight font-medium transition " +
              (selected
                ? "border-crimson-600 bg-crimson-600 text-white"
                : "border-stone-200 bg-white text-stone-600 hover:border-crimson-300")
            }>
            {label}
          </button>
        );
      })}
    </div>
  );

  const ratingBlock = (title: string, items: any[], prefix: string) => (
    <Card className="p-5">
      <h3 className="font-bold">{title}</h3>
      <div className="mt-3 space-y-5">
        {items.map((it: any, idx: number) => {
          const key = prefix ? `${prefix}_${it.id}` : it.id;
          return (
            <div key={it.id} className="border-b border-stone-100 pb-4 last:border-0 last:pb-0">
              <p className="text-[15px] leading-relaxed">
                <span className="mr-1 font-semibold text-crimson-500">{idx + 1}.</span>
                {it.text}
              </p>
              {likert(key)}
            </div>
          );
        })}
      </div>
    </Card>
  );

  const nav = (canNext: boolean, onNext?: () => void) => (
    <div className="flex items-center justify-between">
      <Button variant="secondary" onClick={() => setStep(step - 1)} disabled={step === 0}>← 이전</Button>
      <span className="text-xs text-stone-400">{step + 1} / {TOTAL_STEPS}</span>
      <Button disabled={!canNext} onClick={onNext ?? (() => setStep(step + 1))}>다음 →</Button>
    </div>
  );

  // ---------- 종료 화면들 ----------
  const endCard = (emoji: string, title: string, body: string) => (
    <div className="mx-auto max-w-2xl px-4 py-16">
      <Card className="p-8 text-center">
        <div className="text-3xl">{emoji}</div>
        <h2 className="mt-3 text-lg font-bold">{title}</h2>
        <p className="mt-2 text-[15px] leading-relaxed text-stone-600">{body}</p>
      </Card>
    </div>
  );

  if (done) return endCard("🙏", "설문이 제출되었습니다",
    "소중한 시간을 내어 검토해 주셔서 진심으로 감사드립니다. 사례 지급을 위해 연구자 번호 000-0000-0000로 \"설문을 완료했습니다\"라고 문자를 보내 주세요. 확인 후 그 번호로 올리브영 모바일 상품권 1만 원을 보내드립니다. (번호는 발송 후 즉시 폐기하며, 설문 응답과 연결되지 않습니다.)");
  if (declined) return endCard("🙏", "설문이 종료되었습니다",
    "동의하지 않으셔서 설문을 종료합니다. 시간을 내어 주셔서 감사합니다.");
  if (screenedOut) return endCard("🙏", "참여해 주셔서 감사합니다",
    "본 설문은 한국어 쓰기 수업 지도 경험이 있는 선생님을 대상으로 합니다. 관심을 가져 주셔서 감사합니다.");

  // ---------- 접속 코드 ----------
  if (needCode && !verified) {
    return (
      <div className="mx-auto max-w-md px-4 py-16">
        <Card className="p-6">
          <h1 className="text-lg font-bold">{content.intro.title}</h1>
          <p className="mt-2 text-sm text-stone-500">
            안내받으신 접속 코드를 입력해 주세요.
          </p>
          <form className="mt-4 space-y-3" onSubmit={(e) => { e.preventDefault(); if (code.trim()) verifyCode(); }}>
            <input value={code} onChange={(e) => setCode(e.target.value)}
              className="w-full rounded-xl border border-stone-300 px-4 py-3 focus:border-crimson-500 focus:outline-none focus:ring-2 focus:ring-crimson-200"
              placeholder="접속 코드" />
            {err && <ErrorNote msg={err} />}
            <Button full type="submit" disabled={busy || !code.trim()}>시작하기</Button>
          </form>
        </Card>
      </div>
    );
  }

  // ---------- 본 설문 ----------
  let body;

  if (step === 0) {
    body = (
      <>
        <Card className="p-6">
          <h1 className="text-xl font-bold leading-snug">{content.intro.title}</h1>
          <p className="mt-1 text-sm text-stone-400">소요 시간: {content.intro.duration}</p>
          <div className="mt-4 space-y-3">
            {content.intro.paragraphs.map((t: string, i: number) => (
              <p key={i} className="text-[15px] leading-relaxed text-stone-700">{t}</p>
            ))}
          </div>
          <p className="mt-5 font-semibold">{content.intro.consent_text}</p>
          <div className="mt-2 grid grid-cols-2 gap-2">
            <ChoiceRow selected={answers["consent_choice"] === "yes"} onSelect={() => set("consent_choice", "yes")}>
              동의합니다
            </ChoiceRow>
            <ChoiceRow selected={answers["consent_choice"] === "no"} onSelect={() => set("consent_choice", "no")}>
              동의하지 않습니다
            </ChoiceRow>
          </div>
        </Card>
        {nav(answers["consent_choice"] != null, () => {
          if (answers["consent_choice"] === "no") setDeclined(true);
          else setStep(1);
        })}
      </>
    );
  } else if (step === 1) {
    const bg = content.background;
    const requiredBg = bg.filter((q: any) => !q.optional && q.id !== "writing_period" && q.id !== "ai_tools");
    const periodNeeded = answers["writing_exp"] === "있음";
    const ready = requiredBg.every((q: any) => (answers[q.id] ?? "").toString().trim() !== "") &&
      (!periodNeeded || (answers["writing_period"] ?? "").trim() !== "");
    body = (
      <>
        <Card className="p-6">
          <h2 className="text-lg font-bold">배경 문항</h2>
          <div className="mt-4 space-y-6">
            {bg.map((q: any) => {
              if (q.id === "writing_period" && answers["writing_exp"] !== "있음") return null;
              if (q.id === "ai_tools" && answers["ai_exp"] !== "예") return null;
              return (
                <div key={q.id}>
                  <p className="font-semibold text-[15px]">{q.text}</p>
                  {q.type === "choice" || q.type === "multi" ? (
                    <div className="mt-2 flex flex-wrap gap-2">
                      {q.options.map((o: string) => {
                        const multi = q.type === "multi";
                        const cur: string[] = multi && Array.isArray(answers[q.id]) ? answers[q.id] : [];
                        const isSel = multi ? cur.includes(o) : answers[q.id] === o;
                        return (
                          <button key={o} type="button"
                            onClick={() =>
                              multi
                                ? set(q.id, isSel ? cur.filter((x) => x !== o) : [...cur, o])
                                : set(q.id, o)
                            }
                            className={
                              "rounded-xl border px-4 py-2.5 text-[15px] transition " +
                              (isSel
                                ? "border-crimson-500 bg-crimson-50 font-semibold text-crimson-900"
                                : "border-stone-200 bg-white hover:bg-stone-50")
                            }>
                            {o}
                          </button>
                        );
                      })}
                    </div>
                  ) : (
                    <input value={answers[q.id] ?? ""} onChange={(e) => set(q.id, e.target.value)}
                      placeholder={q.placeholder ?? ""}
                      className="mt-2 w-full rounded-xl border border-stone-300 px-4 py-3 text-[15px] focus:border-crimson-500 focus:outline-none focus:ring-2 focus:ring-crimson-200" />
                  )}
                </div>
              );
            })}
          </div>
        </Card>
        {nav(ready, () => {
          if (answers["writing_exp"] === "없음") setScreenedOut(true);
          else setStep(2);
        })}
      </>
    );
  } else if (step === 2) {
    body = (
      <>
        <Card className="p-6">
          <p className="text-[15px] leading-relaxed text-stone-700">{content.case_intro}</p>
          <div className="mt-4 rounded-xl bg-amber-50 border border-amber-200 p-4">
            <p className="text-[15px] font-semibold text-amber-900">{content.principles.header}</p>
            <ul className="mt-2 space-y-1.5">
              {content.principles.bullets.map((b: string, i: number) => (
                <li key={i} className="text-[15px] leading-relaxed text-amber-800">{b}</li>
              ))}
            </ul>
          </div>
          <p className="mt-4 text-sm text-stone-500">
            다음 화면부터 사례 6개를 하나씩 검토하시게 됩니다. 응답이 중간에 저장되지 않을 수
            있으니, 가급적 한 번에 완료해 주시기를 부탁드립니다.
          </p>
        </Card>
        {nav(true)}
      </>
    );
  } else if (step >= 3 && step <= 8) {
    const no = step - 2;
    const c = content.cases[no - 1];
    const isLast = no === 6;
    body = (
      <>
        <Card className="p-5">
          <h2 className="text-lg font-bold">사례 {no} / 6</h2>
          <p className="mt-2 text-[14px] leading-relaxed text-stone-600">{c.desc}</p>
          <div className="mt-3 space-y-3">
            {c.images.map((src: string, i: number) => (
              <img key={i} src={src} alt={`사례 ${no} 챗봇 대화 ${i + 1}`}
                className="w-full rounded-xl border border-stone-200" />
            ))}
          </div>
        </Card>
        {ratingBlock("문법적 적절성", content.ga_items, `c${no}`)}
        <Card className="p-5">
          <p className="text-[15px] leading-relaxed">{content.ga_open.text}</p>
          <textarea value={answers[`c${no}_ga_open`] ?? ""}
            onChange={(e) => set(`c${no}_ga_open`, e.target.value)} rows={3}
            className="mt-2 w-full rounded-xl border border-stone-300 px-4 py-3 text-[15px] focus:border-crimson-500 focus:outline-none focus:ring-2 focus:ring-crimson-200" />
        </Card>
        {ratingBlock("초급 학습자 이해 가능성", content.uc_items, `c${no}`)}
        {isLast && ratingBlock("교육적 활용 가능성 (6개 사례 전체에 대해)", content.ea_items, "")}
        {nav(caseComplete(no) && (!isLast || content.ea_items.every((it: any) => answers[it.id] != null)))}
      </>
    );
  } else {
    const openReady = content.open_items.every((o: any) => (answers[o.id] ?? "").trim() !== "");
    body = (
      <>
        <Card className="p-6">
          <h2 className="text-lg font-bold">서술형 문항</h2>
          <div className="mt-4 space-y-6">
            {content.open_items.map((o: any, i: number) => (
              <div key={o.id}>
                <p className="text-[15px] leading-relaxed"><span className="mr-1 font-semibold text-crimson-500">{i + 1}.</span>{o.text}</p>
                <textarea value={answers[o.id] ?? ""} onChange={(e) => set(o.id, e.target.value)} rows={4}
                  className="mt-2 w-full rounded-xl border border-stone-300 px-4 py-3 text-[15px] focus:border-crimson-500 focus:outline-none focus:ring-2 focus:ring-crimson-200" />
              </div>
            ))}
          </div>
        </Card>
        <Card className="p-6">
          <h2 className="text-lg font-bold">{content.appendix.title}</h2>
          <p className="mt-2 text-[15px] leading-relaxed text-stone-700">{content.appendix.intro}</p>
          <p className="mt-2 text-[15px] leading-relaxed text-stone-700">{content.appendix.instruction}</p>
          <ol className="mt-4 space-y-2.5">
            {content.appendix.items.map((it: any) => (
              <li key={it.no} className="text-[14px] leading-relaxed">
                <span className="font-semibold">{it.no}. {it.ko}</span>
                <span className="ml-1 italic text-stone-400">/ {it.en}</span>
              </li>
            ))}
          </ol>
          <div className="mt-5">
            <p className="font-semibold text-[15px]">{content.appendix.hard_items_label}</p>
            <input value={answers["app_hard"] ?? ""} onChange={(e) => set("app_hard", e.target.value)}
              placeholder="예: 3, 8 (없으면 비워 두세요)"
              className="mt-2 w-full rounded-xl border border-stone-300 px-4 py-3 text-[15px] focus:border-crimson-500 focus:outline-none focus:ring-2 focus:ring-crimson-200" />
            <p className="mt-4 font-semibold text-[15px]">{content.appendix.reason_label}</p>
            <textarea value={answers["app_reason"] ?? ""} onChange={(e) => set("app_reason", e.target.value)} rows={3}
              className="mt-2 w-full rounded-xl border border-stone-300 px-4 py-3 text-[15px] focus:border-crimson-500 focus:outline-none focus:ring-2 focus:ring-crimson-200" />
          </div>
        </Card>
        {err && <ErrorNote msg={err} />}
        <div className="flex items-center justify-between">
          <Button variant="secondary" onClick={() => setStep(step - 1)}>← 이전</Button>
          <span className="text-xs text-stone-400">{TOTAL_STEPS} / {TOTAL_STEPS}</span>
          <Button disabled={!openReady || busy} onClick={submit}>
            {busy ? "제출 중…" : "제출하기 ✅"}
          </Button>
        </div>
        {!openReady && (
          <p className="text-center text-xs text-stone-400">서술형 문항에 모두 답해 주세요. (부록은 선택입니다.)</p>
        )}
      </>
    );
  }

  return (
    <div className="min-h-screen">
      <header className="sticky top-0 z-10 border-b border-stone-200 bg-white/80 backdrop-blur">
        <div className="mx-auto flex max-w-2xl items-center justify-between px-4 py-3">
          <span className="text-sm font-bold text-stone-800">🖋️ 전문가 검토 설문</span>
          <div className="h-1.5 w-32 overflow-hidden rounded-full bg-stone-200">
            <div className="h-full rounded-full bg-crimson-500 transition-all"
              style={{ width: `${((step + 1) / TOTAL_STEPS) * 100}%` }} />
          </div>
        </div>
      </header>
      <main className="mx-auto max-w-2xl space-y-4 px-4 py-6 pb-16">{body}</main>
    </div>
  );
}
