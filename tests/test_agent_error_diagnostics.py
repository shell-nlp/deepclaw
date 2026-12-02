"""运行错误分类与连接池诊断测试。"""

from deepclaw.web_backend.agent.run_manager import _classify_agent_error


def test_database_pool_timeout_has_stable_code_and_reason():
    """验证连接池超时保留原始原因并生成稳定错误码。"""
    raw = "couldn't get a connection after 30.00 sec"
    code, message = _classify_agent_error(raw)
    assert code == "DATABASE_POOL_TIMEOUT"
    assert "数据库连接池繁忙" in message
    assert raw in message


def test_unknown_run_error_keeps_original_message():
    """验证未知错误不被改写成无信息的通用文案。"""
    code, message = _classify_agent_error("upstream model unavailable")
    assert code == "RUN_ERROR"
    assert message == "upstream model unavailable"
