"""File storage by key (decision 2026-11-03, docs/database.md, "Переезд проектов из папок в базу"):
sources, built sheets, DXF and estimates are addressed by a key written in the database, not by a
project folder. Two implementations behind one protocol: a folder on the server volume
(LocalObjectStore) and an S3-compatible bucket — Cloudflare R2 (S3ObjectStore), chosen by
SHTROBA_OBJECTS (store_from_env).

Keys are slash-separated paths of safe segments: `projects/<project id>/sources/<sha256>/plan.pdf`,
`projects/<project id>/builds/<build id>/project.epd`, task photos
`projects/<project id>/work/<task id>/<photo id>.jpg` (source_key, build_key, work_photo_key).
Everything of a project is under `projects/<project id>/` (project_prefix). Product feedback
photos are not a project's: `feedback/<feedback id>/<photo id>.png` (feedback_photo_key).
"""

from __future__ import annotations

import os
import re
import shutil
import uuid
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import TYPE_CHECKING, BinaryIO, Protocol

if TYPE_CHECKING:
    from mypy_boto3_s3 import S3Client

SEGMENT = re.compile(r"^[\w.\- ()]+$")


class ObjectKeyError(ValueError):
    """A key that is not a safe relative path."""


def check_key(key: str) -> str:
    """The key itself if every segment is a plain name: no empty segments, no "." or "..", no
    leading slash or backslash — a key never leaves its storage."""
    parts = key.split("/")
    if not key or any(p in {"", ".", ".."} or not SEGMENT.match(p) for p in parts):
        raise ObjectKeyError(f"недопустимый ключ файла: {key!r}")
    return key


def safe_name(name: str) -> str:
    """A file name as a key segment: characters outside letters, digits, ".-_ ()" become "_"."""
    clean = re.sub(r"[^\w.\- ()]", "_", Path(name).name).strip(" .")
    return clean or "file"


def project_prefix(project_id: uuid.UUID) -> str:
    """Every file of a project: sources, builds, task photos."""
    return check_key(f"projects/{project_id}")


def sources_prefix(project_id: uuid.UUID) -> str:
    """Every source file of a project (the admin deletes them, service/erasure.py)."""
    return check_key(f"{project_prefix(project_id)}/sources")


def source_key(project_id: uuid.UUID, sha256: str, name: str) -> str:
    return check_key(f"{sources_prefix(project_id)}/{sha256}/{safe_name(name)}")


def build_prefix(project_id: uuid.UUID, build_id: uuid.UUID) -> str:
    return check_key(f"projects/{project_id}/builds/{build_id}")


def build_key(project_id: uuid.UUID, build_id: uuid.UUID, rel: str) -> str:
    return check_key(f"{build_prefix(project_id, build_id)}/{rel}")


def work_prefix(project_id: uuid.UUID) -> str:
    return check_key(f"{project_prefix(project_id)}/work")


def work_photo_key(project_id: uuid.UUID, task_id: uuid.UUID, photo_id: uuid.UUID, ext: str) -> str:
    """A task photo or PDF (docs/work-tasks.md, "Фото"); ext without the dot: jpg, pdf."""
    return check_key(f"{work_prefix(project_id)}/{task_id}/{photo_id}.{ext}")


def feedback_photo_key(feedback_id: uuid.UUID, photo_id: uuid.UUID, ext: str) -> str:
    """A photo of product feedback (db/feedback.py); ext without the dot: jpg, png, webp."""
    return check_key(f"feedback/{feedback_id}/{photo_id}.{ext}")


