import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  server: {
    host: true, // 같은 와이파이의 휴대폰에서도 접속할 수 있게 연다
    proxy: {
      // 화면이 /api/... 를 부르면 백엔드(8000번)로 대신 전달한다.
      // 덕분에 휴대폰은 5173번 주소 하나만 알면 된다.
      '/api': 'http://127.0.0.1:8000',
    },
  },
})
