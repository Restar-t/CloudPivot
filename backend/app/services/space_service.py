"""团队空间服务（M8.5）：创建/成员管理（ADMIN+，不可动 OWNER）/空间独立配额。

- 创建者 = OWNER；空间配额继承创建者的 user.quota_bytes（PLAN §2.2）；
- 成员角色：VIEWER/EDITOR/ADMIN；ADMIN 可管理成员但不可增删改 OWNER 行；
- 移除成员前校验其无进行中任务依赖？简化：空间数据不动，仅移除成员资格；
  OWNER 唯一且不可移除/降级（转让所有权不在本期范围，记录已知限制）。
"""
import logging

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import BizError, ErrorCode
from app.core.logging import space_id_var
from app.models.quota_usage import QuotaUsage
from app.models.space import (
    ROLE_ADMIN,
    ROLE_EDITOR,
    ROLE_OWNER,
    ROLE_VIEWER,
    SPACE_TYPE_PERSONAL,
    SPACE_TYPE_TEAM,
    Space,
    SpaceMember,
)
from app.models.user import User
from app.services.permission import PermissionResolver, ensure_role, get_personal_space

logger = logging.getLogger(__name__)

_ASSIGNABLE_ROLES = {ROLE_VIEWER, ROLE_EDITOR, ROLE_ADMIN}


async def create_team_space(db: AsyncSession, user: User, name: str) -> dict:
    space = Space(type=SPACE_TYPE_TEAM, name=name, owner_id=user.id)
    db.add(space)
    await db.flush()
    db.add(SpaceMember(space_id=space.id, user_id=user.id, role=ROLE_OWNER))
    owner = await db.get(User, user.id)
    db.add(QuotaUsage(space_id=space.id, used_bytes=0, reserved_bytes=0))
    await db.commit()
    await db.refresh(space)
    logger.info("team space created", extra={"space_id": space.id, "user_id": user.id})
    return {"id": space.id, "name": space.name, "type": space.type,
            "quota_bytes": int(owner.quota_bytes), "role": ROLE_OWNER}


async def list_my_spaces(db: AsyncSession, user: User) -> list[dict]:
    rows = (await db.execute(
        select(Space, SpaceMember.role)
        .join(SpaceMember, SpaceMember.space_id == Space.id)
        .where(SpaceMember.user_id == user.id)
        .order_by(Space.id)
    )).all()
    out = []
    for space, role in rows:
        usage = await db.get(QuotaUsage, space.id)
        owner = await db.get(User, space.owner_id)
        out.append({
            "id": space.id, "name": space.name, "type": space.type, "role": role,
            "owner_name": owner.username if owner else "?",
            "used_bytes": usage.used_bytes if usage else 0,
            "quota_bytes": int(owner.quota_bytes) if space.type == SPACE_TYPE_PERSONAL else -1,
        })
    return out


async def _require_space_admin(db: AsyncSession, user: User, space_id: int) -> None:
    role = await PermissionResolver.get_role(db, user.id, space_id)
    if role is None:
        raise BizError(ErrorCode.NOT_FOUND)
    if role not in (ROLE_ADMIN, ROLE_OWNER):
        raise BizError(ErrorCode.FORBIDDEN, message="成员管理需要 ADMIN 及以上权限")


async def list_members(db: AsyncSession, user: User, space_id: int) -> list[dict]:
    await _require_space_admin(db, user, space_id)
    rows = (await db.execute(
        select(User.username, SpaceMember.role, SpaceMember.user_id)
        .join(SpaceMember, SpaceMember.user_id == User.id)
        .where(SpaceMember.space_id == space_id)
        .order_by(SpaceMember.id)
    )).all()
    return [{"user_id": uid, "username": uname, "role": role} for uname, role, uid in rows]


async def add_member(db: AsyncSession, user: User, space_id: int, username: str, role: str) -> dict:
    await _require_space_admin(db, user, space_id)
    if role not in _ASSIGNABLE_ROLES:
        raise BizError(ErrorCode.BAD_REQUEST, message="角色只能是 VIEWER/EDITOR/ADMIN")
    target = (await db.execute(select(User).where(User.username == username))).scalar_one_or_none()
    if target is None:
        raise BizError(ErrorCode.NOT_FOUND, message="用户不存在")
    if target.id == user.id:
        raise BizError(ErrorCode.BAD_REQUEST, message="不能对自己操作")
    exists = await PermissionResolver.get_role(db, target.id, space_id)
    if exists is not None:
        raise BizError(ErrorCode.NAME_CONFLICT, message="该用户已是空间成员")
    db.add(SpaceMember(space_id=space_id, user_id=target.id, role=role))
    await db.commit()
    logger.info("member added", extra={"space_id": space_id, "target": username, "role": role})
    return {"user_id": target.id, "username": username, "role": role}


async def change_member_role(db: AsyncSession, user: User, space_id: int, member_user_id: int, new_role: str) -> dict:
    await _require_space_admin(db, user, space_id)
    if new_role not in _ASSIGNABLE_ROLES:
        raise BizError(ErrorCode.BAD_REQUEST, message="角色只能是 VIEWER/EDITOR/ADMIN")
    member = (
        await db.execute(
            select(SpaceMember).where(
                SpaceMember.space_id == space_id, SpaceMember.user_id == member_user_id
            )
        )
    ).scalar_one_or_none()
    if member is None:
        raise BizError(ErrorCode.NOT_FOUND)
    if member.role == ROLE_OWNER:
        raise BizError(ErrorCode.FORBIDDEN, message="不能变更 OWNER 的角色")
    member.role = new_role
    await db.commit()
    logger.info("member role changed", extra={"space_id": space_id, "member": member_user_id, "role": new_role})
    return {"user_id": member_user_id, "role": new_role}


async def remove_member(db: AsyncSession, user: User, space_id: int, member_user_id: int) -> dict:
    await _require_space_admin(db, user, space_id)
    member = (
        await db.execute(
            select(SpaceMember).where(
                SpaceMember.space_id == space_id, SpaceMember.user_id == member_user_id
            )
        )
    ).scalar_one_or_none()
    if member is None:
        raise BizError(ErrorCode.NOT_FOUND)
    if member.role == ROLE_OWNER:
        raise BizError(ErrorCode.FORBIDDEN, message="不能移除 OWNER")
    await db.delete(member)
    await db.commit()
    logger.info("member removed", extra={"space_id": space_id, "member": member_user_id})
    return {"removed": True, "user_id": member_user_id}
