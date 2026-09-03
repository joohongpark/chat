import { useEffect, useState } from "react";
import { api, post, getToken, setToken, useLang, useT, State, Content, ApiError } from "./lib";
import { Button, Card, Spinner, ErrorNote } from "./ui";
import Consent from "./Consent";
import Background from "./Background";
import Survey from "./Survey";
import Home from "./Home";
import Session from "./Session";

type Phase = "loading" | "entry" | "consent" | "closed" | "app";

/** 입력 중 자동 대시: 한국 휴대폰(01x)은 3-4-4, 그 외(외국 번호 등)는 숫자만. */
function formatPhone(raw: string): string {
  const d = raw.replace(/\D/g, "");
  if (!d.startsWith("01")) return d.slice(0, 15);
  const k = d.slice(0, 11);
  if (k.length <= 3) return k;
  if (k.length <= 7) return `${k.slice(0, 3)}-${k.slice(3)}`;
  return `${k.slice(0, 3)}-${k.slice(3, 7)}-${k.slice(7)}`;
}

export default function Participant({ content }: { content: Content }) {
  const { lang, setLang } = useLang();
  const t = useT();
  const [phase, setPhase] = useState<Phase>("loading");
  const [state, setState] = useState<State | null>(null);
  const [phone, setPhone] = useState("");
  const [pendingPhone, setPendingPhone] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [sessionId, setSessionId] = useState<string | null>(null);

  useEffect(() => {
    if (!getToken()) {
      setPhase("entry");
      return;
    }
    api("/api/me")
      .then((r) => {
        setState(r.state);
        setPhase("app");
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
      } else if (r.status === "new") {
        setPendingPhone(phone);
        setPhase("consent");
      } else {
        setPhase("closed");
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
            ko: "AI 챗봇과 함께 한국어 쓰기를 연습하는 연구입니다. 전화번호를 입력하고 시작해 주세요.",
            en: "This is a study where you practice Korean writing with an AI chatbot. Enter your phone number to begin.",
          })}
        </p>
        <form
          className="mt-5 space-y-3"
          onSubmit={(e) => {
            e.preventDefault();
            if (!busy && phone.trim()) submitPhone();
          }}
        >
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
              : t({ ko: "시작하기", en: "Start" })}
          </Button>
        </form>
        <p className="mt-4 text-xs leading-relaxed text-stone-400">
          {t({
            ko: "처음 오셨으면 연구 안내를 먼저 보여 드려요. 전에 참여했으면 하던 곳에서 이어서 해요.",
            en: "If you are new, we will show you the study information first. If you have participated before, you will continue where you left off.",
          })}
        </p>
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
            ko: "지금은 새로운 참여를 받지 않습니다. 관심을 가져 주셔서 감사합니다!",
            en: "We are not accepting new participants at the moment. Thank you for your interest!",
          })}
        </p>
      </Card>
    );
  } else if (phase === "consent") {
    body = <Consent content={content} phone={pendingPhone} onRegistered={onRegistered} onBack={reset} />;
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
    } else if (state.step === "ineligible") {
      body = (
        <Card className="p-8 text-center">
          <div className="text-3xl">🙏</div>
          <h2 className="mt-3 text-lg font-bold">
            {t({ ko: "참여해 주셔서 감사합니다", en: "Thank you for your interest" })}
          </h2>
          <p className="mt-2 text-[15px] leading-relaxed text-stone-600">
            {t({
              ko: "이 연구는 한국어를 배우는 외국인 학생을 위한 연구예요. 한국어가 모국어인 분은 참여할 수 없어요. 관심을 가져 주셔서 감사합니다!",
              en: "This study is for international students learning Korean. Native Korean speakers cannot participate. Thank you for your interest!",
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

  return (
    <div className="min-h-screen">
      {header}
      <main className="mx-auto max-w-xl px-4 py-6 pb-16">{body}</main>
    </div>
  );
}
