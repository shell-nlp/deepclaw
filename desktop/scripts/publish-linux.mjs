import { copyFile, mkdir, readdir, rename, stat } from 'node:fs/promises'
import { createReadStream, existsSync } from 'node:fs'
import { createHash } from 'node:crypto'

// 将 Linux AppImage 发布到固定下载目录，供服务端安装包接口分发。
const desktopRoot = new URL('../', import.meta.url)
const filename = 'DeepClaw-linux-x64.AppImage'
const releaseDir = new URL('release/', desktopRoot)
const releaseTarget = new URL(filename, releaseDir)
const appImageDir = new URL('src-tauri/target/release/bundle/appimage/', desktopRoot)
const target = new URL('../.deepclaw/downloads/', desktopRoot)
const targetFile = new URL(filename, target)

/** 流式计算发布文件摘要，避免将安装包整体加载到内存。 */
async function checksum(file) {
  const hash = createHash('sha512')
  for await (const chunk of createReadStream(file)) hash.update(chunk)
  return hash.digest('base64')
}

/** 定位待发布的 Linux AppImage。 */
async function findAppImage() {
  if (existsSync(appImageDir)) {
    const entries = await readdir(appImageDir)
    const candidate = entries.filter(entry => entry.endsWith('.AppImage')).sort()[0]
    if (candidate) return new URL(candidate, appImageDir)
  }
  if (existsSync(releaseTarget)) return releaseTarget
  throw new Error('未找到 Linux AppImage，请先在 Linux 环境执行 pnpm package:linux 或 tauri build。')
}

const source = await findAppImage()
await mkdir(releaseDir, { recursive: true })
await mkdir(target, { recursive: true })
if (source.href !== releaseTarget.href) {
  await copyFile(source, new URL(`${filename}.tmp`, releaseDir))
  await rename(new URL(`${filename}.tmp`, releaseDir), releaseTarget)
}
if (existsSync(targetFile)) {
  const [sourceDigest, targetDigest] = await Promise.all([checksum(releaseTarget), checksum(targetFile)])
  if (sourceDigest !== targetDigest) {
    throw new Error('同一版本不能替换 Linux 安装包，请递增版本后重新打包。')
  }
}
await copyFile(releaseTarget, new URL(`${filename}.tmp`, target))
await rename(new URL(`${filename}.tmp`, target), targetFile)
const size = (await stat(targetFile)).size
console.log(`Linux 安装包 ${filename}（${(size / 1024 / 1024).toFixed(1)} MB）已发布至 .deepclaw/downloads。`)
