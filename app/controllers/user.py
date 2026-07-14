from datetime import datetime
from typing import Any, Optional

from fastapi.exceptions import HTTPException
from tortoise.backends.base.client import BaseDBAsyncClient
from tortoise.expressions import Q

from app.core.crud import CRUDBase
from app.models.admin import Dept, Role, User
from app.models.rag import UserDepartment
from app.schemas.login import CredentialsSchema
from app.schemas.users import ResetPassword, UserCreate, UserUpdate
from app.utils.password import get_password_hash, verify_password
from app.utils.password_policy import validate_strong_password


class UserController(CRUDBase[User, UserCreate, UserUpdate]):
    def __init__(self):
        super().__init__(model=User)

    async def get_by_email(self, email: str) -> Optional[User]:
        return await self.model.filter(email=email).first()

    async def get_by_username(self, username: str) -> Optional[User]:
        return await self.model.filter(username=username).first()

    async def list_with_relations(
        self, page: int, page_size: int, search: Q = Q()
    ) -> tuple[int, list[User]]:
        query = self.model.filter(search).distinct()
        total = await query.count()
        users = await (
            query.offset((page - 1) * page_size)
            .limit(page_size)
            .prefetch_related("roles", "user_departments__dept")
        )
        return total, users

    async def create_user(
        self, obj_in: UserCreate, using_db: BaseDBAsyncClient | None = None
    ) -> User:
        obj_dict = obj_in.create_dict()
        obj_dict["password"] = get_password_hash(password=obj_in.password)
        obj = self.model(**obj_dict)
        await obj.save(using_db=using_db)
        return obj

    async def update(
        self,
        id: int,
        obj_in: UserUpdate | dict[str, Any],
        using_db: BaseDBAsyncClient | None = None,
    ) -> User:
        relationship_fields = {"id", "role_ids", "department_ids", "primary_department_id"}
        if isinstance(obj_in, dict):
            obj_dict = {key: value for key, value in obj_in.items() if key not in relationship_fields}
        else:
            obj_dict = obj_in.model_dump(
                exclude_unset=True,
                exclude=relationship_fields,
            )
        query = self.model.filter(id=id)
        if using_db is not None:
            query = query.using_db(using_db)
        obj = await query.get()
        obj.update_from_dict(obj_dict)
        await obj.save(using_db=using_db)
        return obj

    async def update_last_login(self, id: int) -> None:
        user = await self.model.get(id=id)
        user.last_login = datetime.now()
        await user.save()

    async def authenticate(self, credentials: CredentialsSchema) -> Optional["User"]:
        user = await self.model.filter(username=credentials.username).first()
        if not user:
            raise HTTPException(status_code=400, detail="无效的用户名")
        verified = verify_password(credentials.password, user.password)
        if not verified:
            raise HTTPException(status_code=400, detail="密码错误!")
        if not user.is_active:
            raise HTTPException(status_code=400, detail="用户已被禁用")
        return user

    async def update_roles(
        self,
        user: User,
        role_ids: list[int],
        using_db: BaseDBAsyncClient | None = None,
    ) -> None:
        query = Role.filter(id__in=role_ids)
        if using_db is not None:
            query = query.using_db(using_db)
        roles = await query.all()
        if {role.id for role in roles} != set(role_ids):
            raise ValueError("one or more roles do not exist")
        await user.roles.clear(using_db=using_db)
        if roles:
            await user.roles.add(*roles, using_db=using_db)

    async def replace_departments(
        self,
        user: User,
        department_ids: list[int],
        primary_department_id: int | None,
        using_db: BaseDBAsyncClient | None = None,
    ) -> None:
        departments = []
        if department_ids:
            query = Dept.filter(id__in=department_ids, is_deleted=False)
            if using_db is not None:
                query = query.using_db(using_db)
            departments = await query.all()
            if {department.id for department in departments} != set(department_ids):
                raise ValueError("one or more departments do not exist or are deleted")

        links_query = UserDepartment.filter(user_id=user.id)
        if using_db is not None:
            links_query = links_query.using_db(using_db)
        await links_query.delete()
        links = [
            UserDepartment(
                user_id=user.id,
                dept_id=department.id,
                is_primary=department.id == primary_department_id,
            )
            for department in departments
        ]
        if links:
            await UserDepartment.bulk_create(links, using_db=using_db)

    async def serialize_user(self, user: User) -> dict[str, Any]:
        if not user.roles._fetched or not user.user_departments._fetched:
            await user.fetch_related("roles", "user_departments__dept")
        data = await user.to_dict(exclude_fields=["password"])
        data["roles"] = [await role.to_dict() for role in user.roles]
        links = list(user.user_departments)
        departments = [
            {"id": link.dept_id, "name": link.dept.name, "is_primary": link.is_primary}
            for link in links
        ]
        data["department_ids"] = [department["id"] for department in departments]
        data["primary_department_id"] = next(
            (department["id"] for department in departments if department["is_primary"]), None
        )
        data["departments"] = departments
        return data

    async def reset_password(self, reset_in: ResetPassword) -> None:
        user_obj = await self.get(id=reset_in.user_id)
        if user_obj.is_superuser:
            raise HTTPException(status_code=403, detail="不允许重置超级管理员密码")
        try:
            validate_strong_password(reset_in.new_password, user_obj.username)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        user_obj.password = get_password_hash(password=reset_in.new_password)
        await user_obj.save()


user_controller = UserController()
