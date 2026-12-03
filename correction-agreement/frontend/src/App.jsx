import { useCallback, useEffect, useState } from 'react'
import Judgment from './Judgment.jsx'
import Login from './Login.jsx'
import './App.css'

function PairCard({ pair, compareLabel }) {
  return (
    <div className="pair-card">
      <div className="pair-header">
        <strong>[{pair.sample_id}] {pair.sentence}</strong>
        <span className="pair-meta"> (등급 {pair.grade ?? '?'} / 오류어절 {pair.error_word_count ?? '?'}개)</span>
      </div>
      <div className="pair-columns">
        <div className="pair-col">
          <div className="pair-col-title">챗봇 (조건 A: 프롬프트 + RAG)</div>
          {pair.chatbot ? (
            <>
              <pre className="response-text">{pair.chatbot.response}</pre>
              <details>
                <summary>
                  RAG 검색 결과 보기{!pair.chatbot.rag_examples && ' (검색된 사례 없음)'}
                </summary>
                <pre className="response-text">{pair.chatbot.rag_examples || '(검색된 유사 사례 없음)'}</pre>
              </details>
            </>
          ) : (
            <span className="muted">(미완료)</span>
          )}
        </div>
        <div className="pair-col">
          <div className="pair-col-title">{compareLabel}</div>
          {pair.generic ? (
            <pre className="response-text">{pair.generic.response}</pre>
          ) : (
            <span className="muted">(미완료)</span>
          )}
        </div>
      </div>

      <div className="reference-box">
        <div className="pair-col-title">말뭉치 참조 교정 (정답 준거)</div>
        {pair.reference && pair.reference.length > 0 ? (
          <ul className="ref-list">
            {pair.reference.map((e) => (
              <li key={e.어절_번호}>
                <span className="from">{e.원어절}</span>
                <span className="arrow"> → </span>
                <span className="to">{e.교정어절 === '' ? '(삭제)' : e.교정어절}</span>
                {e.교정어절_원주석 !== e.교정어절 && e.교정어절 !== '' && (
                  <span className="raw-annot"> (원주석 {e.교정어절_원주석})</span>
                )}
                {e.오류양상들 && <span className="raw-annot"> · {e.오류양상들}</span>}
              </li>
            ))}
          </ul>
        ) : (
          <span className="muted">(참조 교정 정보 없음)</span>
        )}

        {pair.context && pair.context.length > 1 && (
          <details className="context-details">
            <summary>학습자 원문 문맥 보기 (같은 표본 {pair.context.length}문장)</summary>
            <p className="context-note">
              말뭉치의 참조 교정은 아래 글 전체를 보고 이루어진 판단입니다. 챗봇은 문장 하나만 보고
              교정하므로, 두 조건의 교정이 갈릴 때 이 문맥이 판단 근거가 됩니다.
            </p>
            <ol className="context-list">
              {pair.context.map((s, i) => (
                <li key={i} className={s === pair.sentence ? 'context-current' : undefined}>{s}</li>
              ))}
            </ol>
          </details>
        )}
      </div>
    </div>
  )
}

function DetectionPanel({ title, data }) {
  if (!data) return null
  return (
    <>
      <h2>{title}</h2>
      <div className="summary-row">
        <div className="metric">
          <div className="metric-label">Precision</div>
          <div className="metric-value">{data.precision != null ? data.precision.toFixed(3) : '—'}</div>
        </div>
        <div className="metric">
          <div className="metric-label">Recall</div>
          <div className="metric-value">{data.recall != null ? data.recall.toFixed(3) : '—'}</div>
        </div>
        <div className="metric">
          <div className="metric-label">F1</div>
          <div className="metric-value">{data.f1 != null ? data.f1.toFixed(3) : '—'}</div>
        </div>
        <div className="metric">
          <div className="metric-label">TP / FP / FN</div>
          <div className="metric-value" style={{ fontSize: 16 }}>
            {data.tp} / {data.fp} / {data.fn}
          </div>
        </div>
        <div className="metric">
          <div className="metric-label">시스템 실패 / 파싱 실패</div>
          <div className="metric-value" style={{ fontSize: 16 }}>
            {data.system_failures} / {data.parse_failures}
          </div>
        </div>
      </div>
    </>
  )
}

export default function App() {
  // null = 확인 중, false = 번호 입력 필요, true = 입장
  const [authed, setAuthed] = useState(null)

  useEffect(() => {
    fetch('/api/auth/status')
      .then((r) => r.json())
      .then((d) => setAuthed(!!d.authenticated))
      .catch(() => setAuthed(false))
  }, [])

  if (authed === null) return <div className="app"><p className="muted">확인 중...</p></div>
  if (!authed) return <Login onSuccess={() => setAuthed(true)} />
  return <Dashboard onLogout={() => setAuthed(false)} />
}

