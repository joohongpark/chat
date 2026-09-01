import { useEffect, useState } from "react";
import { api, post } from "./lib";
import { Button, Card, Modal, Spinner, ErrorNote } from "./ui";

const STEP_LABEL: Record<string, string> = {
  background: "배경 정보 대기",
  pre_survey: "사전 설문 대기",
  session_ready: "쓰기 활동 가능",
  session_locked: "다음 활동 잠김",
  session: "쓰기 활동 중",
  post_survey: "사후 설문 대기",
  done: "완료 🎉",
  ineligible: "대상 아님",
};

export default function Admin() {
  const [authed, setAuthed] = useState(!!sessionStorage.getItem("sp_admin_token"));
  const [pw, setPw] = useState("");
  const [err, setErr] = useState("");
  const [data, setData] = useState<any>(null);
  const [detail, setDetail] = useState<any>(null);
  const [settings, setSettings] = useState<any>(null);
  const [savingSettings, setSavingSettings] = useState(false);
  const [replaceOpen, setReplaceOpen] = useState(false);
  const [replaceText, setReplaceText] = useState("");
  const [notice, setNotice] = useState("");

  const load = async () => {
    try {
      const r = await api("/api/admin/overview", {}, true);
      setData(r);
      setSettings(r.settings);
    } catch (e: any) {
      if (e.status === 401) {
        sessionStorage.removeItem("sp_admin_token");
        setAuthed(false);
      } else setErr(e.message);
    }
  };

  useEffect(() => {
    if (authed) load();
  }, [authed]);

  const login = async () => {
    setErr("");
    try {
      const r = await post("/api/admin/auth", { password: pw });
      sessionStorage.setItem("sp_admin_token", r.token);
      setAuthed(true);
    } catch (e: any) {
      setErr(e.message);
    }
  };

  const download = async (path: string, filename: string) => {
    const token = sessionStorage.getItem("sp_admin_token");
    const res = await fetch(path, { headers: { Authorization: `Bearer ${token}` } });
    if (!res.ok) return setErr(`내보내기 실패 (${res.status})`);
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    a.click();
    URL.revokeObjectURL(url);
  };

  const saveSettings = async () => {
    setSavingSettings(true);
    setErr("");
    try {
      const r = await api("/api/admin/settings", {
        method: "PUT",
        body: JSON.stringify({ settings }),
      }, true);
      setSettings(r.settings);
      setNotice("설정을 저장했습니다.");
      setTimeout(() => setNotice(""), 2500);
    } catch (e: any) {
      setErr(e.message);
    } finally {
      setSavingSettings(false);
    }
  };

  const openDetail = async (pid: string) => {
    try {
      setDetail({ loading: true });
      const r = await api(`/api/admin/participant/${pid}`, {}, true);
      setDetail(r);
    } catch (e: any) {
      setDetail(null);
      setErr(e.message);
    }
  };

  const deleteParticipant = async (pid: string, phone: string) => {
    if (!window.confirm(`참여자 ${phone}의 모든 자료를 삭제합니다 (동의 철회 처리).\n삭제 전에 자동 백업이 만들어집니다. 계속할까요?`)) return;
    try {
      await api(`/api/admin/participant/${pid}`, { method: "DELETE" }, true);
      setDetail(null);
      await load();
    } catch (e: any) {
      setErr(e.message);
    }
  };

  const replacePhones = async () => {
    try {
      const r = await post("/api/admin/replace-phones", { confirm: replaceText }, true);
      setReplaceOpen(false);
      setReplaceText("");
      setNotice(`전화번호 ${r.replaced}건을 참여 코드로 치환하고, 기존 백업 ${r.purged_backups}개를 파기했습니다.`);
      await load();
    } catch (e: any) {
      setErr(e.message);
    }
  };

  if (!authed) {
    return (
      <div className="mx-auto max-w-sm px-4 py-24">
        <Card className="p-6">
          <h1 className="text-lg font-bold">🔐 관리자</h1>
          <form onSubmit={(e) => { e.preventDefault(); login(); }} className="mt-4 space-y-3">
            <input
              type="password" value={pw} onChange={(e) => setPw(e.target.value)}
              placeholder="관리자 비밀번호"
              className="w-full rounded-xl border border-slate-300 px-4 py-3 focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-200"
            />
            {err && <ErrorNote msg={err} />}
            <Button full type="submit" disabled={!pw}>로그인</Button>
          </form>
        </Card>
      </div>
    );
  }

  if (!data) return <Spinner label="불러오는 중…" />;

  const ps: any[] = data.participants;
  const completed = ps.filter((p) => p.completed).length;
  const active = ps.filter((p) => !p.completed && !p.ineligible).length;

  return (
    <div className="mx-auto max-w-6xl px-4 py-6 space-y-5">
      <header className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-xl font-bold">✍️ 학습자 실험 대시보드</h1>
        <div className="flex flex-wrap gap-2">
          <Button small variant="secondary" onClick={() => download("/api/admin/export/consents", "consents.csv")}>동의 기록 CSV</Button>
          <Button small variant="secondary" onClick={() => download("/api/admin/export/surveys", "surveys.csv")}>설문 CSV</Button>
          <Button small variant="secondary" onClick={() => download("/api/admin/export/messages", "messages.csv")}>대화 CSV</Button>
          <Button small variant="secondary" onClick={async () => {
            const r = await post("/api/admin/backup", {}, true);
            setNotice(`백업 생성: ${r.file}`);
          }}>수동 백업</Button>
          <Button small variant="ghost" onClick={load}>새로고침</Button>
        </div>
      </header>

      {notice && <div className="rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-700">{notice}</div>}
      {err && <ErrorNote msg={err} />}

      {/* 요약 */}
      <div className="grid grid-cols-3 gap-3">
        {[
          ["등록", ps.length],
          ["진행 중", active],
          ["완료", completed],
        ].map(([label, n]) => (
          <Card key={label as string} className="p-4 text-center">
            <p className="text-2xl font-bold text-indigo-600">{n}</p>
            <p className="text-xs text-slate-500">{label}</p>
          </Card>
        ))}
      </div>

      {/* 설정 */}
      <Card className="p-5">
        <h2 className="font-bold">⚙️ 설정</h2>
        <div className="mt-3 grid grid-cols-2 gap-4 md:grid-cols-5">
          {[
            ["min_gap_days", "활동 간 최소 간격(일)"],
            ["post_deadline_hours", "사후 설문 마감(시간)"],
            ["draft_min_chars", "초고 최소 글자"],
            ["draft_max_chars", "초고 최대 글자"],
          ].map(([key, label]) => (
            <label key={key} className="text-sm">
              <span className="text-slate-500">{label}</span>
              <input
                type="number"
                value={settings?.[key] ?? ""}
                onChange={(e) => setSettings({ ...settings, [key]: Number(e.target.value) })}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2"
              />
            </label>
          ))}
          <label className="text-sm">
            <span className="text-slate-500">피드백 모델</span>
            <input
              value={settings?.model_name ?? ""}
              onChange={(e) => setSettings({ ...settings, model_name: e.target.value })}
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2"
            />
          </label>
        </div>
        <div className="mt-4 flex flex-wrap items-center gap-3">
          <label className="flex items-center gap-2 text-sm">
            <input
              type="checkbox"
              checked={!!settings?.recruitment_open}
              onChange={(e) => setSettings({ ...settings, recruitment_open: e.target.checked })}
              className="h-5 w-5 accent-indigo-600"
            />
            신규 모집 열림 (끄면 "모집이 끝났어요" 표시)
          </label>
          <Button small disabled={savingSettings} onClick={saveSettings}>
            {savingSettings ? "저장 중…" : "설정 저장"}
          </Button>
        </div>
      </Card>

      {/* 참여자 표 */}
      <Card className="overflow-x-auto p-0">
        <table className="w-full min-w-[900px] text-sm">
          <thead>
            <tr className="border-b border-slate-200 bg-slate-50 text-left text-xs text-slate-500">
              <th className="p-3">전화번호</th>
              <th className="p-3">동의 일시</th>
              <th className="p-3">상태</th>
              <th className="p-3">쓰기</th>
              <th className="p-3">사전/사후</th>
              <th className="p-3">TOPIK</th>
              <th className="p-3">마지막 활동</th>
              <th className="p-3">표시</th>
              <th className="p-3"></th>
            </tr>
          </thead>
          <tbody>
            {ps.length === 0 && (
              <tr><td colSpan={9} className="p-8 text-center text-slate-400">아직 참여자가 없습니다.</td></tr>
            )}
            {ps.map((p) => (
              <tr key={p.id} className="border-b border-slate-100 hover:bg-slate-50">
                <td className="p-3 font-mono font-semibold">{p.phone}</td>
                <td className="p-3 text-slate-500">{p.consented_at}</td>
                <td className="p-3">
                  <span className={
                    "rounded-full px-2 py-0.5 text-xs font-semibold " +
                    (p.step === "done" ? "bg-emerald-100 text-emerald-700"
                      : p.ineligible ? "bg-slate-100 text-slate-400"
                      : "bg-indigo-50 text-indigo-700")
                  }>
                    {STEP_LABEL[p.step] ?? p.step}
                  </span>
                  {p.step === "session_locked" && p.next_open_at && (
                    <span className="ml-1 text-xs text-slate-400">({p.next_open_at.slice(5, 10)} 오픈)</span>
                  )}
                </td>
                <td className="p-3">{p.sessions_done} / 3</td>
                <td className="p-3">
                  {p.pre_done ? "✅" : "―"} / {p.post_done ? "✅" : "―"}
                  {p.post_late === true && <span className="ml-1 text-xs text-amber-600">(마감 초과)</span>}
                </td>
                <td className="p-3">
                  {p.topik ?? "―"}
                  {p.warn_topik && <span className="ml-1 text-amber-500" title="TOPIK 3급 이상 응답">⚠️</span>}
                </td>
                <td className="p-3 text-slate-500">{p.last_activity}</td>
                <td className="p-3">
                  {p.delayed && <span className="rounded-full bg-rose-50 px-2 py-0.5 text-xs font-semibold text-rose-600">지연</span>}
                </td>
                <td className="p-3">
                  <button onClick={() => openDetail(p.id)} className="text-xs font-semibold text-indigo-600 hover:underline">
                    상세
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </Card>

      {/* 위험 구역 */}
      <Card className="border-rose-200 p-5">
        <h2 className="font-bold text-rose-700">🚨 위험 구역</h2>
        <p className="mt-1 text-sm text-slate-500">
          사례 지급이 모두 끝난 뒤에만 실행하세요. 모든 전화번호가 참여 코드(P01, P02…)로 바뀌고,
          전화번호가 담긴 기존 백업 파일도 함께 파기됩니다. 되돌릴 수 없습니다.
        </p>
        <div className="mt-3">
          <Button small variant="danger" onClick={() => setReplaceOpen(true)}>전화번호 → 참여 코드 치환</Button>
        </div>
      </Card>

      {/* 치환 확인 */}
      {replaceOpen && (
        <Modal onClose={() => setReplaceOpen(false)}>
          <p className="text-lg font-bold">정말 치환할까요?</p>
          <p className="mt-2 text-sm leading-relaxed text-slate-600">
            전화번호 원본은 어디에도 남지 않습니다. 사례 지급이 끝났는지 다시 확인하세요.
            계속하려면 아래에 <b>치환</b>이라고 입력하세요.
          </p>
          <input
            value={replaceText} onChange={(e) => setReplaceText(e.target.value)}
            className="mt-3 w-full rounded-xl border border-slate-300 px-4 py-2.5"
            placeholder="치환"
          />
          <div className="mt-4 grid grid-cols-2 gap-2">
            <Button variant="secondary" onClick={() => setReplaceOpen(false)}>취소</Button>
            <Button variant="danger" disabled={replaceText !== "치환"} onClick={replacePhones}>실행</Button>
          </div>
        </Modal>
      )}

      {/* 상세 */}
      {detail && (
        <Modal onClose={() => setDetail(null)}>
          {detail.loading ? (
            <Spinner />
          ) : (
            <div className="max-h-[75vh] overflow-y-auto">
              <div className="flex items-center justify-between">
                <p className="text-lg font-bold font-mono">{detail.participant.phone}</p>
                <Button small variant="danger"
                  onClick={() => deleteParticipant(detail.participant.id, detail.participant.phone)}>
                  참여자 삭제
                </Button>
              </div>
              <p className="mt-1 text-xs text-slate-400">동의: {detail.participant.consented_at}</p>
              <p className="mt-2 text-sm text-slate-600">
                모국어 {detail.participant.first_language || "―"} · 학습 기간 {detail.participant.learn_period || "―"} · TOPIK {detail.participant.topik || "―"}
              </p>
              {(["pre", "post"] as const).map((k) =>
                detail.surveys[k] ? (
                  <div key={k} className="mt-4">
                    <p className="font-bold text-sm">{k === "pre" ? "사전" : "사후"} 설문 <span className="font-normal text-xs text-slate-400">({detail.surveys[k].submitted_at})</span></p>
                    <div className="mt-1 grid grid-cols-4 gap-1 text-xs">
                      {Object.entries(detail.surveys[k].answers).map(([id, v]) => (
                        <div key={id} className="rounded bg-slate-50 px-2 py-1">
                          <span className="text-slate-400">{id}</span>{" "}
                          <span className="font-semibold">{String(v).slice(0, 40)}</span>
                        </div>
                      ))}
                    </div>
                  </div>
                ) : null
              )}
              {detail.sessions.map((s: any) => (
                <div key={s.session_no} className="mt-4">
                  <p className="font-bold text-sm">
                    쓰기 {s.session_no} · {s.topic}
                    <span className="ml-1 font-normal text-xs text-slate-400">
                      ({s.stage === "done" ? `완료 ${s.completed_at}` : "진행 중"})
                    </span>
                  </p>
                  <div className="mt-1 space-y-1.5">
                    {s.messages.map((m: any, i: number) => (
                      <div key={i} className={
                        "rounded-lg px-3 py-2 text-xs leading-relaxed whitespace-pre-wrap " +
                        (m.role === "user" ? "bg-indigo-50" : "bg-slate-50")
                      }>
                        <span className="font-bold text-slate-400">[{m.kind}]</span> {m.text}
                      </div>
                    ))}
                  </div>
                </div>
              ))}
            </div>
          )}
        </Modal>
      )}
    </div>
  );
}
