import { useCallback, useEffect, useRef, useState } from 'react'
import { apiPath } from './main.jsx'

const AUTO_QUEUES = [
  { key: '', label: '전체' },
  { key: '완전일치_후보', label: '완전일치 후보' },
  { key: '부분일치_후보', label: '부분일치 후보' },
  { key: '미탐지_후보', label: '미탐지 후보' },
  { key: '과잉수정_후보', label: '과잉수정 후보' },
  { key: '검토필요', label: '검토필요' },
]

/** 문장에서 해당 어절을 강조 표시 */
function HighlightedSentence({ sentence, word }) {
  if (!word) return <span>{sentence}</span>
  const idx = sentence.indexOf(word)
  if (idx < 0) return <span>{sentence}</span>
  return (
    <span>
      {sentence.slice(0, idx)}
      <mark className="err-word">{word}</mark>
      {sentence.slice(idx + word.length)}
    </span>
  )
}

// 본 분석 대상(3.6.2): gemma-4-31b-it, v1.4, RAG 조건. 페이지를 열면 바로 이 조합으로 판정을
// 시작할 수 있어야 하므로 기본값으로 고정한다. /api/models는 알파벳순이라 이 값이 첫 번째로
// 온다는 보장이 없다.
const MAIN_MODEL = 'gemma-4-31b-it'

