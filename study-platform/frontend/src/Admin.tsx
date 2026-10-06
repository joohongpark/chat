import { useEffect, useState } from "react";
import { api, formatPhone, post } from "./lib";
import { Button, Card, Modal, Spinner, ErrorNote } from "./ui";

const LEARN_LABEL: Record<string, string> = { lt6m: "6개월 미만", "6m-1y": "6개월~1년", "1y-2y": "1~2년", gt2y: "2년 이상" };
const EXP_CATS: [string, string][] = [["expert_reward", "전문가 사례"], ["learner_reward", "학습자 사례"], ["ai", "AI 비용"], ["etc", "기타"]];
const EXP_CAT_LABEL: Record<string, string> = Object.fromEntries(EXP_CATS);
const EXP_INPUT_CATS = EXP_CATS.filter(([k]) => k === "ai" || k === "etc");
const TOPIK_LABEL: Record<string, string> = { "1": "1급", "2": "2급", "3+": "3급 이상", none: "미응시(초급)", none_mid: "미응시(중급 이상)" };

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
  const [content, setContent] = useState<any>(null);
  const [experts, setExperts] = useState<any[]>([]);
  const [expertDetail, setExpertDetail] = useState<any>(null);
  const [expenses, setExpenses] = useState<any>(null);
  const [orCredits, setOrCredits] = useState<any>(null);
  const [expForm, setExpForm] = useState<any>({ category: "ai", amount: "", memo: "", spent_at: "" });
  const [expRewards, setExpRewards] = useState<any[]>([]);
  const [rewardOpen, setRewardOpen] = useState(false);
  const [erForm, setErForm] = useState<any>({ phone: "", amount: "10000", memo: "" });
  const [detail, setDetail] = useState<any>(null);
  const [detailTab, setDetailTab] = useState<string>("");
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
      const ex = await api("/api/admin/experts", {}, true);
      try { setExpenses(await api("/api/admin/expenses", {}, true)); } catch { setExpenses(null); }
      try { setOrCredits(await api("/api/admin/openrouter", {}, true)); } catch { setOrCredits(null); }
      try { setExpRewards((await api("/api/admin/expert-rewards", {}, true)).rewards); } catch { setExpRewards([]); }
      setExperts(ex.responses);
    } catch (e: any) {
      if (e.status === 401) {
        sessionStorage.removeItem("sp_admin_token");
        setAuthed(false);
      } else setErr(e.message);
    }
  };

  useEffect(() => {
    if (authed) {
      load();
      api("/api/content", {}, false).then(setContent).catch((e: any) => setErr(e.message));
    }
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
      setDetailTab(
        r.surveys?.pre ? "pre"
        : r.surveys?.post ? "post"
        : r.sessions?.length ? `s${r.sessions[0].session_no}`
        : ""
      );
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
              type="password" inputMode="numeric" pattern="[0-9]*"
              value={pw} onChange={(e) => setPw(e.target.value)}
              placeholder="관리자 비밀번호"
              className="w-full rounded-xl border border-stone-300 px-4 py-3 focus:border-crimson-500 focus:outline-none focus:ring-2 focus:ring-crimson-200"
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
  const surveyItemMap: Record<string, { order: number; ko: string; type: string }> = {};
  if (content) {
    const efficacyItems: any[] = content.survey.efficacy.items;
    efficacyItems.forEach((item, index) => {
      surveyItemMap[item.id] = { order: index + 1, ko: item.ko, type: item.type ?? "likert" };
    });
    content.survey.post_extra.items.forEach((item: any, index: number) => {
      surveyItemMap[item.id] = {
        order: efficacyItems.length + index + 1,
        ko: item.ko,
        type: item.type,
      };
    });
  }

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
            <p className="text-2xl font-bold text-crimson-600">{n}</p>
            <p className="text-xs text-stone-500">{label}</p>
          </Card>
        ))}
      </div>

      {/* 설정 */}
      <Card className="p-5">
        <h2 className="font-bold">⚙️ 설정</h2>
        <p className="mt-1 text-xs text-stone-400">초고 길이 기준: 학습자가 이 범위를 벗어난 초고를 보내려 하면 "조금 짧아요/길어요" 확인창이 한 번 뜹니다. 제출 자체를 막지는 않습니다. 저장하면 즉시 적용됩니다.</p>
        <div className="mt-3 grid grid-cols-2 gap-4 md:grid-cols-5">
          {[
            ["min_gap_days", "활동 간 최소 간격(일)"],
            ["post_deadline_hours", "사후 설문 마감(시간)"],
            ["draft_min_chars", "초고 '짧음' 안내 기준(글자)"],
            ["draft_max_chars", "초고 '긺' 안내 기준(글자)"],
            ["feedback_timeout_secs", "피드백 API 호출 1회 제한(초, 서버가 실패 시 계속 재시도)"],
            ["feedback_budget_secs", "(미사용) 구 프런트 재시도 예산(초)"],
          ].map(([key, label]) => (
            <label key={key} className="text-sm">
              <span className="text-stone-500">{label}</span>
              <input
                type="number"
                value={settings?.[key] ?? ""}
                onChange={(e) => setSettings({ ...settings, [key]: Number(e.target.value) })}
                className="mt-1 w-full rounded-lg border border-stone-300 px-3 py-2"
              />
            </label>
          ))}
          <label className="text-sm">
            <span className="text-stone-500">피드백 모델</span>
            <input
              value={settings?.model_name ?? ""}
              onChange={(e) => setSettings({ ...settings, model_name: e.target.value })}
              className="mt-1 w-full rounded-lg border border-stone-300 px-3 py-2"
            />
          </label>
          <label className="text-sm">
            <span className="text-stone-500">전문가 설문 접속 코드 (비우면 코드 없이 접속)</span>
            <input
              value={settings?.expert_code ?? ""}
              onChange={(e) => setSettings({ ...settings, expert_code: e.target.value })}
              className="mt-1 w-full rounded-lg border border-stone-300 px-3 py-2"
            />
          </label>
        </div>
        <div className="mt-4 flex flex-wrap items-center gap-3">
          <label className="flex items-center gap-2 text-sm">
            <input
              type="checkbox"
              checked={!!settings?.recruitment_open}
              onChange={(e) => setSettings({ ...settings, recruitment_open: e.target.checked })}
              className="h-5 w-5 accent-crimson-600"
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
            <tr className="border-b border-stone-200 bg-stone-50 text-left text-xs text-stone-500">
              <th className="p-3">전화번호</th>
              <th className="p-3">동의 일시</th>
              <th className="p-3">상태</th>
              <th className="p-3">쓰기</th>
              <th className="p-3">사전/사후</th>
              <th className="p-3">TOPIK</th>
              <th className="p-3">마지막 활동</th>
              <th className="p-3">지급</th>
              <th className="p-3">상세</th>
            </tr>
          </thead>
          <tbody>
            {ps.length === 0 && (
              <tr><td colSpan={9} className="p-8 text-center text-stone-400">아직 참여자가 없습니다.</td></tr>
            )}
            {ps.map((p) => (
              <tr key={p.id} className="border-b border-stone-100 hover:bg-stone-50">
                <td className="p-3 font-mono font-semibold">{p.phone}</td>
                <td className="p-3 text-stone-500">{p.consented_at}</td>
                <td className="p-3">
                  <span className={
                    "rounded-full px-2 py-0.5 text-xs font-semibold " +
                    (p.step === "done" ? "bg-emerald-100 text-emerald-700"
                      : p.ineligible ? "bg-stone-100 text-stone-400"
                      : "bg-crimson-50 text-crimson-700")
                  }>
                    {STEP_LABEL[p.step] ?? p.step}
                  </span>
                  {p.delayed && <span className="ml-1 rounded-full bg-rose-50 px-2 py-0.5 text-xs font-semibold text-rose-600" title="다음 할 일이 열려 있는데 2일 넘게 활동 없음">지연</span>}
                  {p.step === "session_locked" && p.next_open_at && (
                    <>
                      <span className="ml-1 text-xs text-stone-400">({p.next_open_at.slice(5, 10)} 오픈)</span>
                      <button onClick={async () => { if (!window.confirm("이 참여자의 다음 쓰기 활동을 지금 바로 열어줄까요?")) return; try { await post(`/api/admin/participant/${p.id}/unlock`, {}, true); await load(); } catch (e: any) { setErr(e.message); } }} className="ml-2 rounded-full border border-crimson-200 px-2 py-0.5 text-xs font-semibold text-crimson-600 hover:bg-crimson-50">잠금 해제</button>
                    </>
                  )}
                </td>
                <td className="p-3">{p.sessions_done} / 3</td>
                <td className="p-3">
                  {p.pre_done ? "✅" : "―"} / {p.post_done ? "✅" : "―"}
                  {p.post_late === true && <span className="ml-1 text-xs text-amber-600">(마감 초과)</span>}
                </td>
                <td className="p-3">
                  {p.topik ? (TOPIK_LABEL[p.topik] ?? p.topik) : "―"}
                  {p.warn_topik && <span className="ml-1 text-amber-500" title="TOPIK 3급 이상 응답">⚠️</span>}
                </td>
                <td className="p-3 text-stone-500">{p.last_activity}</td>
                <td className="p-3 whitespace-nowrap">
                  <input
                    type="checkbox" checked={!!p.reward_paid_at}
                    className="h-4 w-4 cursor-pointer accent-emerald-600 align-middle"
                    title={p.reward_paid_at ? `사례 지급 표시: ${p.reward_paid_at}` : "사례 미지급"}
                    onChange={async (e) => {
                      const next = e.target.checked;
                      const msg = next
                        ? `${p.phone} 님에게 사례(15,000원)를 보낸 것으로 표시할까요?`
                        : `${p.phone} 님의 지급 표시(${p.reward_paid_at})를 취소할까요?\n실수로 체크했을 때만 취소하세요.`;
                      if (!window.confirm(msg)) return;
                      try { await post(`/api/admin/participant/${p.id}/reward`, { paid: next }, true); await load(); }
                      catch (e2: any) { setErr(e2.message); }
                    }}
                  />
                  {p.reward_paid_at && <span className="ml-1 align-middle text-[10px] text-stone-400">{p.reward_paid_at.slice(5, 10)}</span>}
                </td>
                <td className="p-3">
                  <button onClick={() => openDetail(p.id)} className="text-xs font-semibold text-crimson-600 hover:underline">
                    상세
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </Card>

      {/* 전문가 검토 응답 */}
      <Card className="p-5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="font-bold">🖋️ 전문가 검토 ({experts.length}명 응답)</h2>
          <div className="flex gap-2">
            <Button small variant={rewardOpen ? "primary" : "secondary"} onClick={() => setRewardOpen(!rewardOpen)}>💸 지급 {expRewards.length}명</Button>
            <Button small variant="secondary" onClick={() => download("/api/admin/export/experts", "experts.csv")}>전문가 CSV</Button>
          </div>
        </div>
        <p className="mt-1 text-xs text-stone-400">
          설문 주소: <span className="font-mono">/expert</span>
          {settings?.expert_code ? <> · 접속 코드: <span className="font-mono font-semibold">{settings.expert_code}</span></> : " · 접속 코드 없음"}
        </p>
        {rewardOpen && (
          <div className="mt-3 rounded-xl border border-stone-200 bg-stone-50 p-3">
            <p className="text-xs text-stone-500">사례를 보낸 전화번호를 기록해 두는 곳이에요. 같은 번호는 중복 등록이 막히니, 보내기 전에 아래 목록에 이미 있는지 확인하면 두 번 보내는 실수를 막을 수 있어요.</p>
            <div className="mt-2 flex flex-wrap items-end gap-2">
              <label className="text-xs text-stone-500">전화번호
                <input value={erForm.phone} onChange={(e) => setErForm({ ...erForm, phone: formatPhone(e.target.value) })}
                  placeholder="010-1234-5678" className="mt-1 block w-40 rounded-lg border border-stone-300 px-2 py-2 font-mono text-sm" />
              </label>
              <label className="text-xs text-stone-500">금액(원)
                <input type="number" value={erForm.amount} onChange={(e) => setErForm({ ...erForm, amount: e.target.value })}
                  className="mt-1 block w-24 rounded-lg border border-stone-300 px-2 py-2 text-sm" />
              </label>
              <label className="min-w-[140px] flex-1 text-xs text-stone-500">메모
                <input value={erForm.memo} onChange={(e) => setErForm({ ...erForm, memo: e.target.value })}
                  placeholder="예: 올리브영 1만원 쿠폰" className="mt-1 block w-full rounded-lg border border-stone-300 px-2 py-2 text-sm" />
              </label>
              <Button small disabled={!erForm.phone || !Number(erForm.amount)} onClick={async () => {
                if (!window.confirm(`${erForm.phone} 번호로 ${Number(erForm.amount).toLocaleString()}원을 지급한 것으로 기록할까요?`)) return;
                try {
                  await post("/api/admin/expert-rewards", { phone: erForm.phone, amount: Number(erForm.amount), memo: erForm.memo }, true);
                  setErForm({ phone: "", amount: "10000", memo: "" });
                  await load();
                } catch (e: any) { setErr(e.message); }
              }}>지급 기록</Button>
            </div>
            {expRewards.length > 0 && (
              <div className="mt-2 overflow-x-auto">
                <table className="w-full min-w-[480px] text-sm">
                  <thead>
                    <tr className="border-b border-stone-200 text-left text-xs text-stone-500">
                      <th className="p-2">전화번호</th><th className="p-2">금액</th><th className="p-2">일자</th><th className="p-2">메모</th><th className="p-2"></th>
                    </tr>
                  </thead>
                  <tbody>
                    {expRewards.map((r: any) => (
                      <tr key={r.id} className="border-b border-stone-100">
                        <td className="p-2 font-mono font-semibold">{formatPhone(r.phone)}</td>
                        <td className="p-2">{Number(r.amount).toLocaleString()}원</td>
                        <td className="p-2 text-stone-500">{r.paid_at}</td>
                        <td className="p-2 text-stone-600">{r.memo}</td>
                        <td className="p-2">
                          <button onClick={async () => {
                            if (!window.confirm(`${formatPhone(r.phone)} 지급 기록을 삭제할까요?\n잘못 입력했을 때만 삭제하세요.`)) return;
                            try { await api(`/api/admin/expert-rewards/${r.id}`, { method: "DELETE" }, true); await load(); }
                            catch (e: any) { setErr(e.message); }
                          }} className="text-xs font-semibold text-rose-500 hover:underline">삭제</button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        )}
        {experts.length === 0 ? (
          <p className="mt-4 text-center text-sm text-stone-400">아직 응답이 없습니다.</p>
        ) : (
          <div className="mt-3 overflow-x-auto">
            <table className="w-full min-w-[640px] text-sm">
              <thead>
                <tr className="border-b border-stone-200 bg-stone-50 text-left text-xs text-stone-500">
                  <th className="p-2.5">응답</th>
                  <th className="p-2.5">제출 일시</th>
                  <th className="p-2.5">교육 경력</th>
                  <th className="p-2.5">쓰기 경험</th>
                  <th className="p-2.5">지도 수준</th>
                  <th className="p-2.5">AI 사용</th>
                  <th className="p-2.5"></th>
                </tr>
              </thead>
              <tbody>
                {experts.map((r, i) => (
                  <tr key={r.id} className="border-b border-stone-100 hover:bg-stone-50">
                    <td className="p-2.5 font-semibold">{String.fromCharCode(65 + i)}</td>
                    <td className="p-2.5 text-stone-500">{r.submitted_at}</td>
                    <td className="p-2.5">{r.answers.career}</td>
                    <td className="p-2.5">{r.answers.writing_period}</td>
                    <td className="p-2.5">{Array.isArray(r.answers.level) ? r.answers.level.join(", ") : r.answers.level}</td>
                    <td className="p-2.5">{r.answers.ai_exp}{r.answers.ai_tools ? ` (${r.answers.ai_tools})` : ""}</td>
                    <td className="p-2.5">
                      <button onClick={() => setExpertDetail(r)} className="text-xs font-semibold text-crimson-600 hover:underline">상세</button>
                      <button onClick={async () => {
                        if (!window.confirm("이 전문가 응답을 삭제합니다 (테스트 응답 정리용).\n삭제 전 자동 백업이 만들어집니다. 계속할까요?")) return;
                        try { await api(`/api/admin/experts/${r.id}`, { method: "DELETE" }, true); await load(); }
                        catch (e: any) { setErr(e.message); }
                      }} className="ml-2 text-xs font-semibold text-rose-500 hover:underline">삭제</button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      {/* 지출 내역 */}
      <Card className="p-5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="font-bold">💰 지출 내역{expenses ? ` — 총 ${Number(expenses.total).toLocaleString()}원` : ""}</h2>
          {orCredits?.available && (
            <span className="text-xs text-stone-500">
              OpenRouter 사용 <b className="text-stone-700">${Number(orCredits.total_usage).toFixed(2)}</b>
              {" · 잔여 "}<b className="text-stone-700">${Number(orCredits.remaining).toFixed(2)}</b>
            </span>
          )}
        </div>
        <p className="mt-1 text-xs text-stone-400">전문가 사례는 🖋️ 전문가 검토 카드의 💸 지급 기록에서, 학습자 사례는 참여자 표의 '지급' 체크(1인 15,000원)로 자동 집계돼요. 여기에는 그 외 부수 지출만 입력하세요.</p>
        {!expenses ? (
          <p className="mt-3 text-xs text-stone-400">지출 API가 아직 활성화되지 않았습니다 (서버 재시작 후 사용 가능).</p>
        ) : (
          <>
            <div className="mt-2 flex flex-wrap gap-4 text-xs text-stone-500">
              {EXP_CATS.map(([k, label]) => (
                <span key={k}>{label}: <b className="text-stone-700">{Number(expenses.totals?.[k] ?? 0).toLocaleString()}원</b></span>
              ))}
            </div>
            <div className="mt-3 flex flex-wrap items-end gap-2">
              <label className="text-xs text-stone-500">구분
                <select value={expForm.category} onChange={(e) => setExpForm({ ...expForm, category: e.target.value })}
                  className="mt-1 block rounded-lg border border-stone-300 px-2 py-2 text-sm">
                  {EXP_INPUT_CATS.map(([k, label]) => <option key={k} value={k}>{label}</option>)}
                </select>
              </label>
              <label className="text-xs text-stone-500">금액(원)
                <input type="number" value={expForm.amount} onChange={(e) => setExpForm({ ...expForm, amount: e.target.value })}
                  className="mt-1 block w-28 rounded-lg border border-stone-300 px-2 py-2 text-sm" />
              </label>
              <label className="text-xs text-stone-500">일자(비우면 오늘)
                <input type="date" value={expForm.spent_at} onChange={(e) => setExpForm({ ...expForm, spent_at: e.target.value })}
                  className="mt-1 block rounded-lg border border-stone-300 px-2 py-2 text-sm" />
              </label>
              <label className="min-w-[160px] flex-1 text-xs text-stone-500">메모
                <input value={expForm.memo} onChange={(e) => setExpForm({ ...expForm, memo: e.target.value })}
                  placeholder="예: 1차 지급 — …8607 외 3명" className="mt-1 block w-full rounded-lg border border-stone-300 px-2 py-2 text-sm" />
              </label>
              <Button small disabled={!Number(expForm.amount)} onClick={async () => {
                try {
                  await post("/api/admin/expenses", { category: expForm.category, amount: Number(expForm.amount), memo: expForm.memo, spent_at: expForm.spent_at || null }, true);
                  setExpForm({ ...expForm, amount: "", memo: "" });
                  await load();
                } catch (e: any) { setErr(e.message); }
              }}>추가</Button>
            </div>
            {expenses.expenses.length > 0 && (
              <div className="mt-3 overflow-x-auto">
                <table className="w-full min-w-[520px] text-sm">
                  <thead>
                    <tr className="border-b border-stone-200 bg-stone-50 text-left text-xs text-stone-500">
                      <th className="p-2.5">일자</th><th className="p-2.5">구분</th><th className="p-2.5">금액</th><th className="p-2.5">메모</th><th className="p-2.5"></th>
                    </tr>
                  </thead>
                  <tbody>
                    {expenses.expenses.map((r: any) => (
                      <tr key={r.id} className="border-b border-stone-100">
                        <td className="p-2.5 text-stone-500">{r.spent_at}</td>
                        <td className="p-2.5">{EXP_CAT_LABEL[r.category] ?? r.category}</td>
                        <td className="p-2.5 font-semibold">{Number(r.amount).toLocaleString()}원</td>
                        <td className="p-2.5 text-stone-600">{r.memo}</td>
                        <td className="p-2.5">
                          <button onClick={async () => {
                            if (!window.confirm("이 지출 항목을 삭제할까요?")) return;
                            try { await api(`/api/admin/expenses/${r.id}`, { method: "DELETE" }, true); await load(); }
                            catch (e: any) { setErr(e.message); }
                          }} className="text-xs font-semibold text-rose-500 hover:underline">삭제</button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </>
        )}
      </Card>

      {/* 전문가 응답 상세 */}
      {expertDetail && (
        <Modal onClose={() => setExpertDetail(null)}>
          <div className="max-h-[75vh] overflow-y-auto">
            <p className="text-lg font-bold">전문가 응답 상세</p>
            <p className="mt-1 text-xs text-stone-400">제출: {expertDetail.submitted_at}</p>
            <p className="mt-2 text-sm text-stone-600">
              경력 {expertDetail.answers.career} · 쓰기 경험 {expertDetail.answers.writing_period} · 지도 {Array.isArray(expertDetail.answers.level) ? expertDetail.answers.level.join(", ") : expertDetail.answers.level} · 현재 활동 {expertDetail.answers.active} · AI {expertDetail.answers.ai_exp}
            </p>
            {[1, 2, 3, 4, 5, 6].map((no) => (
              <div key={no} className="mt-3 rounded-lg bg-stone-50 p-3 text-xs">
                <p className="font-bold">사례 {no}</p>
                <p className="mt-1">문법: {[1, 2, 3, 4, 5, 6, 7].map((k) => expertDetail.answers[`c${no}_ga${k}`] ?? "―").join(" · ")}</p>
                <p>이해: {[1, 2, 3, 4, 5].map((k) => expertDetail.answers[`c${no}_uc${k}`] ?? "―").join(" · ")}</p>
                {expertDetail.answers[`c${no}_ga_open`] && (
                  <p className="mt-1 whitespace-pre-wrap text-stone-600">✎ {expertDetail.answers[`c${no}_ga_open`]}</p>
                )}
              </div>
            ))}
            <div className="mt-3 rounded-lg bg-stone-50 p-3 text-xs">
              <p className="font-bold">교육적 활용 가능성</p>
              <p className="mt-1">{[1, 2, 3, 4, 5, 6].map((k) => expertDetail.answers[`ea${k}`] ?? "―").join(" · ")}</p>
            </div>
            {["open1", "open2", "open3", "app_hard", "app_reason"].map((k) =>
              expertDetail.answers[k] ? (
                <div key={k} className="mt-3">
                  <p className="text-xs font-bold text-stone-500">{
                    { open1: "서술형 1 (유용한 점)", open2: "서술형 2 (한계·개선점)", open3: "서술형 3 (병행 활용 유의점)",
                      app_hard: "부록: 어려운 문항 번호", app_reason: "부록: 이유·제안" }[k]
                  }</p>
                  <p className="mt-1 whitespace-pre-wrap rounded-lg bg-stone-50 p-3 text-xs">{expertDetail.answers[k]}</p>
                </div>
              ) : null
            )}
          </div>
        </Modal>
      )}

      {/* 위험 구역: 실수 방지를 위해 기본 접힘, 펼쳐야 버튼이 보임 */}
      <details className="rounded-2xl border border-stone-200 bg-white">
        <summary className="cursor-pointer select-none rounded-2xl px-5 py-3 text-sm text-stone-400 hover:bg-stone-50 list-none [&::-webkit-details-marker]:hidden">
          연구 종료 후 개인정보 파기 도구 ▸
        </summary>
        <div className="border-t border-stone-100 px-5 py-4">
          <p className="text-sm text-stone-500">
            사례 지급이 모두 끝난 뒤에만 실행하세요. 모든 전화번호가 참여 코드(P01, P02…)로 바뀌고,
            전화번호가 담긴 기존 백업 파일도 함께 파기됩니다. 되돌릴 수 없습니다.
          </p>
          <div className="mt-3">
            <Button small variant="danger" onClick={() => setReplaceOpen(true)}>전화번호 → 참여 코드 치환</Button>
          </div>
        </div>
      </details>

      {/* 치환 확인 */}
      {replaceOpen && (
        <Modal onClose={() => setReplaceOpen(false)}>
          <p className="text-lg font-bold">정말 치환할까요?</p>
          <p className="mt-2 text-sm leading-relaxed text-stone-600">
            전화번호 원본은 어디에도 남지 않습니다. 사례 지급이 끝났는지 다시 확인하세요.
            계속하려면 아래에 <b>치환</b>이라고 입력하세요.
          </p>
          <input
            value={replaceText} onChange={(e) => setReplaceText(e.target.value)}
            className="mt-3 w-full rounded-xl border border-stone-300 px-4 py-2.5"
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
              <p className="mt-1 text-xs text-stone-400">동의: {detail.participant.consented_at}</p>
              <p className="mt-2 text-sm text-stone-600">
                모국어 {detail.participant.first_language || "―"} · 학습 기간 {detail.participant.learn_period ? (LEARN_LABEL[detail.participant.learn_period] ?? detail.participant.learn_period) : "―"} · TOPIK {detail.participant.topik ? (TOPIK_LABEL[detail.participant.topik] ?? detail.participant.topik) : "―"}
              </p>
              {(() => {
                const tabs: { key: string; label: string }[] = [];
                if (detail.surveys?.pre) tabs.push({ key: "pre", label: "📝 사전 설문" });
                if (detail.surveys?.post) tabs.push({ key: "post", label: "📮 사후 설문" });
                (detail.sessions ?? []).forEach((s: any) =>
                  tabs.push({ key: `s${s.session_no}`, label: `✍️ 쓰기 ${s.session_no}` })
                );
                if (tabs.length === 0) {
                  return <p className="mt-3 text-sm text-stone-400">아직 활동 기록이 없습니다.</p>;
                }
                const activeSurvey =
                  detailTab === "pre" || detailTab === "post" ? detail.surveys[detailTab] : null;
                const activeSession = detailTab.startsWith("s")
                  ? (detail.sessions ?? []).find((s: any) => `s${s.session_no}` === detailTab)
                  : null;
                return (
                  <>
                    <div className="mt-4 flex flex-wrap gap-1.5 border-b border-stone-200 pb-2">
                      {tabs.map((tb) => (
                        <button key={tb.key} onClick={() => setDetailTab(tb.key)}
                          className={
                            "rounded-lg px-3 py-1.5 text-xs font-semibold transition " +
                            (detailTab === tb.key
                              ? "bg-crimson-600 text-white"
                              : "text-stone-500 hover:bg-stone-100")
                          }>
                          {tb.label}
                        </button>
                      ))}
                    </div>
                    <div className="mt-3">
                      {activeSurvey && (
                        <>
                          <p className="text-xs text-stone-400">제출: {activeSurvey.submitted_at}</p>
                          {content ? (() => {
                            const answers = Object.entries(activeSurvey.answers);
                            const knownAnswers = answers
                              .filter(([id]) => surveyItemMap[id])
                              .sort(([a], [b]) => surveyItemMap[a].order - surveyItemMap[b].order);
                            const unknownAnswers = answers.filter(([id]) => !surveyItemMap[id]);
                            return (
                              <div className="mt-2 space-y-2">
                                {knownAnswers.map(([id, value]) => {
                                  const item = surveyItemMap[id];
                                  return item.type === "open" ? (
                                    <div key={id}>
                                      <p className="text-xs text-stone-600">{item.order}. {item.ko}</p>
                                      <div className="mt-1 whitespace-pre-wrap rounded-lg bg-stone-50 px-3 py-2 text-xs">{String(value)}</div>
                                    </div>
                                  ) : (
                                    <div key={id} className="flex items-start justify-between gap-3">
                                      <p className="text-xs text-stone-600">{item.order}. {item.ko}</p>
                                      <span className="shrink-0 rounded-full bg-crimson-50 px-2 py-0.5 text-xs font-bold text-crimson-700">{String(value)}</span>
                                    </div>
                                  );
                                })}
                                {unknownAnswers.map(([id, value]) => (
                                  <div key={id} className="rounded bg-stone-50 px-2 py-1 text-xs">
                                    <span className="text-stone-400">{id}</span>{" "}
                                    <span className="font-semibold">{String(value).slice(0, 40)}</span>
                                  </div>
                                ))}
                              </div>
                            );
                          })() : (
                            <div className="mt-1 grid grid-cols-4 gap-1 text-xs">
                              {Object.entries(activeSurvey.answers).map(([id, v]) => (
                                <div key={id} className="rounded bg-stone-50 px-2 py-1">
                                  <span className="text-stone-400">{id}</span>{" "}
                                  <span className="font-semibold">{String(v).slice(0, 40)}</span>
                                </div>
                              ))}
                            </div>
                          )}
                        </>
                      )}
                      {activeSession && (
                        <>
                          <div className="flex items-center justify-between gap-2">
                            <p className="text-xs text-stone-400">
                              {activeSession.topic} · {activeSession.stage === "done" ? `완료 ${activeSession.completed_at}` : "진행 중"} · 메시지 {activeSession.messages.length}개
                            </p>
                            <button
                              onClick={async () => {
                                const no = activeSession.session_no;
                                if (!window.confirm(
                                  `쓰기 활동 ${no}을(를) 삭제합니다.\n` +
                                  `회차 번호가 꼬이지 않도록 ${no}회차 이후의 쓰기 활동과 사후 설문 응답도 함께 삭제됩니다.\n` +
                                  `참여자는 ${no}회차부터 다시 하게 됩니다.\n` +
                                  `삭제 전에 자동 백업이 만들어집니다. 계속할까요?`)) return;
                                try {
                                  await api(`/api/admin/participant/${detail.participant.id}/session/${no}`, { method: "DELETE" }, true);
                                  await openDetail(detail.participant.id);
                                  await load();
                                } catch (e: any) { setErr(e.message); }
                              }}
                              className="shrink-0 rounded-full border border-rose-200 px-2.5 py-0.5 text-xs font-semibold text-rose-600 hover:bg-rose-50">
                              이 활동 삭제
                            </button>
                          </div>
                          <div className="mt-2 space-y-1.5">
                            {activeSession.messages.map((m: any, i: number) => (
                              <div key={i} className={
                                "rounded-lg px-3 py-2 text-xs leading-relaxed whitespace-pre-wrap " +
                                (m.role === "user" ? "bg-crimson-50" : "bg-stone-50")
                              }>
                                <span className="font-bold text-stone-400">[{m.kind}]</span> {m.text}
                              </div>
                            ))}
                          </div>
                        </>
                      )}
                    </div>
                  </>
                );
              })()}
            </div>
          )}
        </Modal>
      )}
    </div>
  );
}
