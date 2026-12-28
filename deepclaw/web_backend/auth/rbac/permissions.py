"""受保护功能的 RBAC 权限目录。

每个目录项都对应后端真实使用 require_permission 的路由；未加权限守卫的功能不能
出现在目录里，避免 UI 显示可控、服务端却不执行鉴权。
"""

from deepclaw.web_backend.auth.rbac.schemas import (
    RbacPermissionDefinitionResponse,
    RbacPermissionRuleResponse,
)

PERMISSION_DEFINITIONS = (
    RbacPermissionDefinitionResponse(
        code="system.usage.view",
        group="系统管理",
        name="查看使用概览",
        description="查看当前在线用户数、今日问答次数和本月问答次数。",
        rules=[
            RbacPermissionRuleResponse(path="/api/system/usage/overview", action="read"),
            RbacPermissionRuleResponse(path="/api/system/usage/accounts", action="read"),
        ],
    ),
    RbacPermissionDefinitionResponse(
        code="system.feedback.view",
        group="系统管理",
        name="查看回答反馈",
        description="查看用户对回答的点赞与点踩记录。",
        rules=[
            RbacPermissionRuleResponse(path="/api/system/chat-feedback", action="read"),
            RbacPermissionRuleResponse(
                path="/api/system/chat-feedback/delete", action="write"
            ),
        ],
    ),

    RbacPermissionDefinitionResponse(
        code="logs.view",
        group="日志管理",
        name="查看系统日志",
        description="查询和查看脱敏后的系统日志及链路详情。",
        rules=[RbacPermissionRuleResponse(path="/api/system/logs", action="read")],
    ),
    RbacPermissionDefinitionResponse(
        code="sso.manage",
        group="系统管理",
        name="配置单点登录",
        description="新增、修改和测试 OIDC 单点登录提供方。",
        rules=[
            RbacPermissionRuleResponse(path="/api/auth/sso/config", action="read"),
            RbacPermissionRuleResponse(path="/api/auth/sso/config", action="write"),
        ],
    ),
    RbacPermissionDefinitionResponse(
        code="chat.view",
        group="聊天",
        name="查看聊天",
        description="查看自己的聊天历史、运行状态和消息。",
        rules=[RbacPermissionRuleResponse(path="/api/agui/*", action="read")],
    ),
    RbacPermissionDefinitionResponse(
        code="chat.manage",
        group="聊天",
        name="使用聊天",
        description="发送消息、继续或取消运行，并删除自己的会话。",
        rules=[RbacPermissionRuleResponse(path="/api/agui/*", action="write")],
    ),
    RbacPermissionDefinitionResponse(
        code="chat.feedback",
        group="聊天",
        name="评价回答",
        description="对回答点赞或点踩，并记录反馈给管理员。",
        rules=[
            RbacPermissionRuleResponse(path="/api/chat/feedback", action="read"),
            RbacPermissionRuleResponse(path="/api/chat/feedback", action="write"),
        ],
    ),
    RbacPermissionDefinitionResponse(
        code="files.view",
        group="聊天",
        name="读取聊天文件",
        description="查看自己的文件、收藏与清理设置，搜索或下载文件。",
        rules=[RbacPermissionRuleResponse(path="/api/files", action="read")],
    ),
    RbacPermissionDefinitionResponse(
        code="files.manage",
        group="聊天",
        name="写入聊天文件",
        description="上传、收藏和删除本人文件，保存智能体产物及设置自动清理。",
        rules=[RbacPermissionRuleResponse(path="/api/files", action="write")],
    ),
    RbacPermissionDefinitionResponse(
        code="schedules.view",
        group="能力与连接",
        name="查看定时任务",
        description="查看自己的定时任务、通知和结果文件。",
        rules=[RbacPermissionRuleResponse(path="/api/schedules", action="read")],
    ),
    RbacPermissionDefinitionResponse(
        code="schedules.manage",
        group="能力与连接",
        name="管理定时任务",
        description="创建、修改、启停和删除自己的定时任务，并删除通知。",
        rules=[RbacPermissionRuleResponse(path="/api/schedules", action="write")],
    ),
    RbacPermissionDefinitionResponse(
        code="agent.config.manage",
        group="能力与连接",
        name="配置智能体",
        description="配置全局执行后端和新对话默认运行模式。",
        rules=[RbacPermissionRuleResponse(path="/api/agent/config", action="manage")],
    ),
    RbacPermissionDefinitionResponse(
        code="mcp.use",
        group="能力与连接",
        name="使用 MCP",
        description="在聊天中连接 MCP 服务并调用其工具。",
        rules=[RbacPermissionRuleResponse(path="/agent/tools/mcp", action="use")],
    ),
    RbacPermissionDefinitionResponse(
        code="mcp.manage",
        group="能力与连接",
        name="管理 MCP",
        description="配置、测试和启停对所有用户生效的 MCP 服务。",
        rules=[RbacPermissionRuleResponse(path="/agent/tools/mcp", action="manage")],
    ),
    RbacPermissionDefinitionResponse(
        code="knowledge.view",
        group="知识库",
        name="查看知识库",
        description="查看知识库、文档与切片。",
        rules=[RbacPermissionRuleResponse(path="/api/rag/*", action="read")],
    ),
    RbacPermissionDefinitionResponse(
        code="knowledge.manage",
        group="知识库",
        name="管理知识库",
        description="创建知识库、上传文件、修改与删除内容。",
        rules=[RbacPermissionRuleResponse(path="/api/rag/*", action="write")],
    ),
    RbacPermissionDefinitionResponse(
        code="skills.view",
        group="能力与连接",
        name="查看技能",
        description="查看当前可用的技能包。",
        rules=[RbacPermissionRuleResponse(path="/api/agent/*", action="read")],
    ),
    RbacPermissionDefinitionResponse(
        code="skills.manage",
        group="能力与连接",
        name="管理技能",
        description="上传和删除技能包。",
        rules=[RbacPermissionRuleResponse(path="/api/agent/*", action="write")],
    ),
    RbacPermissionDefinitionResponse(
        code="channels.view",
        group="能力与连接",
        name="查看渠道",
        description="查看渠道绑定与消息任务。",
        rules=[RbacPermissionRuleResponse(path="/api/channels/*", action="read")],
    ),
    RbacPermissionDefinitionResponse(
        code="channels.manage",
        group="能力与连接",
        name="管理渠道",
        description="创建、编辑、删除渠道绑定并处理消息任务。",
        rules=[RbacPermissionRuleResponse(path="/api/channels/*", action="write")],
    ),
    RbacPermissionDefinitionResponse(
        code="devices.view",
        group="能力与连接",
        name="查看设备",
        description="查看已配对设备与设备任务。",
        rules=[RbacPermissionRuleResponse(path="/api/devices/*", action="read")],
    ),
    RbacPermissionDefinitionResponse(
        code="devices.manage",
        group="能力与连接",
        name="管理设备",
        description="配对、撤销设备并取消设备任务。",
        rules=[RbacPermissionRuleResponse(path="/api/devices/*", action="write")],
    ),
    RbacPermissionDefinitionResponse(
        code="users.view",
        group="用户管理",
        name="查看用户",
        description="查看系统用户列表和账号资料。",
        rules=[RbacPermissionRuleResponse(path="/api/auth/users/*", action="read")],
    ),
    RbacPermissionDefinitionResponse(
        code="users.manage",
        group="用户管理",
        name="管理用户",
        description="创建、编辑、停用、删除用户及重置密码。",
        rules=[RbacPermissionRuleResponse(path="/api/auth/users/*", action="write")],
    ),
    RbacPermissionDefinitionResponse(
        code="roles.view",
        group="角色管理",
        name="查看角色",
        description="查看角色目录、角色权限与授权策略。",
        rules=[RbacPermissionRuleResponse(path="/api/auth/rbac/*", action="read")],
    ),
    RbacPermissionDefinitionResponse(
        code="roles.manage",
        group="角色管理",
        name="管理角色",
        description="新建角色、配置权限和维护授权策略。",
        rules=[RbacPermissionRuleResponse(path="/api/auth/rbac/*", action="write")],
    ),
    RbacPermissionDefinitionResponse(
        code="models.view",
        group="模型管理",
        name="查看模型",
        description="查看模型目录和模型详情。",
        rules=[
            RbacPermissionRuleResponse(path="/api/models", action="read"),
            RbacPermissionRuleResponse(path="/api/models/catalog", action="read"),
        ],
    ),
    RbacPermissionDefinitionResponse(
        code="models.manage",
        group="模型管理",
        name="管理模型",
        description="新增、编辑、删除、测试和切换模型。",
        rules=[RbacPermissionRuleResponse(path="/api/models", action="write")],
    ),
)


def list_permission_definitions() -> list[RbacPermissionDefinitionResponse]:
    """返回具有实际后端守卫的权限目录。

    Returns:
        按代码定义顺序排列的受保护功能权限。
    """
    return list(PERMISSION_DEFINITIONS)


def allowed_permission_pairs() -> set[tuple[str, str]]:
    """返回目录项映射的真实 Casbin 路径动作白名单。

    Returns:
        角色权限 API 可写入的路径动作集合。
    """
    return {
        (rule.path, rule.action)
        for definition in PERMISSION_DEFINITIONS
        for rule in definition.rules
    }


def matches_rule_path(rule_path: str, request_path: str) -> bool:
    """按 Casbin keyMatch 语义判断路径是否命中规则。

    Args:
        rule_path: 策略中的路径规则，支持结尾通配符星号。
        request_path: 具体请求路径。

    Returns:
        bool: 命中时返回真。
    """
    if rule_path.endswith("*"):
        return request_path.startswith(rule_path[:-1])
    return rule_path == request_path
