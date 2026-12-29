from typing import Any

from deepclaw.agent_registry import Agent


class RagAgent(Agent):
    """RAG 智能体。"""

    agent_id = "rag"
    name = "知识库问答"
    description = "基于知识库检索和生成"
    capabilities = frozenset(
        {"knowledge_base", "deep_thinking", "internet_search"}
    )
    allowed_state_keys = frozenset(
        {"index_names", "selected_skills", "internet_search", "deep_thinking"}
    )

    @classmethod
    def build_agent(
        cls,
        *,
        checkpointer: Any | None = None,
        store: Any | None = None,
        runtime_mode: str | None = None,
        backend_type: str | None = None,
    ) -> Any:
        """构建 RAG Agent 图。

        Args:
            checkpointer: LangGraph 检查点存储。
            store: LangGraph 长期存储。
            runtime_mode: RAG Agent 仅支持 standard。
            backend_type: 执行后端；RAG Agent 不使用该参数。

        Returns:
            已装配的 RAG Agent 图。
        """
        if runtime_mode not in {None, "standard"}:
            raise ValueError("RAG Agent 仅支持 standard 运行模式")

        from langchain.agents import create_agent

        from deepclaw.agents.rag.state import StateSchema
        from deepclaw.middleware.common import BusinessMiddleware
        from deepclaw.middleware.files import FileMiddleware
        from deepclaw.middleware.rag import RAGMiddleware
        from deepclaw.middleware.skill_selection import SkillSelectionMiddleware
        from deepclaw.tools.retriever import get_default_retriever
        from deepclaw.utils import get_chat_model

        model = get_chat_model(tags=["agent"])
        rewrite_model = get_chat_model(tags=["rag"])
        return create_agent(
            model=model,
            middleware=[
                RAGMiddleware(
                    vector_store=get_default_retriever,
                    rewrite_query=True,
                    model=rewrite_model,
                    retrieve_router=True,
                ),
                BusinessMiddleware(),
                SkillSelectionMiddleware(),
                FileMiddleware(),
            ],
            checkpointer=checkpointer,
            store=store,
            state_schema=StateSchema,
        )
