import { useEffect, useRef, useState } from "react";
import { api, post, useT, Content, State } from "./lib";
import { Button, Card, Modal, Spinner, ErrorNote } from "./ui";

interface Msg {
  role: string;
  kind: string;
  text: string;
}

export default function Session({
  sessionId, content, state, onExit,
}: { sessionId: string; content: Content; state: State; onExit: () => Promise<void> }) {
  const t = useT();
  const [data, setData] = useState<any>(null);
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [stage, setStage] = useState<string>("draft");
  const [input, setInput] = useState("");
  const [thinking, setThinking] = useState(false);
  const [err, setErr] = useState("");
  const [softWarn, setSoftWarn] = useState<null | "short" | "long">(null);
  const [revising, setRevising] = useState(false);
  const [revision, setRevision] = useState("");
  const [celebrate, setCelebrate] = useState(false);
  const bottomRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    api(`/api/session/${sessionId}`).then((d) => {
      setData(d);
      setMsgs(d.messages.filter((m: Msg) => m.kind !== "notice"));
      setStage(d.stage);
      if (d.stage === "done") setCelebrate(true);
    }).catch((e) => setErr(e.message));
  }, [sessionId]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [msgs, thinking, celebrate]);

  if (err && !data) return <ErrorNote msg={err} />;
  if (!data) return <Spinner />;

  const topic = data.topic;
  const draftText = msgs.find((m) => m.kind === "draft")?.text ?? "";

  const sendDraft = async (force = false) => {
    const text = input.trim();
    if (!text) return;
    if (!force) {
      if (text.length < data.draft_min_chars) return setSoftWarn("short");
      if (text.length > data.draft_max_chars) return setSoftWarn("long");
    }
    setSoftWarn(null);
    setErr("");
    setMsgs((p) => [...p, { role: "user", kind: "draft", text }]);
    setInput("");
    setThinking(true);
    try {
      const r = await post(`/api/session/${sessionId}/draft`, { text });
      setMsgs((p) => [...p, { role: "model", kind: "feedback", text: r.feedback }]);
      setStage("chat");
      setRevision(text);
    } catch (e: any) {
      setErr(e.message);
      setMsgs((p) => p.slice(0, -1));
      setInput(text);
    } finally {
      setThinking(false);
    }
  };

  const sendQuestion = async () => {
    const text = input.trim();
    if (!text) return;
    setErr("");
    setMsgs((p) => [...p, { role: "user", kind: "question", text }]);
    setInput("");
    setThinking(true);
    try {
      const r = await post(`/api/session/${sessionId}/chat`, { text });
      setMsgs((p) => [...p, { role: "model", kind: "feedback", text: r.feedback }]);
    } catch (e: any) {
      setErr(e.message);
      setMsgs((p) => p.slice(0, -1));
      setInput(text);
    } finally {
      setThinking(false);
    }
  };

  const sendRevision = async () => {
    const text = revision.trim();
    if (!text) return;
    setErr("");
    setThinking(true);
    try {
      await post(`/api/session/${sessionId}/revision`, { text });
      setMsgs((p) => [...p, { role: "user", kind: "revision", text }]);
      setRevising(false);
      setStage("done");
      setCelebrate(true);
    } catch (e: any) {
      setErr(e.message);
    } finally {
      setThinking(false);
    }
  };

  const bubble = (m: Msg, i: number) => {
    const mine = m.role === "user";
    const label =
      m.kind === "draft" ? t({ ko: "내가 쓴 글", en: "My writing" })
      : m.kind === "revision" ? t({ ko: "고쳐 쓴 글", en: "My revised writing" })
      : null;
    return (
      <div key={i} className={"flex " + (mine ? "justify-end" : "justify-start")}>
        <div className={
          "max-w-[85%] rounded-2xl px-4 py-3 text-[15px] leading-relaxed whitespace-pre-wrap " +
          (mine
            ? "bg-indigo-600 text-white rounded-br-md"
            : "bg-white border border-slate-200 shadow-sm rounded-bl-md")
        }>
          {label && (
            <p className={"mb-1 text-[11px] font-bold " + (mine ? "text-indigo-200" : "text-slate-400")}>
              {label}
            </p>
          )}
          {m.text}
        </div>
      </div>
    );
  };

  return (
    <div className="space-y-4">
      {/* 주제 카드 */}
      <Card className="p-4">
        <div className="flex items-center justify-between gap-2">
          <div>
            <p className="text-xs font-bold text-indigo-500">
              {t({ ko: `쓰기 활동 ${data.session_no}`, en: `Writing session ${data.session_no}` })}
              {" · "}
              {t({ ko: "오늘의 주제", en: "Today's topic" })}
            </p>
            <p className="text-lg font-bold leading-snug">{t(topic.title)}</p>
          </div>
          <button onClick={onExit} className="shrink-0 rounded-full px-3 py-1 text-xs text-slate-400 hover:bg-slate-100">
            {t({ ko: "← 나가기", en: "← Back" })}
          </button>
        </div>
        {stage === "draft" && (
          <p className="mt-2 rounded-xl bg-amber-50 px-3.5 py-2.5 text-sm leading-relaxed text-amber-800">
            💡 {t(topic.guide)}
          </p>
        )}
      </Card>

      {/* 대화 */}
      <div className="space-y-3">
        {stage === "draft" && msgs.length === 0 && (
          <div className="flex justify-start">
            <div className="max-w-[85%] rounded-2xl rounded-bl-md border border-slate-200 bg-white px-4 py-3 text-[15px] leading-relaxed shadow-sm">
              🤖{" "}
              {t({
                ko: `안녕하세요! 오늘은 "${topic.title.ko}"에 대해 써 봐요. 5~6문장으로 쓰고, 아래의 [글 보내기]를 눌러 주세요.`,
                en: `Hello! Today, let's write about "${topic.title.en}". Write 5-6 sentences and press [Send my writing] below.`,
              })}
            </div>
          </div>
        )}
        {msgs.map(bubble)}
        {thinking && !revising && (
          <div className="flex justify-start">
            <div className="rounded-2xl rounded-bl-md border border-slate-200 bg-white px-4 py-3 shadow-sm">
              <span className="inline-flex gap-1">
                <span className="h-2 w-2 animate-bounce rounded-full bg-slate-300" style={{ animationDelay: "0ms" }} />
                <span className="h-2 w-2 animate-bounce rounded-full bg-slate-300" style={{ animationDelay: "120ms" }} />
                <span className="h-2 w-2 animate-bounce rounded-full bg-slate-300" style={{ animationDelay: "240ms" }} />
              </span>
            </div>
          </div>
        )}
        {celebrate && (
          <Card className="p-6 text-center">
            <div className="text-3xl">🎉</div>
            <p className="mt-2 text-lg font-bold">
              {t({ ko: "참 잘했어요!", en: "Great job!" })}
            </p>
            <p className="mt-1 text-[15px] text-slate-600">
              {t({
                ko: "오늘의 쓰기 활동이 끝났어요. 수고했어요!",
                en: "Today's writing session is complete. Well done!",
              })}
            </p>
            <div className="mt-4">
              <Button onClick={onExit}>
                {t({ ko: "확인", en: "OK" })}
              </Button>
            </div>
          </Card>
        )}
        <div ref={bottomRef} />
      </div>

      {err && <ErrorNote msg={err} />}

      {/* 입력 영역 */}
      {stage === "draft" && !celebrate && (
        <Card className="p-4">
          <p className="text-sm font-semibold text-slate-600">
            {t({ ko: "5~6문장으로 써 주세요.", en: "Please write 5-6 sentences." })}
          </p>
          <textarea
            value={input}
            onChange={(e) => setInput(e.target.value)}
            rows={6}
            disabled={thinking}
            placeholder={t({ ko: "여기에 글을 써 주세요…", en: "Write your text here…" })}
            className="mt-2 w-full rounded-xl border border-slate-300 px-4 py-3 text-[15px] leading-relaxed focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-200"
          />
          <div className="mt-2 flex items-center justify-between">
            <span className="text-xs text-slate-400">{input.trim().length}{t({ ko: "자", en: " chars" })}</span>
            <Button small disabled={thinking || !input.trim()} onClick={() => sendDraft()}>
              {t({ ko: "글 보내기 ✉️", en: "Send my writing ✉️" })}
            </Button>
          </div>
        </Card>
      )}

      {stage === "chat" && !celebrate && (
        <Card className="p-4">
          <p className="rounded-xl bg-indigo-50 px-3.5 py-2.5 text-sm leading-relaxed text-indigo-800">
            {t({
              ko: "피드백을 읽어 보세요. 궁금한 것이 있으면 물어보세요. 다 이해했으면 [고쳐 쓴 글 내기]를 눌러 주세요.",
              en: "Read the feedback. Ask questions if anything is unclear. When you are ready, press [Submit revised writing].",
            })}
          </p>
          <div className="mt-3 flex gap-2">
            <input
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey && !thinking) {
                  e.preventDefault();
                  sendQuestion();
                }
              }}
              disabled={thinking}
              placeholder={t({ ko: "질문을 써 보세요 (선택)", en: "Ask a question (optional)" })}
              className="min-w-0 flex-1 rounded-xl border border-slate-300 px-4 py-2.5 text-[15px] focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-200"
            />
            <Button small variant="secondary" disabled={thinking || !input.trim()} onClick={sendQuestion}>
              {t({ ko: "보내기", en: "Send" })}
            </Button>
          </div>
          <div className="mt-3">
            <Button full disabled={thinking} onClick={() => setRevising(true)}>
              {t({ ko: "고쳐 쓴 글 내기 ✏️", en: "Submit revised writing ✏️" })}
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
          <p className="mt-2 text-[15px] leading-relaxed text-slate-600">
            {softWarn === "short"
              ? t({
                  ko: "5~6문장으로 조금 더 써 볼까요? 그래도 지금 보내고 싶으면 [그대로 보내기]를 눌러 주세요.",
                  en: "Could you write a bit more (5-6 sentences)? If you still want to send it now, press [Send anyway].",
                })
              : t({
                  ko: "5~6문장으로 조금 줄여 볼까요? 그래도 지금 보내고 싶으면 [그대로 보내기]를 눌러 주세요.",
                  en: "Could you make it a bit shorter (5-6 sentences)? If you still want to send it now, press [Send anyway].",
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

      {/* 고쳐 쓰기 */}
      {revising && (
        <Modal onClose={() => !thinking && setRevising(false)}>
          <p className="text-lg font-bold">{t({ ko: "고쳐 쓰기 ✏️", en: "Rewrite ✏️" })}</p>
          <p className="mt-1 text-sm leading-relaxed text-slate-500">
            {t({
              ko: "피드백을 생각하면서 글 전체를 다시 써 주세요. 아래에 처음 쓴 글이 있어요.",
              en: "Rewrite your whole text using the feedback. Your first draft is below to help you.",
            })}
          </p>
          <textarea
            value={revision}
            onChange={(e) => setRevision(e.target.value)}
            rows={7}
            disabled={thinking}
            className="mt-3 w-full rounded-xl border border-slate-300 px-4 py-3 text-[15px] leading-relaxed focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-200"
          />
          <div className="mt-3 grid grid-cols-2 gap-2">
            <Button variant="secondary" disabled={thinking} onClick={() => setRevising(false)}>
              {t({ ko: "취소", en: "Cancel" })}
            </Button>
            <Button disabled={thinking || !revision.trim()} onClick={sendRevision}>
              {thinking ? t({ ko: "제출 중…", en: "Submitting…" }) : t({ ko: "제출하기", en: "Submit" })}
            </Button>
          </div>
        </Modal>
      )}
    </div>
  );
}
