/** 为 Windows x64 的 Desktop 发行包准备独立 site-packages，缓存按锁文件内容区分。 */
import { createHash } from 'node:crypto'
import { existsSync, readFileSync } from 'node:fs'
import { mkdir, mkdtemp, rename, rm } from 'node:fs/promises'
import { join } from 'node:path'
import { execFile } from 'node:child_process'
import { promisify } from 'node:util'

const lock = join(import.meta.dirname, 'requirements.lock')

/** 计算本次需要复制到安装包的依赖路径，不在版本库或用户数据库中写入构建缓存。 */
export function automationVendor(paths) {
  const digest = createHash('sha256').update(readFileSync(lock)).digest('hex')
  return join(paths.root, 'automation-python', digest)
}

/** 使用发行包内的 Python 安装锁定的二进制 wheel；全部成功后才发布缓存目录。 */
export async function prepareAutomation(paths) {
  const vendor = automationVendor(paths)
  if (existsSync(vendor)) return
  const parent = join(paths.root, 'automation-python')
  await mkdir(parent, { recursive: true })
  const staging = await mkdtemp(join(parent, 'prepare-'))
  try {
    const python = join(paths.runtime, 'primary-runtime', 'dependencies', 'python', 'python.exe')
    const args = ['-m', 'pip', 'install', '--disable-pip-version-check', '--no-input', '--only-binary=:all:',
      '--no-compile', '--require-hashes', '--target', staging, '-r', lock]
    // 国内镜像同步滞后时向官方源取同一版本，两个来源均须通过锁文件摘要校验。
    const run = promisify(execFile)
    try {
      await run(python, [...args, '--index-url', 'https://pypi.tuna.tsinghua.edu.cn/simple'], { windowsHide: true })
    } catch {
      await run(python, [...args, '--index-url', 'https://pypi.org/simple'], { windowsHide: true })
    }
    try { await rename(staging, vendor) }
    catch (error) { if (!existsSync(vendor)) throw error }
  } finally {
    await rm(staging, { recursive: true, force: true })
  }
}
