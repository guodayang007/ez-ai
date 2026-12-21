import { Link } from 'react-router-dom'
import type { ExecutionDetail } from '../api'

/** 执行详情页上的调试入口：所有调试操作都在调试台页面里完成。 */
export function DebugPanel({ ex }: { ex: ExecutionDetail }) {
  const paused = ex.status === 'waiting_for_user'
  return (
    <div className={`card panel debug-entry${paused && ex.debug ? ' hot' : ''}`}>
      <div>
        <h2>调试台</h2>
        <div className="sub">
          {paused && ex.debug
            ? '执行已暂停、浏览器保持打开：去调试台查看现场、试定位、改步骤后继续。'
            : '查看每一步的页面现场（页面结构、iframe、条件逐项结果、浏览器报错），修改步骤并保存到编排草稿。'}
        </div>
      </div>
      <Link className={`btn${paused ? ' primary' : ''}`} to={`/executions/${ex.id}/debug`}>
        打开调试台
      </Link>
    </div>
  )
}
