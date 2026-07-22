"""
Seed the database with demo data for local development and testing.

Creates: departments, users, and document metadata.
Run: python -m app.commands.seed_data
"""

import asyncio

from tortoise import Tortoise
from tortoise.transactions import in_transaction

from app.models import Dept, KnowledgeDocument, User, UserDepartment
from app.models.enums import DocumentStatus
from app.settings import TORTOISE_ORM
from app.utils.password import get_password_hash


async def seed() -> None:
    await Tortoise.init(config=TORTOISE_ORM)
    await Tortoise.generate_schemas()

    if await User.exists():
        print("Database already has base data -- reconciling RAG permissions.")
        await Tortoise.close_connections()
        from app.commands.seed_rag_menus import seed as seed_menus

        await seed_menus()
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

        # Documents (直接关联部门,不再有知识库概念)
        docs_data = [
            (it, "IDC数据中心基础知识.pdf", "application/pdf", 245000, "a" * 64),
            (it, "GPU选型对比手册.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", 89000, "b" * 64),
            (eng, "服务器运维规范.md", "text/markdown", 12000, "c" * 64),
            (finance, "2025年报销管理制度.pdf", "application/pdf", 156000, "d" * 64),
            (finance, "采购审批流程.docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document", 34000, "e" * 64),
            (hr, "考勤与年假制度.pdf", "application/pdf", 112000, "f" * 64),
            (hr, "员工手册.pdf", "application/pdf", 320000, "g" * 64),
            (eng, "API设计规范.md", "text/markdown", 8000, "h" * 64),
            (it, "系统架构设计文档.pdf", "application/pdf", 198000, "i" * 64),
            (public, "公司组织架构公告.pdf", "application/pdf", 45000, "j" * 64),
        ]
        for dept, filename, mime, size, sha in docs_data:
            await KnowledgeDocument.create(
                dept=dept, original_filename=filename,
                storage_key=f"seed/{filename}", media_type=mime,
                byte_size=size, sha256=sha, status=DocumentStatus.READY, using_db=conn,
            )

    print("Seed complete!")
    print("  5 departments: IT部, 财务部, 人事部, 工程部, 公共")
    print("  4 users: admin(admin123), zhangsan(user123), lisi(user123), wangwu(user123)")
    print("  10 document records (linked directly to departments)")
    print("  Login: admin / admin123  (superuser)")
    print("  Login: zhangsan / user123 (finance dept)")

    await Tortoise.close_connections()

    # Also seed RAG menus (separate connection to avoid transaction conflicts)
    print("\nSeeding RAG menus...")
    from app.commands.seed_rag_menus import seed as seed_menus
    await seed_menus()


if __name__ == "__main__":
    asyncio.run(seed())
