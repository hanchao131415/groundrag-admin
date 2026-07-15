"""
Seed the database with demo data for local development and testing.

Creates: departments, users, knowledge bases, and document metadata.
Run: python -m app.commands.seed_data
"""

import asyncio

from tortoise import Tortoise
from tortoise.transactions import in_transaction

from app.models import Dept, KnowledgeBase, KnowledgeBaseDepartment, KnowledgeDocument, User, UserDepartment
from app.models.enums import DocumentStatus
from app.settings import TORTOISE_ORM
from app.utils.password import get_password_hash


async def seed() -> None:
    await Tortoise.init(config=TORTOISE_ORM)
    await Tortoise.generate_schemas()

    if await User.exists():
        print("Database already has data -- skipping seed.")
        await Tortoise.close_connections()
        return

    async with in_transaction() as conn:
        # Departments
        it = await Dept.create(name="IT部", desc="信息技术部门", order=1, using_db=conn)
        finance = await Dept.create(name="财务部", desc="财务管理部门", order=2, using_db=conn)
        hr = await Dept.create(name="人事部", desc="人力资源部门", order=3, using_db=conn)
        eng = await Dept.create(name="工程部", desc="工程研发部门", order=4, using_db=conn)
        public = await Dept.create(name="公共", desc="全公司共享", order=0, using_db=conn)

        # Users (all pwd = user123, admin pwd = admin123)
        admin = await User.create(username="admin", email="admin@groundrag.com",
            password=get_password_hash("admin123"), is_superuser=True, is_active=True, using_db=conn)
        zhangsan = await User.create(username="zhangsan", email="zhangsan@groundrag.com",
            password=get_password_hash("user123"), is_superuser=False, is_active=True, using_db=conn)
        lisi = await User.create(username="lisi", email="lisi@groundrag.com",
            password=get_password_hash("user123"), is_superuser=False, is_active=True, using_db=conn)
        wangwu = await User.create(username="wangwu", email="wangwu@groundrag.com",
            password=get_password_hash("user123"), is_superuser=False, is_active=True, using_db=conn)

        # User-Department links
        await UserDepartment.create(user=admin, dept=it, using_db=conn)
        await UserDepartment.create(user=admin, dept=public, using_db=conn)
        await UserDepartment.create(user=zhangsan, dept=finance, using_db=conn)
        await UserDepartment.create(user=zhangsan, dept=public, using_db=conn)
        await UserDepartment.create(user=lisi, dept=it, using_db=conn)
        await UserDepartment.create(user=lisi, dept=eng, using_db=conn)
        await UserDepartment.create(user=lisi, dept=public, using_db=conn)
        await UserDepartment.create(user=wangwu, dept=hr, using_db=conn)

        # User-Role links: admin 绑管理员角色,其余绑普通用户角色(role 由 init_roles 创建)。
        # 不绑定的话普通用户登录后无任何 API 权权,无法演示部门隔离。
        await conn.execute_query(
            "INSERT INTO user_role (user_id, role_id) SELECT ?, id FROM role WHERE name=?",
            [admin.id, "管理员"]
        )
        for u in (zhangsan, lisi, wangwu):
            await conn.execute_query(
                "INSERT INTO user_role (user_id, role_id) SELECT ?, id FROM role WHERE name=?",
                [u.id, "普通用户"]
            )

        # Knowledge Bases
        kb_it = await KnowledgeBase.create(name="IT基础知识库", description="IDC、服务器、网络、GPU等IT基础设施知识", is_enabled=True, using_db=conn)
        kb_finance = await KnowledgeBase.create(name="财务制度库", description="报销、预算、采购等财务管理制度", is_enabled=True, using_db=conn)
        kb_hr = await KnowledgeBase.create(name="人事制度库", description="考勤、年假、招聘等人事政策", is_enabled=True, using_db=conn)
        kb_eng = await KnowledgeBase.create(name="工程知识库", description="技术文档、设计方案、研发规范", is_enabled=True, using_db=conn)
        kb_public = await KnowledgeBase.create(name="公共知识库", description="公司公告、全员通知", is_enabled=True, using_db=conn)

        # KB-Department links
        await KnowledgeBaseDepartment.create(knowledge_base=kb_it, dept=it, using_db=conn)
        await KnowledgeBaseDepartment.create(knowledge_base=kb_it, dept=eng, using_db=conn)
        await KnowledgeBaseDepartment.create(knowledge_base=kb_finance, dept=finance, using_db=conn)
        await KnowledgeBaseDepartment.create(knowledge_base=kb_hr, dept=hr, using_db=conn)
        await KnowledgeBaseDepartment.create(knowledge_base=kb_eng, dept=eng, using_db=conn)
        await KnowledgeBaseDepartment.create(knowledge_base=kb_eng, dept=it, using_db=conn)
        await KnowledgeBaseDepartment.create(knowledge_base=kb_public, dept=it, using_db=conn)
        await KnowledgeBaseDepartment.create(knowledge_base=kb_public, dept=finance, using_db=conn)
        await KnowledgeBaseDepartment.create(knowledge_base=kb_public, dept=hr, using_db=conn)
        await KnowledgeBaseDepartment.create(knowledge_base=kb_public, dept=eng, using_db=conn)

        # Documents
        docs_data = [
            (kb_it, it, "IDC数据中心基础知识.pdf", "application/pdf", 245000, "a" * 64),
            (kb_it, it, "GPU选型对比手册.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", 89000, "b" * 64),
            (kb_it, eng, "服务器运维规范.md", "text/markdown", 12000, "c" * 64),
            (kb_finance, finance, "2025年报销管理制度.pdf", "application/pdf", 156000, "d" * 64),
            (kb_finance, finance, "采购审批流程.docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document", 34000, "e" * 64),
            (kb_hr, hr, "考勤与年假制度.pdf", "application/pdf", 112000, "f" * 64),
            (kb_hr, hr, "员工手册.pdf", "application/pdf", 320000, "g" * 64),
            (kb_eng, eng, "API设计规范.md", "text/markdown", 8000, "h" * 64),
            (kb_eng, it, "系统架构设计文档.pdf", "application/pdf", 198000, "i" * 64),
            (kb_public, public, "公司组织架构公告.pdf", "application/pdf", 45000, "j" * 64),
        ]
        for kb, dept, filename, mime, size, sha in docs_data:
            await KnowledgeDocument.create(
                knowledge_base=kb, dept=dept, original_filename=filename,
                storage_key=f"seed/{filename}", media_type=mime,
                byte_size=size, sha256=sha, status=DocumentStatus.READY, using_db=conn,
            )

    print("Seed complete!")
    print("  5 departments: IT部, 财务部, 人事部, 工程部, 公共")
    print("  4 users: admin(admin123), zhangsan(user123), lisi(user123), wangwu(user123)")
    print("  5 knowledge bases, 10 document records")
    print("  Login: admin / admin123  (superuser)")
    print("  Login: zhangsan / user123 (finance dept)")

    await Tortoise.close_connections()

    # Also seed RAG menus (separate connection to avoid transaction conflicts)
    print("\nSeeding RAG menus...")
    from app.commands.seed_rag_menus import seed as seed_menus
    await seed_menus()


if __name__ == "__main__":
    asyncio.run(seed())
