import { useEffect, useRef, useState } from "react";
import { api, post, useLang, useT, BiText, Content, State } from "./lib";
import { Button, Card, Modal, Spinner, ErrorNote } from "./ui";

/** 화면 표시용 메시지 */
interface Item {
  who: "user" | "bot";
  kind: string;          // draft | feedback | revision
  text: string;
  sentence?: string;     // feedback일 때 대상 문장
  num?: number;          // feedback일 때 문장 번호
}

// 한국어가 없는 제출 차단(2026-10-25 영어 초고 2건): 한글이 하나도 없거나
// 로마자가 한글보다 많으면 막는다. 이름·고유명사 몇 단어는 통과한다. 백엔드도 같은 규칙으로 422.
const lacksKorean = (s: string) => {
  const ko = (s.match(/[가-힣ㄱ-ㅎㅏ-ㅣ]/g) ?? []).length;
  const latin = (s.match(/[A-Za-z]/g) ?? []).length;
  return ko === 0 || latin > ko;
};

export default function Session({
  sessionId, content, state, onExit,
}: { sessionId: string; content: Content; state: State; onExit: () => Promise<void> }) {
  const t = useT();
  const { lang } = useLang();
  // 핵심 안내문: 현재 언어 + 다른 언어를 작게 병기 (초급 이해 보장)
  const both = (b: BiText) => (
    <>
      {b[lang]}
      <span className="mt-1 block text-xs opacity-70">{lang === "ko" ? b.en : b.ko}</span>
    </>
  );
  const [data, setData] = useState<any>(null);
  const [items, setItems] = useState<Item[]>([]);
  const [stage, setStage] = useState<string>("draft");
  const [input, setInput] = useState("");
  const [thinking, setThinking] = useState(false);
  const [progress, setProgress] = useState<{ cur: number; total: number } | null>(null);
  const [err, setErr] = useState("");
  const [softWarn, setSoftWarn] = useState<null | "short" | "long">(null);
  const [revWarn, setRevWarn] = useState(false);
  const [langWarn, setLangWarn] = useState(false); // 한국어 없는 글 — [그대로 보내기] 없이 막는다   // 다시 쓴 글이 너무 짧음 — 실수 제출 방지 확인창
  const [revising, setRevising] = useState(false);
  const [revision, setRevision] = useState("");
  const [doneState, setDoneState] = useState<State | null>(null);
  const [peek, setPeek] = useState(false);
  const [celebrate, setCelebrate] = useState(false);
  const [slow, setSlow] = useState(false);       // 서버가 재시도 중(지연 안내)
  const [stuck, setStuck] = useState(false);     // 재시도가 길어짐 — 나갔다 와도 된다는 안내
  const bottomRef = useRef<HTMLDivElement>(null);
  const loopRunning = useRef(false);

  // 저장된 메시지를 표시용 목록으로 변환 (chunk는 뒤따르는 feedback의 머리글로 흡수)
  const toItems = (msgs: any[]): Item[] => {
    const out: Item[] = [];
    let lastChunk: string | null = null;
    let num = 0;
    for (const m of msgs) {
      if (m.kind === "notice") continue;
      if (m.kind === "chunk") { lastChunk = m.text; continue; }
      if (m.kind === "feedback") {
        num += 1;
        out.push({ who: "bot", kind: "feedback", text: m.text, sentence: lastChunk ?? undefined, num });
        lastChunk = null;
        continue;
      }
      out.push({ who: m.role === "user" ? "user" : "bot", kind: m.kind, text: m.text });
    }
    return out;
  };

  // 피드백 생성은 서버가 백그라운드에서 끝까지 수행한다(실패해도 계속 재시도하며,
  // 이 화면을 닫아도 멈추지 않는다). 프런트는 stage가 feedback인 동안 세션 상태를
  // 주기적으로 읽어 화면만 갱신한다. 연결 오류가 이어지면 안내와 [이어서 받기] 버튼을 띄운다.
  const pollFeedback = async () => {
    if (loopRunning.current) return;
    loopRunning.current = true;
    setThinking(true);
    setErr("");
    setSlow(false);
    setStuck(false);
    let netFails = 0;
    try {
      for (;;) {
        try {
          const d = await api(`/api/session/${sessionId}`, { timeoutMs: 15_000 });
          netFails = 0;
          setItems(toItems(d.messages));
          setProgress({ cur: d.next_chunk, total: d.chunks_total });
          const g = d.generation;
          setSlow(!!g && g.attempts > 0);
          setStuck(!!g && g.attempts >= 3);
          if (d.stage !== "feedback") {
            setStage(d.stage);
            setProgress(null);
            return;
          }
        } catch {
          netFails += 1;
          if (netFails >= 8) {  // 약 20초 이상 연결 불가 → 안내 후 멈춤(버튼으로 재개)
            setErr(t({
              ko: "연결이 불안정해요. 잠시 후 [피드백 이어서 받기]를 눌러 주세요.",
              en: "The connection is unstable. Please press [Continue feedback] in a moment.",
            }));
            return;
          }
        }
        await new Promise((res) => setTimeout(res, 2500));
      }
    } finally {
      setThinking(false);
      setSlow(false);
      setStuck(false);
      loopRunning.current = false;
    }
  };

  useEffect(() => {
    api(`/api/session/${sessionId}`).then((d) => {
      setData(d);
      setItems(toItems(d.messages));
      setStage(d.stage);
      if (d.stage === "done") setCelebrate(true);
      if (d.stage === "feedback") {
        setProgress({ cur: d.next_chunk, total: d.chunks_total });
        pollFeedback();
      }
    }).catch((e) => setErr(e.message));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sessionId]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [items, thinking, celebrate, slow, stuck]);

  if (err && !data) return <ErrorNote msg={err} />;
  if (!data) return <Spinner />;

  const topic = data.topic;
  const feedbackItems = items.filter((m) => m.kind === "feedback");

  const sendDraft = async (force = false) => {
    const text = input.trim();
    if (!text) return;
    if (lacksKorean(text)) return setLangWarn(true);
    if (!force) {
      if (text.length < data.draft_min_chars) return setSoftWarn("short");
      if (text.length > data.draft_max_chars) return setSoftWarn("long");
    }
    setSoftWarn(null);
    setErr("");
    setItems((p) => [...p, { who: "user", kind: "draft", text }]);
    setInput("");
    setThinking(true);
    try {
      const r = await post(`/api/session/${sessionId}/draft`, { text });
      setStage("feedback");
      setProgress({ cur: 0, total: r.chunks_total });
      setThinking(false);
      await pollFeedback();
    } catch (e: any) {
      setErr(e.message);
      setItems((p) => p.slice(0, -1));
      setInput(text);
      setThinking(false);
    }
  };

  const sendRevision = async (force = false) => {
    const text = revision.trim();
    if (!text) return;
    if (lacksKorean(text)) return setLangWarn(true);
    if (!force) {
      // 실수로 [내기]를 누른 경우 방지(2026-10-07 참여자가 17자 입력 중 제출됨):
      // 초고 하한 미만이거나 초고 길이의 60% 미만이면 한 번 확인한다.
      const draftLen = items.find((m) => m.kind === "draft")?.text.trim().length ?? 0;
      if (text.length < data.draft_min_chars || (draftLen > 0 && text.length < draftLen * 0.6)) {
        setRevWarn(true);
        return;
      }
    }
    setRevWarn(false);
    setErr("");
    setThinking(true);
    try {
      const r = await post(`/api/session/${sessionId}/revision`, { text });
      setDoneState(r.state ?? null);
      setItems((p) => [...p, { who: "user", kind: "revision", text }]);
      setRevising(false);
      setStage("done");
      setCelebrate(true);
    } catch (e: any) {
      setErr(e.message);
    } finally {
      setThinking(false);
    }
  };

  const feedbackBubble = (m: Item, i: number) => (
    <div key={i} className="flex justify-start">
      <div className="max-w-[85%] rounded-2xl rounded-bl-md border border-stone-200 bg-white px-4 py-3 text-[15px] leading-relaxed shadow-sm">
        {m.num != null && (
          <p className="mb-1.5 rounded-lg bg-crimson-50 px-2.5 py-1.5 text-[13px] leading-snug text-crimson-800">
            <span className="font-bold">{t({ ko: `문장 ${m.num}`, en: `Sentence ${m.num}` })}</span>
            {m.sentence && <span className="text-crimson-500"> · "{m.sentence}"</span>}
          </p>
        )}
        <span className="whitespace-pre-wrap">{m.text}</span>
      </div>
    </div>
  );

  const bubble = (m: Item, i: number) => {
    if (m.kind === "feedback") return feedbackBubble(m, i);
    const mine = m.who === "user";
    const label =
      m.kind === "draft" ? t({ ko: "내가 쓴 글", en: "My writing" })
      : m.kind === "revision" ? t({ ko: "다시 쓴 글", en: "My new writing" })
      : null;
    return (
      <div key={i} className={"flex " + (mine ? "justify-end" : "justify-start")}>
        <div className={
          "max-w-[85%] rounded-2xl px-4 py-3 text-[15px] leading-relaxed whitespace-pre-wrap " +
          (mine
            ? "bg-crimson-600 text-white rounded-br-md"
            : "bg-white border border-stone-200 shadow-sm rounded-bl-md")
        }>
          {label && (
            <p className={"mb-1 text-[11px] font-bold " + (mine ? "text-crimson-200" : "text-stone-400")}>
              {label}
            </p>
          )}
          {m.text}
        </div>
      </div>
    );
  };

  // 한국어 없는 글 안내창: 초고·다시 쓰기 화면 공용. 보내기 버튼 없음.
  const langModal = langWarn && (
    <Modal onClose={() => setLangWarn(false)}>
      <p className="text-lg font-bold">{t({ ko: "한국어로 써 주세요 🇰🇷", en: "Please write in Korean 🇰🇷" })}</p>
      <p className="mt-2 text-[15px] leading-relaxed text-stone-600">
        {both({
          ko: "이 연구는 한국어로 쓴 글만 받아요. 짧아도, 틀려도 괜찮아요. 한국어로 5~6문장을 써 주세요.",
          en: "This study only accepts writing in Korean. Short and imperfect is fine. Please write 5-6 sentences in Korean.",
        })}
      </p>
      <div className="mt-4">
        <Button onClick={() => setLangWarn(false)}>{t({ ko: "한국어로 쓸게요", en: "OK, I'll write in Korean" })}</Button>
      </div>
    </Modal>
  );

  // ---------- 다시 쓰기 화면 ('다시 써요' 장치: 피드백을 숨기고 처음부터 다시 쓴다) ----------
  if (revising && !celebrate) {
    return (
      <div className="space-y-4">
        <Card className="p-4">
          <div className="flex items-center justify-between gap-2">
            <div>
              <p className="text-xs font-bold text-crimson-500">
                {t({ ko: `쓰기 활동 ${data.session_no}`, en: `Writing session ${data.session_no}` })}
              </p>
              <p className="text-lg font-bold leading-snug">
                {t({ ko: "다시 쓰기 ✏️", en: "Rewrite ✏️" })}
              </p>
            </div>
            <button onClick={() => setRevising(false)}
              className="shrink-0 rounded-full px-3 py-1 text-xs text-stone-400 hover:bg-stone-100">
              {t({ ko: "← 뒤로", en: "← Back" })}
            </button>
          </div>
          <p className="mt-2 rounded-xl bg-amber-50 px-3.5 py-2.5 text-sm leading-relaxed text-amber-800">
            💡 {both({
              ko: "이제 글을 처음부터 다시 쓰세요. 고칠 곳을 생각하면서 쓰세요. 챗봇의 문장과 똑같이 안 써도 괜찮아요.",
              en: "Now write your text again from the start. Think about what to fix. Your sentences do not have to be the same as the chatbot's.",
            })}
          </p>
        </Card>

        {peek && (
          <Card className="max-h-72 space-y-3 overflow-y-auto p-4">
            {feedbackItems.map((m, i) => feedbackBubble(m, i))}
          </Card>
        )}

        <Card className="p-4">
          <textarea
            value={revision}
            onChange={(e) => setRevision(e.target.value)}
            rows={7}
            disabled={thinking}
            placeholder={t({ ko: "여기에 다시 써 주세요…", en: "Write your text again here…" })}
            className="w-full rounded-xl border border-stone-300 px-4 py-3 text-[15px] leading-relaxed focus:border-crimson-500 focus:outline-none focus:ring-2 focus:ring-crimson-200"
          />
          {err && <div className="mt-2"><ErrorNote msg={err} /></div>}
          <div className="mt-3 flex items-center justify-between gap-2">
            <Button small variant="secondary" onClick={() => setPeek(!peek)}>
              {peek
                ? t({ ko: "닫기", en: "Hide" })
                : t({ ko: "고칠 곳 보기 👀", en: "See feedback 👀" })}
            </Button>
            <Button small disabled={thinking || !revision.trim()} onClick={() => sendRevision()}>
              {thinking ? t({ ko: "내는 중…", en: "Sending…" }) : t({ ko: "다 썼어요! 내기 ✅", en: "Done! Submit ✅" })}
            </Button>
          </div>
        </Card>

        {revWarn && (
          <Modal onClose={() => setRevWarn(false)}>
            <p className="text-lg font-bold">{t({ ko: "아직 다 안 쓴 것 같아요 🤏", en: "It looks unfinished 🤏" })}</p>
            <p className="mt-2 text-[15px] leading-relaxed text-stone-600">
              {both({
                ko: "다시 쓴 글이 처음 글보다 많이 짧아요. 더 쓰고 싶으면 [더 쓰기]를, 이대로 내고 싶으면 [그대로 내기]를 눌러 주세요.",
                en: "Your new text is much shorter than your first one. Press [Keep writing] to continue, or [Submit anyway] to send it as it is.",
              })}
            </p>
            <div className="mt-4 grid grid-cols-2 gap-2">
              <Button variant="secondary" onClick={() => setRevWarn(false)}>
                {t({ ko: "더 쓰기", en: "Keep writing" })}
              </Button>
              <Button onClick={() => sendRevision(true)}>
                {t({ ko: "그대로 내기", en: "Submit anyway" })}
              </Button>
            </div>
          </Modal>
        )}
        {langModal}
      </div>
    );
  }

  // ---------- 기본 화면 (초고 → 문장별 피드백 → 검토) ----------
  return (
    <div className="space-y-4">
      {/* 주제 카드 */}
      <Card className="p-4">
        <div className="flex items-center justify-between gap-2">
          <div>
            <p className="text-xs font-bold text-crimson-500">
              {t({ ko: `쓰기 활동 ${data.session_no}`, en: `Writing session ${data.session_no}` })}
              {" · "}
              {t({ ko: "오늘의 주제", en: "Today's topic" })}
            </p>
            <p className="text-lg font-bold leading-snug">{t(topic.title)}</p>
          </div>
          <button onClick={onExit} className="shrink-0 rounded-full px-3 py-1 text-xs text-stone-400 hover:bg-stone-100">
            {t({ ko: "← 나가기", en: "← Back" })}
          </button>
        </div>
        {stage === "draft" && (
          <p className="mt-2 rounded-xl bg-amber-50 px-3.5 py-2.5 text-sm leading-relaxed text-amber-800">
            💡 {both(topic.guide)}
          </p>
        )}
      </Card>

      {/* 대화 */}
      <div className="space-y-3">
        {stage === "draft" && items.length === 0 && (
          <div className="flex justify-start">
            <div className="max-w-[85%] rounded-2xl rounded-bl-md border border-stone-200 bg-white px-4 py-3 text-[15px] leading-relaxed shadow-sm">
              🤖{" "}
              {t({
                ko: `안녕하세요! 오늘은 "${topic.title.ko}"에 대해 써 봐요. 5~6문장을 쓰고, 아래의 [글 보내기]를 눌러 주세요.`,
                en: `Hello! Today, let's write about "${topic.title.en}". Write 5-6 sentences and press [Send my writing] below.`,
              })}
            </div>
          </div>
        )}
        {items.map(bubble)}
        {thinking && (
          <div className="flex justify-start">
            <div className="rounded-2xl rounded-bl-md border border-stone-200 bg-white px-4 py-3 shadow-sm">
              <span className="inline-flex items-center gap-2">
                <span className="inline-flex gap-1">
                  <span className="h-2 w-2 animate-bounce rounded-full bg-stone-300" style={{ animationDelay: "0ms" }} />
                  <span className="h-2 w-2 animate-bounce rounded-full bg-stone-300" style={{ animationDelay: "120ms" }} />
                  <span className="h-2 w-2 animate-bounce rounded-full bg-stone-300" style={{ animationDelay: "240ms" }} />
                </span>
                {progress && progress.total > 0 && (
                  <span className="text-xs text-stone-400">
                    {t({
                      ko: `문장을 읽고 있어요 (${Math.min(progress.cur + 1, progress.total)}/${progress.total})`,
                      en: `Reading your sentences (${Math.min(progress.cur + 1, progress.total)}/${progress.total})`,
                    })}
                  </span>
                )}
              </span>
            </div>
          </div>
        )}
        {slow && thinking && !stuck && (
          <div className="flex justify-start">
            <div className="max-w-[85%] rounded-2xl rounded-bl-md bg-amber-50 px-4 py-3 text-sm leading-relaxed text-amber-800">
              🐢 {both({
                ko: "지금 조금 느려요. 잠깐만 기다려 주세요.",
                en: "It's a bit slow right now. Please wait a moment.",
              })}
            </div>
          </div>
        )}
        {stuck && thinking && (
          <div className="flex justify-start">
            <div className="max-w-[85%] rounded-2xl rounded-bl-md bg-amber-50 px-4 py-3 text-sm leading-relaxed text-amber-800">
              🐢 {both({
                ko: "피드백이 많이 늦어지고 있어요. 서버가 계속 시도하고 있어요. 이 화면을 닫았다가 나중에 다시 열어도 이어서 볼 수 있어요.",
                en: "Feedback is taking a long time. The server keeps trying. You can close this page and come back later to continue.",
              })}
            </div>
          </div>
        )}
        {celebrate && (
          <Card className="p-6 text-center">
            <div className="text-3xl">🎉</div>
            <p className="mt-2 text-lg font-bold">
              {data.session_no >= state.session_count
                ? t({ ko: "쓰기 활동을 모두 마쳤어요!", en: "You finished all the writing sessions!" })
                : t({ ko: "오늘 쓰기 활동이 끝났어요!", en: "Today's writing session is done!" })}
            </p>
            <p className="mt-1 text-[15px] text-stone-600">
              {data.session_no >= state.session_count
                ? t({
                    ko: "정말 수고했어요! 이제 마지막 설문이 있어요. 24시간 안에 해 주세요.",
                    en: "Great work! There is one last survey. Please do it within 24 hours.",
                  })
                : t({
                    ko: "수고했어요! 다음에 또 만나요.",
                    en: "Thank you for your hard work! See you next time.",
                  })}
            </p>
            {data.session_no < state.session_count && doneState?.next_open_at && (
              <p className="mt-2 text-[15px] font-semibold text-crimson-700">
                {t({
                  ko: `다음 쓰기 활동은 ${doneState.next_open_at.slice(0, 10)}부터 할 수 있어요.`,
                  en: `Your next writing session opens on ${doneState.next_open_at.slice(0, 10)}.`,
                })}
              </p>
            )}
            <div className="mt-4">
              <Button onClick={onExit}>
                {data.session_no >= state.session_count
                  ? t({ ko: "설문 하러 가기 📮", en: "Go to the survey 📮" })
                  : t({ ko: "확인", en: "OK" })}
              </Button>
            </div>
          </Card>
        )}
        <div ref={bottomRef} />
      </div>

      {err && !celebrate && (
        <div className="space-y-2">
          <ErrorNote msg={err} />
          {stage === "feedback" && !thinking && (
            <Button full onClick={pollFeedback}>
              {t({ ko: "피드백 이어서 받기 🔄", en: "Continue feedback 🔄" })}
            </Button>
          )}
        </div>
      )}

      {/* 초고 입력 */}
      {stage === "draft" && !celebrate && (
        <Card className="p-4">
          <p className="text-sm font-semibold text-stone-600">
            {t({ ko: "5~6문장을 써 주세요.", en: "Please write 5-6 sentences." })}
          </p>
          <textarea
            value={input}
            onChange={(e) => setInput(e.target.value)}
            rows={6}
            disabled={thinking}
            placeholder={t({ ko: "여기에 글을 써 주세요…", en: "Write your text here…" })}
            className="mt-2 w-full rounded-xl border border-stone-300 px-4 py-3 text-[15px] leading-relaxed focus:border-crimson-500 focus:outline-none focus:ring-2 focus:ring-crimson-200"
          />
          <div className="mt-2 flex items-center justify-between">
            <span className="text-xs text-stone-400">{input.trim().length}{t({ ko: "자", en: " chars" })}</span>
            <Button small disabled={thinking || !input.trim()} onClick={() => sendDraft()}>
              {t({ ko: "글 보내기 ✉️", en: "Send my writing ✉️" })}
            </Button>
          </div>
        </Card>
      )}

      {/* 검토 단계: 피드백 다 읽으면 다시 쓰기로 */}
      {stage === "chat" && !celebrate && !thinking && (
        <Card className="p-4">
          <p className="rounded-xl bg-crimson-50 px-3.5 py-2.5 text-sm leading-relaxed text-crimson-800">
            {both({
              ko: "잘 읽어 보세요. 다 읽었어요? 그러면 아래 [다시 쓰기]를 눌러 주세요.",
              en: "Read the feedback carefully. All done? Then press [Rewrite ✏️] below.",
            })}
          </p>
          <div className="mt-3">
            <Button full onClick={() => { setPeek(false); setRevising(true); }}>
              {t({ ko: "다시 쓰기 ✏️", en: "Rewrite ✏️" })}
            </Button>
          </div>
        </Card>
      )}

      {/* 소프트 검증 확인창 */}
      {softWarn && (
        <Modal onClose={() => setSoftWarn(null)}>
          <p className="text-lg font-bold">
            {softWarn === "short"
              ? t({ ko: "조금 짧아요 🤏", en: "A bit short 🤏" })
              : t({ ko: "조금 길어요 📏", en: "A bit long 📏" })}
          </p>
          <p className="mt-2 text-[15px] leading-relaxed text-stone-600">
            {softWarn === "short"
              ? t({
                  ko: "5~6문장을 써 주세요. 지금 이대로 보내고 싶으면 [그대로 보내기]를 눌러 주세요.",
                  en: "Please write 5-6 sentences. If you want to send it as it is, press [Send anyway].",
                })
              : t({
                  ko: "글이 조금 길어요. 5~6문장이면 좋아요. 지금 이대로 보내고 싶으면 [그대로 보내기]를 눌러 주세요.",
                  en: "Your text is a bit long. 5-6 sentences is good. If you want to send it as it is, press [Send anyway].",
                })}
          </p>
          <div className="mt-4 grid grid-cols-2 gap-2">
            <Button variant="secondary" onClick={() => setSoftWarn(null)}>
              {t({ ko: "더 쓰기", en: "Keep writing" })}
            </Button>
            <Button onClick={() => sendDraft(true)}>
              {t({ ko: "그대로 보내기", en: "Send anyway" })}
            </Button>
          </div>
        </Modal>
      )}
      {langModal}
    </div>
  );
}
