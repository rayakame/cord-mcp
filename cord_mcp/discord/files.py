"""Utilities and classes for interacting with files and web resources."""

from __future__ import annotations

__all__: typing.Sequence[str] = (
    "URL",
    "AsyncReader",
    "AsyncReaderContextManager",
    "Bytes",
    "File",
    "IteratorReader",
    "LazyByteIteratorish",
    "Pathish",
    "Rawish",
    "Resource",
    "Resourceish",
    "WebReader",
    "WebResource",
    "ensure_path",
    "ensure_resource",
    "unwrap_bytes",
)

import abc
import asyncio
import base64
import concurrent.futures
import inspect
import io
import mimetypes
import os
import pathlib
import shutil
import typing
import urllib.parse
import urllib.request

import aiohttp

from cord_mcp.discord.internal import net, time

if typing.TYPE_CHECKING:
    import types

_MAGIC: typing.Final[int] = 50 * 1024
SPOILER_TAG: typing.Final[str] = "SPOILER_"

ReaderImplT = typing.TypeVar("ReaderImplT", bound="AsyncReader")

type Pathish = os.PathLike[str] | str
"""Type hint representing a literal file or path."""

RAWISH_TYPES = (bytes, bytearray, memoryview, io.BytesIO, io.StringIO)

type Rawish = bytes | bytearray | memoryview | io.BytesIO | io.StringIO
"""Type hint representing valid raw data types."""

type LazyByteIteratorish = (
    typing.AsyncIterator[bytes]
    | typing.AsyncIterable[bytes]
    | typing.Iterator[bytes]
    | typing.Iterable[bytes]
    | typing.AsyncIterator[str]
    | typing.AsyncIterable[str]
    | typing.Iterator[str]
    | typing.Iterable[str]
    | typing.AsyncGenerator[bytes, typing.Any]
    | typing.Generator[bytes, typing.Any, typing.Any]
    | typing.AsyncGenerator[str, typing.Any]
    | typing.Generator[str, typing.Any, typing.Any]
    | asyncio.StreamReader
    | aiohttp.StreamReader
)
"""Type hint representing an iterator/iterable of bytes."""

type Resourceish = Resource[typing.Any] | Pathish | Rawish
"""Type hint representing a file or path to a file/URL/data URI."""


def ensure_path(pathish: Pathish) -> pathlib.Path:
    """Convert a path-like object to a [`pathlib.Path`][] instance."""
    return pathlib.Path(pathish)


def unwrap_bytes(data: Rawish) -> bytes:
    """Convert a byte-like object to bytes."""
    if isinstance(data, bytearray):
        data = bytes(data)
    elif isinstance(data, memoryview):
        data = data.tobytes()
    elif isinstance(data, io.StringIO):
        data = bytes(data.read(), "utf-8")
    elif isinstance(data, io.BytesIO):
        data = data.read()
    return data


def ensure_resource(url_or_resource: Resourceish, /) -> Resource[AsyncReader]:
    """Given a resource or string, convert it to a valid resource as needed."""
    if isinstance(url_or_resource, Resource):
        return url_or_resource

    if isinstance(url_or_resource, RAWISH_TYPES):
        data = unwrap_bytes(url_or_resource)
        filename = generate_filename_from_details(mimetype=None, extension=None, data=data)
        return typing.cast("Resource[AsyncReader]", Bytes(data, filename))

    url_or_resource = str(url_or_resource)

    if url_or_resource.startswith(("https://", "http://")):
        return typing.cast("Resource[AsyncReader]", URL(url_or_resource))
    if url_or_resource.startswith("data:"):
        try:
            return typing.cast("Resource[AsyncReader]", Bytes.from_data_uri(url_or_resource))
        except ValueError:
            pass

    path = pathlib.Path(url_or_resource)
    return typing.cast("Resource[AsyncReader]", File(path, path.name))


def guess_mimetype_from_filename(name: str, /) -> str | None:
    """Guess the mimetype of an object given a filename."""
    guess, _ = mimetypes.guess_type(name)
    return guess


def guess_mimetype_from_data(data: bytes, /) -> str | None:
    """Guess the mimetype of some data from the header."""
    if data.startswith(b"\211PNG\r\n\032\n"):
        return "image/png"
    if data[6:].startswith((b"Exif", b"JFIF")):
        return "image/jpeg"
    if data.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    if data.startswith(b"RIFF") and data[8:].startswith(b"WEBP"):
        return "image/webp"
    return None


def guess_file_extension(mimetype: str) -> str | None:
    """Guess the file extension for a given mimetype."""
    return mimetypes.guess_extension(mimetype)


