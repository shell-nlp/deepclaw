from typing import Any, ClassVar

from langgraph.graph.state import CompiledStateGraph
from loguru import logger

from deepclaw.agent_registry import Agent
from deepclaw.agents.general.state import StateSchema
from deepclaw.agents.general.utils import SKILLS_VIRTUAL_ROOT, user_namespace_factory
from deepclaw.constant import (
    AGENT_VIRTUAL_PREFERENCES,
    HOME_PATH,
    SANDBOX_SHARED_AGENTS,
    SANDBOX_USER_AGENTS,
    SANDBOX_USER_SKILLS,
    SKILL_RUNTIME_PATH,
    WORKSPACE_PATH,
)
from deepclaw.settings import settings
from deepclaw.utils import count_message_tokens, get_chat_model


class GeneralAgent(Agent):
    """通用智能体。"""

    agent_id = "agent"
    name = "通用智能体"
    description = "通用工具调用、MCP 与深度思考"
    capabilities = frozenset({"mcp", "deep_thinking", "internet_search"})
    allowed_state_keys = frozenset(
        {
            "internet_search",
            "deep_thinking",
            "mcp_config",
            "knowledge_enabled",
            "index_names",
            "selected_skills",
            "device_id",
        }
    )
    is_default = True
    default_deep_agent: ClassVar[bool] = False
    runtime_modes = frozenset({"standard", "deep"})

    @classmethod
    def get_common_middleware(cls) -> list:
        """返回所有 Agent 可复用的通用中间件。

        Args:
            无。

        Returns:
            通用中间件实例列表。
        """
        from langchain.agents.middleware.human_in_the_loop import (
            HumanInTheLoopMiddleware,
        )

        from deepclaw.middleware import (
            BusinessMiddleware,
            CronMiddleware,
            MCPMiddleware,
            RecommendedQuestionsMiddleware,
        )
        from deepclaw.middleware.chart import ChartMiddleware
        from deepclaw.middleware.device_tools import DeviceToolsMiddleware

        def when_get_weather(request) -> bool:
            """判断天气工具调用是否需要人工审批。

            Args:
                request: 工具调用请求。
            """
            query = request.tool_call["args"].get("location", "")
            return query.startswith("南阳")

        return [
            RecommendedQuestionsMiddleware(),
            BusinessMiddleware(),
            CronMiddleware(),
            MCPMiddleware(),
            DeviceToolsMiddleware(),
            HumanInTheLoopMiddleware(
                interrupt_on={
                    "get_weather": {
                        "allowed_decisions": ["approve", "edit", "reject"],
                        "description": "工具执行等待批准",
                        "when": when_get_weather,
                    },
                    "ask_user": True,
                },
                description_prefix="工具执行等待批准",
            ),
            ChartMiddleware(),
        ]

    @classmethod
    def get_common_tools(cls) -> list:
        """返回所有 Agent 可复用的通用工具。

        Args:
            无。

        Returns:
            通用工具列表。
        """
        from deepclaw.tools import ask_user, get_weather
        # from deepclaw.tools import web_fetch
        from deepclaw.tools.retriever import retrieve_context

        return [
            get_weather,
            # web_fetch,  # 暂停向智能体注册网页抓取工具。
            ask_user,
            retrieve_context,
        ]

    @classmethod
    def build_agent(
        cls,
        *,
        checkpointer: Any | None = None,
        store: Any | None = None,
        runtime_mode: str | None = None,
        backend_type: str | None = None,
    ) -> CompiledStateGraph:
        """构建通用 Agent 图。

        Args:
            checkpointer: LangGraph 检查点存储。
            store: LangGraph 长期存储。
            runtime_mode: Thread 固定的运行模式，取值为 standard 或 deep。
            backend_type: 执行后端类型；为空时使用部署环境配置。

        Returns:
            已装配的通用 Agent 图。
        """

        resolved_runtime_mode = runtime_mode or (
            "deep" if cls.default_deep_agent else "standard"
        )
        if resolved_runtime_mode not in cls.runtime_modes:
            raise ValueError(f"不支持的 Agent 运行模式: {resolved_runtime_mode}")
        deep_agent = resolved_runtime_mode == "deep"
        resolved_backend_type = backend_type or settings.BACKEND_TYPE
        middleware = cls.get_common_middleware()
        from deepclaw.middleware.files import FileMiddleware

        middleware.append(FileMiddleware())
        agent_tools = cls.get_common_tools()

        skills = None
        memory = None
        model = get_chat_model()
        model.tags = ["agent"]

        backend = None

        if not WORKSPACE_PATH.exists():
            WORKSPACE_PATH.mkdir(parents=True, exist_ok=True)
        if resolved_backend_type == "opensandbox":
            from deepclaw.sandbox.open_sandbox import OpenSandbox
            from deepclaw.middleware.sandbox.opensandbox_kill import (
                OpenSandboxKillMiddleware,
            )

            # 注意：以下是 Docker 容器内路径（容器 OS 永远为 Linux），
            # 与宿主 OS 无关，不要替换为 WORKSPACE_PATH 等 host 路径。
            # 共用与个人技能会按用户物化到私有技能目录，避免共享挂载绕过停用开关。
            skills = [SANDBOX_USER_SKILLS]
            memory = [SANDBOX_SHARED_AGENTS, SANDBOX_USER_AGENTS]
            middleware.append(OpenSandboxKillMiddleware())
            backend = OpenSandbox()
            logger.info("使用 OpenSandbox 作为后端")
        elif resolved_backend_type == "cube_sandbox":
            from deepclaw.middleware.sandbox.cube_sandbox_kill import (
                CubeSandboxKillMiddleware,
            )
            from deepclaw.sandbox.cube_sandbox import CubeSandbox

            skills = [SANDBOX_USER_SKILLS]
            memory = [SANDBOX_SHARED_AGENTS, SANDBOX_USER_AGENTS]
            middleware.append(CubeSandboxKillMiddleware())
            backend = CubeSandbox()
            logger.info("使用 CubeSandbox 作为后端")
        elif resolved_backend_type == "local_shell":
            from deepclaw.sandbox.local_shell import DeepClawLocalShellBackend

            # 实际目录按运行用户动态解析，见下方 UserSkillsMiddleware。
            skills = [str(SKILL_RUNTIME_PATH)]
            memory = [str(WORKSPACE_PATH / "AGENTS.md")]
            backend = DeepClawLocalShellBackend(
                root_dir=HOME_PATH,
                virtual_mode=False,
                inherit_env=True,
            )
            logger.info("使用 DeepClawLocalShellBackend 作为后端")
        elif resolved_backend_type == "store":
            # 技能由运行前同步写入 store（见 AgentRunManager），这里只声明 SkillsMiddleware 的读取源。
            skills = [SKILLS_VIRTUAL_ROOT]
            logger.info("使用 StoreBackend 作为后端")

        from deepagents.backends import CompositeBackend, StoreBackend

        if resolved_backend_type == "store":
            backend = StoreBackend(namespace=user_namespace_factory)

        composite_backend = CompositeBackend(
            default=backend,
            routes={"/memories/": StoreBackend(namespace=user_namespace_factory)},
        )

        if settings.USE_TOOL_SEARCH:
            from deepclaw.middleware.tool_search import DeferredToolMiddleware

            # 设备权限按每次请求刷新，不进入延迟工具的持久化缓存。
            device_index = next(index for index, item in enumerate(middleware)
                                if type(item).__name__ == "DeviceToolsMiddleware")
            middleware.insert(device_index, DeferredToolMiddleware())

        if deep_agent:
            from deepclaw.middleware import SkillSelectionMiddleware
            from deepclaw.middleware.background_tasks import BackgroundTaskMiddleware
            from deepclaw.middleware.deep_agent_prompt import (
                DeepAgentPromptMiddleware,
            )

            middleware.extend(
                [
                    SkillSelectionMiddleware(),
                    DeepAgentPromptMiddleware(
                        include_background_task_prompt=settings.BACKGROUND_TASKS_ENABLED
                    ),
                ]
            )
            if settings.BACKGROUND_TASKS_ENABLED:
                middleware.append(BackgroundTaskMiddleware())
            if resolved_backend_type == "local_shell":
                from deepclaw.middleware.user_skills import UserSkillsMiddleware

                middleware.append(
                    UserSkillsMiddleware(
                        backend=composite_backend,
                        runtime_root=SKILL_RUNTIME_PATH,
                    )
                )
            logger.info("使用 DeepAgent")
            from deepagents import FilesystemPermission, create_deep_agent

            permissions = None
            if resolved_backend_type == "store":
                permissions = [
                    FilesystemPermission(
                        operations=["read", "write"],
                        paths=["/**"],
                        mode="allow",
                    )
                ]

            memory = list(memory or [])
            memory.append(AGENT_VIRTUAL_PREFERENCES)
            return create_deep_agent(
                model=model,
                tools=agent_tools,
                middleware=middleware,
                backend=composite_backend,
                skills=skills,
                memory=memory,
                checkpointer=checkpointer,
                store=store,
                state_schema=StateSchema,
                permissions=permissions,
            )

        logger.info("正在使用 ReactAgent")
        from langchain.agents import create_agent
        from deepclaw.middleware.context_compression import ContextCompressionMiddleware

        middleware.extend(
            [
                ContextCompressionMiddleware(
                    model=get_chat_model(),
                    # 达到模型最大输入上下文的 80% 时触发；优先使用上一条
                    # AIMessage 的 usage_metadata，缺失时回退本地 token 计数。
                    trigger=("fraction", 0.8),
                    token_counter=count_message_tokens,
                ),
            ]
        )
        return create_agent(
            model=model,
            tools=agent_tools,
            middleware=middleware,
            checkpointer=checkpointer,
            store=store,
            state_schema=StateSchema,
        )


if __name__ == "__main__":
    model = get_chat_model()
    for chunk in model.stream("1+1="):
        print(chunk)
