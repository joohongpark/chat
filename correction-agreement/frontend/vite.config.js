import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// 서브패스(예: nginx의 /eval/)로 서비스할 때는 빌드 시 BASE_PATH를 준다.
//   BASE_PATH=/eval/ npm run build
// 그러면 index.html이 /eval/assets/... 를 가리키고, 앱의 API 호출도 같은 접두사를 쓴다.
const base = process.env.BASE_PATH || '/'

// https://vite.dev/config/
export default defineConfig({
  base,
  plugins: [react()],
  // 리버스 프록시(VPS)가 /assets 경로를 가로채는 문제 회피: 산출물을 /app/ 아래로
  build: { assetsDir: 'app' },
  server: {
    proxy: {
      '/api': 'http://localhost:8502',
    },
  },
})
