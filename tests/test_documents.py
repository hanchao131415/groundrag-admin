from collections.abc import AsyncIterator

import pytest
from fastapi import FastAPI, HTTPException
from httpx import ASGITransport, AsyncClient
from pydantic import ValidationError
from tortoise import Tortoise
from tortoise.exceptions import IntegrityError, OperationalError

from app.core.dependency import AuthControl, PermissionControl
from app.core.init_app import register_exceptions
from app.models import Dept, KnowledgeBase, KnowledgeBaseDepartment, KnowledgeDocument, User, UserDepartment
from app.models.enums import DocumentStatus
from app.rag.api.documents import router as document_router
from app.rag.schemas.documents import DocumentCreate, DocumentUpdate
from app.rag.services.documents import DocumentService


@pytest.fixture
async def database() -> AsyncIterator[None]:
    await Tortoise.init(config={"connections": {"sqlite": "sqlite://:memory:"}, "apps": {"models": {"models": ["app.models.admin", "app.models.rag"], "default_connection": "sqlite"}}})
    await Tortoise.generate_schemas()
    connection = Tortoise.get_connection("sqlite")
    await connection.execute_script('CREATE UNIQUE INDEX "uidx_active_document_content" ON "knowledge_document" ("knowledge_base_id", "dept_id", "sha256") WHERE "is_deleted" = 0;')
    try:
        yield
    finally:
        await Tortoise.close_connections()
        await Tortoise._reset_apps()


async def make_user(name: str, *departments: Dept, superuser: bool = False) -> User:
    user = await User.create(username=name, email=f"{name}@example.com", password="hash", is_superuser=superuser)
    for department in departments:
        await UserDepartment.create(user=user, dept=department)
    return user


async def make_kb(name: str, *departments: Dept, enabled: bool = True) -> KnowledgeBase:
    kb = await KnowledgeBase.create(name=name, is_enabled=enabled)
    for department in departments:
        await KnowledgeBaseDepartment.create(knowledge_base=kb, dept=department)
    return kb


def payload(kb: KnowledgeBase, dept: Dept, filename: str = "report.pdf", sha: str = "a" * 64) -> DocumentCreate:
    return DocumentCreate(knowledge_base_id=kb.id, dept_id=dept.id, filename=filename, media_type="application/pdf", byte_size=12, sha256=sha)


def test_document_input_is_strict_and_normalized() -> None:
    data = DocumentCreate(knowledge_base_id=1, dept_id=2, filename=r"C:\fakepath\ Report.PDF ", media_type=" application/pdf ", byte_size=1, sha256="A" * 64)
    assert data.filename == "Report.PDF"
    assert data.sha256 == "a" * 64
    assert data.media_type == "application/pdf"
    for invalid in ({**data.model_dump(), "storage_key": "client/path"}, {**data.model_dump(), "filename": "../secret"}, {**data.model_dump(), "filename": ""}, {**data.model_dump(), "byte_size": 0}, {**data.model_dump(), "byte_size": 100 * 1024 * 1024 + 1}, {**data.model_dump(), "sha256": "x" * 64}):
        with pytest.raises(ValidationError):
            DocumentCreate.model_validate(invalid)


@pytest.mark.asyncio
async def test_create_uses_opaque_key_and_validates_kb_department_scope(database) -> None:
    owned = await Dept.create(name="owned")
    other = await Dept.create(name="other")
    user = await make_user("creator", owned)
    kb = await make_kb("kb", owned)
    unrelated = await make_kb("unrelated", other)

    created = await DocumentService.create(user, payload(kb, owned, r"C:\fakepath\report.pdf"))
    assert created.filename == "report.pdf"
    assert len(created.storage_key) == 32
    assert "report" not in created.storage_key
    assert created.status == DocumentStatus.PENDING_UPLOAD

    for bad in (payload(unrelated, owned), payload(kb, other)):
        with pytest.raises(HTTPException) as exc:
            await DocumentService.create(user, bad)
        assert (exc.value.status_code, exc.value.detail) == (404, "RESOURCE_NOT_FOUND")


