"""Search / stats / traces service 层测试。

这些 service 是纯 Python 业务逻辑(部门名解析、DB 聚合、缓存分支),
不依赖 faiss/torch,适合单测。rag_runtime 用 monkeypatch 打桩。

覆盖重点:
- SearchService._department_names: 超管 ['*'] vs 普通用户部门名列表 vs 无部门空列表
- SearchService.search/chat: 503 未就绪、缓存命中短路、正常 retrieve/ask 流程
- stats.dashboard / traces.list_traces/trace_stats/get_trace: 空数据 + 正常数据 + detail_json 解析
"""

from collections.abc import AsyncIterator
from datetime import datetime
from typing import Any, Dict, Optional

import pytest
from fastapi import HTTPException
from tortoise import Tortoise

from app.models import Dept, RAGEvalSample, RAGQueryLog, User, UserDepartment
from app.models.enums import RAGQueryStatus
from app.rag.services.rag_runtime import rag_runtime
from app.rag.services.search import SearchService


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
async def database() -> AsyncIterator[None]:
    await Tortoise.init(
        config={
            "connections": {"sqlite": "sqlite://:memory:"},
            "apps": {
                "models": {
                    "models": ["app.models.admin", "app.models.rag"],
                    "default_connection": "sqlite",
                }
            },
        }
    )
    await Tortoise.generate_schemas()
    try:
        yield
    finally:
        await Tortoise.close_connections()
        await Tortoise._reset_apps()


@pytest.fixture(autouse=True)
def _reset_runtime_state(monkeypatch):
    """每个测试前后清理 rag_runtime 的运行时状态,避免互相污染。

    is_ready 是只读 property,无法直接 setattr 到实例;通过替换类上的
    property descriptor 实现(类属性会覆盖实例 __dict__)。fixture 结束时
    monkeypatch 自动还原,无需手动恢复。
    """
    yield


def _set_ready(monkeypatch, ready: bool) -> None:
    """把 rag_runtime.is_ready 打桩为固定布尔值(覆盖原只读 property)。"""
    from unittest.mock import PropertyMock

    monkeypatch.setattr(
        type(rag_runtime), "is_ready", PropertyMock(return_value=ready), raising=True
    )


async def _make_user(name: str, *departments: Dept, superuser: bool = False) -> User:
    user = await User.create(
        username=name,
        email=f"{name}@example.com",
        password="hash",
        is_superuser=superuser,
    )
    for department in departments:
        await UserDepartment.create(user=user, dept=department)
    return user


def _force_ready(monkeypatch, ready: bool = True) -> Dict[str, Any]:
    """把 rag_runtime 打桩成就绪状态,返回 calls 字典记录调用。"""
    calls: Dict[str, Any] = {"retrieve": [], "ask": [], "cache_lookup": [], "cache_store": []}

    _set_ready(monkeypatch, ready)

    async def fake_retrieve(query, *, department_ids=None, top_k=None):
        calls["retrieve"].append({"query": query, "department_ids": department_ids, "top_k": top_k})
        return [
            {"content": "chunk-A", "source": "doc1.md", "score": 0.9, "department": "IT部"},
            {"content": "chunk-B", "source": "doc2.md", "score": 0.5, "department": "财务部"},
        ]

    async def fake_ask(question, *, department_ids=None, user=None):
        calls["ask"].append({"question": question, "department_ids": department_ids, "user": user})
        return {
            "answer": "依据文档,答案是 X",
            "sources": [{"content": "chunk-A", "source": "doc1.md", "score": 0.9}],
            "trace_id": "trace-abc-123",
        }

    async def fake_cache_lookup(question, dept_ids):
        calls["cache_lookup"].append({"question": question, "dept_ids": dept_ids})
        return None  # 默认未命中

    async def fake_cache_store(question, answer, dept_ids):
        calls["cache_store"].append({"question": question, "answer": answer, "dept_ids": dept_ids})

    monkeypatch.setattr(rag_runtime, "retrieve", fake_retrieve, raising=False)
    monkeypatch.setattr(rag_runtime, "ask", fake_ask, raising=False)
    monkeypatch.setattr(rag_runtime, "cache_lookup", fake_cache_lookup, raising=False)
    monkeypatch.setattr(rag_runtime, "cache_store", fake_cache_store, raising=False)
    return calls


# ---------------------------------------------------------------------------
# _department_names
# ---------------------------------------------------------------------------


async def test_department_names_superuser_returns_unrestricted(database, monkeypatch):
    """超管返回 ['*'],表示无部门限制的全库检索。"""
    user = await _make_user("root", superuser=True)
    names = await SearchService._department_names(user)
    assert names == ["*"]


