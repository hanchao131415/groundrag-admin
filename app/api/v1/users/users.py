import logging

from fastapi import APIRouter, Query
from tortoise.expressions import Q
from tortoise.transactions import in_transaction

from app.controllers.user import user_controller
from app.schemas.base import Fail, Success, SuccessExtra
from app.schemas.users import *

logger = logging.getLogger(__name__)

router = APIRouter()


@router.get("/list", summary="查看用户列表")
async def list_user(
    page: int = Query(1, description="页码"),
    page_size: int = Query(10, description="每页数量"),
    username: str = Query("", description="用户名称，用于搜索"),
    email: str = Query("", description="邮箱地址"),
    dept_id: int = Query(None, description="部门ID"),
):
    q = Q()
    if username:
        q &= Q(username__contains=username)
    if email:
        q &= Q(email__contains=email)
    if dept_id is not None:
        q &= Q(user_departments__dept_id=dept_id)
    query = user_controller.model.filter(q).distinct()
    total = await query.count()
    user_objs = await query.offset((page - 1) * page_size).limit(page_size)
    data = [await user_controller.serialize_user(obj) for obj in user_objs]
    return SuccessExtra(data=data, total=total, page=page, page_size=page_size)


@router.get("/get", summary="查看用户")
async def get_user(user_id: int = Query(..., description="用户ID")):
    user_obj = await user_controller.get(id=user_id)
    return Success(data=await user_controller.serialize_user(user_obj))


@router.post("/create", summary="创建用户")
async def create_user(user_in: UserCreate):
    user = await user_controller.get_by_email(user_in.email)
    if user:
        return Fail(code=400, msg="The user with this email already exists in the system.")
    async with in_transaction() as connection:
        new_user = await user_controller.create_user(obj_in=user_in, using_db=connection)
        await user_controller.update_roles(new_user, user_in.role_ids, using_db=connection)
        await user_controller.replace_departments(
            new_user,
            user_in.department_ids,
            user_in.primary_department_id,
            using_db=connection,
        )
    return Success(msg="Created Successfully")


@router.post("/update", summary="更新用户")
async def update_user(user_in: UserUpdate):
    async with in_transaction() as connection:
        user = await user_controller.update(id=user_in.id, obj_in=user_in, using_db=connection)
        await user_controller.update_roles(user, user_in.role_ids, using_db=connection)
        await user_controller.replace_departments(
            user,
            user_in.department_ids,
            user_in.primary_department_id,
            using_db=connection,
        )
    return Success(msg="Updated Successfully")


@router.delete("/delete", summary="删除用户")
async def delete_user(user_id: int = Query(..., description="用户ID")):
    await user_controller.remove(id=user_id)
    return Success(msg="Deleted Successfully")


@router.post("/reset_password", summary="重置密码")
async def reset_password(reset_in: ResetPassword):
    await user_controller.reset_password(reset_in)
    return Success(msg="密码重置成功")
