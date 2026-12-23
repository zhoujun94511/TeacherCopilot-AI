import io
import os
import pathlib
from abc import ABC, abstractmethod
from collections.abc import Callable, Iterator

from app.core.config import get_settings

_DEFAULT_LOCAL_STORAGE_DIR = pathlib.Path(__file__).resolve().parents[2] / "data" / "private_storage"


class CloseableByteStream(Iterator[bytes]):
    """Byte-chunk iterator with guaranteed idempotent cleanup on exhaustion, abort, or GC."""

    def __init__(self, chunk_iter: Iterator[bytes], close_cb: Callable[[], None]) -> None:
        self._iter: Iterator[bytes] | None = chunk_iter
        self._close_cb = close_cb
        self._closed = False

    def __iter__(self) -> Iterator[bytes]:
        return self

    def __next__(self) -> bytes:
        if self._closed or self._iter is None:
            raise StopIteration
        try:
            return next(self._iter)
        except StopIteration:
            self.close()
            raise
        except BaseException:
            self.close()
            raise

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        it = self._iter
        self._iter = None
        if it is not None and hasattr(it, "close"):
            try:
                it.close()
            except Exception:
                pass
        try:
            self._close_cb()
        except Exception:
            pass

    def __enter__(self) -> "CloseableByteStream":
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    def __del__(self) -> None:
        self.close()


class ObjectStore(ABC):
    backend_name: str = "base"

    @abstractmethod
    def put_bytes(self, bucket: str, object_key: str, data: bytes, content_type: str) -> None: ...

    @abstractmethod
    def get_bytes(self, bucket: str, object_key: str) -> bytes | None: ...

    @abstractmethod
    def delete(self, bucket_or_key: str, object_key: str | None = None) -> None: ...

    def open_stream(self, bucket: str, object_key: str, chunk_size: int = 65536) -> CloseableByteStream | None:
        raw = self.get_bytes(bucket, object_key)
        if raw is None:
            return None

        def _gen() -> Iterator[bytes]:
            for i in range(0, len(raw), chunk_size):
                yield raw[i : i + chunk_size]

        return CloseableByteStream(_gen(), lambda: None)


class LocalPrivateObjectStore(ObjectStore):
    backend_name = "local"

    def __init__(self, root: pathlib.Path | None = None) -> None:
        env_dir = (
            os.environ.get("LOCAL_PRIVATE_STORAGE_DIR")
            or os.environ.get("LOCAL_STORAGE_DIR")
            or ""
        ).strip()
        base = root or (pathlib.Path(env_dir) if env_dir else _DEFAULT_LOCAL_STORAGE_DIR)
        base.mkdir(parents=True, exist_ok=True)
        self._root = base

    def _resolve(self, bucket: str, object_key: str) -> pathlib.Path:
        safe_rel = pathlib.Path(bucket) / object_key
        dest = (self._root / safe_rel).resolve()
        if self._root.resolve() not in dest.parents:
            raise ValueError("Invalid object key path traversal")
        return dest

    def put_bytes(self, bucket: str, object_key: str, data: bytes, content_type: str) -> None:
        _ = content_type
        dest = self._resolve(bucket, object_key)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)

    def get_bytes(self, bucket: str, object_key: str) -> bytes | None:
        dest = self._resolve(bucket, object_key)
        if not dest.exists():
            return None
        return dest.read_bytes()

    def delete(self, bucket_or_key: str, object_key: str | None = None) -> None:
        if object_key is None:
            bucket, key = get_settings().minio_bucket, bucket_or_key
        else:
            bucket, key = bucket_or_key, object_key
        dest = self._resolve(bucket, key)
        dest.unlink(missing_ok=True)

    def open_stream(self, bucket: str, object_key: str, chunk_size: int = 65536) -> CloseableByteStream | None:
        dest = self._resolve(bucket, object_key)
        if not dest.is_file():
            return None
        try:
            fh = dest.open("rb")
        except FileNotFoundError:
            return None

        def _gen() -> Iterator[bytes]:
            while True:
                chunk = fh.read(chunk_size)
                if not chunk:
                    break
                yield chunk

        return CloseableByteStream(_gen(), fh.close)