def generate_filename_from_details(
    *, mimetype: str | None = None, extension: str | None = None, data: bytes | None = None
) -> str:
    """Given optional information about a resource, generate a quasi-unique filename."""
    if data is not None and mimetype is None:
        mimetype = guess_mimetype_from_data(data)

    if extension is None and mimetype is not None:
        extension = guess_file_extension(mimetype)

    if not extension:
        extension = ""
    elif not extension.startswith("."):
        extension = f".{extension}"

    return time.uuid() + extension


def to_data_uri(data: bytes, mimetype: str | None) -> str:
    """Convert the data and mimetype to a data URI."""
    if mimetype is None:
        mimetype = guess_mimetype_from_data(data)
        if mimetype is None:
            msg = "Cannot infer mimetype from input data, specify it manually."
            raise TypeError(msg)

    b64 = base64.b64encode(data).decode()
    return f"data:{mimetype};base64,{b64}"


class AsyncReader(typing.AsyncIterable[bytes], abc.ABC):
    """Protocol for reading a resource asynchronously using bit inception."""

    __slots__: typing.Sequence[str] = ("filename", "mimetype")

    def __init__(self, filename: str, mimetype: str | None) -> None:
        self.filename = filename
        self.mimetype = mimetype

    async def data_uri(self) -> str:
        """Fetch the data URI by reading the entire resource."""
        return to_data_uri(await self.read(), self.mimetype)

    async def read(self) -> bytes:
        """Read the rest of the resource and return it in a [`bytes`][] object."""
        buff = bytearray()
        async for chunk in self:
            buff.extend(chunk)
        return bytes(buff)


class AsyncReaderContextManager[ReaderImplT: "AsyncReader"](abc.ABC):
    """Context manager that returns a reader."""

    __slots__: typing.Sequence[str] = ()

    @abc.abstractmethod
    async def __aenter__(self) -> ReaderImplT: ...

    @abc.abstractmethod
    async def __aexit__(
        self, exc_type: type[BaseException] | None, exc: BaseException | None, exc_tb: types.TracebackType | None
    ) -> None: ...

    if not typing.TYPE_CHECKING:

        def __enter__(self) -> typing.NoReturn:
            cls = type(self)
            msg = f"{cls.__module__}.{cls.__qualname__} is async-only, did you mean 'async with'?"
            raise TypeError(msg) from None

        def __exit__(self, exc_type: type[Exception], exc_val: Exception, exc_tb: types.TracebackType) -> None:
            return None


@typing.final
class _NoOpAsyncReaderContextManagerImpl(AsyncReaderContextManager[ReaderImplT]):
    __slots__: typing.Sequence[str] = ("impl",)

    def __init__(self, impl: ReaderImplT) -> None:
        self.impl = impl

    @typing.override
    async def __aenter__(self) -> ReaderImplT:
        return self.impl

    @typing.override
    async def __aexit__(
        self, exc_type: type[BaseException] | None, exc: BaseException | None, exc_tb: types.TracebackType | None
    ) -> None:
        pass


def _to_write_path(path: Pathish, default_filename: str, *, force: bool) -> pathlib.Path:
    path = ensure_path(path)
    if path.is_dir():
        path = path.joinpath(default_filename)

    if not force and path.exists():
        msg = f"file {path!r} already exists; use [force=True][] to overwrite"
        raise FileExistsError(msg)

    return path.expanduser()


def _open_write_path(path: Pathish, default_filename: str, force: bool) -> typing.BinaryIO:
    path = _to_write_path(path, default_filename, force=force)
    return path.open("wb")


class Resource[ReaderImplT: "AsyncReader"]:
    """Base for any uploadable or downloadable representation of information."""

    __slots__: typing.Sequence[str] = ()

    @property
    def url(self) -> str:
        """URL of the resource."""
        raise NotImplementedError

    @property
    def filename(self) -> str:
        """Filename of the resource."""
        raise NotImplementedError

    @property
    def extension(self) -> str | None:
        """File extension, if there is one."""
        _, _, ext = self.filename.rpartition(".")
        return ext if ext != self.filename else None

    async def read(self, *, executor: concurrent.futures.Executor | None = None) -> bytes:
        """Read the entire resource at once into memory."""
        async with self.stream(executor=executor) as reader:
            return await reader.read()

    async def save(
        self, path: Pathish, *, executor: concurrent.futures.Executor | None = None, force: bool = False
    ) -> None:
        """Save this resource to disk in chunks."""
        loop = asyncio.get_running_loop()
        file = await loop.run_in_executor(executor, _open_write_path, path, self.filename, force)

        try:
            async with self.stream(executor=executor) as reader:
                async for chunk in reader:
                    await loop.run_in_executor(executor, file.write, chunk)
        finally:
            await loop.run_in_executor(executor, file.close)

    def stream(
        self, *, executor: concurrent.futures.Executor | None = None, head_only: bool = False
    ) -> AsyncReaderContextManager[ReaderImplT]:
        """Produce a stream of data for the resource."""
        raise NotImplementedError

    @typing.override
    def __str__(self) -> str:
        return self.url

    @typing.override
    def __repr__(self) -> str:
        return f"{type(self).__name__}(url={self.url!r}, filename={self.filename!r})"

    @typing.override
    def __eq__(self, other: object) -> bool:
        if isinstance(other, Resource):
            return self.url == other.url
        return False

    @typing.override
    def __hash__(self) -> int:
        return hash((self.__class__, self.url))


