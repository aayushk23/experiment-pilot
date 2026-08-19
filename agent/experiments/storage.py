"""Async experiment storage abstractions with SQLite and MongoDB adapters."""

from __future__ import annotations

import abc
import asyncio
import hashlib
import json
import logging
import re
import sqlite3
from pathlib import Path
from typing import Any

from .models import ExperimentFilters, ExperimentListResult, ExperimentRun

logger = logging.getLogger(__name__)


class ExperimentStoreError(RuntimeError):
    """Raised when an experiment store operation fails."""


class ExperimentConflictError(ExperimentStoreError):
    """Raised when creating an experiment whose ID already exists."""


class ExperimentStore(abc.ABC):
    """Storage contract used by the service and integration layers."""

    @abc.abstractmethod
    async def initialize(self) -> None:
        """Create indexes or local schema needed by the store."""

    @abc.abstractmethod
    async def close(self) -> None:
        """Release store resources."""

    @abc.abstractmethod
    async def create(self, run: ExperimentRun) -> ExperimentRun:
        """Insert a new run, raising on an existing ID."""

    @abc.abstractmethod
    async def save(self, run: ExperimentRun) -> ExperimentRun:
        """Upsert a complete run document."""

    @abc.abstractmethod
    async def get(self, experiment_id: str, owner_id: str) -> ExperimentRun | None:
        """Fetch a run scoped to its owner."""

    @abc.abstractmethod
    async def list(
        self,
        owner_id: str,
        filters: ExperimentFilters,
    ) -> ExperimentListResult:
        """List owner-scoped runs and a pre-pagination total."""

    @abc.abstractmethod
    async def delete(self, experiment_id: str, owner_id: str) -> bool:
        """Delete an owner-scoped run, returning whether it existed."""