@pytest.mark.asyncio
async def test_scope_list_detail_duplicate_and_soft_delete(database) -> None:
    first = await Dept.create(name="first")
    second = await Dept.create(name="second")
    user = await make_user("reader", first)
    root = await make_user("root", superuser=True)
    kb = await make_kb("shared", first, second)
    one = await DocumentService.create(user, payload(kb, first))
    with pytest.raises(HTTPException) as exc:
        await DocumentService.create(user, payload(kb, first))
    assert (exc.value.status_code, exc.value.detail) == (409, "DOCUMENT_DUPLICATE")
    two = await DocumentService.create(root, payload(kb, second))

    page = await DocumentService.list(user, page=1, page_size=20)
    assert [item.id for item in page.items] == [one.id]
    with pytest.raises(HTTPException) as hidden:
        await DocumentService.detail(user, two.id)
    assert hidden.value.status_code == 404

    await DocumentService.delete(user, one.id)
    await DocumentService.delete(user, one.id)
    replacement = await DocumentService.create(user, payload(kb, first))
    assert replacement.id != one.id


@pytest.mark.asyncio
@pytest.mark.parametrize("invalidator", ["disable_kb", "delete_kb", "delete_dept", "unlink_dept"])
async def test_list_and_detail_require_current_active_kb_department_relationship(database, invalidator) -> None:
    dept = await Dept.create(name=f"active-{invalidator}")
    user = await make_user(f"active-{invalidator}", dept)
    root = await make_user(f"root-{invalidator}", superuser=True)
    kb = await make_kb(f"active-{invalidator}", dept)
    document = await DocumentService.create(user, payload(kb, dept, sha="c" * 64))

    if invalidator == "disable_kb":
        kb.is_enabled = False
        await kb.save(update_fields=["is_enabled"])
    elif invalidator == "delete_kb":
        kb.is_deleted = True
        await kb.save(update_fields=["is_deleted"])
    elif invalidator == "delete_dept":
        dept.is_deleted = True
        await dept.save(update_fields=["is_deleted"])
    else:
        await KnowledgeBaseDepartment.filter(knowledge_base=kb, dept=dept).delete()

    for actor in (user, root):
        assert (await DocumentService.list(actor, page=1, page_size=20)).items == []
        with pytest.raises(HTTPException) as exc:
            await DocumentService.detail(actor, document.id)
        assert (exc.value.status_code, exc.value.detail) == (404, "RESOURCE_NOT_FOUND")


@pytest.mark.asyncio
async def test_identity_updates_only_while_pending(database) -> None:
    dept = await Dept.create(name="dept")
    user = await make_user("updater", dept)
    kb = await make_kb("kb", dept)
    document = await DocumentService.create(user, payload(kb, dept))
    updated = await DocumentService.update(user, document.id, DocumentUpdate(filename="renamed.pdf"))
    assert updated.filename == "renamed.pdf"

    row = await KnowledgeDocument.get(id=document.id)
    row.status = DocumentStatus.READY
    await row.save(update_fields=["status"])
    with pytest.raises(HTTPException) as exc:
        await DocumentService.update(user, document.id, DocumentUpdate(filename="again.pdf"))
    assert (exc.value.status_code, exc.value.detail) == (409, "DOCUMENT_IDENTITY_LOCKED")
    with pytest.raises(ValidationError):
        DocumentUpdate.model_validate({"storage_key": "bad"})
    with pytest.raises(ValidationError):
        DocumentUpdate.model_validate({"status": "failed"})


def build_api(user: User, *, allowed: bool) -> FastAPI:
    app = FastAPI()
    register_exceptions(app)
    app.include_router(document_router, prefix="/api/v1/rag/documents")
    app.dependency_overrides[AuthControl.is_authed] = lambda: user
    async def permission() -> None:
        if not allowed:
            raise HTTPException(status_code=403, detail="FUNCTION_PERMISSION_DENIED")
    app.dependency_overrides[PermissionControl.has_permission] = permission
    return app