export default function Judgment({ models }) {
  const [model, setModel] = useState(null)
  const [promptVersion, setPromptVersion] = useState('v1.4')
  const [condition, setCondition] = useState('rag')
  // 규칙 기반 직접 동일 사례를 일괄 확정한 뒤에는 최소 편집 동일 후보부터 검토한다.
  const [queue, setQueue] = useState('완전일치_후보')
  // 1차 판정이 전부 끝났으므로 기본은 재판정 모드
  const [recheckMode, setRecheckMode] = useState(true)
  const [categories, setCategories] = useState({})
  const [extraCategories, setExtraCategories] = useState({})
  const [procedure, setProcedure] = useState([])
  const [procedureOver, setProcedureOver] = useState([])
  const [tree, setTree] = useState(null)
  const [answers, setAnswers] = useState([])       // 이 사례에서 지금까지 고른 답
  const [lastJudged, setLastJudged] = useState(null)  // 되돌리기용
  const [flash, setFlash] = useState(null)            // 방금 확정한 범주를 잠깐 띄운다
  const [recent, setRecent] = useState([])            // 최근 판정한 문장 (다시 보기)
  const [manual, setManual] = useState(false)      // 절차 대신 범주를 직접 고르는 예외 모드
  const [progress, setProgress] = useState(null)
  const [reliability, setReliability] = useState(null)
  const [sentence, setSentence] = useState(null)   // 현재 문장과 그 사례 전부
  const [activeId, setActiveId] = useState(null)   // 지금 판정 중인 사례
  const [remaining, setRemaining] = useState(0)
  const [pendingCategory, setPendingCategory] = useState(null)
  const [note, setNote] = useState('')
  const [message, setMessage] = useState('')
  const [versions, setVersions] = useState([])
  const noteRef = useRef(null)

  useEffect(() => {
    fetch('/api/judgment/categories').then((r) => r.json()).then((d) => {
      setCategories(d.categories)
      setExtraCategories(d.extra_categories || {})
      setProcedure(d.procedure || [])
      setProcedureOver(d.procedure_over || [])
      setTree(d.tree || null)
    })
  }, [])

  useEffect(() => {
    if (models.length && !model) {
      setModel(models.includes(MAIN_MODEL) ? MAIN_MODEL : models[0])
    }
  }, [models, model])

  // 판정 사례가 실제로 있는 판본만 고를 수 있게 한다(하드코딩하면 새 판본이 누락된다)
  useEffect(() => {
    if (!model) return
    fetch(`/api/judgment/prompt-versions?model=${encodeURIComponent(model)}`)
      .then((r) => r.json())
      .then((v) => {
        setVersions(v)
        setPromptVersion((prev) => (v.includes(prev) ? prev : v[0] || prev))
      })
  }, [model])

  const loadProgress = useCallback(() => {
    if (!model) return
    const p = new URLSearchParams({ model, prompt_version: promptVersion, condition })
    fetch(`/api/judgment/progress?${p}`).then((r) => r.json()).then(setProgress)
    fetch(`/api/judgment/reliability?${p}`).then((r) => r.json()).then(setReliability)
    // 재판정 모드에서는 재판정 기록 기준의 최근 목록을 받는다
    fetch(`/api/judgment/recent?${p}&recheck=${recheckMode}`).then((r) => r.json()).then(setRecent)
  }, [model, promptVersion, condition, recheckMode])

  // 한 문장의 사례를 한꺼번에 불러온다. 오류가 둘인 문장은 함께 보아야
  // 챗봇이 두 오류를 한 항목으로 묶어 지적한 경우 등을 제대로 판정할 수 있다.
  const loadNext = useCallback(() => {
    if (!model) return
    const p = new URLSearchParams({
      model, prompt_version: promptVersion, condition, recheck: recheckMode,
    })
    if (queue) p.set('auto_candidate', queue)
    fetch(`/api/judgment/sentence?${p}`)
      .then((r) => r.json())
      .then((d) => {
        setRemaining(d.remaining)
        setSentence(d.sentence ? d : null)
        setActiveId(null)
        setPendingCategory(null)
        setAnswers([])
        setNote('')
      })
  }, [model, promptVersion, condition, queue, recheckMode])

  // 이미 판정한 문장으로 되돌아간다. 큐 순서와 무관하게 그 문장을 그대로 연다.
  const loadSentence = useCallback((sampleId, sentText) => {
    if (!model) return
    const p = new URLSearchParams({
      model, prompt_version: promptVersion, condition, recheck: recheckMode,
      sample_id: sampleId, sentence: sentText,
    })
    fetch(`/api/judgment/sentence?${p}`)
      .then((r) => r.json())
      .then((d) => {
        setRemaining(d.remaining)
        setSentence(d.sentence ? d : null)
        // 전부 판정된 문장이면 대기 목록이 비므로, 첫 사례를 직접 지정해 화면에 띄운다
        setActiveId(d.items && d.items.length ? d.items[0].id : null)
        setPendingCategory(null)
        setAnswers([])
        setNote('')
      })
  }, [model, promptVersion, condition, recheckMode])

  useEffect(() => { loadNext(); loadProgress() }, [loadNext, loadProgress])

  // 확정 알림은 잠시 뒤 스스로 사라진다
  useEffect(() => {
    if (!flash) return undefined
    const id = setTimeout(() => setFlash(null), 1600)
    return () => clearTimeout(id)
  }, [flash])

  // 판정할 사례: 사용자가 고른 것이 있으면 그것, 없으면 아직 판정 안 된 첫 사례.
  // ds_layer=1(문체 층위 교정)은 판정 대상이 아니므로 대기 목록에서 뺀다(부록 C.3(1)).
  const judgedKey = recheckMode ? 'recheck_category' : 'final_category'
  const noteKey = recheckMode ? 'recheck_note' : 'note'
  // 재판정 모드에서는 재판정 표본(in_recheck_sample=1)에 든 사례만 판정 대기에 올린다.
  // 같은 문장의 표본 밖 사례는 문맥 참고용으로 보여 주기만 한다 — 판정해도 907건 집계에
  // 들어가지 않아 진행률이 멈춘 것처럼 보였다(10/4 확인: 누적 178건이 표본 밖 판정).
  const inScope = (c) => !recheckMode || c.in_recheck_sample === 1
  const pending = sentence
    ? sentence.items.filter((c) => (
        !c[judgedKey] && c.ds_layer !== 1 && inScope(c)
        && (!queue || c.auto_candidate === queue)
      ))
    : []
  const current = sentence
    ? (sentence.items.find((c) => c.id === activeId) || pending[0] || null)
    : null
  // 이 문장에서 챗봇이 제안한 수정 전체(같은 제안이 여러 참조에 연결되면 한 번만)
  const chatEdits = sentence
    ? sentence.items.filter((c, i, arr) => (
        c.챗봇_고칠곳 && arr.findIndex((o) => (
          o.챗봇_고칠곳 === c.챗봇_고칠곳 && o.챗봇_이렇게써요 === c.챗봇_이렇게써요
        )) === i
      ))
    : []
  const isAlternateHonorific = current?.auto_reason?.startsWith('대체 위치 수정:') || false

  // 판정된 사례를 다시 열거나 같은 문장의 다른 사례로 이동하면 DB에 저장된 메모를
  // 입력란에 불러온다. 빈 문자열로만 초기화하면 메모가 저장되어 있어도 보이지 않고,
  // 재판정할 때 기존 메모를 의도치 않게 지울 수도 있다.
  useEffect(() => {
    // 재판정 메모는 별도 열(recheck_note)에 저장되어 1차 메모를 덮지 않는다
    setNote(recheckMode ? (current?.recheck_note || '') : (current?.note || ''))
  }, [current?.id, current?.note, current?.recheck_note, recheckMode])

  const submit = useCallback((category, subtype, extra = {}) => {
    if (!current) return
    fetch('/api/judgment/judge', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        case_id: current.id, category, subtype: subtype || null,
        note: note || null, recheck: recheckMode, ...extra,
      }),
    })
      .then((r) => r.json())
      .then((d) => {
        if (!d.ok) { setMessage(d.error); return }
        setMessage('')
        setPendingCategory(null)
        setAnswers([])
        setNote('')
        // 잘못 눌렀을 때 되돌릴 수 있도록 직전 판정을 기억해 둔다
        const label = subtype ? `${category} · ${subtype}` : category
        setLastJudged({ id: current.id, label })
        // 화면이 조용히 바뀌면 넘어간 줄 모르므로 확정 내용을 잠깐 띄운다
        setFlash({ label: extra.flag ? `${label} (${extra.flag})` : label, at: Date.now() })
        // 이 문장에 판정할 사례가 더 남았으면 화면을 유지한 채 다음 사례로 넘어간다
        const rest = sentence.items.filter(
          (c) => (
            c.id !== current.id && !c[judgedKey] && c.ds_layer !== 1 && inScope(c)
            && (!queue || c.auto_candidate === queue)
          ))
        if (rest.length) {
          setSentence({
            ...sentence,
            // 메모도 함께 넣어 둔다 — 범주만 갱신하면 방금 판정한 사례를 다시 열었을 때
            // 저장된 메모가 빈 칸으로 보인다(DB에는 있음)
            items: sentence.items.map((c) => (
              c.id === current.id
                ? { ...c, [judgedKey]: category, [noteKey]: note || null }
                : c)),
          })
          setActiveId(rest[0].id)
          setRemaining((n) => Math.max(0, n - 1))
          loadProgress()
        } else {
          loadNext()
          loadProgress()
        }
      })
  }, [current, note, recheckMode, sentence, judgedKey, noteKey, loadNext, loadProgress])

  // 이 사례에 적용할 절차: 말뭉치가 주석한 자리인지, 챗봇만 지적한 자리인지에 따라 갈린다
  const branch = current && current.어절_번호 == null ? 'overcorrection' : 'reference'
  const flow = tree ? tree[branch] : null

  // 지금까지 고른 답을 따라 내려가 현재 물어야 할 질문을 찾는다
  let node = null
  let nodeId = flow ? flow.start : null
  if (flow) {
    for (const a of answers) {
      const edge = flow.nodes[a.nodeId]?.[a.answer]
      nodeId = edge && edge.next ? edge.next : null
      if (!nodeId) break
    }
    node = nodeId ? flow.nodes[nodeId] : null
  }

  const answerStep = useCallback((yes) => {
    if (!flow || !node || !nodeId) return
    const key = yes ? 'yes' : 'no'
    const edge = node[key]
    const nextAnswers = [...answers, { nodeId, step: node.step, answer: key }]
    if (edge.next) {
      setAnswers(nextAnswers)
      return
    }
    const path = nextAnswers
      .map((a) => `${a.step}:${a.answer === 'yes' ? '예' : '아니오'}`)
      .join(' > ')
    submit(edge.category, edge.subtype, {
      flag: edge.flag || (isAlternateHonorific ? '대체_위치_수정' : null),
      decision_path: path,
    })
  }, [flow, node, nodeId, answers, submit, isAlternateHonorific])

  const undoLast = useCallback(() => {
    if (!lastJudged) return
    fetch('/api/judgment/undo', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ case_id: lastJudged.id, recheck: recheckMode }),
    })
      .then((r) => r.json())
      .then(() => {
        setLastJudged(null)
        setAnswers([])
        setActiveId(lastJudged.id)
        loadNext()
        loadProgress()
      })
  }, [lastJudged, recheckMode, loadNext, loadProgress])

  // 단축키. 절차 모드는 1=예 / 2=아니오, 되돌리기는 u, 한 단계 뒤로는 Backspace.
  // 직접 선택 모드에서는 예전처럼 1~3으로 범주와 세부 유형을 고른다.
  useEffect(() => {
    const onKey = (e) => {
      if (document.activeElement === noteRef.current) return
      if (!current) return

      if (e.key === 'u' && lastJudged) { undoLast(); return }

      if (!manual && flow) {
        if (e.key === 'Backspace' && answers.length) {
          e.preventDefault()
          setAnswers((a) => a.slice(0, -1))
          return
        }
        if (e.key === '1') answerStep(true)
        if (e.key === '2') answerStep(false)
        return
      }

      const cats = Object.keys(categories)
      if (!pendingCategory) {
        const i = ['1', '2', '3'].indexOf(e.key)
        if (i >= 0 && cats[i]) {
          const cat = cats[i]
          if (categories[cat].length === 0) submit(cat, null)
          else setPendingCategory(cat)
        }
      } else {
        const subs = categories[pendingCategory]
        const i = ['1', '2', '3'].indexOf(e.key)
        if (i >= 0 && subs[i]) submit(pendingCategory, subs[i])
        if (e.key === 'Escape') setPendingCategory(null)
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [categories, pendingCategory, current, submit, manual, flow, answers,  // eslint-disable-line react-hooks/exhaustive-deps
      answerStep, lastJudged, undoLast])

  // 링크는 fetch를 거치지 않으므로 접두사를 직접 붙인다
  const exportUrl = model
    ? apiPath(`/api/judgment/export?${new URLSearchParams({ model, prompt_version: promptVersion, condition })}`)
    : '#'

  return (
    <div>
      <div className="controls-row">
        <label>
          모델{' '}
          <select value={model || ''} onChange={(e) => setModel(e.target.value)}>
            {models.map((m) => <option key={m} value={m}>{m}</option>)}
          </select>
        </label>
        <label>
          프롬프트{' '}
          <select value={promptVersion} onChange={(e) => setPromptVersion(e.target.value)}>
            {(versions.length ? versions : [promptVersion]).map((v) => (
              <option key={v} value={v}>{v}</option>
            ))}
          </select>
        </label>
        <label>
          조건{' '}
          <select value={condition} onChange={(e) => setCondition(e.target.value)}>
            <option value="rag">rag (RAG 사용)</option>
            <option value="standalone">standalone (RAG 미사용)</option>
          </select>
        </label>
        <div className="mode-toggle" role="group" aria-label="판정 모드">
          <button type="button"
            className={'mode-btn' + (!recheckMode ? ' active' : '')}
            onClick={() => setRecheckMode(false)}>
            1차 판정
          </button>
          <button type="button"
            className={'mode-btn recheck' + (recheckMode ? ' active' : '')}
            onClick={() => setRecheckMode(true)}>
            재판정{progress?.recheck_total ? ` ${progress.recheck_done}/${progress.recheck_total}` : ''}
          </button>
        </div>
        <a href={exportUrl} className="export-link">CSV 내보내기</a>
      </div>

      {progress && (
        <>
          <div className="progress-bar">
            <div className="progress-fill"
              style={{ width: `${progress.total ? (progress.judged / progress.total) * 100 : 0}%` }} />
          </div>
          <div className="summary-row">
            <div className="metric">
              <div className="metric-label">판정 완료</div>
              <div className="metric-value">
                {progress.judged.toLocaleString()} / {progress.total.toLocaleString()}
              </div>
            </div>
            {progress.by_final.map((f) => (
              <div className="metric" key={`${f.final_category}-${f.final_subtype}`}>
                <div className="metric-label">
                  {f.final_category}{f.final_subtype ? ` · ${f.final_subtype}` : ''}
                </div>
                <div className="metric-value">{f.c.toLocaleString()}</div>
              </div>
            ))}
            {(progress.by_flag || []).map((f) => (
              <div className="metric flag-metric" key={f.flag}
                title="범주를 바꾸지 않는 부가 표시입니다. 결과에서 따로 보고합니다.">
                <div className="metric-label">표시 · {f.flag.replace(/_/g, ' ')}</div>
                <div className="metric-value">{f.c.toLocaleString()}</div>
              </div>
            ))}
            {progress.ds_total > 0 && (
              <div className="metric" title="구어/문어 문체 층위(DS) 교정 — 판정 대상에서 분리, 별도 집계">
                <div className="metric-label">문체 층위 · 별도 집계</div>
                <div className="metric-value">
                  {progress.ds_total.toLocaleString()}
                  <span className="muted"> (무수정 {progress.ds_untouched.toLocaleString()})</span>
                </div>
              </div>
            )}
          </div>
        </>
      )}

      {recheckMode && (
        <div className="recheck-banner">
          재판정 모드입니다. 1차 판정 결과는 표시되지 않습니다.
          {progress && ` 재판정 표본 ${progress.recheck_done}/${progress.recheck_total}건 완료.`}
          {reliability && reliability.n > 0 && (
            <> 현재 판정자 내 일치율 {(reliability.agreement * 100).toFixed(1)}%
              (κ = {reliability.kappa != null ? reliability.kappa.toFixed(3) : '—'}, n={reliability.n})</>
          )}
        </div>
      )}

      {procedure.length > 0 && (
        <details className="changelog">
          <summary>판정 절차 (부록 C.1)</summary>
          <p className="context-note">말뭉치가 고친 자리</p>
          <ol className="procedure-list">
            {procedure.map((step) => <li key={step}>{step.replace(/^[\d-]+단계\s+/, '')}</li>)}
          </ol>
          <p className="context-note">챗봇만 고친 자리 (과잉 수정 후보)</p>
          <ol className="procedure-list">
            {procedureOver.map((step) => <li key={step}>{step.replace(/^[\d-]+단계\s+/, '')}</li>)}
          </ol>
        </details>
      )}

      <div className="filters-row judge-queues">
        {AUTO_QUEUES.map((q) => {
          // 큐 전체(key === '')는 모든 auto_candidate의 합으로 완료/전체를 낸다.
          const stats = q.key
            ? [progress?.by_auto.find((a) => a.auto_candidate === q.key)].filter(Boolean)
            : (progress?.by_auto || [])
          // 재판정 모드에서는 재판정 표본 기준으로 남음/완료를 센다
          const total = stats.reduce((s, a) => s + (recheckMode ? (a.recheck_c || 0) : a.c), 0)
          const done = stats.reduce((s, a) => s + (recheckMode ? (a.recheck_judged || 0) : a.judged), 0)
          return (
            <button
              key={q.key || 'all'}
              type="button"
              className={queue === q.key ? 'model-btn active' : 'model-btn'}
              onClick={() => setQueue(q.key)}
              title={progress ? `이미 판정 ${done.toLocaleString()}건 / 전체 ${total.toLocaleString()}건` : undefined}
            >
              {q.label}
              {progress ? ` (${(total - done).toLocaleString()}건 남음${done ? ` · ${done.toLocaleString()}건 완료` : ''})` : ''}
            </button>
          )
        })}
      </div>

      {message && <p className="error-msg">{message}</p>}

      {/* 이미 판정한 문장으로 되돌아가는 통로. 다시 판정하면 덮어쓴다.
          재판정 모드에서도 자기 재판정을 고칠 수 있어야 한다 (1차 결과는 여전히 숨김). */}
      {recent.length > 0 && (
        <details className="changelog">
          <summary>최근 {recheckMode ? '재판정' : '판정'}한 문장 다시 보기 ({recent.length})</summary>
          <ul className="recent-list">
            {recent.map((s) => (
              <li key={`${s.표본_번호}|${s.문장}`}>
                <button type="button" className="recent-item"
                  onClick={() => loadSentence(s.표본_번호, s.문장)}>
                  <span className="recent-sent">{s.문장}</span>
                  <span className="recent-meta">표본 {s.표본_번호} · {s.n}건 판정</span>
                </button>
              </li>
            ))}
          </ul>
        </details>
      )}

      {/* 확정 알림 — 화면이 조용히 바뀌면 넘어간 줄 모른다 */}
      {flash && (
        <div className="flash-toast" role="status">
          <span className="flash-check">확정</span> {flash.label}
        </div>
      )}

      {!current ? (
        <p className="muted">
          {remaining === 0 ? '이 큐에 판정할 사례가 없습니다.' : '불러오는 중...'}
        </p>
      ) : (
        // key를 사례 id로 두면 사례가 바뀔 때마다 카드가 다시 그려져 등장 효과가 재생된다
        <div className="judge-card" key={current.id}>
          <div className="judge-meta">
            남은 사례 {remaining.toLocaleString()}건 · 표본 {sentence.sample_id}
            {sentence.items.length > 1 && ` · 이 문장의 사례 ${sentence.items.length}건`}
            {current.오류양상들 ? ` · 오류 양상 ${current.오류양상들}` : ''}
          </div>

          <div className="judge-sentence">
            <HighlightedSentence sentence={current.문장} word={current.원어절 || current.챗봇_고칠곳} />
          </div>

          {/* 이미 판정한 사례를 다시 열었을 때 — 기존 판정을 보여주고, 다시 답하면 덮어쓴다 */}
          {!recheckMode && current.final_category && (
            <div className="rejudge-banner">
              이 사례는 이미 <strong>
                {current.final_category}
                {current.final_subtype ? ` · ${current.final_subtype}` : ''}
                {current.flag ? ` (${current.flag.replace(/_/g, ' ')})` : ''}
              </strong>로 판정되어 있습니다
              {current.decision_path ? ` (${current.decision_path})` : ''}.
              아래 절차로 다시 답하면 덮어씁니다.
            </div>
          )}

          {/* 이 문장의 모든 사례를 한눈에 보여주고, 눌러서 판정 대상을 고를 수 있게 한다 */}
          {sentence.items.length > 1 && (
            <div className="case-strip">
              {sentence.items.map((c, i) => {
                const done = c[judgedKey]
                const active = c.id === current.id
                const ds = c.ds_layer === 1
                const outOfSample = !inScope(c)
                return (
                  <button
                    key={c.id}
                    type="button"
                    className={`case-chip${active ? ' active' : ''}${done || ds || outOfSample ? ' done' : ''}`}
                    disabled={ds || outOfSample}
                    title={ds ? '문체 층위(DS) 교정 — 판정 대상 아님, 별도 집계'
                      : outOfSample ? '재판정 표본 밖 사례 — 문맥 참고용, 판정 불필요' : undefined}
                    onClick={() => { setActiveId(c.id); setPendingCategory(null) }}
                  >
                    <span className="case-no">{i + 1}</span>
                    <span className="case-edit">
                      {c.원어절 ? `${c.원어절} → ${c.교정어절 || '(삭제)'}` : `과잉: ${c.챗봇_고칠곳}`}
                    </span>
                    <span className="case-state">{ds ? '문체·제외' : outOfSample ? '표본 밖' : (done || c.auto_candidate)}</span>
                  </button>
                )
              })}
            </div>
          )}

          {sentence.reference && sentence.reference.length > 0 && (
            <div className="judge-ref-all">
              <span className="judge-col-title">이 문장의 참조 교정 전체</span>
              {sentence.reference.map((e) => (
                <span key={e.어절_번호} className="ref-inline">
                  <span className="from">{e.원어절}</span>
                  <span className="arrow"> → </span>
                  <span className="to">{e.교정어절 === '' ? '(삭제)' : e.교정어절}</span>
                </span>
              ))}
            </div>
          )}

          {/* 한 문장에 오류가 여럿이면 다른 자리를 챗봇이 어떻게 고쳤는지 알아야 판정할 수 있다.
              재판정 모드에서는 표본 밖 사례를 열 수 없으므로 문장의 챗봇 제안을 모두 보여준다 */}
          {sentence.items.length > 1 && (
            <div className="judge-ref-all chat">
              <span className="judge-col-title">이 문장의 챗봇 제안 전체</span>
              {chatEdits.length ? chatEdits.map((e) => (
                <span key={`${e.챗봇_고칠곳}>${e.챗봇_이렇게써요}`} className="ref-inline">
                  <span className="from">{e.챗봇_고칠곳}</span>
                  <span className="arrow"> → </span>
                  <span className="to">{e.챗봇_이렇게써요 || '(제시 없음)'}</span>
                </span>
              )) : <span className="muted">챗봇이 이 문장에서 고친 곳 없음</span>}
            </div>
          )}

          {sentence.context && sentence.context.length > 1 && (
            <details className="context-details">
              <summary>학습자 원문 문맥 보기 (같은 표본 {sentence.context.length}문장)</summary>
              <p className="context-note">
                말뭉치의 참조 교정은 아래 글 전체를 보고 이루어진 판단입니다. 챗봇은 문장 하나만 보고
                교정하므로, 판정이 애매할 때 이 문맥이 근거가 됩니다.
              </p>
              <ol className="context-list">
                {sentence.context.map((s, i) => (
                  <li key={i} className={s === current.문장 ? 'context-current' : undefined}>{s}</li>
                ))}
              </ol>
            </details>
          )}

          <div className="judge-compare">
            <div className="judge-col">
              <div className="judge-col-title">참조 교정 (말뭉치)</div>
              {current.원어절 ? (
                <div className="judge-edit">
                  <span className="from">{current.원어절}</span>
                  <span className="arrow"> → </span>
                  <span className="to">{current.교정어절 || '(삭제)'}</span>
                  {current.교정어절_원주석 !== current.교정어절 && (
                    <div className="raw-annot">원주석: {current.교정어절_원주석 || '(삭제)'}</div>
                  )}
                </div>
              ) : (
                <span className="muted">해당 위치에 주석된 참조 오류 없음</span>
              )}
            </div>
            <div className="judge-col">
              <div className="judge-col-title">챗봇 제안</div>
              {current.챗봇_고칠곳 ? (
                <div className="judge-edit">
                  <span className="from">{current.챗봇_고칠곳}</span>
                  <span className="arrow"> → </span>
                  <span className="to">{current.챗봇_이렇게써요 || '(제시 없음)'}</span>
                </div>
              ) : (
                <span className="muted">챗봇이 이 오류를 지적하지 않음</span>
              )}
            </div>
          </div>

          <div className="judge-auto">
            자동 후보: <strong>{current.auto_candidate}</strong> — {current.auto_reason}
            {current.similarity != null && ` (유사도 ${current.similarity})`}
            <div className="auto-caveat">
              자동 분류는 검토 순서를 정하는 참고 정보입니다. 최종 범주는 표 3-7 기준으로 직접 확정하세요.
            </div>
          </div>

          {/* 지금까지 답한 단계 — 눌러서 그 지점으로 되돌아갈 수 있다 */}
          {!manual && answers.length > 0 && (
            <div className="answer-trail">
              {answers.map((a, i) => (
                <button
                  key={a.nodeId}
                  type="button"
                  className="answer-crumb"
                  title="이 단계로 되돌아갑니다"
                  onClick={() => setAnswers(answers.slice(0, i))}
                >
                  {a.step} {a.answer === 'yes' ? '예' : '아니오'}
                </button>
              ))}
            </div>
          )}

          <div className="judge-actions">
            {!manual && node ? (
              <>
                <div className="step-question">
                  {/* 어느 절차를 타고 있는지 보여준다 — 챗봇만 고친 자리는 표 3-7 구조상
                      과잉 수정 여부만 가릴 수 있어서, 라벨이 없으면 왜 결과가 과잉 수정뿐인지
                      헷갈린다 */}
                  <span className={`branch-label${branch === 'overcorrection' ? ' over' : ''}`}>
                    {branch === 'overcorrection'
                      ? '챗봇만 고친 자리 — 과잉 수정 여부 판정'
                      : '말뭉치가 고친 자리'}
                  </span>
                  <span className="step-no">{node.step}</span>
                  <span className="step-text">{node.question}</span>
                  {node.hint && <div className="step-hint">{node.hint}</div>}
                </div>
                <button type="button" className="judge-btn yes" onClick={() => answerStep(true)}>
                  <kbd>1</kbd> 예
                </button>
                <button type="button" className="judge-btn no" onClick={() => answerStep(false)}>
                  <kbd>2</kbd> 아니오
                </button>
                {answers.length > 0 && (
                  <button type="button" className="judge-btn cancel"
                    onClick={() => setAnswers((a) => a.slice(0, -1))}>
                    한 단계 뒤로
                  </button>
                )}
              </>
            ) : !pendingCategory ? (
              <>
                <span className="pending-label">범주를 직접 고릅니다</span>
                {[...Object.keys(categories), ...Object.keys(extraCategories)].map((cat, i) => {
                  const subs = categories[cat] || extraCategories[cat] || []
                  return (
                    <button
                      key={cat}
                      type="button"
                      className="judge-btn"
                      onClick={() => {
                        if (subs.length === 0) submit(cat, null)
                        else setPendingCategory(cat)
                      }}
                    >
                      <kbd>{i + 1}</kbd> {cat}
                    </button>
                  )
                })}
              </>
            ) : (
              <>
                <span className="pending-label">{pendingCategory} 세부 유형:</span>
                {(categories[pendingCategory] || extraCategories[pendingCategory] || []).map((sub, i) => (
                  <button key={sub} type="button" className="judge-btn"
                    onClick={() => submit(pendingCategory, sub)}>
                    <kbd>{i + 1}</kbd> {sub}
                  </button>
                ))}
                <button type="button" className="judge-btn cancel"
                  onClick={() => setPendingCategory(null)}>
                  <kbd>Esc</kbd> 취소
                </button>
              </>
            )}
          </div>

          <div className="judge-extra">
            {isAlternateHonorific && (
              <button
                type="button"
                className="link-btn"
                title="같은 높임법 불일치를 말뭉치와 다른 위치에서 해결한 대안 교정"
                onClick={() => submit('부분 일치', '표현 선택 차이', {
                  flag: '대체_위치_수정',
                  decision_path: '대체 위치 수정: 같은 높임법 불일치를 다른 위치에서 해결',
                })}
              >
                표현 선택 차이로 확정
              </button>
            )}
            <button
              type="button"
              className="link-btn"
              onClick={() => { setManual((m) => !m); setAnswers([]); setPendingCategory(null) }}
            >
              {manual ? '판정 절차로 돌아가기' : '절차에 맞지 않는 사례 — 범주 직접 선택'}
            </button>
            {/* 자동 대조가 대응을 놓쳤거나 말뭉치 주석이 이상한 사례는 여기서 빼 둔다.
                드문 예외를 절차의 질문으로 매번 묻지 않기 위한 통로다. */}
            <button
              type="button"
              className="link-btn"
              title="자동 대조가 잘못 짝지었거나 말뭉치 주석이 이상해 판정할 수 없는 사례"
              onClick={() => submit('검토 필요', null, { decision_path: '판정 보류' })}
            >
              판정 보류 (검토 필요)
            </button>
            {lastJudged && (
              <button type="button" className="link-btn undo" onClick={undoLast}>
                <kbd>u</kbd> 직전 판정 취소 ({lastJudged.label})
              </button>
            )}
          </div>

          <input
            ref={noteRef}
            type="text"
            className="judge-note"
            placeholder={recheckMode ? '재판정 메모 (선택 — 1차 메모와 별도 저장)' : '메모 (선택)'}
            value={note}
            onChange={(e) => setNote(e.target.value)}
          />
        </div>
      )}

      {!recheckMode && progress && progress.judged > 0 && (
        <div className="recheck-setup">
          <RecheckSetup model={model} promptVersion={promptVersion} condition={condition}
            onDone={loadProgress} progress={progress} reliability={reliability} />
        </div>
      )}
    </div>
  )
}

function RecheckSetup({ model, promptVersion, condition, onDone, progress, reliability }) {
  const [ratio, setRatio] = useState(0.25)
  const [seed, setSeed] = useState(42)
  const [result, setResult] = useState(null)

  const run = () => {
    fetch('/api/judgment/recheck-sample', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ model, prompt_version: promptVersion, condition, ratio, seed }),
    })
      .then((r) => r.json())
      .then((d) => { setResult(d); onDone() })
  }

  return (
    <details className="changelog">
      <summary>판정자 내 신뢰도 검증 (재판정 표본 추출)</summary>
      <p>
        1차 판정을 마치고 일정 기간이 지난 뒤 전체의 20~30%를 무작위 재판정하여 판정자 내 일치도를
        산출합니다(논문 3.6.2). 표본은 1차 판정 범주별로 층화 추출합니다.
      </p>
      <div className="controls-row">
        <label>
          비율{' '}
          <input type="number" step="0.05" min="0.05" max="1" value={ratio}
            onChange={(e) => setRatio(parseFloat(e.target.value))} style={{ width: 70 }} />
        </label>
        <label>
          시드{' '}
          <input type="number" value={seed} onChange={(e) => setSeed(parseInt(e.target.value, 10))}
            style={{ width: 70 }} />
        </label>
        <button type="button" onClick={run}>재판정 표본 추출</button>
      </div>
      {result && (
        <p>추출 완료: 판정완료 {result.판정완료}건 중 {result.재판정표본}건 (비율 {result.비율}, 시드 {result.seed})</p>
      )}
      {progress.recheck_total > 0 && (
        <p>재판정 진행: {progress.recheck_done} / {progress.recheck_total}건</p>
      )}
      {reliability && reliability.n > 0 && (
        <>
          <p>
            판정자 내 일치율 {(reliability.agreement * 100).toFixed(1)}% ·
            Cohen's κ = {reliability.kappa != null ? reliability.kappa.toFixed(3) : '—'} (n={reliability.n})
          </p>
          <div className="table-scroll">
          <table className="confusion">
            <thead>
              <tr><th>1차 \ 재판정</th>{Object.keys(reliability.confusion[0] || {})
                .filter((k) => k !== '1차').map((k) => <th key={k}>{k}</th>)}</tr>
            </thead>
            <tbody>
              {reliability.confusion.map((row) => (
                <tr key={row['1차']}>
                  <th>{row['1차']}</th>
                  {Object.keys(row).filter((k) => k !== '1차').map((k) => <td key={k}>{row[k]}</td>)}
                </tr>
              ))}
            </tbody>
          </table>
          </div>
        </>
      )}
    </details>
  )
}
