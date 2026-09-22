import { useState } from "react";
import { useT, State } from "./lib";
import { Button, Card, ErrorNote } from "./ui";

export default function Home({
  state, onStartSession, onReset,
}: { state: State; onStartSession: () => Promise<void>; onReset: () => void }) {
  const t = useT();
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");

  const start = async () => {
    setErr("");
    setBusy(true);
    try {
      await onStartSession();
    } catch (e: any) {
      setErr(e.message);
    } finally {
      setBusy(false);
    }
  };

  const rows: { icon: string; label: string; sub?: string; state: "done" | "now" | "todo" }[] = [];
  rows.push({
    icon: "📝",
    label: t({ ko: "사전 설문", en: "Pre-survey" }),
    state: state.pre_done ? "done" : "now",
  });
  for (let i = 1; i <= state.session_count; i++) {
    const done = i <= state.sessions_done;
    const isNext = i === state.sessions_done + 1 && !state.post_done;
    let sub: string | undefined;
    let rowState: "done" | "now" | "todo" = "todo";
    if (done) {
      rowState = "done";
      sub = state.session_dates[i - 1]?.slice(0, 10);
    } else if (isNext && (state.step === "session_ready" || state.step === "session")) {
      rowState = "now";
    } else if (isNext && state.step === "session_locked" && state.next_open_at) {
      sub = t({
        ko: `${state.next_open_at.slice(0, 10)}부터 할 수 있어요`,
        en: `Opens on ${state.next_open_at.slice(0, 10)}`,
      });
    }
    rows.push({
      icon: "✍️",
      label: t({ ko: `쓰기 활동 ${i}`, en: `Writing session ${i}` }),
      sub,
      state: rowState,
    });
  }
  rows.push({
    icon: "📮",
    label: t({ ko: "사후 설문", en: "Post-survey" }),
    state: state.post_done ? "done" : state.step === "post_survey" ? "now" : "todo",
  });

  if (state.step === "done") {
    return (
      <>
      <Card className="p-8 text-center">
        <div className="text-4xl">🎉</div>
        <h1 className="mt-3 text-xl font-bold">
          {t({ ko: "모든 활동이 끝났어요!", en: "All activities are complete!" })}
        </h1>
        <p className="mt-2 text-[15px] leading-relaxed text-stone-600">
          {t({
            ko: "참여해 주셔서 정말 감사합니다. 사례(편의점 모바일 상품권 15,000원)는 활동 완료 후 2주 안에 등록하신 전화번호로 문자로 보내 드려요.",
            en: "Thank you so much for participating. Your reward (a 15,000 KRW convenience store mobile gift card) will be sent by text message to your registered phone number within two weeks.",
          })}
        </p>
        <div className="mx-auto mt-6 max-w-xs space-y-2 text-left">
          {rows.map((r, i) => (
            <div key={i} className="flex items-center gap-2 text-sm text-stone-500">
              <span className="text-emerald-500">✓</span> {r.label}
              {r.sub && <span className="ml-auto text-xs text-stone-400">{r.sub}</span>}
            </div>
          ))}
        </div>
        <p className="mt-6 text-center">
          <button onClick={onReset} className="text-xs text-stone-400 underline hover:text-stone-600">
            {t({ ko: "처음 화면으로 돌아가기", en: "Back to the start screen" })}
          </button>
        </p>
      </Card>
      <p className="mt-4 px-1 text-[12.5px] leading-relaxed text-stone-800">
        {t({
          ko: "📢 이 연구와 관계없는 안내예요. 몽골인 한국어 학습자(TOPIK 2급~6급)를 찾는 다른 연구가 있어요. 실험을 완료하면 15,000원을 드려요. 관심이 있으면 연락해 보세요. (카카오톡: melon132 / 메일: contact@example.org)",
          en: "📢 This notice is not related to this study. Another study is looking for Mongolian learners of Korean (TOPIK level 2\u20136). You will receive 15,000 KRW for completing it. If you are interested, please contact: KakaoTalk melon132 / email: contact@example.org",
        })}
      </p>
      </>
    );
  }

  return (
    <div className="space-y-4">
      <Card className="p-5">
        <div className="flex items-center justify-between">
          <h1 className="text-lg font-bold">{t({ ko: "나의 진행 상황", en: "My progress" })}</h1>
          <span className="rounded-full bg-crimson-50 px-3 py-1 text-xs font-bold text-crimson-600">
            {state.sessions_done} / {state.session_count}
            {t({ ko: "회 완료", en: " done" })}
          </span>
        </div>
        <div className="mt-4 space-y-2.5">
          {rows.map((r, i) => (
            <div key={i} className={
              "flex items-center gap-3 rounded-xl border px-4 py-3 " +
              (r.state === "done"
                ? "border-emerald-100 bg-emerald-50/60"
                : r.state === "now"
                ? "border-crimson-200 bg-crimson-50/60"
                : "border-stone-100 bg-stone-50/60 opacity-70")
            }>
              <span className="text-lg">{r.state === "done" ? "✅" : r.icon}</span>
              <div className="flex-1">
                <p className={"text-[15px] font-semibold " + (r.state === "todo" ? "text-stone-400" : "")}>
                  {r.label}
                </p>
                {r.sub && <p className="text-xs text-stone-400">{r.sub}</p>}
              </div>
              {r.state === "now" && (
                <span className="rounded-full bg-crimson-600 px-2.5 py-0.5 text-[11px] font-bold text-white">
                  {t({ ko: "지금", en: "Now" })}
                </span>
              )}
            </div>
          ))}
        </div>
      </Card>

      {err && <ErrorNote msg={err} />}

      {(state.step === "session_ready" || state.step === "session") && (
        <Card className="p-5">
          <p className="text-sm text-stone-500">
            {t({ ko: "다음 주제", en: "Next topic" })}
          </p>
          <p className="mt-0.5 text-lg font-bold">
            {state.next_topic ? t(state.next_topic) : ""}
          </p>
          <div className="mt-4">
            <Button full disabled={busy} onClick={start}>
              {busy
                ? t({ ko: "여는 중…", en: "Opening…" })
                : state.step === "session"
                ? t({ ko: "이어서 하기", en: "Continue" })
                : t({ ko: `쓰기 활동 ${state.sessions_done + 1} 시작하기`, en: `Start writing session ${state.sessions_done + 1}` })}
            </Button>
          </div>
        </Card>
      )}

      {state.step === "session_locked" && state.next_open_at && (
        <Card className="p-5 text-center">
          <div className="text-2xl">⏳</div>
          <p className="mt-2 text-[15px] font-semibold">
            {t({
              ko: `다음 쓰기 활동은 ${state.next_open_at.slice(0, 10)}부터 할 수 있어요.`,
              en: `Your next writing session opens on ${state.next_open_at.slice(0, 10)}.`,
            })}
          </p>
          <p className="mt-1 text-sm text-stone-500">
            {t({
              ko: "조금 쉬었다가 다시 만나요! 다음 주제: ",
              en: "See you soon! Next topic: ",
            })}
            {state.next_topic ? t(state.next_topic) : ""}
          </p>
        </Card>
      )}

    </div>
  );
}
