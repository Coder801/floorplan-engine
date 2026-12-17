"""S3ObjectStore against moto: the same contract as LocalObjectStore (docs/database.md, Б1)."""

from __future__ import annotations

import io
from collections.abc import Iterator
from pathlib import Path

import boto3
import pytest
from moto import mock_aws

from floorplan_engine.service.objects import (
    LocalObjectStore,
    ObjectKeyError,
    S3ObjectStore,
    copy_objects,
    store_from_env,
)

BUCKET = "shtroba-test"


@pytest.fixture
def store() -> Iterator[S3ObjectStore]:
    with mock_aws():
        client = boto3.client("s3", region_name="us-east-1")
        client.create_bucket(Bucket=BUCKET)
        yield S3ObjectStore(client, BUCKET)


def test_put_get_exists(store: S3ObjectStore) -> None:
    key = "projects/p1/sources/abc/plan.pdf"
    assert not store.exists(key)
    store.put(key, b"%PDF")
    assert store.exists(key)
    assert store.get(key) == b"%PDF"
    assert store.local_path(key) is None


def test_put_stream_writes_from_the_current_position(store: S3ObjectStore) -> None:
    """A big upload goes to the bucket from its file, as LocalObjectStore.put_stream."""
    stream = io.BytesIO(b"--" + b"x" * 1000)
    stream.seek(2)
    store.put_stream("projects/1/big.pdf", stream)
    assert store.get("projects/1/big.pdf") == b"x" * 1000


def test_get_missing_is_file_not_found(store: S3ObjectStore) -> None:
    with pytest.raises(FileNotFoundError):
        store.get("projects/p1/nope.pdf")


def test_bad_key_rejected(store: S3ObjectStore) -> None:
    with pytest.raises(ObjectKeyError):
        store.put("../escape", b"x")


def test_delete_prefix_keeps_siblings(store: S3ObjectStore) -> None:
    for key in ("projects/1/a.pdf", "projects/1/builds/b/x.epd", "projects/10/a.pdf"):
        store.put(key, b"x")
    store.delete_prefix("projects/1")
    assert not store.exists("projects/1/a.pdf")
    assert not store.exists("projects/1/builds/b/x.epd")
    assert store.exists("projects/10/a.pdf")


def test_delete_prefix_single_object(store: S3ObjectStore) -> None:
    store.put("feedback/f/p.png", b"x")
    store.delete_prefix("feedback/f/p.png")
    assert not store.exists("feedback/f/p.png")


def test_delete_prefix_many_objects(store: S3ObjectStore) -> None:
    for i in range(1005):  # more than one DeleteObjects batch
        store.put(f"projects/big/{i}.bin", b"")
    store.delete_prefix("projects/big")
    assert not store.exists("projects/big/0.bin")
    assert not store.exists("projects/big/1004.bin")


def test_store_from_env_folder(tmp_path: object) -> None:
    assert isinstance(store_from_env({"SHTROBA_OBJECTS": "data/objects"}), LocalObjectStore)
    assert isinstance(store_from_env({}), LocalObjectStore)


def test_store_from_env_s3() -> None:
    env = {
        "SHTROBA_OBJECTS": "s3://shtroba-uploads-dev",
        "S3_ENDPOINT": "https://acc.r2.cloudflarestorage.com",
        "S3_ACCESS_KEY_ID": "id",
        "S3_SECRET_ACCESS_KEY": "secret",
    }
    store = store_from_env(env)
    assert isinstance(store, S3ObjectStore)
    assert store.bucket == "shtroba-uploads-dev"


def test_store_from_env_s3_needs_credentials() -> None:
    with pytest.raises(RuntimeError, match="S3_ACCESS_KEY_ID"):
        store_from_env({"SHTROBA_OBJECTS": "s3://b", "S3_ENDPOINT": "https://x"})


@pytest.mark.parametrize("bad", ["s3://", "s3://bucket/prefix"])
def test_store_from_env_s3_bad_url(bad: str) -> None:
    with pytest.raises(RuntimeError, match="ожидается"):
        store_from_env({"SHTROBA_OBJECTS": bad})


def test_copy_folder_to_bucket_and_back(store: S3ObjectStore, tmp_path: Path) -> None:
    """Moving the storage: everything is copied once, a second run copies only what is new, and
    nothing is deleted from either side."""
    folder = LocalObjectStore(tmp_path / "from")
    folder.put("projects/1/sources/s/План (1).pdf", b"%PDF")
    folder.put("feedback/f/p.png", b"png")
    (folder.root / "feedback" / "f" / ".p.png.abc.tmp").write_bytes(b"half")
    store.put("projects/2/a.pdf", b"theirs")
    assert len(copy_objects(folder, store)) == 2
    assert store.get("projects/1/sources/s/План (1).pdf") == b"%PDF"
    assert store.sizes() == {**folder.sizes(), "projects/2/a.pdf": 6}
    folder.put("projects/1/new.epd", b"1")
    assert copy_objects(folder, store) == ["projects/1/new.epd"]
    back = LocalObjectStore(tmp_path / "back")
    assert copy_objects(store, back, ["projects/2/a.pdf"]) == ["projects/2/a.pdf"]
    assert back.sizes() == {"projects/2/a.pdf": 6}


def test_copy_rewrites_a_cut_file_and_names_a_lost_one(
    store: S3ObjectStore, tmp_path: Path
) -> None:
    folder = LocalObjectStore(tmp_path)
    folder.put("a/cut", b"123")
    store.put("a/cut", b"1")
    assert copy_objects(folder, store) == ["a/cut"]
    assert store.get("a/cut") == b"123"
    with pytest.raises(FileNotFoundError, match="a/none"):
        copy_objects(folder, store, ["a/none"])


def test_sizes_lists_every_page(store: S3ObjectStore) -> None:
    for i in range(1005):
        store.put(f"p/{i}", b"x")
    assert len(store.sizes()) == 1005
