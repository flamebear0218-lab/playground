import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";

// 개발 중(npm run dev): /api 요청은 파이썬 서버(8000번)로 넘긴다.
// 로고 그림은 저장소의 assets 폴더를 그대로 쓴다 (/logo_dark.png 처럼).
export default defineConfig({
  plugins: [react()],
  publicDir: "../assets",
  server: { proxy: { "/api": "http://localhost:8000" } },
  test: { environment: "node" },
});
