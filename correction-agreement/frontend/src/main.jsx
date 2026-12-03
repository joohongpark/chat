import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App.jsx'

// 앱이 놓인 경로. 루트면 '/', nginx 서브패스로 빌드하면 '/eval/'.
export const BASE = import.meta.env.BASE_URL

/** '/api/...' 를 앱이 놓인 경로 기준으로 바꾼다. 루트 배포면 그대로다. */
export function apiPath(path) {
  return path.startsWith('/api/') ? BASE.replace(/\/$/, '') + path : path
}

// 호출 지점이 스무 곳이라 fetch를 한 번 감싸 두 가지를 한곳에서 처리한다.
//   1) 서브패스 배포일 때 /api 앞에 접두사를 붙인다
//   2) 세션이 만료되면(401) 어느 화면에 있든 번호 입력으로 돌아간다
const originalFetch = window.fetch
window.fetch = (input, ...rest) => {
  const url = typeof input === 'string' ? apiPath(input) : input
  return originalFetch(url, ...rest).then((r) => {
    if (r.status === 401 && !String(url).includes('/api/auth/')) {
      window.location.reload()
    }
    return r
  })
}

createRoot(document.getElementById('root')).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