function Dashboard({ onLogout }) {
  const [models, setModels] = useState([])
  const [model, setModel] = useState(null)
  const [versions, setVersions] = useState([])
  const [chatbotVersion, setChatbotVersion] = useState(null)
  const [grades, setGrades] = useState([])
  const [gradeFilter, setGradeFilter] = useState('')
  const [onlyPairs, setOnlyPairs] = useState(true)
  const [summary, setSummary] = useState(null)
  const [detection, setDetection] = useState(null)
  const [detectionB, setDetectionB] = useState(null)
  const [compareTargets, setCompareTargets] = useState([])
  const [compare, setCompare] = useState('generic')
  const [pairs, setPairs] = useState({ total: 0, limit: 20, offset: 0, items: [] })
  const [changelog, setChangelog] = useState({})
  const [autoRefresh, setAutoRefresh] = useState(false)
  // 판정(표 3-7)이 본 분석이므로 페이지를 열면 바로 그 화면으로 진입한다.
  const [tab, setTab] = useState('judge')
  const [searchInput, setSearchInput] = useState('')
  const [search, setSearch] = useState('')
  const [page, setPage] = useState(0)
  const PAGE_SIZE = 20

  // 검색어는 300ms 디바운스 후 실제 필터에 반영
  useEffect(() => {
    const id = setTimeout(() => setSearch(searchInput), 300)
    return () => clearTimeout(id)
  }, [searchInput])

  // 필터가 바뀌면 1페이지로 리셋
  useEffect(() => {
    setPage(0)
  }, [model, chatbotVersion, onlyPairs, gradeFilter, search, compare])

  useEffect(() => {
    fetch('/api/models').then((r) => r.json()).then(setModels)
    fetch('/api/changelog').then((r) => r.json()).then(setChangelog)
    fetch('/api/compare-targets').then((r) => r.json()).then(setCompareTargets)
  }, [])

  useEffect(() => {
    if (models.length && !model) setModel(models[0])
  }, [models, model])

  useEffect(() => {
    if (!model) return
    fetch(`/api/prompt-versions?model=${encodeURIComponent(model)}`)
      .then((r) => r.json())
      .then((v) => {
        setVersions(v)
        setChatbotVersion((prev) => (v.includes(prev) ? prev : v[v.length - 1]))
      })
    fetch(`/api/grades?model=${encodeURIComponent(model)}`).then((r) => r.json()).then(setGrades)
  }, [model])

  const loadData = useCallback(() => {
    if (!model || !chatbotVersion) return
    fetch(`/api/summary?model=${encodeURIComponent(model)}&chatbot_version=${encodeURIComponent(chatbotVersion)}`)
      .then((r) => r.json())
      .then(setSummary)
    const base = `model=${encodeURIComponent(model)}&chatbot_version=${encodeURIComponent(chatbotVersion)}`
    fetch(`/api/detection-metrics?${base}&condition=rag`)
      .then((r) => r.json())
      .then(setDetection)
    // 조건 B는 챗봇과 출력 형식이 같으므로 동일 지표를 산출할 수 있다
    fetch(`/api/detection-metrics?${base}&condition=standalone`)
      .then((r) => r.json())
      .then((d) => setDetectionB(d && (d.tp + d.fp + d.fn) > 0 ? d : null))
      .catch(() => setDetectionB(null))
    const params = new URLSearchParams({
      model, chatbot_version: chatbotVersion, only_pairs: onlyPairs, compare,
      limit: PAGE_SIZE, offset: page * PAGE_SIZE,
    })
    if (gradeFilter) params.set('grade', gradeFilter)
    if (search) params.set('q', search)
    fetch(`/api/pairs?${params}`).then((r) => r.json()).then(setPairs)
  }, [model, chatbotVersion, onlyPairs, gradeFilter, search, page, compare])

  useEffect(() => {
    loadData()
  }, [loadData])

  useEffect(() => {
    if (!autoRefresh) return undefined
    const id = setInterval(loadData, 30000)
    return () => clearInterval(id)
  }, [autoRefresh, loadData])

  return (
    <div className="app">
      <div className="app-header">
        <h1>교정 일치도 분석</h1>
        <button
          type="button"
          className="logout-btn"
          onClick={() => {
            fetch('/api/auth/logout', { method: 'POST' }).finally(onLogout)
          }}
        >
          잠금
        </button>
      </div>

      <div className="tab-row">
        <button type="button" className={tab === 'judge' ? 'tab-btn active' : 'tab-btn'}
          onClick={() => setTab('judge')}>판정 (표 3-7, gemma v1.4 본 분석)</button>
        <button type="button" className={tab === 'monitor' ? 'tab-btn active' : 'tab-btn'}
          onClick={() => setTab('monitor')}>배치 모니터링</button>
      </div>

      {tab === 'judge' ? <Judgment models={models} /> : (
      <>
      <div className="model-row">
        {models.map((m) => (
          <button
            key={m}
            type="button"
            className={m === model ? 'model-btn active' : 'model-btn'}
            onClick={() => setModel(m)}
          >
            {m}
          </button>
        ))}
      </div>

      {versions.length > 0 && (
        <div className="controls-row">
          <label>
            챗봇 프롬프트 버전 (범용 조건과 비교할 대상){' '}
            <select value={chatbotVersion || ''} onChange={(e) => setChatbotVersion(e.target.value)}>
              {versions.map((v) => (
                <option key={v} value={v}>{v}</option>
              ))}
            </select>
          </label>
        </div>
      )}

      {chatbotVersion && (
        <details className="changelog">
          <summary>챗봇 프롬프트 {chatbotVersion} 변경 이력</summary>
          <p>{changelog[chatbotVersion] || '(기록 없음)'}</p>
        </details>
      )}
      <details className="changelog">
        <summary>범용 조건이란?</summary>
        <p>{changelog.generic}</p>
      </details>

      {summary && (
        <div className="summary-row">
          <div className="metric">
            <div className="metric-label">성공</div>
            <div className="metric-value">{summary.success.toLocaleString()}</div>
          </div>
          <div className="metric">
            <div className="metric-label">실패</div>
            <div className="metric-value">{summary.failed.toLocaleString()}</div>
          </div>
          <div className="metric">
            <div className="metric-label">대기</div>
            <div className="metric-value">{summary.pending.toLocaleString()}</div>
          </div>
          <div className="metric">
            <div className="metric-label">누적 예상 비용</div>
            <div className="metric-value">${summary.cost.toFixed(4)}</div>
          </div>
        </div>
      )}
      {summary && (
        <div className="progress-bar">
          <div
            className="progress-fill"
            style={{ width: `${summary.total ? ((summary.success + summary.failed) / summary.total) * 100 : 0}%` }}
          />
        </div>
      )}

      {detection && (
        <details className="changelog">
          <summary>오류 위치 탐지 지표는 무엇을 측정하나요?</summary>
          <p>
            챗봇이 "고칠 곳"으로 지적한 어절과 말뭉치 오류 주석 어절을 대조해 Recall/Precision/F1을 계산합니다.
            <strong> 오류의 위치를 찾았는지</strong>만 측정하고, 찾은 위치의 수정 표현이 정답과 같은지는 측정하지
            않습니다(그건 사람이 판정하는 완전일치/부분일치/불일치의 몫입니다). 빈 응답(시스템 실패)은
            미탐지(FN)에 넣지 않고 별도로 집계합니다. 조건 B는 챗봇과 출력 형식이 같으므로 같은 지표를
            적용할 수 있지만, 범용 조건은 자유 서술형이라 적용하지 않습니다.
          </p>
        </details>
      )}
      <DetectionPanel title="오류 위치 탐지 지표 — 조건 A (프롬프트 + RAG)" data={detection} />
      <DetectionPanel title="오류 위치 탐지 지표 — 조건 B (동일 프롬프트, RAG 미적용)" data={detectionB} />

      <h2>문장별 응답 비교</h2>

      <div className="filters-row">
        <label>
          비교 대상{' '}
          <select value={compare} onChange={(e) => setCompare(e.target.value)}>
            {compareTargets.map((t) => (
              <option key={t.key} value={t.key}>{t.label}</option>
            ))}
          </select>
        </label>
        <label>
          <input type="checkbox" checked={onlyPairs} onChange={(e) => setOnlyPairs(e.target.checked)} />
          두 조건 모두 완료된 문장만 보기
        </label>
        <label>
          등급 필터{' '}
          <select value={gradeFilter} onChange={(e) => setGradeFilter(e.target.value)}>
            <option value="">(전체)</option>
            {grades.map((g) => (
              <option key={g} value={g}>{g}</option>
            ))}
          </select>
        </label>
        <label>
          검색{' '}
          <input
            type="text"
            placeholder="문장 또는 응답 내용 검색"
            value={searchInput}
            onChange={(e) => setSearchInput(e.target.value)}
            style={{ minWidth: 220 }}
          />
        </label>
        <label>
          <input type="checkbox" checked={autoRefresh} onChange={(e) => setAutoRefresh(e.target.checked)} />
          자동 새로고침 (30초)
        </label>
        <button type="button" onClick={loadData}>지금 새로고침</button>
      </div>

      <div className="pagination-row">
        <span>
          {pairs.total.toLocaleString()}건 중 {pairs.total === 0 ? 0 : page * PAGE_SIZE + 1}
          –{Math.min((page + 1) * PAGE_SIZE, pairs.total)}
        </span>
        <button type="button" disabled={page === 0} onClick={() => setPage((p) => Math.max(0, p - 1))}>
          이전
        </button>
        <span>페이지 {page + 1} / {Math.max(1, Math.ceil(pairs.total / PAGE_SIZE))}</span>
        <button
          type="button"
          disabled={(page + 1) * PAGE_SIZE >= pairs.total}
          onClick={() => setPage((p) => p + 1)}
        >
          다음
        </button>
      </div>

      {pairs.items.map((p) => (
        <PairCard key={`${p.sample_id}-${p.sentence}`} pair={p} compareLabel={pairs.compare_label} />
      ))}

      {pairs.items.length === 0 && <p className="muted">표시할 결과가 없습니다.</p>}
      </>
      )}
    </div>
  )
}
