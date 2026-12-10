"""异步任务消费者（M8.1/M8.2）：缩略图 + 全文索引 + 删除清理。

纪律（T15）：
- 任务带 fileId+versionId；写回前校验仍是当前版本（旧任务不覆盖新版本）；
- 文件 trashed/deleted → 同步删索引与缩略图（删除后不暴露）；
- 索引/缩略图为异步产物，查询侧永远连接实时文件状态与成员角色（延迟期不泄露）。
"""
import io
import logging

from sqlalchemy import delete as _delete
from sqlalchemy import select

from app.core.config import get_settings
from app.models.file_version import FileVersion
from app.models.search_alert import FileIndex
from app.models.storage_object import StorageObject
from app.models.user_file import FILE_STATUS_NORMAL, UserFile

logger = logging.getLogger(__name__)

_IMAGE_MAGIC = (b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n", b"GIF87a", b"GIF89a")
_THUMB_MAX = 256


def thumb_key(version_id: int) -> str:
    return f"thumb/{version_id}.png"


def _is_image(head: bytes) -> bool:
    return any(head.startswith(m) for m in _IMAGE_MAGIC)


async def on_file_created(db, storage, event_id: int, payload: dict) -> None:
    """file.created / version.created：生成缩略图 + 文本索引（写回前校验版本有效性）。"""
    file_id = int(payload["file_id"])
    version_id = int(payload["version_id"])

    version = await db.get(FileVersion, version_id)
    if version is None:
        return
    file = await db.get(UserFile, file_id)
    if file is None or file.status != FILE_STATUS_NORMAL:
        return
    if file.current_version_id != version.id:
        logger.info("stale async task skipped", extra={"event_id": event_id, "file_id": file_id})
        return  # T15：旧任务不覆盖新版本
    obj = await db.get(StorageObject, version.storage_object_id)
    if obj is None:
        return

    from app.core.config import get_settings

    settings = get_settings()
    head = b""
    async for chunk in storage.get_range(obj.bucket, obj.object_key, 0, min(64, obj.size)):
        head += chunk

    # ① 缩略图（图片魔数 → Pillow 缩到 ≤256px，PNG 输出）
    if _is_image(head):
        try:
            from PIL import Image

            raw = b""
            read_cap = min(obj.size, settings.share_preview_text_max_bytes * 8)
            async for chunk in storage.get_range(obj.bucket, obj.object_key, 0, read_cap):
                raw += chunk
            with Image.open(io.BytesIO(raw)) as im:
                im.thumbnail((_THUMB_MAX, _THUMB_MAX))
                buf = io.BytesIO()
                im.convert("RGB").save(buf, format="PNG")
            await storage.put_stream(
                storage.bucket_candidate, thumb_key(version_id), io.BytesIO(buf.getvalue()),
                buf.getbuffer().nbytes, content_type="image/png",
            )
        except Exception as exc:  # noqa: BLE001 — 缩略图失败不影响主流程
            logger.warning("thumbnail generation failed", extra={"event_id": event_id, "error": str(exc)})

    # ② 文本索引（≤1MiB，UTF-8/GBK）
    ext = file.name.rsplit(".", 1)[-1].lower() if "." in file.name else ""
    extract_cap = settings.index_extract_max_bytes
    if ext in {"txt", "md", "csv", "json", "log"} and obj.size <= extract_cap:
        data = b""
        async for chunk in storage.get_range(obj.bucket, obj.object_key, 0, min(obj.size, extract_cap)):
            data += chunk
        text = None
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            try:
                text = data.decode("gbk")
            except UnicodeDecodeError:
                pass
        if text is None:
            await db.execute(_delete(FileIndex).where(FileIndex.file_id == file_id))
        else:
            if len(text) > 60000:  # TEXT 列 65535B 上限，utf8mb4 余量
                text = text[:60000]
            existing = (await db.execute(
                select(FileIndex).where(FileIndex.file_id == file_id)
            )).scalar_one_or_none()
            if existing:
                existing.content_text = text
                existing.version_no = version.version_no
                existing.space_id = file.space_id
            else:
                db.add(FileIndex(file_id=file_id, space_id=file.space_id,
                                 version_no=version.version_no, content_text=text))
    await db.commit()


async def on_file_removed(db, storage, event_id: int, payload: dict) -> None:
    """file.trashed / file.deleted：同步删索引与缩略图（T15：删除后不暴露）。"""
    file_id = int(payload.get("file_id", 0))
    await db.execute(_delete(FileIndex).where(FileIndex.file_id == file_id))
    version_id = payload.get("version_id")
    if version_id and storage is not None:
        try:
            await storage.delete(storage.bucket_candidate, thumb_key(int(version_id)))
        except Exception:  # noqa: BLE001 — 已不存在则忽略
            pass
    await db.commit()