class SQLiteExperimentStore(ExperimentStore):
    """Zero-dependency local store using one short-lived connection per call."""

    def __init__(self, path: str | Path):
        self.path = Path(path).expanduser().resolve()

    async def initialize(self) -> None:
        try:
            await asyncio.to_thread(self._initialize_sync)
        except (OSError, sqlite3.Error) as exc:
            raise ExperimentStoreError(
                f"Could not initialize SQLite store: {exc}"
            ) from exc

    async def close(self) -> None:
        return None

    async def create(self, run: ExperimentRun) -> ExperimentRun:
        try:
            await asyncio.to_thread(self._create_sync, run)
        except sqlite3.IntegrityError as exc:
            raise ExperimentConflictError(
                f"Experiment {run.id!r} already exists"
            ) from exc
        except (OSError, sqlite3.Error) as exc:
            raise ExperimentStoreError(f"Could not create experiment: {exc}") from exc
        return run

    async def save(self, run: ExperimentRun) -> ExperimentRun:
        try:
            await asyncio.to_thread(self._save_sync, run)
        except (OSError, sqlite3.Error) as exc:
            raise ExperimentStoreError(f"Could not save experiment: {exc}") from exc
        return run

    async def get(self, experiment_id: str, owner_id: str) -> ExperimentRun | None:
        try:
            payload = await asyncio.to_thread(self._get_sync, experiment_id, owner_id)
        except (OSError, sqlite3.Error) as exc:
            raise ExperimentStoreError(f"Could not read experiment: {exc}") from exc
        return ExperimentRun.model_validate_json(payload) if payload else None

    async def list(
        self,
        owner_id: str,
        filters: ExperimentFilters,
    ) -> ExperimentListResult:
        try:
            rows, total = await asyncio.to_thread(self._list_sync, owner_id, filters)
        except (OSError, sqlite3.Error) as exc:
            raise ExperimentStoreError(f"Could not list experiments: {exc}") from exc
        return ExperimentListResult(
            items=[ExperimentRun.model_validate_json(payload) for payload in rows],
            total=total,
        )

    async def delete(self, experiment_id: str, owner_id: str) -> bool:
        try:
            return await asyncio.to_thread(self._delete_sync, experiment_id, owner_id)
        except (OSError, sqlite3.Error) as exc:
            raise ExperimentStoreError(f"Could not delete experiment: {exc}") from exc

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=10)
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA busy_timeout = 10000")
        return connection

    def _initialize_sync(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as connection:
            connection.execute("PRAGMA journal_mode = WAL")
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS experiments (
                    id TEXT NOT NULL,
                    owner_id TEXT NOT NULL,
                    session_id TEXT NOT NULL,
                    task TEXT NOT NULL,
                    status TEXT NOT NULL,
                    is_demo INTEGER NOT NULL,
                    started_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    model_ids TEXT NOT NULL,
                    dataset_ids TEXT NOT NULL,
                    payload TEXT NOT NULL,
                    PRIMARY KEY (owner_id, id)
                )
                """
            )
            primary_key = [
                row[1]
                for row in sorted(
                    connection.execute("PRAGMA table_info(experiments)"),
                    key=lambda row: row[5] or 999,
                )
                if row[5]
            ]
            if primary_key == ["id"]:
                connection.executescript(
                    """
                    ALTER TABLE experiments RENAME TO experiments_legacy;
                    CREATE TABLE experiments (
                        id TEXT NOT NULL,
                        owner_id TEXT NOT NULL,
                        session_id TEXT NOT NULL,
                        task TEXT NOT NULL,
                        status TEXT NOT NULL,
                        is_demo INTEGER NOT NULL,
                        started_at TEXT NOT NULL,
                        updated_at TEXT NOT NULL,
                        model_ids TEXT NOT NULL,
                        dataset_ids TEXT NOT NULL,
                        payload TEXT NOT NULL,
                        PRIMARY KEY (owner_id, id)
                    );
                    INSERT OR IGNORE INTO experiments SELECT * FROM experiments_legacy;
                    DROP TABLE experiments_legacy;
                    """
                )
            connection.executescript(
                """
                CREATE INDEX IF NOT EXISTS idx_experiments_owner_started
                    ON experiments(owner_id, started_at DESC, id DESC);
                CREATE INDEX IF NOT EXISTS idx_experiments_owner_status
                    ON experiments(owner_id, status);
                CREATE INDEX IF NOT EXISTS idx_experiments_owner_session
                    ON experiments(owner_id, session_id);
                """
            )

    def _create_sync(self, run: ExperimentRun) -> None:
        values = _sqlite_values(run)
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO experiments (
                    id, owner_id, session_id, task, status, is_demo,
                    started_at, updated_at, model_ids, dataset_ids, payload
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                values,
            )

    def _save_sync(self, run: ExperimentRun) -> None:
        values = _sqlite_values(run)
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO experiments (
                    id, owner_id, session_id, task, status, is_demo,
                    started_at, updated_at, model_ids, dataset_ids, payload
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(owner_id, id) DO UPDATE SET
                    session_id = excluded.session_id,
                    task = excluded.task,
                    status = excluded.status,
                    is_demo = excluded.is_demo,
                    started_at = excluded.started_at,
                    updated_at = excluded.updated_at,
                    model_ids = excluded.model_ids,
                    dataset_ids = excluded.dataset_ids,
                    payload = excluded.payload
                """,
                values,
            )

    def _get_sync(self, experiment_id: str, owner_id: str) -> str | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT payload FROM experiments WHERE id = ? AND owner_id = ?",
                (experiment_id, owner_id),
            ).fetchone()
        return str(row[0]) if row else None

    def _list_sync(
        self,
        owner_id: str,
        filters: ExperimentFilters,
    ) -> tuple[list[str], int]:
        clauses = ["owner_id = ?"]
        parameters: list[Any] = [owner_id]
        if filters.status is not None:
            clauses.append("status = ?")
            parameters.append(filters.status.value)
        if filters.session_id:
            clauses.append("session_id = ?")
            parameters.append(filters.session_id)
        if filters.demo is not None:
            clauses.append("is_demo = ?")
            parameters.append(int(filters.demo))
        if filters.date_from is not None:
            clauses.append("started_at >= ?")
            parameters.append(filters.date_from.isoformat())
        if filters.date_to is not None:
            clauses.append("started_at <= ?")
            parameters.append(filters.date_to.isoformat())
        if filters.model:
            clauses.append("model_ids LIKE ? ESCAPE '\\'")
            parameters.append(f"%{_escape_like(filters.model)}%")
        if filters.dataset:
            clauses.append("dataset_ids LIKE ? ESCAPE '\\'")
            parameters.append(f"%{_escape_like(filters.dataset)}%")
        if filters.search:
            escaped = f"%{_escape_like(filters.search)}%"
            clauses.append(
                "(id LIKE ? ESCAPE '\\' OR task LIKE ? ESCAPE '\\' "
                "OR session_id LIKE ? ESCAPE '\\' OR model_ids LIKE ? ESCAPE '\\' "
                "OR dataset_ids LIKE ? ESCAPE '\\')"
            )
            parameters.extend([escaped] * 5)

        where = " AND ".join(clauses)
        with self._connect() as connection:
            total = int(
                connection.execute(
                    f"SELECT COUNT(*) FROM experiments WHERE {where}",
                    parameters,
                ).fetchone()[0]
            )
            rows = connection.execute(
                f"SELECT payload FROM experiments WHERE {where} "
                "ORDER BY started_at DESC, id DESC LIMIT ? OFFSET ?",
                [*parameters, filters.limit, filters.offset],
            ).fetchall()
        return [str(row[0]) for row in rows], total

    def _delete_sync(self, experiment_id: str, owner_id: str) -> bool:
        with self._connect() as connection:
            cursor = connection.execute(
                "DELETE FROM experiments WHERE id = ? AND owner_id = ?",
                (experiment_id, owner_id),
            )
        return cursor.rowcount > 0