class WebReader(AsyncReader):
    """Asynchronous reader to use to read data from a web resource."""

    __slots__: typing.Sequence[str] = ("charset", "head_only", "reason", "size", "status", "stream", "url")

    def __init__(
        self,
        *,
        filename: str,
        mimetype: str | None,
        stream: aiohttp.StreamReader,
        url: str,
        status: int,
        reason: str,
        charset: str | None,
        size: int | None,
        head_only: bool,
    ) -> None:
        super().__init__(filename, mimetype)
        self.stream = stream
        self.url = url
        self.status = status
        self.reason = reason
        self.charset = charset
        self.size = size
        self.head_only = head_only

    @typing.override
    async def read(self) -> bytes:
        return b"" if self.head_only else await self.stream.read()

    @typing.override
    async def __aiter__(self) -> typing.AsyncGenerator[typing.Any, bytes]:
        if self.head_only:
            yield b""
        else:
            while not self.stream.at_eof():
                chunk, _ = await self.stream.readchunk()
                yield chunk


@typing.final
class _WebReaderAsyncReaderContextManagerImpl(AsyncReaderContextManager[WebReader]):
    __slots__: typing.Sequence[str] = ("_client_response_ctx", "_client_session", "_head_only", "_web_resource")

    def __init__(self, web_resource: WebResource, *, head_only: bool) -> None:
        self._web_resource = web_resource
        self._head_only = head_only
        self._client_session: aiohttp.ClientSession | None = None
        self._client_response_ctx: typing.AsyncContextManager[aiohttp.ClientResponse] | None = None

    @typing.override
    async def __aenter__(self) -> WebReader:
        method = "HEAD" if self._head_only else "GET"

        ctx = None
        client_session = aiohttp.ClientSession()

        try:
            ctx = client_session.request(method, self._web_resource.url, raise_for_status=False)
            resp: aiohttp.ClientResponse = await ctx.__aenter__()

            if not (200 <= resp.status < 400):
                raise await net.generate_error_response(resp)

            filename = self._web_resource.filename

            mimetype = None
            if resp.content_disposition is not None:
                mimetype = resp.content_disposition.type
            if mimetype is None:
                mimetype = resp.content_type

            self._client_response_ctx = ctx
            self._client_session = client_session

            return WebReader(
                stream=resp.content,
                url=str(resp.real_url),
                status=resp.status,
                reason=str(resp.reason),
                filename=filename,
                charset=resp.charset,
                mimetype=mimetype,
                size=resp.content_length,
                head_only=self._head_only,
            )
        except Exception as ex:
            if ctx is not None:
                await ctx.__aexit__(type(ex), ex, ex.__traceback__)
            await client_session.close()
            raise

    @typing.override
    async def __aexit__(
        self, exc_type: type[BaseException] | None, exc: BaseException | None, exc_tb: types.TracebackType | None
    ) -> None:
        if self._client_response_ctx is not None:
            await self._client_response_ctx.__aexit__(exc_type, exc, exc_tb)
        if self._client_session is not None:
            await self._client_session.close()


class WebResource(Resource[WebReader]):
    """Base class for a resource that resides on the internet."""

    __slots__: typing.Sequence[str] = ()

    @typing.override
    def stream(
        self, *, executor: concurrent.futures.Executor | None = None, head_only: bool = False
    ) -> AsyncReaderContextManager[WebReader]:
        """Start streaming the content into memory by downloading it."""
        return _WebReaderAsyncReaderContextManagerImpl(self, head_only=head_only)


