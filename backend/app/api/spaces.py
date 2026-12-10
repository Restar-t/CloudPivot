"""团队空间接口（M8.5）+ 告警列表（M8.4）。"""
from fastapi import APIRouter, Query
from pydantic import BaseModel, Field

from app.core.response import ApiRoute
from app.core.config import get_settings
from app.core.errors import BizError, ErrorCode
from app.deps import CurrentUser, DB
from app.services import alert_service, space_service

router = APIRouter(route_class=ApiRoute, tags=["spaces"])


class SpaceCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=64)


class MemberRequest(BaseModel):
    username: str = Field(min_length=1, max_length=32)
    role: str = Field(pattern="^(VIEWER|EDITOR|ADMIN)$")


class MemberRoleRequest(BaseModel):
    role: str = Field(pattern="^(VIEWER|EDITOR|ADMIN)$")


@router.post("/spaces")
async def create_space(body: SpaceCreateRequest, user: CurrentUser, db: DB) -> dict:
    return await space_service.create_team_space(db, user, body.name)


@router.get("/spaces")
async def my_spaces(user: CurrentUser, db: DB) -> dict:
    return {"items": await space_service.list_my_spaces(db, user)}


@router.get("/spaces/{space_id}/members")
async def members(space_id: int, user: CurrentUser, db: DB) -> dict:
    return {"items": await space_service.list_members(db, user, space_id)}


@router.post("/spaces/{space_id}/members")
async def add_member(space_id: int, body: MemberRequest, user: CurrentUser, db: DB) -> dict:
    return await space_service.add_member(db, user, space_id, body.username, body.role)


@router.patch("/spaces/{space_id}/members/{member_user_id}")
async def change_role(
    space_id: int, member_user_id: int, body: MemberRoleRequest, user: CurrentUser, db: DB
) -> dict:
    return await space_service.change_member_role(db, user, space_id, member_user_id, body.role)


@router.delete("/spaces/{space_id}/members/{member_user_id}")
async def remove_member(space_id: int, member_user_id: int, user: CurrentUser, db: DB) -> dict:
    return await space_service.remove_member(db, user, space_id, member_user_id)


@router.get("/alerts")
async def alerts(
    status: str = Query(default=None, pattern="^(OPEN|RESOLVED)$"),
    user: CurrentUser = None, db: DB = None,
) -> dict:
    if not _can_read_alerts(user.id):
        raise BizError(ErrorCode.FORBIDDEN)
    return {"items": await alert_service.list_alerts(db, status)}


def _can_read_alerts(user_id: int) -> bool:
    return str(user_id) in {
        value.strip() for value in get_settings().alert_admin_user_ids.split(",")
        if value.strip()
    }


@router.get("/alerts/access")
async def alert_access(user: CurrentUser) -> dict:
    return {"allowed": _can_read_alerts(user.id)}
