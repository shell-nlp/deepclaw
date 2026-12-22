import { copyFile, mkdir, readdir, rename, stat, writeFile } from 'node:fs/promises'
import { readFileSync, createReadStream, existsSync } from 'node:fs'
import { createHash } from 'node:crypto'

// 分发源由客户端在配对后指定；先发布版本文件，最后原子替换清单。
const desktopRoot = new URL('../', import.meta.url)
const packageConfig = JSON.parse(readFileSync(new URL('package.json', desktopRoot), 'utf8'))
let version = packageConfig.version
if (!version) {
  const tauriConfig = JSON.parse(readFileSync(new URL('src-tauri/tauri.conf.json', desktopRoot), 'utf8'))
  version = tauriConfig.version
}
if (!version) throw new Error('无法读取版本号，请检查 desktop/package.json 或 desktop/src-tauri/tauri.conf.json。')
const filename = `DeepClaw-Setup-x64-${version}.exe`
const releaseDir = new URL('release/', desktopRoot)
const releaseTarget = new URL(filename, releaseDir)
const nsisDir = new URL('src-tauri/target/release/bundle/nsis/', desktopRoot)
const target = new URL('../.deepclaw/downloads/', desktopRoot)
const updates = new URL('updates/', target)
await mkdir(updates, { recursive: true })

/**
 * 定位待发布的安装包：优先 Tauri NSIS 产物，其次 release 目录中已命名的版本文件。
 */
async function findInstaller() {
  if (existsSync(nsisDir)) {
    const entries = await readdir(nsisDir)
    const tauriDefault = entries.filter((entry) => entry.endsWith(`_${version}_x64-setup.exe`)).sort()
    const exact = entries.filter((entry) => entry === filename)
    const candidate = tauriDefault[0] || exact[0]
    if (candidate) return new URL(candidate, nsisDir)
  }
  if (existsSync(releaseTarget)) return releaseTarget
  throw new Error(`未找到 ${version} 版本的安装包，请先执行 pnpm build && tauri build 生成 Tauri NSIS 安装程序。`)
}
/** 流式计算发布文件摘要，避免将安装包整体加载到内存。
 * Args:
 *   file: 待计算文件的 URL。
 */
async function checksum(file) {
  const hash = createHash('sha512')
  for await (const chunk of createReadStream(file)) hash.update(chunk)
  return hash.digest('base64')
}
const source = await findInstaller()
if (source.href !== releaseTarget.href) {
  await mkdir(releaseDir, { recursive: true })
  await copyFile(source, new URL(`${filename}.tmp`, releaseDir))
  await rename(new URL(`${filename}.tmp`, releaseDir), releaseTarget)
}
const sha512 = await checksum(releaseTarget)
const size = (await stat(releaseTarget)).size
if (existsSync(new URL(filename, updates)) && await checksum(new URL(filename, updates)) !== sha512) throw new Error('同一版本不能替换安装包，请递增 desktop/package.json 与 desktop/src-tauri/tauri.conf.json 中的版本后重新打包。')
await copyFile(releaseTarget, new URL(`${filename}.tmp`, updates))
await rename(new URL(`${filename}.tmp`, updates), new URL(filename, updates))
const blockmapCandidates = [new URL(`${source.href}.blockmap`), new URL(`${filename}.blockmap`, releaseDir)]
const blockmap = blockmapCandidates.find((candidate) => existsSync(candidate))
if (blockmap) {
  await copyFile(blockmap, new URL(`${filename}.blockmap.tmp`, updates))
  await rename(new URL(`${filename}.blockmap.tmp`, updates), new URL(`${filename}.blockmap`, updates))
}
await copyFile(releaseTarget, new URL('DeepClaw-Setup-x64.exe.tmp', target))
await rename(new URL('DeepClaw-Setup-x64.exe.tmp', target), new URL('DeepClaw-Setup-x64.exe', target))
// JSON 是 YAML 的兼容子集，直接生成兼容现有后端的更新清单。
const manifest = { version, files: [{ url: filename, sha512, size }], path: filename, sha512, releaseDate: new Date().toISOString() }
await writeFile(new URL('latest.yml.tmp', updates), JSON.stringify(manifest, null, 2))
await rename(new URL('latest.yml.tmp', updates), new URL('latest.yml', updates))
console.log(`安装包 ${version} 与更新清单已发布至 .deepclaw/downloads；未上传到外部服务。`)
