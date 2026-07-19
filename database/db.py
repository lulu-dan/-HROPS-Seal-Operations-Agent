"""SQLAlchemy 会话与数据库引擎。"""

from __future__ import annotations

from collections.abc import Generator

from sqlalchemy import Engine, create_engine, event, inspect
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.pool import StaticPool

from config.settings import get_settings


class Base(DeclarativeBase):
    pass


def create_engine_for_url(database_url: str, *, echo: bool = False) -> Engine:
    options: dict[str, object] = {"echo": echo}
    if database_url.startswith("sqlite"):
        options["connect_args"] = {"check_same_thread": False}
        if database_url in {"sqlite://", "sqlite:///:memory:"}:
            options["poolclass"] = StaticPool
    database_engine = create_engine(database_url, **options)
    if database_url.startswith("sqlite"):
        @event.listens_for(database_engine, "connect")
        def _enable_sqlite_foreign_keys(dbapi_connection: object, _: object) -> None:
            cursor = dbapi_connection.cursor()  # type: ignore[attr-defined]
            try:
                cursor.execute("PRAGMA foreign_keys=ON")
            finally:
                cursor.close()
    return database_engine


def create_session_factory(bind: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=bind, class_=Session, autoflush=False, expire_on_commit=False)


engine = create_engine_for_url(get_settings().database_url)
SessionLocal = create_session_factory(engine)


def get_session() -> Generator[Session, None, None]:
    """适用于脚本、UI 或依赖注入的会话上下文生成器。"""

    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


def init_database(bind: Engine | None = None) -> None:
    # 延迟导入确保所有映射类已经注册到 metadata。
    import models  # noqa: F401

    target = bind or engine
    Base.metadata.create_all(target)
    _upgrade_sqlite_schema(target)


def _upgrade_sqlite_schema(bind: Engine) -> None:
    """为旧 SQLite 数据库执行幂等的轻量兼容升级。

    当前项目没有引入迁移框架；这里只处理 V1/V1.1 的固定新增列、旧业务
    类型映射和 P0/P1 韧性增强字段。新数据库和内存数据库同样可安全调用。
    """

    if bind.dialect.name != "sqlite":
        return

    with bind.begin() as connection:
        schema = inspect(connection)
        if not schema.has_table("seal_tickets"):
            return
        existing = {column["name"] for column in schema.get_columns("seal_tickets")}
        column_definitions: dict[str, str] = {
            "business_reason": "TEXT",
            "attachment": "TEXT",
            "certificate_type": "VARCHAR(100)",
            "change_description": "TEXT",
            "assigned_to": "VARCHAR(100)",
            "sla_hours": "FLOAT NOT NULL DEFAULT 72.0",
            "sla_deadline": "DATETIME",
            "sla_status": "VARCHAR(16) NOT NULL DEFAULT 'NORMAL'",
            "version": "INTEGER NOT NULL DEFAULT 1",
            "idempotency_key": "VARCHAR(128)",
            "data_quality_status": "VARCHAR(16) NOT NULL DEFAULT 'VALID'",
        }
        added = set(column_definitions) - existing
        for name, sql_type in column_definitions.items():
            if name not in existing:
                connection.exec_driver_sql(
                    f"ALTER TABLE seal_tickets ADD COLUMN {name} {sql_type}"
                )

        # 旧分类到 V1.1 通用用印分类的映射仅用于兼容已有虚构样例。
        connection.exec_driver_sql(
            """
            UPDATE seal_tickets
            SET ticket_type = CASE ticket_type
                WHEN 'ONBOARDING' THEN 'SEAL_CERTIFICATE'
                WHEN 'OFFBOARDING' THEN 'SEAL_CERTIFICATE'
                WHEN 'RENEWAL' THEN 'SEAL_CONTRACT'
                WHEN 'TRANSFER' THEN 'SEAL_CHANGE'
                WHEN 'UNION' THEN 'SEAL_AGREEMENT'
                WHEN 'OTHER' THEN 'SEAL_OTHER'
                ELSE ticket_type
            END
            WHERE ticket_type IN (
                'ONBOARDING', 'OFFBOARDING', 'RENEWAL',
                'TRANSFER', 'UNION', 'OTHER'
            )
            """
        )

        if "sla_hours" in added:
            connection.exec_driver_sql(
                """
                UPDATE seal_tickets
                SET sla_hours = CASE ticket_type
                    WHEN 'SEAL_CONTRACT' THEN 48.0
                    WHEN 'SEAL_CERTIFICATE' THEN 24.0
                    WHEN 'SEAL_CHANGE' THEN 36.0
                    WHEN 'SEAL_AGREEMENT' THEN 48.0
                    ELSE 72.0
                END
                """
            )
        else:
            connection.exec_driver_sql(
                "UPDATE seal_tickets SET sla_hours = 72.0 WHERE sla_hours IS NULL"
            )

        connection.exec_driver_sql(
            """
            UPDATE seal_tickets
            SET sla_deadline = datetime(
                submit_time,
                '+' || CAST(sla_hours AS TEXT) || ' hours'
            )
            WHERE sla_deadline IS NULL
            """
        )
        connection.exec_driver_sql(
            """
            UPDATE seal_tickets
            SET sla_status = CASE
                WHEN status IN ('COMPLETED', 'ARCHIVED', 'CANCELLED') THEN
                    CASE
                        WHEN completed_at IS NOT NULL AND completed_at > sla_deadline
                            THEN 'BREACHED'
                        ELSE 'NORMAL'
                    END
                WHEN sla_deadline < CURRENT_TIMESTAMP THEN 'BREACHED'
                WHEN sla_deadline <= datetime(CURRENT_TIMESTAMP, '+6 hours') THEN 'WARNING'
                ELSE 'NORMAL'
            END
            WHERE sla_deadline IS NOT NULL
            """
        )
        connection.exec_driver_sql(
            "CREATE INDEX IF NOT EXISTS ix_seal_tickets_assigned_to "
            "ON seal_tickets (assigned_to)"
        )
        connection.exec_driver_sql(
            "CREATE INDEX IF NOT EXISTS ix_seal_tickets_sla_deadline "
            "ON seal_tickets (sla_deadline)"
        )
        connection.exec_driver_sql(
            "CREATE INDEX IF NOT EXISTS ix_seal_tickets_sla_status "
            "ON seal_tickets (sla_status)"
        )
        connection.exec_driver_sql(
            "CREATE UNIQUE INDEX IF NOT EXISTS ix_seal_tickets_idempotency_key "
            "ON seal_tickets (idempotency_key) WHERE idempotency_key IS NOT NULL"
        )
        connection.exec_driver_sql(
            "CREATE INDEX IF NOT EXISTS ix_seal_tickets_data_quality_status "
            "ON seal_tickets (data_quality_status)"
        )


def drop_database(bind: Engine | None = None) -> None:
    import models  # noqa: F401

    Base.metadata.drop_all(bind or engine)
