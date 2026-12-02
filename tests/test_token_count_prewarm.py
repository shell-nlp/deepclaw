"""Tokenizer 启动预热测试。"""

from deepclaw.utils import token_count


def test_prewarm_token_counter_uses_active_model(monkeypatch):
    """验证启动预热会实际调用一次 tokenizer 计数。

    Args:
        monkeypatch: pytest 提供的依赖替换工具。
    """
    calls = []

    def resolve_counter(**kwargs):
        """记录 tokenizer 解析参数并返回轻量计数器。

        Args:
            kwargs: 模型和编码参数。
        """
        calls.append(kwargs)
        return lambda text: len(text)

    monkeypatch.setattr(token_count, "_resolve_token_counter", resolve_counter)
    token_count.prewarm_token_counter(model_name="deepseek-flash")
    assert calls == [{"model_name": "deepseek-flash", "encoding_name": None}]