class MongoExperimentStore(ExperimentStore):
    """Optional adapter over an already-configured synchronous Mongo database."""

    def __init__(
        self,
        database: Any,
        *,
        collection_name: str = "experiments",
        client: Any | None = None,
    ):
        self.collection = database[collection_name]
        self.client = client

    async def initialize(self) -> None:
        try:
            await asyncio.to_thread(self._initialize_sync)
        except Exception as exc:
            raise ExperimentStoreError(
                f"Could not initialize Mongo store: {exc}"
            ) from exc

    async def close(self) -> None:
        if self.client is not None:
            await asyncio.to_thread(self.client.close)

    async def create(self, run: ExperimentRun) -> ExperimentRun:
        try:
            await asyncio.to_thread(self.collection.insert_one, _mongo_document(run))
        except Exception as exc:
            if exc.__class__.__name__ == "DuplicateKeyError":
                raise ExperimentConflictError(
                    f"Experiment {run.id!r} already exists"
                ) from exc
            raise ExperimentStoreError(f"Could not create experiment: {exc}") from exc
        return run

    async def save(self, run: ExperimentRun) -> ExperimentRun:
        document = _mongo_document(run)
        try:
            await asyncio.to_thread(
                self.collection.replace_one,
                {
                    "_id": _mongo_storage_key(run.owner_id, run.id),
                    "owner_id": run.owner_id,
                },
                document,
                upsert=True,
            )
        except Exception as exc:
            raise ExperimentStoreError(f"Could not save experiment: {exc}") from exc
        return run

    async def get(self, experiment_id: str, owner_id: str) -> ExperimentRun | None:
        try:
            document = await asyncio.to_thread(
                self.collection.find_one,
                {
                    "_id": _mongo_storage_key(owner_id, experiment_id),
                    "owner_id": owner_id,
                },
            )
        except Exception as exc:
            raise ExperimentStoreError(f"Could not read experiment: {exc}") from exc
        return _run_from_mongo(document) if document else None

    async def list(
        self,
        owner_id: str,
        filters: ExperimentFilters,
    ) -> ExperimentListResult:
        query = _mongo_query(owner_id, filters)
        try:
            total, documents = await asyncio.to_thread(
                self._list_sync,
                query,
                filters.limit,
                filters.offset,
            )
        except Exception as exc:
            raise ExperimentStoreError(f"Could not list experiments: {exc}") from exc
        return ExperimentListResult(
            items=[_run_from_mongo(document) for document in documents],
            total=total,
        )

    async def delete(self, experiment_id: str, owner_id: str) -> bool:
        try:
            result = await asyncio.to_thread(
                self.collection.delete_one,
                {
                    "_id": _mongo_storage_key(owner_id, experiment_id),
                    "owner_id": owner_id,
                },
            )
        except Exception as exc:
            raise ExperimentStoreError(f"Could not delete experiment: {exc}") from exc
        return bool(result.deleted_count)

    def _initialize_sync(self) -> None:
        self.collection.create_index([("owner_id", 1), ("started_at", -1)])
        self.collection.create_index([("owner_id", 1), ("status", 1)])
        self.collection.create_index([("owner_id", 1), ("session_id", 1)])
        self.collection.create_index([("owner_id", 1), ("model_ids", 1)])
        self.collection.create_index([("owner_id", 1), ("dataset_ids", 1)])

    def _list_sync(
        self,
        query: dict[str, Any],
        limit: int,
        offset: int,
    ) -> tuple[int, list[dict[str, Any]]]:
        total = int(self.collection.count_documents(query))
        cursor = (
            self.collection.find(query)
            .sort([("started_at", -1), ("_id", -1)])
            .skip(offset)
            .limit(limit)
        )
        return total, list(cursor)


