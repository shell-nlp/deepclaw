/** @type {import('next').NextConfig} */
const backendOrigin =
  process.env.DEEPCLAW_DEV_BACKEND_ORIGIN || 'http://127.0.0.1:7869'
const isDevelopment = process.env.NODE_ENV === 'development'

const nextConfig = {
  reactStrictMode: true,
  // 关闭 Next 服务自身的 gzip 压缩：dev 下 /api 经 rewrites 反代到 FastAPI，
  // 其 compression 中间件会缓冲 text/event-stream 的小分片，导致思考/工具
  // 事件攒到运行结束才一次性到达。SSE 响应本身也带 no-transform 与 X-Accel-Buffering。
  compress: false,
  ...(isDevelopment
    ? {
        async rewrites() {
          return [
            {
              source: '/api/:path*',
              destination: `${backendOrigin}/api/:path*`,
            },
            {
              source: '/charts/:path*',
              destination: `${backendOrigin}/charts/:path*`,
            },
          ]
        },
      }
    : {
        output: 'export',
      }),
}

module.exports = nextConfig