async def test_department_names_normal_user_returns_linked_departments(database):
    """普通用户返回其关联部门的名字列表(名字而非 ID,因为引擎用名字)。"""
    it = await Dept.create(name="IT部", order=1)
    fin = await Dept.create(name="财务部", order=2)
    hr = await Dept.create(name="人事部", order=3, is_deleted=True)  # 已删除,应排除
    user = await _make_user("alice", it, fin, hr)

    names = await SearchService._department_names(user)
    assert set(names) == {"IT部", "财务部"}
    assert "人事部" not in names  # 软删除的部门不在范围内


async def test_department_names_user_without_departments_returns_empty(database):
    """无部门用户返回空列表(检索时等同于零权限)。"""
    user = await _make_user("nobody")
    names = await SearchService._department_names(user)
    assert names == []


# ---------------------------------------------------------------------------
# SearchService.search
# ---------------------------------------------------------------------------


async def test_search_returns_503_when_not_ready(database, monkeypatch):
    _set_ready(monkeypatch, False)
    user = await _make_user("u1", superuser=True)
    with pytest.raises(HTTPException) as exc:
        await SearchService.search(user, "any question")
    assert exc.value.status_code == 503


async def test_search_superuser_passes_none_department_ids(database, monkeypatch):
    """超管 dept_names == ['*'],传给 retrieve 的应是 None(全库语义)。"""
    calls = _force_ready(monkeypatch)
    user = await _make_user("root", superuser=True)
    res = await SearchService.search(user, "GPU 选型", top_k=2)

    assert calls["retrieve"][0]["department_ids"] is None
    assert calls["retrieve"][0]["top_k"] == 2
    assert res.total == 2
    assert res.results[0].content == "chunk-A"
    assert res.results[0].department == "IT部"


async def test_search_normal_user_passes_dept_name_list(database, monkeypatch):
    """普通用户的 department_ids 是部门名列表(非 None、非 ['*'])。"""
    calls = _force_ready(monkeypatch)
    it = await Dept.create(name="IT部", order=1)
    user = await _make_user("bob", it)
    await SearchService.search(user, "问题")
    assert calls["retrieve"][0]["department_ids"] == ["IT部"]


# ---------------------------------------------------------------------------
# SearchService.chat — 缓存分支
# ---------------------------------------------------------------------------


async def test_chat_returns_cache_hit_short_circuits_pipeline(database, monkeypatch):
    """缓存命中时不调用 retrieve/ask,直接返回 trace_id=cache-hit。"""
    _force_ready(monkeypatch)
    # 覆盖 cache_lookup 让它命中
    async def _fake_hit(q, d):
        return "这是缓存里的旧答案"

    monkeypatch.setattr(
        rag_runtime, "cache_lookup", _fake_hit, raising=False
    )
    user = await _make_user("root", superuser=True)
    res = await SearchService.chat(user, "重复问题")

    assert res.answer == "这是缓存里的旧答案"
    assert res.trace_id == "cache-hit"
    assert res.sources == []


async def test_chat_cache_miss_runs_full_pipeline_and_stores(database, monkeypatch):
    """缓存未命中:走完整 ask 流程,并把结果写回缓存。"""
    calls = _force_ready(monkeypatch)
    user = await _make_user("root", superuser=True)
    res = await SearchService.chat(user, "新问题")

    assert res.answer == "依据文档,答案是 X"
    assert res.trace_id == "trace-abc-123"
    assert len(res.sources) == 1
    # cache_store 被调用,写入的答案与 ask 返回一致
    assert calls["cache_store"][0]["answer"] == "依据文档,答案是 X"


async def test_chat_runtime_error_becomes_503(database, monkeypatch):
    """rag_runtime.ask 抛 RuntimeError 时转成 503。"""
    _force_ready(monkeypatch)

    async def failing_ask(*a, **kw):
        raise RuntimeError("index corrupted")

    monkeypatch.setattr(rag_runtime, "ask", failing_ask, raising=False)
    user = await _make_user("root", superuser=True)
    with pytest.raises(HTTPException) as exc:
        await SearchService.chat(user, "x")
    assert exc.value.status_code == 503
    assert "index corrupted" in exc.value.detail


