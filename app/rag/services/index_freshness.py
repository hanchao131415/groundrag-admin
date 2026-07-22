"""根据已发布索引清单推导索引新鲜度，不触发任何构建操作。"""

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class IndexFreshnessResult:
    index_freshness: str
    needs_rebuild: bool
    freshness_reasons: tuple[str, ...]


class IndexFreshnessEvaluator:
    """纯状态机：调用方负责提供文档变化计数与当前配置指纹。"""

    @staticmethod
    def evaluate(
        *,
        manifest: Any,
        pending_document_changes: int,
        current_config_hash: str,
        build_state: str,
        check_failed: bool = False,
    ) -> IndexFreshnessResult:
        if build_state == "building":
            return IndexFreshnessResult("building", False, ())
        if build_state == "failed":
            return IndexFreshnessResult("failed", True, ("BUILD_FAILED",))
        if manifest is None:
            return IndexFreshnessResult("missing", True, ("INDEX_MISSING",))

        reasons = []
        if pending_document_changes > 0:
            reasons.append("DOCUMENTS_CHANGED")
        if manifest.config_hash != current_config_hash:
            reasons.append("CONFIG_CHANGED")
        if check_failed:
            reasons.append("FRESHNESS_CHECK_FAILED")
        if reasons:
            return IndexFreshnessResult("stale", True, tuple(reasons))
        return IndexFreshnessResult("current", False, ())
