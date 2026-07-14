from datetime import datetime
from typing import Optional

from pydantic import BaseModel, EmailStr, Field, field_validator, model_validator

from app.utils.password_policy import validate_strong_password


class BaseUser(BaseModel):
    id: int
    email: Optional[EmailStr] = None
    username: Optional[str] = None
    is_active: Optional[bool] = True
    is_superuser: Optional[bool] = False
    created_at: Optional[datetime]
    updated_at: Optional[datetime]
    last_login: Optional[datetime]
    roles: Optional[list] = []


class DepartmentAssignmentMixin(BaseModel):
    department_ids: list[int] = Field(default_factory=list)
    primary_department_id: int | None = None

    @model_validator(mode="after")
    def validate_department_assignment(self) -> "DepartmentAssignmentMixin":
        if len(self.department_ids) != len(set(self.department_ids)):
            raise ValueError("department_ids must not contain duplicate values")
        if self.primary_department_id is not None and self.primary_department_id not in self.department_ids:
            raise ValueError("primary_department_id must be included in department_ids")
        return self


class UserCreate(DepartmentAssignmentMixin):
    email: EmailStr = Field(example="admin@qq.com")
    username: str = Field(example="admin")
    password: str = Field(example="123456")
    is_active: Optional[bool] = True
    is_superuser: Optional[bool] = False
    role_ids: list[int] = Field(default_factory=list)

    def create_dict(self):
        return self.model_dump(
            exclude_unset=True,
            exclude={"role_ids", "department_ids", "primary_department_id"},
        )


class UserUpdate(DepartmentAssignmentMixin):
    id: int
    email: EmailStr
    username: str
    is_active: Optional[bool] = True
    is_superuser: Optional[bool] = False
    role_ids: list[int] = Field(default_factory=list)


class UpdatePassword(BaseModel):
    old_password: str = Field(description="旧密码")
    new_password: str = Field(description="新密码")


class ResetPassword(BaseModel):
    user_id: int = Field(description="用户ID")
    new_password: str = Field(description="新密码")
    confirm_password: str = Field(description="确认密码")

    @field_validator("new_password")
    @classmethod
    def validate_password_strength(cls, password: str) -> str:
        validate_strong_password(password)
        return password

    @model_validator(mode="after")
    def validate_confirmation(self) -> "ResetPassword":
        if self.new_password != self.confirm_password:
            raise ValueError("passwords do not match")
        return self
