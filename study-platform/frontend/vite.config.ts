import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  // 리버스 프록시(VPS)가 /assets 경로를 가로채는 문제 회피: 산출물을 /app/ 아래로
  build: { assetsDir: "app" },
  server: {
    proxy: { "/api": "http://localhost:8600" },
  },
});