@pytest.mark.asyncio
async def test_api_permission_precedes_scope(database) -> None:
    visible = await Dept.create(name="visible")
    hidden = await Dept.create(name="hidden")
    user = await make_user("api", visible)
    kb = await make_kb("hidden", hidden)
    hidden_doc = await KnowledgeDocument.create(knowledge_base=kb, dept=hidden, original_filename="x.txt", storage_key="opaque", media_type="text/plain", byte_size=1, sha256="b" * 64)
    for allowed, status in ((False, 403), (True, 404)):
        async with AsyncClient(transport=ASGITransport(app=build_api(user, allowed=allowed)), base_url="http://test") as client:
            response = await client.get(f"/api/v1/rag/documents/{hidden_doc.id}")
        assert response.status_code == status


@pytest.mark.asyncio
async def test_create_rolls_back_and_maps_non_unique_database_errors(database, monkeypatch) -> None:
    dept = await Dept.create(name="rollback")
    user = await make_user("rollback", dept)
    kb = await make_kb("rollback", dept)

    def fail_serialize(_document: KnowledgeDocument):
        raise OperationalError("response construction failed")

    monkeypatch.setattr(DocumentService, "_serialize", fail_serialize)
    with pytest.raises(HTTPException) as exc:
        await DocumentService.create(user, payload(kb, dept))
    assert (exc.value.status_code, exc.value.detail) == (500, "DATABASE_ERROR")
    assert not await KnowledgeDocument.all().exists()


@pytest.mark.asyncio
async def test_non_target_integrity_error_is_not_inferred_from_existing_duplicate(database, monkeypatch) -> None:
    dept = await Dept.create(name="integrity-other")
    user = await make_user("integrity-other", dept)
    kb = await make_kb("integrity-other", dept)
    data = payload(kb, dept)
    await DocumentService.create(user, data)

    async def fail_create(*args, **kwargs):
        raise IntegrityError("FOREIGN KEY constraint failed")

    monkeypatch.setattr(KnowledgeDocument, "create", fail_create)
    with pytest.raises(HTTPException) as exc:
        await DocumentService.create(user, data)
    assert (exc.value.status_code, exc.value.detail) == (500, "DATABASE_ERROR")


@pytest.mark.asyncio
async def test_update_integrity_error_does_not_treat_document_as_its_own_duplicate(database, monkeypatch) -> None:
    dept = await Dept.create(name="integrity-update")
    user = await make_user("integrity-update", dept)
    kb = await make_kb("integrity-update", dept)
    document = await DocumentService.create(user, payload(kb, dept))

    async def fail_save(*args, **kwargs):
        raise IntegrityError("FOREIGN KEY constraint failed")

    monkeypatch.setattr(KnowledgeDocument, "save", fail_save)
    with pytest.raises(HTTPException) as exc:
        await DocumentService.update(user, document.id, DocumentUpdate(filename="changed.pdf"))
    assert (exc.value.status_code, exc.value.detail) == (500, "DATABASE_ERROR")


@pytest.mark.asyncio
async def test_migration_named_partial_index_enforces_only_active_duplicates(database) -> None:
    connection = Tortoise.get_connection("sqlite")
    indexes = await connection.execute_query_dict("PRAGMA index_list('knowledge_document')")
    assert any(row["name"] == "uidx_active_document_content" and row["partial"] == 1 for row in indexes)

    dept = await Dept.create(name="migration-index")
    user = await make_user("migration-index", dept)
    kb = await make_kb("migration-index", dept)
    first = await DocumentService.create(user, payload(kb, dept))
    with pytest.raises(HTTPException) as exc:
        await DocumentService.create(user, payload(kb, dept))
    assert (exc.value.status_code, exc.value.detail) == (409, "DOCUMENT_DUPLICATE")
    await DocumentService.delete(user, first.id)
    await DocumentService.create(user, payload(kb, dept))


def test_router_contract_and_main_registration() -> None:
    from app.api.v1 import v1_router

    routes = {(method, route.path) for route in v1_router.routes for method in route.methods}
    assert {
        ("GET", "/rag/documents"),
        ("POST", "/rag/documents"),
        ("GET", "/rag/documents/{document_id}"),
        ("PUT", "/rag/documents/{document_id}"),
        ("DELETE", "/rag/documents/{document_id}"),
    } <= routes