class ObjectStore(Protocol):
    def put(self, key: str, data: bytes) -> None: ...
    def put_stream(self, key: str, stream: BinaryIO) -> None:
        """Write from a stream in chunks, from where it is now: a big upload never sits in memory
        whole (db/intake_queue.py)."""
        ...

    def get(self, key: str) -> bytes: ...
    def exists(self, key: str) -> bool: ...
    def delete_prefix(self, prefix: str) -> None: ...
    def sizes(self) -> dict[str, int]:
        """Every file of the storage: key → size in bytes."""
        ...

    def local_path(self, key: str) -> Path | None:
        """The file on this machine, to serve it without reading into memory; None for remote
        storage (then the API serves get() or a signed link)."""
        ...


class LocalObjectStore:
    """Objects as files under root: root/<key>. Writing goes through a temporary file and a
    rename, so a reader never sees half a file."""

    def __init__(self, root: Path) -> None:
        self.root = root

    def _path(self, key: str) -> Path:
        return self.root / check_key(key)

    def put(self, key: str, data: bytes) -> None:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
        tmp.write_bytes(data)
        tmp.replace(path)

    def put_stream(self, key: str, stream: BinaryIO) -> None:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
        with tmp.open("wb") as out:
            shutil.copyfileobj(stream, out, 1024 * 1024)
        tmp.replace(path)

    def get(self, key: str) -> bytes:
        path = self._path(key)
        if not path.is_file():
            raise FileNotFoundError(f"нет файла {key}")
        return path.read_bytes()

    def exists(self, key: str) -> bool:
        return self._path(key).is_file()

    def delete_prefix(self, prefix: str) -> None:
        """Delete everything under a key prefix (a project, a build)."""
        base = self._path(prefix.rstrip("/"))
        if base.is_file():
            base.unlink()
            return
        if base.is_dir():
            for p in sorted(base.rglob("*"), key=lambda p: len(p.parts), reverse=True):
                p.unlink() if p.is_file() else p.rmdir()
            base.rmdir()

    def sizes(self) -> dict[str, int]:
        # a half-written put (.name.<hex>.tmp) is not an object
        return {
            p.relative_to(self.root).as_posix(): p.stat().st_size
            for p in sorted(self.root.rglob("*"))
            if p.is_file() and not (p.name.startswith(".") and p.name.endswith(".tmp"))
        }

    def local_path(self, key: str) -> Path | None:
        path = self._path(key)
        return path if path.is_file() else None


class S3ObjectStore:
    """Objects in an S3-compatible bucket (Cloudflare R2): the key is the object key. A PUT is
    atomic in S3, so a reader never sees half a file. Not on this machine: local_path is None and
    the API serves get()."""

    _DELETE_BATCH = 1000  # S3 DeleteObjects limit

    def __init__(self, client: S3Client, bucket: str) -> None:
        self.client = client
        self.bucket = bucket

    def put(self, key: str, data: bytes) -> None:
        self.client.put_object(Bucket=self.bucket, Key=check_key(key), Body=data)

    def put_stream(self, key: str, stream: BinaryIO) -> None:
        self.client.put_object(Bucket=self.bucket, Key=check_key(key), Body=stream)

    def get(self, key: str) -> bytes:
        try:
            obj = self.client.get_object(Bucket=self.bucket, Key=check_key(key))
        except self.client.exceptions.NoSuchKey as exc:
            raise FileNotFoundError(f"нет файла {key}") from exc
        return obj["Body"].read()

    def exists(self, key: str) -> bool:
        from botocore.exceptions import ClientError

        try:
            self.client.head_object(Bucket=self.bucket, Key=check_key(key))
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") in {"404", "NoSuchKey", "NotFound"}:
                return False
            raise
        return True

    def delete_prefix(self, prefix: str) -> None:
        """The object itself and everything under prefix/ — as LocalObjectStore: a file or a
        folder, never a sibling with a longer name (projects/1 does not touch projects/10)."""
        base = check_key(prefix.rstrip("/"))
        keys = [base] if self.exists(base) else []
        keys += self._listing(f"{base}/")
        for i in range(0, len(keys), self._DELETE_BATCH):
            batch = keys[i : i + self._DELETE_BATCH]
            self.client.delete_objects(
                Bucket=self.bucket,
                Delete={"Objects": [{"Key": k} for k in batch], "Quiet": True},
            )

    def sizes(self) -> dict[str, int]:
        return self._listing("")

    def _listing(self, prefix: str) -> dict[str, int]:
        pages = self.client.get_paginator("list_objects_v2").paginate(
            Bucket=self.bucket, Prefix=prefix
        )
        return {obj["Key"]: obj["Size"] for page in pages for obj in page.get("Contents", [])}

    def local_path(self, key: str) -> Path | None:
        return None


