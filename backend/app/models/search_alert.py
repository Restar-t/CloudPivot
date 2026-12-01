"""全文索引与告警（M8）。

file_index：文本类文件的内容索引；FULLTEXT ngram（MySQL，中文分词）；行随文件
trashed/deleted 同步删除（T15：删除后索引不暴露）；查询连接实时文件状态与成员角色
（T15：索引延迟期不泄露无权内容）。SQLite（单测）无 FULLTEXT，检索路径按方言降级 LIKE。

alert：运营告警（爆破锁定/对账偏差/对象缺失/GC 异常/outbox 永久失败）。
"""
from datetime import datetime

from sqlalchemy import BigInteger, DateTime, Index, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.time import utcnow
from app.db.base import Base
from app.db.types import Int64PK


class FileIndex(Base):
    __tablename__ = "file_index"
    # FULLTEXT ngram 索引由迁移 0007 以原生 SQL 创建（SQLAlchemy 不支持 parser 参数）
    __table_args__ = (
        {"mysql_charset": "utf8mb4", "mysql_collate": "utf8mb4_0900_ai_ci"},
    )

    id: Mapped[int] = mapped_column(Int64PK, primary_key=True, autoincrement=True)
    file_id: Mapped[int] = mapped_column(BigInteger, unique=True, nullable=False)
    space_id: Mapped[int] = mapped_column(BigInteger, nullable=False)  # 成员过滤依据
    version_no: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    content_text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow, server_default=text("CURRENT_TIMESTAMP"),
        onupdate=utcnow,
    )


class Alert(Base):
    __tablename__ = "alert"
    __table_args__ = (
        Index("ix_alert_status_created", "status", "created_at"),
        {"mysql_charset": "utf8mb4", "mysql_collate": "utf8mb4_0900_ai_ci"},
    )

    id: Mapped[int] = mapped_column(Int64PK, primary_key=True, autoincrement=True)
    type: Mapped[str] = mapped_column(String(32), nullable=False)
    detail: Mapped[str] = mapped_column(String(512), nullable=False, default="")
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="OPEN")  # OPEN/RESOLVED
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow, server_default=text("CURRENT_TIMESTAMP")
    )