@typing.final
class URL(WebResource):
    """A URL that represents a web resource."""

    __slots__: typing.Sequence[str] = ("_filename", "_url")

    def __init__(self, url: str, filename: str | None = None) -> None:
        self._url = url
        self._filename = filename

    @property
    @typing.override
    def url(self) -> str:
        return self._url

    @property
    @typing.override
    def filename(self) -> str:
        if self._filename:
            return self._filename
        parsed = urllib.parse.urlparse(self._url)
        return os.path.basename(parsed.path)


class ThreadedFileReader(AsyncReader):
    """Asynchronous file reader that reads a resource from local storage."""

    __slots__: typing.Sequence[str] = ("_executor", "_pointer")

    def __init__(
        self,
        filename: str,
        mimetype: str | None,
        executor: concurrent.futures.ThreadPoolExecutor | None,
        pointer: typing.BinaryIO,
    ) -> None:
        super().__init__(filename, mimetype)
        self._executor = executor
        self._pointer = pointer

    @typing.override
    async def __aiter__(self) -> typing.AsyncGenerator[typing.Any, bytes]:
        loop = asyncio.get_running_loop()
        while True:
            chunk = await loop.run_in_executor(self._executor, self._pointer.read, _MAGIC)
            yield chunk
            if len(chunk) < _MAGIC:
                break


def _open_read_path(path: pathlib.Path) -> typing.BinaryIO:
    return path.expanduser().open("rb")


@typing.final
class _ThreadedFileReaderContextManagerImpl(AsyncReaderContextManager[ThreadedFileReader]):
    __slots__: typing.Sequence[str] = ("executor", "file", "filename", "path")

    def __init__(
        self,
        executor: concurrent.futures.ThreadPoolExecutor | None,
        filename: str,
        path: pathlib.Path,
    ) -> None:
        self.executor = executor
        self.filename = filename
        self.path = path
        self.file: typing.BinaryIO | None = None

    @typing.override
    async def __aenter__(self) -> ThreadedFileReader:
        if self.file:
            msg = "File is already open"
            raise RuntimeError(msg)

        loop = asyncio.get_running_loop()
        file = await loop.run_in_executor(self.executor, _open_read_path, self.path)
        self.file = file
        return ThreadedFileReader(self.filename, None, self.executor, file)

    @typing.override
    async def __aexit__(
        self, exc_type: type[BaseException] | None, exc: BaseException | None, exc_tb: types.TracebackType | None
    ) -> None:
        if not self.file:
            msg = "File isn't open"
            raise RuntimeError(msg)

        loop = asyncio.get_running_loop()
        await loop.run_in_executor(self.executor, self.file.close)
        self.file = None


def _copy_to_path(current_path: pathlib.Path, copy_to_path: Pathish, default_filename: str, force: bool) -> None:
    copy_to_path = _to_write_path(copy_to_path, default_filename, force=force)
    shutil.copy2(current_path, copy_to_path)


class File(Resource[ThreadedFileReader]):
    """A resource that exists on the local machine's storage to be uploaded."""

    __slots__: typing.Sequence[str] = ("_filename", "is_spoiler", "path")

    path: pathlib.Path
    is_spoiler: bool
    _filename: str | None

    def __init__(self, path: Pathish, /, filename: str | None = None, *, spoiler: bool = False) -> None:
        self.path = ensure_path(path)
        self.is_spoiler = spoiler
        self._filename = filename

    @property
    @typing.final
    @typing.override
    def url(self) -> str:
        return f"attachment://{self.filename}"

    @property
    @typing.override
    def filename(self) -> str:
        filename = self._filename or self.path.name
        if self.is_spoiler:
            return SPOILER_TAG + filename
        return filename

    @typing.override
    def stream(
        self, *, executor: concurrent.futures.Executor | None = None, head_only: bool = False
    ) -> AsyncReaderContextManager[ThreadedFileReader]:
        """Start streaming the resource using a thread pool executor."""
        if executor is None or isinstance(executor, concurrent.futures.ThreadPoolExecutor):
            return _ThreadedFileReaderContextManagerImpl(executor, self.filename, self.path)

        msg = "The executor must be a ThreadPoolExecutor or None"
        raise TypeError(msg)

    @typing.override
    async def save(
        self, path: Pathish, *, executor: concurrent.futures.Executor | None = None, force: bool = False
    ) -> None:
        loop = asyncio.get_running_loop()
        await loop.run_in_executor(executor, _copy_to_path, self.path, path, self.filename, force)