async def test_chat_busy_error_maps_to_503(database, monkeypatch):
    """RAGBusyError → 503 RAG_QUERY_BUSY."""
    from app.rag.services.execution import RAGBusyError

    _force_ready(monkeypatch)

    async def busy_ask(*a, **kw):
        raise RAGBusyError("RAG_QUERY_BUSY")

    monkeypatch.setattr(rag_runtime, "ask", busy_ask, raising=False)
    user = await _make_user("root", superuser=True)
    with pytest.raises(HTTPException) as exc:
        await SearchService.chat(user, "q")
    assert exc.value.status_code == 503
    assert exc.value.detail == "RAG_QUERY_BUSY"


async def test_chat_build_in_progress_maps_to_409(database, monkeypatch):
    """RAGBuildInProgressError → 409 RAG_BUILD_IN_PROGRESS."""
    from app.rag.services.execution import RAGBuildInProgressError

    _force_ready(monkeypatch)

    async def build_busy_ask(*a, **kw):
        raise RAGBuildInProgressError("RAG_BUILD_IN_PROGRESS")

    monkeypatch.setattr(rag_runtime, "ask", build_busy_ask, raising=False)
    user = await _make_user("root", superuser=True)
    with pytest.raises(HTTPException) as exc:
        await SearchService.chat(user, "q")
    assert exc.value.status_code == 409
    assert exc.value.detail == "RAG_BUILD_IN_PROGRESS"


async def test_search_busy_error_maps_to_503(database, monkeypatch):
    """RAGBusyError in search → 503 RAG_QUERY_BUSY."""
    from app.rag.services.execution import RAGBusyError

    _set_ready(monkeypatch, True)

    async def busy_retrieve(*a, **kw):
        raise RAGBusyError("RAG_QUERY_BUSY")

    monkeypatch.setattr(rag_runtime, "retrieve", busy_retrieve, raising=False)
    user = await _make_user("root", superuser=True)
    with pytest.raises(HTTPException) as exc:
        await SearchService.search(user, "q")
    assert exc.value.status_code == 503
    assert exc.value.detail == "RAG_QUERY_BUSY"


# ---------------------------------------------------------------------------
# stats.dashboard
# ---------------------------------------------------------------------------


async def _make_query_log(
    *,
    trace_id: str,
    status: RAGQueryStatus = RAGQueryStatus.SUCCEEDED,
    duration_ms: int = 300,
    input_tokens: int = 100,
    output_tokens: int = 50,
    cost: str = "0.001",
    created_at: Optional[datetime] = None,
    detail_json: Optional[str] = None,
    user: Optional[User] = None,
) -> RAGQueryLog:
    # RAGQueryLog 的 user 是非空外键,lazy-create 共享实例(每个测试独立内存 DB)
    if user is None:
        user = await User.filter(username="loguser").first()
        if user is None:
            user = await User.create(username="loguser", email="log@example.com", password="h")
    return await RAGQueryLog.create(
        user=user,
        trace_id=trace_id,
        question_hash="h" + trace_id,
        question_summary="示例问题 " + trace_id,
        status=status,
        duration_ms=duration_ms,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        source_hit_count=2,
        estimated_cost=cost,
        created_at=created_at or datetime.now(),
        detail_json=detail_json or "{}",
    )


async def test_dashboard_empty_when_no_data(database):
    from app.rag.services.stats import dashboard

    data = await dashboard()
    assert data["operational"]["total_queries"] == 0
    assert "evaluation" not in data
    assert data["daily"] == []


async def test_dashboard_aggregates_operational_and_latency(database):
    from app.rag.services.stats import dashboard

    now = datetime.now()
    await _make_query_log(trace_id="t1", status=RAGQueryStatus.SUCCEEDED, duration_ms=200, created_at=now)
    await _make_query_log(trace_id="t2", status=RAGQueryStatus.FAILED, duration_ms=3000, created_at=now)
    await _make_query_log(trace_id="t3", status=RAGQueryStatus.SUCCEEDED, duration_ms=6000, created_at=now)

    data = await dashboard()
    op = data["operational"]
    assert op["total_queries"] == 3
    assert op["succeeded"] == 2
    assert op["failed"] == 1
    assert op["success_rate"] == round(2 / 3 * 100, 1)

    dist = data["latency"]["distribution"]
    assert dist["fast"] == 1      # 200ms
    assert dist["slow"] == 1      # 3000ms
    assert dist["timeout"] == 1   # 6000ms


