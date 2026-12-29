"""后台任务存储抽象契约。"""

from __future__ import annotations

from typing import Protocol

from deepclaw.background_tasks.models import BackgroundTaskRecord


class BackgroundTaskStore(Protocol):
    """后台任务持久化抽象，业务运行器只依赖此契约。"""

    async def initialize(self) -> None:
        """幂等初始化存储结构。

        Args:
            无。
        """

    async def create_task(self, task: BackgroundTaskRecord) -> bool:
        """创建任务；重复主键返回 False。

        Args:
            task: 待写入的后台任务记录。
        """

    async def get_task(self, task_id: str) -> BackgroundTaskRecord | None:
        """按任务 ID 读取记录。

        Args:
            task_id: 后台任务 ID。
        """

    async def find_by_idempotency_key(self, key: str) -> BackgroundTaskRecord | None:
        """按幂等键查找已有任务。

        Args:
            key: 幂等键。
        """

    async def save_task(self, task: BackgroundTaskRecord) -> None:
        """保存任务记录的最新状态。

        Args:
            task: 后台任务记录。
        """

    async def touch_task(
        self,
        task_id: str,
        *,
        worker_id: str,
        heartbeat_at: float,
    ) -> None:
        """刷新本进程正在执行任务的租约心跳。

        Args:
            task_id: 后台任务 ID。
            worker_id: 当前执行进程标识。
            heartbeat_at: 最新心跳时间戳。
        """

    async def list_tasks_by_parent(
        self,
        parent_thread_id: str,
        owner_user_id: str,
        *,
        limit: int = 50,
    ) -> list[BackgroundTaskRecord]:
        """列出父 Thread 下属于指定用户的任务。

        Args:
            parent_thread_id: 父 Thread ID。
            owner_user_id: 任务所属用户 ID。
            limit: 最大返回数量。
        """

    async def claim_pending_notifications(
        self,
        parent_thread_id: str,
        owner_user_id: str,
        *,
        limit: int = 20,
    ) -> list[BackgroundTaskRecord]:
        """领取尚未投递给父代理的终态任务。

        Args:
            parent_thread_id: 父 Thread ID。
            owner_user_id: 任务所属用户 ID。
            limit: 最大领取数量。
        """

    async def recover_incomplete_tasks(self, *, stale_before: float | None = None) -> int:
        """将进程异常中断时遗留的活跃任务标记为已取消。

        Args:
            stale_before: 只恢复心跳早于该时间戳的任务；为空时恢复全部活跃任务。
        """

    async def close(self) -> None:
        """释放存储资源。

        Args:
            无。
        """