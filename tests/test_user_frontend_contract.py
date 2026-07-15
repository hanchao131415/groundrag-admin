import re
from pathlib import Path

# 基于测试文件位置定位项目资源,避免依赖当前工作目录(cwd)。
# tests/ 在项目根下,parents[1] 即项目根。
_PROJECT_ROOT = Path(__file__).resolve().parents[1]
USER_VIEW = _PROJECT_ROOT / "web" / "src" / "views" / "system" / "user" / "index.vue"


def user_view_source() -> str:
    return USER_VIEW.read_text(encoding="utf-8")


def test_user_modal_supports_multiple_departments_and_primary_department() -> None:
    source = user_view_source()

    department_select = re.search(
        r'<NTreeSelect\s+[^>]*v-model:value="modalForm\.department_ids"[^>]*>',
        source,
        re.DOTALL,
    )
    assert department_select is not None
    assert re.search(r"\bmultiple\b", department_select.group())
    assert re.search(r':cascade="false"', department_select.group())
    assert 'v-model:value="modalForm.primary_department_id"' in source
    assert ':options="selectedDepartmentOptions"' in source


def test_primary_department_is_cleared_when_membership_is_removed() -> None:
    source = user_view_source()

    assert re.search(r"watch\(\s*\(\)\s*=>\s*modalForm\.value\.department_ids", source)
    assert re.search(
        r"modalForm\.value\.primary_department_id\s*=\s*null", source
    )


def test_user_list_and_edit_use_membership_response_fields() -> None:
    source = user_view_source()

    assert "row.departments" in source
    assert "is_primary" in source
    assert "modalForm.value.department_ids" in source
    assert "row.department_ids" in source
    assert "modalForm.value.primary_department_id" in source
    assert "row.primary_department_id" in source
    assert "modalForm.value.dept_id" not in source
    assert "row.dept?.id" not in source


def test_user_modal_preserves_role_and_secure_password_reset_controls() -> None:
    source = user_view_source()

    assert 'v-model:value="modalForm.role_ids"' in source
    assert 'v-model:value="modalForm.is_superuser"' in source
    assert 'v-model:value="modalForm.is_active"' in source
    assert "api.resetPassword" in source
    assert 'v-model:value="resetForm.new_password"' in source
    assert 'v-model:value="resetForm.confirm_password"' in source
    assert 'type="password"' in source