async def test_evaluation_metrics_from_samples(database):
    from app.rag.services.stats import _evaluation_metrics

    # 一个样本:relevant={1,2,3}, retrieved={1,2,4} → tp=2, p=2/3, r=2/3, f1=2/3
    await RAGEvalSample.create(
        question="q1",
        relevant_doc_ids="1,2,3",
        retrieved_doc_ids="1,2,4",
        k_value=5,
    )
    ev = await _evaluation_metrics()
    assert ev["has_data"] is True
    assert ev["samples"] == 1
    assert ev["avg_precision"] == round(2 / 3, 4)
    assert ev["avg_recall"] == round(2 / 3, 4)


async def test_daily_trend_carries_token_and_cost_fields(database):
    from app.rag.services.stats import dashboard

    now = datetime.now()
    await _make_query_log(trace_id="d1", input_tokens=100, output_tokens=50, cost="0.002", created_at=now)
    await _make_query_log(trace_id="d2", input_tokens=200, output_tokens=30, cost="0.001", created_at=now)

    data = await dashboard()
    today = data["daily"][0]
    assert today["total"] == 2
    assert today["ok"] == 2
    assert today["input_tokens"] == 300
    assert today["output_tokens"] == 80
    assert today["cost_usd"] == round(0.003, 6)


async def test_dashboard_token_usage_aggregation(database):
    from app.rag.services.stats import dashboard

    now = datetime.now()
    await _make_query_log(trace_id="u1", input_tokens=100, output_tokens=50, created_at=now)
    await _make_query_log(trace_id="u2", input_tokens=200, output_tokens=30, created_at=now)

    tu = (await dashboard())["token_usage"]
    assert tu["input_tokens"] == 300
    assert tu["output_tokens"] == 80
    assert tu["total_tokens"] == 380
    assert tu["queries"] == 2


# ---------------------------------------------------------------------------
# traces service
# ---------------------------------------------------------------------------


async def test_list_traces_empty(database):
    from app.rag.services.traces import list_traces

    res = await list_traces(limit=10, offset=0)
    assert res["total"] == 0
    assert res["items"] == []


async def test_list_traces_parses_detail_and_status(database):
    from app.rag.services.traces import list_traces

    detail = json_dumps({
        "user": "alice",
        "ts": "2026-07-15T10:00:00",
        "steps": [{"name": "retrieve"}, {"name": "generate"}],
        "answer": "答案是 A",
    })
    await _make_query_log(
        trace_id="tr-1",
        status=RAGQueryStatus.SUCCEEDED,
        detail_json=detail,
    )
    res = await list_traces()
    item = res["items"][0]
    assert item["trace_id"] == "tr-1"
    assert item["user"] == "alice"
    assert item["status"] == "ok"
    assert item["step_count"] == 2
    assert item["answer"] == "答案是 A"


async def test_get_trace_returns_full_detail_or_none(database):
    from app.rag.services.traces import get_trace

    detail = json_dumps({"error": "boom", "answer": "partial"})
    await _make_query_log(
        trace_id="tr-x",
        status=RAGQueryStatus.FAILED,
        detail_json=detail,
    )
    found = await get_trace("tr-x")
    assert found is not None
    assert found["status"] == "error"
    assert found["error"] == "boom"
    assert found["sources"] == []

    missing = await get_trace("does-not-exist")
    assert missing is None


async def test_get_trace_returns_source_summaries(database):
    from app.rag.services.traces import get_trace

    sources = [{"source": "IT部/manual.md", "department": "IT部", "score": 0.91, "excerpt": "Docker 摘要"}]
    await _make_query_log(trace_id="tr-sources", detail_json=json_dumps({"sources": sources}))

    found = await get_trace("tr-sources")

    assert found is not None
    assert found["sources"] == sources


async def test_trace_stats_aggregates(database):
    from app.rag.services.traces import trace_stats

    await _make_query_log(trace_id="a", status=RAGQueryStatus.SUCCEEDED, duration_ms=100, input_tokens=10, output_tokens=5, cost="0.002")
    await _make_query_log(trace_id="b", status=RAGQueryStatus.FAILED, duration_ms=300, input_tokens=20, output_tokens=0, cost="0")

    stats = await trace_stats()
    assert stats["total"] == 2
    assert stats["ok"] == 1
    assert stats["error"] == 1
    assert stats["total_tokens"] == 35  # 10+5 + 20+0
    assert stats["total_cost_usd"] == round(0.002, 6)


def test_parse_detail_handles_invalid_json():
    from app.rag.services.traces import _parse_detail

    assert _parse_detail(None) == {}
    assert _parse_detail("") == {}
    assert _parse_detail("{not json") == {}
    assert _parse_detail('{"a": 1}') == {"a": 1}


def json_dumps(obj: Any) -> str:
    import json

    return json.dumps(obj, ensure_ascii=False)
