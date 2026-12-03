import { useEffect, useRef, useState } from 'react'

/** 6자리 번호를 입력해야 대시보드로 들어갈 수 있다. */
export default function Login({ onSuccess }) {
  const [pin, setPin] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const inputRef = useRef(null)

  useEffect(() => { inputRef.current?.focus() }, [])

  const submit = (e) => {
    e.preventDefault()
    if (pin.length !== 6 || busy) return
    setBusy(true)
    setError('')
    fetch('/api/auth/login', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ pin }),
    })
      .then(async (r) => {
        const d = await r.json().catch(() => ({}))
        if (r.ok && d.ok) { onSuccess(); return }
        setError(d.error || '로그인에 실패했습니다.')
        setPin('')
        inputRef.current?.focus()
      })
      .catch(() => setError('서버에 연결할 수 없습니다.'))
      .finally(() => setBusy(false))
  }

  return (
    <div className="login-screen">
      <form className="login-card" onSubmit={submit}>
        <h1 className="login-title">교정 일치도 분석</h1>
        <p className="login-desc">접속 번호 6자리를 입력하세요.</p>
        <input
          ref={inputRef}
          className="login-input"
          // 모바일에서 숫자 키패드가 바로 뜨도록 한다
          type="tel"
          inputMode="numeric"
          autoComplete="one-time-code"
          pattern="[0-9]*"
          maxLength={6}
          placeholder="******"
          value={pin}
          onChange={(e) => setPin(e.target.value.replace(/\D/g, '').slice(0, 6))}
        />
        <button type="submit" className="login-btn" disabled={pin.length !== 6 || busy}>
          {busy ? '확인 중...' : '입장'}
        </button>
        {error && <p className="login-error">{error}</p>}
      </form>
    </div>
  )
}