class FallbackExperimentStore(ExperimentStore):
    """Choose a primary store at initialization, otherwise use local fallback."""

    def __init__(self, primary: ExperimentStore, fallback: ExperimentStore):
        self.primary = primary
        self.fallback = fallback
        self.active: ExperimentStore | None = None
        self.primary_error: ExperimentStoreError | None = None

    async def initialize(self) -> None:
        try:
            await self.primary.initialize()
        except ExperimentStoreError as exc:
            self.primary_error = exc
            await self.primary.close()
            await self.fallback.initialize()
            self.active = self.fallback
            logger.warning(
                "Primary experiment store %s unavailable; activated fallback store %s",
                type(self.primary).__name__,
                type(self.fallback).__name__,
            )
        else:
            self.active = self.primary

    async def close(self) -> None:
        if self.active is not None:
            await self.active.close()

    async def create(self, run: ExperimentRun) -> ExperimentRun:
        return await self._selected().create(run)

    async def save(self, run: ExperimentRun) -> ExperimentRun:
        return await self._selected().save(run)

    async def get(self, experiment_id: str, owner_id: str) -> ExperimentRun | None:
        return await self._selected().get(experiment_id, owner_id)

    async def list(
        self,
        owner_id: str,
        filters: ExperimentFilters,
    ) -> ExperimentListResult:
        return await self._selected().list(owner_id, filters)

    async def delete(self, experiment_id: str, owner_id: str) -> bool:
        return await self._selected().delete(experiment_id, owner_id)

    def _selected(self) -> ExperimentStore:
        if self.active is None:
            raise ExperimentStoreError("Store has not been initialized")
        return self.active


def _sqlite_values(run: ExperimentRun) -> tuple[Any, ...]:
    return (
        run.id,
        run.owner_id,
        run.session_id,
        run.task,
        run.status.value,
        int(run.is_demo),
        run.started_at.isoformat(),
        run.updated_at.isoformat(),
        json.dumps([model.model_id for model in run.models]),
        json.dumps([dataset.dataset_id for dataset in run.datasets]),
        run.model_dump_json(),
    )


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _mongo_document(run: ExperimentRun) -> dict[str, Any]:
    document = run.model_dump(mode="json")
    document["_id"] = _mongo_storage_key(run.owner_id, run.id)
    document["model_ids"] = [model.model_id for model in run.models]
    document["dataset_ids"] = [dataset.dataset_id for dataset in run.datasets]
    return document


def _run_from_mongo(document: dict[str, Any]) -> ExperimentRun:
    payload = dict(document)
    payload.pop("_id", None)
    payload.pop("model_ids", None)
    payload.pop("dataset_ids", None)
    return ExperimentRun.model_validate(payload)


def _mongo_storage_key(owner_id: str, experiment_id: str) -> str:
    canonical = json.dumps([owner_id, experiment_id], separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _mongo_datetime(value: Any) -> str:
    return value.isoformat().replace("+00:00", "Z")


def _mongo_query(owner_id: str, filters: ExperimentFilters) -> dict[str, Any]:
    query: dict[str, Any] = {"owner_id": owner_id}
    if filters.status is not None:
        query["status"] = filters.status.value
    if filters.session_id:
        query["session_id"] = filters.session_id
    if filters.demo is not None:
        query["is_demo"] = filters.demo
    if filters.model:
        query["model_ids"] = filters.model
    if filters.dataset:
        query["dataset_ids"] = filters.dataset
    if filters.date_from is not None or filters.date_to is not None:
        date_query: dict[str, str] = {}
        if filters.date_from is not None:
            date_query["$gte"] = _mongo_datetime(filters.date_from)
        if filters.date_to is not None:
            date_query["$lte"] = _mongo_datetime(filters.date_to)
        query["started_at"] = date_query
    if filters.search:
        escaped = {"$regex": re.escape(filters.search), "$options": "i"}
        query["$or"] = [
            {"id": escaped},
            {"task": escaped},
            {"session_id": escaped},
            {"model_ids": escaped},
            {"dataset_ids": escaped},
        ]
    return query
