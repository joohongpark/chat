import { useState } from "react";
import { post, useT, Content } from "./lib";
import { Button, Card, ChoiceRow, ErrorNote } from "./ui";

export default function Background({
  content, onDone,
}: { content: Content; onDone: () => Promise<void> }) {
  const t = useT();
  const bg = content.survey.background;
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");

  const visible = (q: any) => !q.show_if || answers[q.show_if.id] === q.show_if.value;
  const ready = bg.questions.filter(visible).every((q: any) => {
    const v = (answers[q.id] ?? "").trim();
    if (v === "") return false;
    if (q.type === "choice_other" && v === "other")
      return (answers[q.id + "_other"] ?? "").trim() !== "";
    return true;
  });

  const submit = async () => {
    setErr("");
    setBusy(true);
    try {
      await post("/api/background", {
        native_korean: answers["native_korean"],
        first_language:
          answers["first_language"] === "other"
            ? (answers["first_language_other"] ?? "").trim()
            : answers["first_language"] ?? "",
        learn_period: answers["learn_period"] ?? "",
        topik:
          answers["topik"] === "none" && answers["self_level"] === "intermediate"
            ? "none_mid"
            : answers["topik"] ?? "",
      });
      await onDone();
    } catch (e: any) {
      setErr(e.message);
      setBusy(false);
    }
  };

  return (
    <Card className="p-5">
      <h1 className="text-lg font-bold">{t(bg.heading)}</h1>
      <div className="mt-4 space-y-6">
        {bg.questions.filter(visible).map((q: any) => (
          <div key={q.id}>
            <p className="font-semibold text-[15px]">{q.text.ko}</p>
            <p className="mt-0.5 text-[13px] italic text-stone-500">{q.text.en}</p>
            {q.type === "choice" ? (
              <div className="mt-2 space-y-2">
                {q.options.map((o: any) => (
                  <ChoiceRow key={o.value} selected={answers[q.id] === o.value}
                    onSelect={() => setAnswers((p) => ({ ...p, [q.id]: o.value }))}>
                    {o.ko} <span className="text-stone-400">· {o.en}</span>
                  </ChoiceRow>
                ))}
              </div>
            ) : q.type === "choice_other" ? (
              <>
                <div className="mt-2 grid grid-cols-2 gap-2">
                  {q.options.map((o: any) => (
                    <ChoiceRow key={o.value} selected={answers[q.id] === o.value}
                      onSelect={() => setAnswers((p) => ({ ...p, [q.id]: o.value }))}>
                      {o.ko} <span className="text-stone-400">· {o.en}</span>
                    </ChoiceRow>
                  ))}
                </div>
                {answers[q.id] === "other" && (
                  <input
                    value={answers[q.id + "_other"] ?? ""}
                    onChange={(e) => setAnswers((p) => ({ ...p, [q.id + "_other"]: e.target.value }))}
                    placeholder={t(q.other_placeholder)}
                    className="mt-2 w-full rounded-xl border border-stone-300 px-4 py-3 text-[15px] focus:border-crimson-500 focus:outline-none focus:ring-2 focus:ring-crimson-200"
                  />
                )}
              </>
            ) : (
              <input
                value={answers[q.id] ?? ""}
                onChange={(e) => setAnswers((p) => ({ ...p, [q.id]: e.target.value }))}
                placeholder={t(q.placeholder)}
                className="mt-2 w-full rounded-xl border border-stone-300 px-4 py-3 text-[15px] focus:border-crimson-500 focus:outline-none focus:ring-2 focus:ring-crimson-200"
              />
            )}
          </div>
        ))}
      </div>
      <div className="mt-6 space-y-3">
        {err && <ErrorNote msg={err} />}
        <Button full disabled={!ready || busy} onClick={submit}>
          {busy ? t({ ko: "저장 중…", en: "Saving…" }) : t({ ko: "다음", en: "Next" })}
        </Button>
      </div>
    </Card>
  );
}
