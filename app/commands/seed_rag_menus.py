"""Add RAG menus and API permissions to existing database. Run once after login is working."""

import asyncio
from tortoise import Tortoise
from app.settings import TORTOISE_ORM


# (name, path=url_route, component=vue_dir, parent_path, icon, order)
# path: the URL users visit; component: dir under /src/views/ with index.vue
RAG_MENUS = [
    ("知识管理", "", "", "", "mdi:book-open-page-variant-outline", 10),
    ("统计仪表板", "/rag-dashboard", "/rag/dashboard", "", "mdi:view-dashboard-outline", 1),
    ("智能问答", "/rag-chat", "/rag/chat", "", "mdi:robot-outline", 2),
    ("知识搜索", "/rag-search", "/rag/search", "", "mdi:file-search-outline", 3),
    ("知识库管理", "/rag-knowledge", "/rag/knowledge", "", "mdi:database-cog-outline", 4),
    ("文档管理", "/rag-documents", "/rag/documents", "", "mdi:file-document-outline", 5),
    ("查询追踪", "/rag-traces", "/rag/traces", "", "mdi:timeline-text-outline", 6),
    ("RAG状态", "/rag-status", "/rag/status", "", "mdi:chart-bar", 7),
]

RAG_APIS = [
    ("GET", "/api/v1/rag/status", "RAG状态"),
    ("GET", "/api/v1/rag/traces", "查询追踪列表"),
    ("GET", "/api/v1/rag/traces/{trace_id}", "查询追踪详情"),
    ("GET", "/api/v1/rag/traces/stats", "查询追踪统计"),
    ("GET", "/api/v1/rag/stats/dashboard", "统计仪表板"),
    ("POST", "/api/v1/rag/search", "知识搜索"),
    ("POST", "/api/v1/rag/chat", "智能问答"),
    ("POST", "/api/v1/rag/chat/stream", "流式问答"),
    ("POST", "/api/v1/rag/index/build", "构建索引"),
    ("GET", "/api/v1/rag/index/info", "索引信息"),
    ("GET", "/api/v1/rag/knowledge-bases", "知识库列表"),
    ("POST", "/api/v1/rag/knowledge-bases", "创建知识库"),
    ("GET", "/api/v1/rag/knowledge-bases/{knowledge_base_id}", "知识库详情"),
    ("PUT", "/api/v1/rag/knowledge-bases/{knowledge_base_id}", "更新知识库"),
    ("DELETE", "/api/v1/rag/knowledge-bases/{knowledge_base_id}", "删除知识库"),
    ("GET", "/api/v1/rag/documents", "文档列表"),
    ("POST", "/api/v1/rag/documents", "创建文档"),
    ("POST", "/api/v1/rag/documents/upload", "上传文档"),
    ("GET", "/api/v1/rag/documents/{document_id}", "文档详情"),
    ("PUT", "/api/v1/rag/documents/{document_id}", "更新文档"),
    ("DELETE", "/api/v1/rag/documents/{document_id}", "删除文档"),
]

# 普通用户可访问的 RAG 只读/查询类 API(method, path)。
# 管理类操作(增删知识库/文档、构建索引)不授予,保持最小权限。
RAG_READONLY_APIS = [
    ("GET", "/api/v1/rag/status"),
    ("GET", "/api/v1/rag/stats/dashboard"),
    ("POST", "/api/v1/rag/search"),
    ("POST", "/api/v1/rag/chat"),
    ("POST", "/api/v1/rag/chat/stream"),
    ("GET", "/api/v1/rag/knowledge-bases"),
    ("GET", "/api/v1/rag/documents"),
]


async def seed() -> None:
    await Tortoise.init(config=TORTOISE_ORM)
    conn = Tortoise.get_connection("sqlite")

    existing = await conn.execute_query("SELECT id FROM menu WHERE name=?", ["知识管理"])
    if existing[1]:
        print("RAG menus already exist - skipping.")
        await Tortoise.close_connections()
        return

    parent_ids = {}
    for name, path, component, parent_path, icon, order in RAG_MENUS:
        pid = parent_ids.get(parent_path, 0) if parent_path else 0
        await conn.execute_query(
            """INSERT INTO menu (name, path, component, parent_id, icon, "order", is_hidden, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, 0, datetime('now'), datetime('now'))""",
            [name, path, component, pid, icon, order],
        )
        row = await conn.execute_query("SELECT id FROM menu WHERE name=?", [name])
        if row[1]:
            parent_ids[path] = row[1][0]["id"]
    print(f"Inserted {len(RAG_MENUS)} RAG menus")

    api_count = 0
    for method, path, summary in RAG_APIS:
        row = await conn.execute_query("SELECT id FROM api WHERE path=? AND method=?", [path, method])
        if not row[1]:
            await conn.execute_query(
                "INSERT INTO api (path, method, summary, tags, created_at, updated_at) VALUES (?,?,?,?,datetime('now'),datetime('now'))",
                [path, method, summary, "rag"],
            )
            api_count += 1
    print(f"Inserted {api_count} RAG API permissions")

    apis = await conn.execute_query("SELECT id FROM api WHERE tags='rag'")
    role_api_count = 0
    for api in apis[1]:
        row = await conn.execute_query("SELECT role_id FROM role_api WHERE role_id=1 AND api_id=?", [api["id"]])
        if not row[1]:
            await conn.execute_query("INSERT INTO role_api (role_id, api_id) VALUES (1, ?)", [api["id"]])
            role_api_count += 1
    print(f"Granted {role_api_count} APIs to admin role")

    # 给普通用户角色(role_id=2)授予 RAG 只读权限,使其能使用搜索/问答演示部门隔离。
    # 管理类操作(增删知识库/文档、构建索引)不授予,保持最小权限原则。
    user_role = await conn.execute_query("SELECT id FROM role WHERE name='普通用户'")
    if user_role[1]:
        user_role_id = user_role[1][0]["id"]
        user_api_count = 0
        for method, path in RAG_READONLY_APIS:
            api_row = await conn.execute_query(
                "SELECT id FROM api WHERE method=? AND path=?", [method, path]
            )
            if not api_row[1]:
                continue
            api_id = api_row[1][0]["id"]
            exists = await conn.execute_query(
                "SELECT 1 FROM role_api WHERE role_id=? AND api_id=?", [user_role_id, api_id]
            )
            if not exists[1]:
                await conn.execute_query(
                    "INSERT INTO role_api (role_id, api_id) VALUES (?, ?)", [user_role_id, api_id]
                )
                user_api_count += 1
        print(f"Granted {user_api_count} readonly RAG APIs to normal-user role")

    # Grant RAG menus to admin role (role_id=1)
    rag_menu_rows = await conn.execute_query("SELECT id FROM menu WHERE parent_id IN (SELECT id FROM menu WHERE name='知识管理') OR name='知识管理'")
    menu_count = 0
    for m in rag_menu_rows[1]:
        row = await conn.execute_query("SELECT role_id FROM role_menu WHERE role_id=1 AND menu_id=?", [m["id"]])
        if not row[1]:
            await conn.execute_query("INSERT INTO role_menu (role_id, menu_id) VALUES (1, ?)", [m["id"]])
            menu_count += 1
    print(f"Granted {menu_count} menus to admin role")

    await Tortoise.close_connections()
    print("\nDone. Log out and log back in to see RAG menus.")


if __name__ == "__main__":
    asyncio.run(seed())
