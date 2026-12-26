import type { DesktopBridge, LocalTask } from '../../shared/protocol'

const names: Record<string, string> = { read: '读取文件', write: '写入文件', edit: '精确编辑', shell: '运行命令', grep: '搜索内容', find: '查找文件', ls: '浏览目录', list_files: '浏览目录', read_file: '读取文件', write_file: '写入文件', run_command: '运行命令' }
const statuses: Record<string, string> = { queued: '等待自动执行', awaiting_approval: '等待你确认', running: '正在执行', succeeded: '已完成', failed: '执行失败', cancelled: '已取消', rejected: '已拒绝', uncertain: '需要核对', pending: '等待设备接收' }

/** 读取任务参数中的第一个非空字符串。
 * Args:
 *   value: 原始参数值。
 */
function textValue(value: unknown): string {
  return typeof value === 'string' ? value : ''
}

/** 把任务转换为用户可快速判断的自然语言摘要。
 * Args:
 *   task: 本机任务。
 */
function taskSummary(task: LocalTask): { headline: string; detail: string } {
  const args = task.arguments
  const path = textValue(args.path) || textValue(args.cwd) || '未提供路径'
  const operation = task.operation
  if (operation === 'shell' || operation === 'run_command') {
    const command = textValue(args.command) || textValue(args.program) || '运行命令'
    return { headline: '在本机执行命令', detail: `${path} · ${command}` }
  }
  if (operation === 'grep') return { headline: '搜索本机文件内容', detail: `${path} · “${textValue(args.pattern) || '未提供模式'}”` }
  if (operation === 'find') return { headline: '查找本机文件', detail: `${path} · ${textValue(args.pattern) || '未提供模式'}` }
  if (operation === 'edit') {
    const edits = Array.isArray(args.edits) ? args.edits.length : 0
    return { headline: '精确修改本机文件', detail: `${path} · ${edits} 处替换` }
  }
  if (operation === 'write' || operation === 'write_file') {
    const size = textValue(args.content).length
    return { headline: '写入本机文件', detail: `${path} · ${size} 个字符` }
  }
  if (operation === 'read' || operation === 'read_file') return { headline: '读取本机文件', detail: path }
  return { headline: names[operation] || operation, detail: path }
}

/** 渲染真实本机任务、可读审批摘要和执行输出；Args: tasks 任务列表, busy 提交状态, act 本机操作入口。 */
export function TaskList({ tasks, busy, act }: { tasks: LocalTask[]; busy: boolean; act: (action: (bridge: DesktopBridge) => Promise<void>) => Promise<boolean> }) {
  return <section className="task-panel" id="execution-records"><div className="section-heading"><div><h3>执行记录</h3><p>每一次本机操作，都有据可查。</p></div><span className="count">{tasks.length} 条</span></div>
    {!tasks.length ? <div className="empty-tasks"><span className="empty-line"/><p>还没有执行任务</p><small>回到聊天，选择这台设备并发送一个需要本机处理的任务。</small></div> : tasks.map(task => {
      const summary = taskSummary(task)
      return <article className="task" key={task.task_id} data-status={task.status}>
        <div className="task-title"><strong>{names[task.operation] || task.operation}</strong><span>{statuses[task.status] || task.status}</span></div>
        <div className="task-summary" role="status"><strong>{summary.headline}</strong><span title={summary.detail}>{summary.detail}</span>{task.approval === 'automatic' && <small className="task-auto">自动执行</small>}</div>
        {(task.operation === 'shell' || task.operation === 'run_command') && textValue(task.arguments.command || task.arguments.program) && <pre className="task-command">{textValue(task.arguments.command || task.arguments.program)}</pre>}
        {task.status === 'awaiting_approval' && <><details className="task-parameter-details"><summary>核对完整参数</summary><pre className="task-arguments">{JSON.stringify(task.arguments, null, 2)}</pre></details><div className="task-actions"><button className="secondary" disabled={busy} onClick={() => void act(bridge => bridge.decide(task.task_id, false))}>拒绝</button><button className="primary" disabled={busy} onClick={() => void act(bridge => bridge.decide(task.task_id, true))}>允许此次操作</button></div></>}
        {task.status === 'uncertain' && <p className="task-uncertain-help">任务在中断前后是否已经执行无法确认。请先查看结果，不要直接重复执行；必要时重新同步设备状态后再处理。</p>}
        {['running', 'queued'].includes(task.status) && <button className="text-button danger" disabled={busy} onClick={() => void act(bridge => bridge.cancel(task.task_id))}>停止任务</button>}
        {(task.output || task.result) && <details><summary>查看结果</summary>{task.output && <pre>{task.output}</pre>}{task.result && <pre>{JSON.stringify(task.result, null, 2)}</pre>}</details>}
      </article>
    })}
  </section>
}
