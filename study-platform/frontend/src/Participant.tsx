import { useEffect, useState } from "react";
import { api, post, getToken, setToken, useLang, useT, State, Content, ApiError, formatPhone } from "./lib";
import { Button, Card, Spinner, ErrorNote, Modal } from "./ui";
import Consent from "./Consent";
import Background from "./Background";
import Survey from "./Survey";
import Home from "./Home";
import Session from "./Session";

type Phase = "loading" | "entry" | "consent" | "closed" | "app";

export default function Participant({ content }: { content: Content }) {
  const { lang, setLang } = useLang();
  const t = useT();
  const [phase, setPhase] = useState<Phase>("loading");
  const [state, setState] = useState<State | null>(null);
  const [phone, setPhone] = useState("");
  const [entryMode, setEntryMode] = useState<"choice" | "returning">("choice");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [sessionId, setSessionId] = useState<string | null>(null);
  // 마감 안내: 아직 끝나지 않은 참여자가 들어올 때 한 번(탭 세션당) 보여 준다
  const [deadlineNotice, setDeadlineNotice] = useState(false);
  const maybeDeadlineNotice = (st: State) => {
    let seen = false;
    try { seen = sessionStorage.getItem("sp_deadline_seen") === "1"; } catch {}
    if (st.step !== "done" && st.step !== "closed" && !seen) setDeadlineNotice(true);
  };
  const dismissDeadlineNotice = () => {
    try { sessionStorage.setItem("sp_deadline_seen", "1"); } catch {}
    setDeadlineNotice(false);
  };

  useEffect(() => {
    if (!getToken()) {
      setPhase("entry");
      return;
    }
    api("/api/me")
      .then((r) => {
        setState(r.state);
        setPhase("app");
        maybeDeadlineNotice(r.state);
      })
      .catch(() => {
        setToken(null);
        setPhase("entry");
      });
  }, []);

  const submitPhone = async () => {
    setErr("");
    setBusy(true);
    try {
      const r = await post("/api/entry", { phone });
      if (r.status === "existing") {
        setToken(r.token);
        setState(r.state);
        setPhase("app");
        maybeDeadlineNotice(r.state);
      } else {
        setErr(t({
          ko: "등록되지 않은 번호예요. 번호를 다시 확인해 주세요.",
          en: "This number is not registered. Please check your number and try again.",
        }));
      }
    } catch (e: any) {
      setErr(e.message);
    } finally {
      setBusy(false);
    }
  };

  const onRegistered = (token: string, st: State) => {
    setToken(token);
    setState(st);
    setPhase("app");
  };

  const refresh = async () => {
    const r = await api("/api/me");
    setState(r.state);
  };

  const reset = () => {
    setToken(null);
    setState(null);
    setSessionId(null);
    setPhone("");
    setErr("");
    setEntryMode("choice");
    setPhase("entry");
  };

  const langToggle = (
    <button
      onClick={() => setLang(lang === "ko" ? "en" : "ko")}
      className="rounded-full border border-stone-300 bg-white px-3 py-1 text-xs font-semibold text-stone-600 hover:bg-stone-100"
    >
      {lang === "ko" ? "English" : "한국어"}
    </button>
  );

  const header = (
    <header className="sticky top-0 z-10 border-b border-stone-200 bg-white/80 backdrop-blur">
      <div className="mx-auto flex max-w-xl items-center justify-between px-4 py-3">
        <div className="flex items-center gap-2">
          <span className="text-lg">✍️</span>
          <span className="text-sm font-bold text-stone-800">
            {t({ ko: "한국어 쓰기 연습", en: "Korean Writing Practice" })}
          </span>
        </div>
        <div className="flex items-center gap-2">
          {state && phase === "app" && (
            <span className="hidden text-xs text-stone-400 sm:inline">
              {t({ ko: `…${state.phone_tail} 번호로 참여 중`, en: `Signed in as …${state.phone_tail}` })}
            </span>
          )}
          {state && phase === "app" && (
            <button
              onClick={() => {
                if (
                  window.confirm(
                    "로그아웃할까요? 전화번호를 입력하면 다시 이어서 할 수 있어요.\n\nLog out? You can continue later by entering your phone number."
                  )
                )
                  reset();
              }}
              className="rounded-full border border-stone-300 bg-white px-3 py-1 text-xs font-semibold text-stone-600 hover:bg-stone-100"
            >
              {t({ ko: "로그아웃", en: "Log out" })}
            </button>
          )}
          {langToggle}
        </div>
      </div>
    </header>
  );

  let body;
  if (phase === "loading") {
    body = <Spinner />;
  } else if (phase === "entry") {
    body = (
      <Card className="p-6">
        <h1 className="text-xl font-bold">
          {t({ ko: "안녕하세요! 👋", en: "Welcome! 👋" })}
        </h1>
        <p className="mt-2 text-[15px] leading-relaxed text-stone-600">
          {t({
            ko: "AI 챗봇과 함께 한국어 쓰기를 연습하는 연구입니다.",
            en: "This is a study where you practice Korean writing with an AI chatbot.",
          })}
        </p>
        {entryMode === "choice" ? (
          <div className="mt-5 space-y-3">
            <Button
              full
              onClick={() => {
                if (content.recruitment_open === false) setPhase("closed");
                else setPhase("consent");
              }}
            >
              {t({ ko: "처음 참여해요", en: "I'm new here" })}
            </Button>
            <Button
              full
              variant="secondary"
              onClick={() => {
                setErr("");
                setEntryMode("returning");
              }}
            >
              {t({ ko: "이미 참여하고 있어요", en: "I'm already participating" })}
            </Button>
            <p className="text-xs leading-relaxed text-stone-400">
              {t({
                ko: "처음이시면 연구 안내를 먼저 보여 드리고, 동의하신 뒤에 전화번호를 입력해요.",
                en: "If you are new, we will show you the study information first; you enter your phone number after giving consent.",
              })}
            </p>
          </div>
        ) : (
          <>
            <form
              className="mt-5 space-y-3"
              onSubmit={(e) => {
                e.preventDefault();
                if (!busy && phone.trim()) submitPhone();
              }}
            >
              <p className="text-sm text-stone-500">
                {t({
                  ko: "참여를 시작할 때 입력한 전화번호로 이어서 해요.",
                  en: "Continue with the phone number you registered with.",
                })}
              </p>
              <input
                type="tel"
                inputMode="tel"
                value={phone}
                onChange={(e) => setPhone(formatPhone(e.target.value))}
                placeholder="010-1234-5678"
                className="w-full rounded-xl border border-stone-300 px-4 py-3 text-lg tracking-wide focus:border-crimson-500 focus:outline-none focus:ring-2 focus:ring-crimson-200"
              />
              {err && <ErrorNote msg={err} />}
              <Button full disabled={busy || !phone.trim()} type="submit">
                {busy
                  ? t({ ko: "확인 중…", en: "Checking…" })
                  : t({ ko: "이어서 하기", en: "Continue" })}
              </Button>
            </form>
            <div className="mt-3">
              <Button
                full
                variant="secondary"
                type="button"
                onClick={() => {
                  setErr("");
                  setPhone("");
                  setEntryMode("choice");
                }}
              >
                {t({ ko: "← 뒤로", en: "← Back" })}
              </Button>
            </div>
          </>
        )}
      </Card>
    );
  } else if (phase === "closed") {
    body = (
      <Card className="p-8 text-center">
        <div className="text-3xl">🙏</div>
        <h2 className="mt-3 text-lg font-bold">
          {t({ ko: "모집이 끝났어요", en: "Recruitment has ended" })}
        </h2>
        <p className="mt-2 text-[15px] text-stone-600">
          {t({
            ko: "신규 참여 모집은 마감되었습니다. 이미 등록한 참여자는 '이미 참여하고 있어요'로 들어가 계속 활동할 수 있어요. 관심을 가져 주셔서 감사합니다!",
            en: "We are no longer accepting new participants. If you have already registered, you can continue through 'I'm already participating'. Thank you for your interest!",
          })}
        </p>
      </Card>
    );
  } else if (phase === "consent") {
    body = <Consent content={content} onRegistered={onRegistered} onBack={reset} />;
  } else if (state) {
    if (sessionId) {
      body = (
        <Session
          sessionId={sessionId}
          content={content}
          state={state}
          onExit={async () => {
            setSessionId(null);
            await refresh();
          }}
        />
      );
    } else if (state.step === "background") {
      body = <Background content={content} onDone={refresh} />;
    } else if (state.step === "closed") {
      body = (
        <Card className="p-8 text-center">
          <div className="text-3xl">🙏</div>
          <h2 className="mt-3 text-lg font-bold">
            {t({ ko: "연구 참여가 마무리되었어요", en: "Your participation has ended" })}
          </h2>
          <p className="mt-2 text-[15px] leading-relaxed text-stone-600">
            {t({
              ko: "연구 일정상 참여는 11월 7일(토)까지만 진행돼요. 쓰기 활동 사이에는 2일 간격이 필요해서 남은 활동을 그 전까지 모두 마칠 수 없어, 참여가 여기서 마무리됩니다. 지금까지 참여해 주셔서 진심으로 감사합니다.",
              en: "Because of the research schedule, the study runs only until Saturday, November 7. Writing sessions must be at least two days apart, so the remaining sessions cannot be completed by then, and your participation ends here. Thank you so much for taking part.",
            })}
          </p>
          <p className="mt-2 text-xs leading-relaxed text-stone-400">
            {lang === "ko"
              ? "Because of the research schedule, the study runs only until Saturday, November 7. Writing sessions must be at least two days apart, so the remaining sessions cannot be completed by then, and your participation ends here. Thank you so much for taking part."
              : "연구 일정상 참여는 11월 7일(토)까지만 진행돼요. 쓰기 활동 사이에는 2일 간격이 필요해서 남은 활동을 그 전까지 모두 마칠 수 없어, 참여가 여기서 마무리됩니다. 지금까지 참여해 주셔서 진심으로 감사합니다."}
          </p>
        </Card>
      );
    } else if (state.step === "ineligible") {
      body = (
        <Card className="p-8 text-center">
          <div className="text-3xl">🙏</div>
          <h2 className="mt-3 text-lg font-bold">
            {t({ ko: "참여해 주셔서 감사합니다", en: "Thank you for your interest" })}
          </h2>
          <p className="mt-2 text-[15px] leading-relaxed text-stone-600">
            {t({
              ko: "이 연구는 한국어를 배우는 초급(TOPIK 1~2급 정도) 외국인 학생을 위한 연구예요. 한국어가 모국어이거나 중급 이상인 분은 참여할 수 없어요. 관심을 가져 주셔서 감사합니다! 혹시 실수로 잘못 선택하셨다면, 아래 연락처로 알려 주세요.",
              en: "This study is for international students at a beginner level of Korean (around TOPIK 1–2). Native Korean speakers and learners at intermediate level or above cannot participate. Thank you for your interest! If you selected this by mistake, please contact us using the contact information below.",
            })}
          </p>
        </Card>
      );
    } else if (state.step === "pre_survey") {
      body = <Survey kind="pre" content={content} state={state} onDone={refresh} />;
    } else if (state.step === "post_survey") {
      body = <Survey kind="post" content={content} state={state} onDone={refresh} />;
    } else {
      body = (
        <Home
          state={state}
          onStartSession={async () => {
            try {
              const r = await post("/api/session/start", {});
              setSessionId(r.id);
            } catch (e: any) {
              if (e instanceof ApiError && e.status === 409) await refresh();
              else throw e;
            }
          }}
          onReset={reset}
        />
      );
    }
  }

  const deadlineModal = deadlineNotice && phase === "app" && (
    <Modal onClose={dismissDeadlineNotice}>
      <p className="text-lg font-bold">
        {t({ ko: "11월 7일(토) 자정까지 모두 마무리해 주세요 ⏰", en: "Please finish everything by Sat, Nov 7 (midnight) ⏰" })}
      </p>
      <p className="mt-2 text-[15px] leading-relaxed text-stone-600">
        {lang === "ko"
          ? "연구 일정 때문에 참여는 11월 7일(토) 밤 12시에 마감돼요. 남은 쓰기 활동과 사후 설문을 그 전까지 모두 마무리해 주세요. 마감 뒤에 완료한 활동은 보상을 드리기 어려워요. 끝까지 함께해 주셔서 감사합니다 🙏"
          : "Because of the research schedule, the study closes at midnight on Saturday, November 7. Please complete your remaining writing session(s) and the post-survey before then. Activities completed after the deadline may not be eligible for the reward. Thank you for staying with us 🙏"}
        <span className="mt-1 block text-xs opacity-70">
          {lang === "ko"
            ? "Because of the research schedule, the study closes at midnight on Saturday, November 7. Please complete your remaining writing session(s) and the post-survey before then. Activities completed after the deadline may not be eligible for the reward. Thank you for staying with us 🙏"
            : "연구 일정 때문에 참여는 11월 7일(토) 밤 12시에 마감돼요. 남은 쓰기 활동과 사후 설문을 그 전까지 모두 마무리해 주세요. 마감 뒤에 완료한 활동은 보상을 드리기 어려워요. 끝까지 함께해 주셔서 감사합니다 🙏"}
        </span>
      </p>
      <div className="mt-4">
        <Button onClick={dismissDeadlineNotice}>{t({ ko: "네, 알겠어요", en: "OK, got it" })}</Button>
      </div>
    </Modal>
  );

  return (
    <div className="min-h-screen">
      {header}
      {deadlineModal}
      <main className="mx-auto max-w-xl px-4 py-6">{body}</main>
      <footer className="mx-auto max-w-xl px-4 pb-10 pt-2">
        <div className="space-y-0.5 border-t border-stone-200 pt-4 text-[11px] leading-relaxed text-stone-400">
          {content.consent.header.map((h: any, i: number) => (
            <p key={i}>{t(h)}</p>
          ))}
        </div>
      </footer>
    </div>
  );
}