class MinioObjectStore(ObjectStore):
    backend_name = "minio"

    def __init__(self, endpoint: str, access_key: str, secret_key: str, secure: bool = False) -> None:
        from minio import Minio

        self._client = Minio(
            endpoint,
            access_key=access_key,
            secret_key=secret_key,
            secure=secure,
        )
        self._verified_buckets: set[str] = set()

    def _ensure_bucket(self, bucket: str) -> None:
        from minio.error import S3Error

        if bucket in self._verified_buckets:
            return
        if not self._client.bucket_exists(bucket):
            try:
                self._client.make_bucket(bucket)
            except S3Error as exc:
                if exc.code not in ("BucketAlreadyOwnedByYou", "BucketAlreadyExists"):
                    raise
        self._verified_buckets.add(bucket)

    def put_bytes(self, bucket: str, object_key: str, data: bytes, content_type: str) -> None:
        self._ensure_bucket(bucket)
        self._client.put_object(
            bucket,
            object_key,
            io.BytesIO(data),
            length=len(data),
            content_type=content_type or "application/octet-stream",
        )

    def get_bytes(self, bucket: str, object_key: str) -> bytes | None:
        from minio.error import S3Error

        try:
            resp = self._client.get_object(bucket, object_key)
            try:
                return resp.read()
            finally:
                resp.close()
                resp.release_conn()
        except S3Error as exc:
            if exc.code in ("NoSuchKey", "NoSuchBucket"):
                return None
            raise

    def delete(self, bucket_or_key: str, object_key: str | None = None) -> None:
        from minio.error import S3Error

        if object_key is None:
            bucket, key = get_settings().minio_bucket, bucket_or_key
        else:
            bucket, key = bucket_or_key, object_key
        try:
            self._client.remove_object(bucket, key)
        except S3Error as exc:
            if exc.code in ("NoSuchKey", "NoSuchBucket"):
                return
            raise

    def open_stream(self, bucket: str, object_key: str, chunk_size: int = 65536) -> CloseableByteStream | None:
        from minio.error import S3Error

        try:
            resp = self._client.get_object(bucket, object_key)
        except S3Error as exc:
            if exc.code in ("NoSuchKey", "NoSuchBucket"):
                return None
            raise

        def _close() -> None:
            try:
                resp.close()
            finally:
                resp.release_conn()

        def _gen() -> Iterator[bytes]:
            for chunk in resp.stream(chunk_size):
                if chunk:
                    yield chunk

        return CloseableByteStream(_gen(), _close)


_cached_store: ObjectStore | None = None
_cached_store_key: tuple[str, str, str, bool, str] | None = None


def get_object_store() -> ObjectStore:
    global _cached_store, _cached_store_key
    settings = get_settings()
    mode = (settings.storage_backend or "auto").lower()
    local_dir = (
        os.environ.get("LOCAL_PRIVATE_STORAGE_DIR")
        or os.environ.get("LOCAL_STORAGE_DIR")
        or ""
    ).strip()
    cache_key = (mode, settings.minio_endpoint, settings.minio_root_user, settings.minio_secure, local_dir)
    if _cached_store is not None and _cached_store_key == cache_key:
        return _cached_store
    if mode == "minio" or (mode == "auto" and settings.minio_endpoint not in ("", "localhost:9000")):
        _cached_store = MinioObjectStore(
            endpoint=settings.minio_endpoint,
            access_key=settings.minio_root_user,
            secret_key=settings.minio_root_password,
            secure=settings.minio_secure,
        )
    else:
        _cached_store = LocalPrivateObjectStore()
    _cached_store_key = cache_key
    return _cached_store