class IteratorReader(AsyncReader):
    """Asynchronous file reader that operates on in-memory data."""

    __slots__: typing.Sequence[str] = ("data",)

    def __init__(self, filename: str, mimetype: str | None, data: bytes | LazyByteIteratorish) -> None:
        super().__init__(filename, mimetype)
        self.data = data

    @typing.override
    async def __aiter__(self) -> typing.AsyncGenerator[typing.Any, bytes]:
        buff = bytearray()
        iterator = self._wrap_iter()

        try:
            while True:
                while len(buff) < _MAGIC:
                    chunk = await iterator.__anext__()
                    buff.extend(chunk)
                yield bytes(buff)
                buff.clear()
        except StopAsyncIteration:
            pass

        if buff:
            yield bytes(buff)

    async def _wrap_iter(self) -> typing.AsyncGenerator[typing.Any, bytes]:
        if isinstance(self.data, bytes):
            for i in range(0, len(self.data), _MAGIC):
                yield self.data[i : i + _MAGIC]
        elif isinstance(self.data, typing.AsyncIterator) or inspect.isasyncgen(self.data):
            try:
                while True:
                    yield self._assert_bytes(await self.data.__anext__())
            except StopAsyncIteration:
                pass
        elif isinstance(self.data, typing.Iterator) or inspect.isgenerator(self.data):
            try:
                while True:
                    yield self._assert_bytes(next(self.data))
            except StopIteration:
                pass
        elif isinstance(self.data, typing.Iterable):
            for chunk in self.data:
                yield self._assert_bytes(chunk)
        elif isinstance(self.data, typing.AsyncIterable):  # pyright: ignore[reportUnnecessaryIsInstance]
            async for chunk in self.data:
                yield self._assert_bytes(chunk)
        else:
            self._assert_bytes(self.data)

    @staticmethod
    def _assert_bytes(data: object) -> bytes:
        if isinstance(data, str):
            return bytes(data, "utf-8")
        if not isinstance(data, bytes):
            msg = f"Expected bytes but received {type(data).__name__}"
            raise TypeError(msg)
        return data


def _write_bytes(
    path: Pathish, default_filename: str, data: bytearray | bytes | memoryview[typing.Any], force: bool
) -> None:
    path = _to_write_path(path, default_filename, force=force)
    path.write_bytes(data)


class Bytes(Resource[IteratorReader]):
    """Representation of in-memory data to upload."""

    __slots__: typing.Sequence[str] = ("_filename", "data", "is_spoiler", "mimetype")

    data: bytes | LazyByteIteratorish
    mimetype: str | None
    is_spoiler: bool

    def __init__(
        self,
        data: Rawish | LazyByteIteratorish,
        filename: str,
        /,
        mimetype: str | None = None,
        *,
        spoiler: bool = False,
    ) -> None:
        if isinstance(data, RAWISH_TYPES):
            data = unwrap_bytes(typing.cast("Rawish", data))

        self.data = data

        if mimetype is None:
            mimetype = guess_mimetype_from_filename(filename) or "text/plain;charset=UTF-8"

        self._filename = filename
        self.mimetype = mimetype
        self.is_spoiler = spoiler

    @property
    @typing.override
    def url(self) -> str:
        return f"attachment://{self.filename}"

    @property
    @typing.override
    def filename(self) -> str:
        if self.is_spoiler:
            return SPOILER_TAG + self._filename
        return self._filename

    @typing.override
    def stream(
        self, *, executor: concurrent.futures.Executor | None = None, head_only: bool = False
    ) -> AsyncReaderContextManager[IteratorReader]:
        """Start streaming the content in chunks."""
        return _NoOpAsyncReaderContextManagerImpl(IteratorReader(self.filename, self.mimetype, self.data))

    @typing.override
    async def save(
        self, path: Pathish, *, executor: concurrent.futures.Executor | None = None, force: bool = False
    ) -> None:
        if not isinstance(self.data, (bytes, bytearray, memoryview)):
            await super().save(path, executor=executor, force=force)
            return

        loop = asyncio.get_running_loop()
        await loop.run_in_executor(executor, _write_bytes, path, self.filename, self.data, force)

    @staticmethod
    def from_data_uri(data_uri: str, filename: str | None = None) -> Bytes:
        """Parse a given data URI."""
        if not data_uri.startswith("data:"):
            msg = "Invalid data URI passed"
            raise ValueError(msg)

        try:
            with urllib.request.urlopen(data_uri) as response:
                mimetype, _ = mimetypes.guess_type(data_uri)
                data = response.read()
        except Exception as ex:
            msg = "Failed to decode data URI"
            raise ValueError(msg) from ex

        if filename is None:
            filename = generate_filename_from_details(mimetype=mimetype, data=data)

        return Bytes(data, filename, mimetype=mimetype)
