import { useState } from "react";
import { post, useLang, useT, Content, State } from "./lib";
import { Button, Card, LikertRow, ErrorNote } from "./ui";

export default function Survey({
  kind, content, state, onDone,
}: { kind: "pre" | "post"; content: Content; state: State; onDone: () => Promise<void> }) {
  const { lang } = useLang();
  void lang;
  const t = useT();
  const sv = content.survey;
  // 문항과 척도는 논문 3.4.3에 따라 한국어 + 매개어(영어) 병기로 항상 함께 표시
  const likertLabels = sv.likert.labels.map((l: any) => `${l.ko} · ${l.en}`);
  const items: any[] = sv.efficacy.items;
  const extras: any[] = kind === "post" ? sv.post_extra.items : [];
  const likertExtras = extras.filter((i) => i.type === "likert");
  const openExtras = extras.filter((i) => i.type === "open");

  const [answers, setAnswers] = useState<Record<string, number | string>>({});
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");

  const requiredIds = [...items.map((i) => i.id), ...likertExtras.map((i) => i.id)];
  const answeredCount = requiredIds.filter((id) => answers[id] != null).length;
  const ready = answeredCount === requiredIds.length;
  // 화면 문항 번호(1부터, 효능감 → 사후 추가 순)와 동일한 순서
  const missingNums = requiredIds
    .map((id, i) => (answers[id] == null ? i + 1 : null))
    .filter((n): n is number => n !== null);

  const submit = async () => {
    setErr("");
    setBusy(true);
    try {
      await post("/api/survey", { kind, answers });
      await onDone();
    } catch (e: any) {
      setErr(e.message);
      setBusy(false);
    }
  };

  const likertBlock = (item: any, idx: number) => (
    <div key={item.id} className="border-b border-stone-100 pb-5 last:border-0 last:pb-0">
      <p className="text-[15px] font-semibold leading-relaxed">
        <span className="mr-1.5 text-crimson-500">{idx + 1}.</span>
        {item.ko}
      </p>
      <p className="mt-0.5 text-[13px] italic leading-relaxed text-stone-500">{item.en}</p>
      <div className="mt-2.5">
        <LikertRow
          value={(answers[item.id] as number) ?? null}
          onChange={(v) => setAnswers((p) => ({ ...p, [item.id]: v }))}
          labels={likertLabels}
        />
      </div>
    </div>
  );

  return (
    <div className="space-y-4">
      <Card className="p-5">
        <h1 className="text-lg font-bold">
          {kind === "pre"
            ? t({ ko: "사전 설문", en: "Pre-survey" })
            : t({ ko: "사후 설문", en: "Post-survey" })}
        </h1>
        {kind === "post" && state.post_deadline && (
          <div className="mt-2 rounded-xl bg-amber-50 border border-amber-200 px-4 py-3 text-sm text-amber-800">
            {state.post_deadline_passed
              ? t({
                  ko: "마감 시간이 지났어요. 괜찮아요! 지금 설문을 해 주세요.",
                  en: "The deadline has passed, but that's okay! Please answer the survey now.",
                })
              : t({
                  ko: `${state.post_deadline}까지 응답해 주세요.`,
                  en: `Please respond by ${state.post_deadline}.`,
                })}
          </div>
        )}
        <p className="mt-2 text-[15px] leading-relaxed text-stone-600">{t(sv.efficacy.heading)}</p>
        <p className="mt-1 text-xs text-stone-400">
          {answeredCount} / {requiredIds.length}
        </p>
      </Card>

      <Card className="space-y-5 p-5">{items.map((item, i) => likertBlock(item, i))}</Card>

      {kind === "post" && (
        <Card className="space-y-5 p-5">
          <p className="text-[15px] leading-relaxed text-stone-600">{t(sv.post_extra.heading)}</p>
          {likertExtras.map((item, i) => likertBlock(item, items.length + i))}
          {openExtras.map((item) => (
            <div key={item.id}>
              <p className="text-[15px] font-semibold leading-relaxed">{item.ko}</p>
              <p className="mt-0.5 text-[13px] italic leading-relaxed text-stone-500">{item.en}</p>
              <textarea
                value={(answers[item.id] as string) ?? ""}
                onChange={(e) => setAnswers((p) => ({ ...p, [item.id]: e.target.value }))}
                rows={4}
                className="mt-2 w-full rounded-xl border border-stone-300 px-4 py-3 text-[15px] focus:border-crimson-500 focus:outline-none focus:ring-2 focus:ring-crimson-200"
              />
            </div>
          ))}
        </Card>
      )}

      <div className="space-y-3">
        {err && <ErrorNote msg={err} />}
        <Button full disabled={!ready || busy} onClick={submit}>
          {busy ? t({ ko: "제출 중…", en: "Submitting…" }) : t({ ko: "제출하기", en: "Submit" })}
        </Button>
        {!ready && (
          <p className="text-center text-xs text-stone-400">
            {answeredCount === 0
              ? t({ ko: "모든 문항에 답해 주세요.", en: "Please answer all questions." })
              : t({
                  ko: `아직 답하지 않은 문항: ${missingNums.join(", ")}번`,
                  en: `Not answered yet: No. ${missingNums.join(", ")}`,
                })}
          </p>
        )}
      </div>
    </div>
  );
}