COPY_WORKERS = 8


def copy_objects(
    source: ObjectStore, target: ObjectStore, keys: Iterable[str] | None = None
) -> list[str]:
    """Copy files between storages (folder ↔ bucket) and return the copied keys. A key is never
    rewritten with other content (docs/database.md), so a file already there with the same size is
    skipped: an interrupted copy is simply run again. Nothing is deleted on either side."""
    have, there = source.sizes(), target.sizes()
    wanted = have if keys is None else list(keys)
    if lost := [k for k in wanted if k not in have]:
        raise FileNotFoundError(f"нет файла {lost[0]} (всего нет: {len(lost)})")
    todo = [k for k in wanted if there.get(k) != have[k]]
    with ThreadPoolExecutor(COPY_WORKERS) as pool:
        list(pool.map(lambda k: target.put(k, source.get(k)), todo))
    return todo


OBJECTS_ENV = (
    "SHTROBA_OBJECTS"  # folder of the file storage (default data/objects) or s3://<bucket>
)
S3_SCHEME = "s3://"
# Bucket credentials for SHTROBA_OBJECTS=s3://…: R2 → API Tokens, Object Read & Write
S3_ENV = ("S3_ENDPOINT", "S3_ACCESS_KEY_ID", "S3_SECRET_ACCESS_KEY")


def s3_store(bucket: str, env: dict[str, str]) -> S3ObjectStore:
    missing = [name for name in S3_ENV if not env.get(name)]
    if missing:
        raise RuntimeError(f"{OBJECTS_ENV}={S3_SCHEME}{bucket}: не заданы {', '.join(missing)}")
    import boto3
    from botocore.config import Config

    client = boto3.client(
        "s3",
        endpoint_url=env["S3_ENDPOINT"],
        aws_access_key_id=env["S3_ACCESS_KEY_ID"],
        aws_secret_access_key=env["S3_SECRET_ACCESS_KEY"],
        region_name=env.get("S3_REGION", "auto"),
        config=Config(
            signature_version="s3v4",
            # newer boto3 default checksums vs R2: send them only when required
            request_checksum_calculation="when_required",
            response_checksum_validation="when_required",
            retries={"max_attempts": 3, "mode": "standard"},
        ),
    )
    return S3ObjectStore(client, bucket)


def store_from_env(env: dict[str, str] | None = None) -> ObjectStore:
    """File storage of this server: SHTROBA_OBJECTS — a folder (on Railway — on the volume) or
    s3://<bucket> (Cloudflare R2, credentials in S3_ENDPOINT, S3_ACCESS_KEY_ID,
    S3_SECRET_ACCESS_KEY)."""
    env = dict(os.environ) if env is None else env
    return store_at(env.get(OBJECTS_ENV, "data/objects"), env)


def store_at(where: str, env: dict[str, str] | None = None) -> ObjectStore:
    """The storage at an address: a folder or s3://<bucket> (credentials from the environment)."""
    env = dict(os.environ) if env is None else env
    if where.startswith(S3_SCHEME):
        bucket = where.removeprefix(S3_SCHEME).strip("/")
        if not bucket or "/" in bucket:
            raise RuntimeError(f"{OBJECTS_ENV}: ожидается {S3_SCHEME}<бакет>, получено {where!r}")
        return s3_store(bucket, env)
    return LocalObjectStore(Path(where))
