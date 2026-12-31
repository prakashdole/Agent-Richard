"""Reading a full data export: a bare conversations.json, or a .zip read in place.

Nothing is extracted to disk and nothing is logged. A top-level JSON array is decoded one
element at a time, so memory is bounded by the largest single conversation.
"""

from __future__ import annotations

import codecs
import json
import re
import zipfile
import zlib
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path, PurePosixPath

MAX_UPLOAD = 512 * 1024 * 1024
MAX_MEMBER = 512 * 1024 * 1024  # uncompressed bytes of one file inside a zip
MAX_ELEMENT = 50 * 1024 * 1024  # one conversation
CHUNK = 1024 * 1024

# `conversations.json`, or the numbered shards newer ChatGPT exports use.
_CHATS = re.compile(r"conversations(?:-\d+)?\.json")
_ACTIVITY = ("myactivity.json", "my activity.json")
_ACTIVITY_HTML = ("myactivity.html", "my activity.html")
_CARD = b'<div class="outer-cell'
_STRUCTURE = re.compile(r'["{}\[\]]')
_IN_STRING = re.compile(r'\\.|"', re.DOTALL)
_DAMAGED = "The JSON is damaged or incomplete."


class ExportError(ValueError):
    """Safe to show to the owner."""


def members(path: Path) -> list[tuple[str | None, str]]:
    """(zip member name or None for a bare file, "json" | "html") for what should be read."""
    with path.open("rb") as handle:
        head = handle.read(64)
    if not head.startswith(b"PK"):
        return [(None, "html" if head.lstrip(b"\xef\xbb\xbf \t\r\n").startswith(b"<") else "json")]
    try:
        with zipfile.ZipFile(path) as archive:
            infos = [i for i in archive.infolist() if not i.is_dir()]
    except (zipfile.BadZipFile, OSError, ValueError, NotImplementedError):
        raise ExportError("The .zip file is damaged. Download the export again.") from None

    def name_of(info) -> str:
        return PurePosixPath(info.filename).name.lower()

    chats = [i for i in infos if _CHATS.fullmatch(name_of(i))]
    gemini = [i for i in infos if "gemini" in i.filename.lower()]
    activity = [i for i in gemini if name_of(i) in _ACTIVITY]
    pages = [i for i in gemini if name_of(i) in _ACTIVITY_HTML]
    chosen, kind = (chats, "json") if chats else (activity, "json") if activity else (pages, "html")
    if not chosen:
        if any(name_of(i).endswith(".zip") for i in infos):
            raise ExportError("This .zip holds another .zip. Unzip it once and upload the inner .zip.")
        raise ExportError("No conversations.json or Gemini Apps activity file was found in the .zip.")
    for info in chosen:
        if info.file_size > MAX_MEMBER:
            raise ExportError("A file in the .zip is over 512 MiB uncompressed.")
        if info.flag_bits & 0x1:
            raise ExportError("The .zip is password protected. Upload it without a password.")
    return [(i.filename, kind) for i in sorted(chosen, key=lambda i: i.filename)]


@contextmanager
def opened(path: Path, member: str | None):
    """A seekable binary stream of the file or of one zip member."""
    try:
        if member is None:
            with path.open("rb") as handle:
                yield handle
        else:
            with zipfile.ZipFile(path) as archive, archive.open(member) as handle:
                yield handle
    except (zipfile.BadZipFile, zlib.error, EOFError, RuntimeError, NotImplementedError, KeyError):
        raise ExportError("The .zip file is damaged. Download the export again.") from None


class _Source:
    """Reads a stream and stops once it passes the member limit, whatever the zip declared."""

    def __init__(self, stream):
        self.stream = stream
        self.count = 0

    def read(self, size: int) -> bytes:
        data = self.stream.read(size)
        self.count += len(data)
        if self.count > MAX_MEMBER:
            raise ExportError("A file in the export is over 512 MiB.")
        return data


# --- JSON arrays ---------------------------------------------------------------------


class _Buffer:
    def __init__(self, stream):
        self.source = _Source(stream)
        # surrogateescape keeps a bad byte one byte long, so offsets stay exact.
        self.decoder = codecs.getincrementaldecoder("utf-8")("surrogateescape")
        self.text = ""
        self.pos = 0  # next unread character of `text`
        self.offset = 0  # byte position of `pos` in the stream
        self.eof = False

    def fill(self, size: int = CHUNK) -> bool:
        if self.eof:
            return False
        if self.pos > CHUNK:
            self.text, self.pos = self.text[self.pos :], 0
        data = self.source.read(size)
        self.eof = not data
        self.text += self.decoder.decode(data, final=self.eof)
        return True

    def advance(self, end: int) -> None:
        self.offset += len(self.text[self.pos : end].encode("utf-8", "surrogateescape"))
        self.pos = end

    def next_char(self, skip: re.Pattern) -> str:
        """Skip whitespace (and separators) and return the next character, or "" at the end."""
        while True:
            self.advance(skip.match(self.text, self.pos).end())
            if self.pos < len(self.text):
                return self.text[self.pos]
            if not self.fill():
                return ""


_SPACE = re.compile("[\\s\ufeff]*")
_SEPARATORS = re.compile(r"[\s,]*")


def iter_array(stream) -> Iterator[tuple[int, int, object]]:
    """(byte offset, byte length, value) for each element of a top-level JSON array.

    An element over MAX_ELEMENT is skipped without being held and comes back as None.
    """
    buffer = _Buffer(stream)
    first = buffer.next_char(_SPACE)
    if first != "[":
        hint = buffer.text[buffer.pos : buffer.pos + 4000]
        if '"data_files"' in hint:
            raise ExportError("This is the export manifest. Upload the conversations .zip it lists.")
        raise ExportError(
            "This is not a list of conversations. Upload conversations.json or the export .zip."
        )
    buffer.advance(buffer.pos + 1)
    decoder = json.JSONDecoder()
    while True:
        char = buffer.next_char(_SEPARATORS)
        if char == "]":
            return
        if not char:
            raise ExportError(_DAMAGED)
        yield _element(buffer, decoder)


def _element(buffer: _Buffer, decoder: json.JSONDecoder) -> tuple[int, int, object]:
    start = buffer.offset
    while True:
        try:
            value, end = decoder.raw_decode(buffer.text, buffer.pos)
            if end < len(buffer.text) or buffer.eof:  # a number could continue in the next chunk
                buffer.advance(end)
                length = buffer.offset - start
                return start, length, value if length <= MAX_ELEMENT else None
        except json.JSONDecodeError as error:
            # Running out of input fails at the very end, or on a string still open. Anything
            # earlier is real damage, so stop instead of reading on.
            cut_off = error.pos >= len(buffer.text) - 16 or error.msg.startswith("Unterminated string")
            if buffer.eof or not cut_off:
                raise ExportError(_DAMAGED) from None
        except RecursionError:
            raise ExportError("The JSON is nested too deeply to read.") from None
        held = len(buffer.text) - buffer.pos
        if held > MAX_ELEMENT:
            return _skip(buffer, start)
        # Reading as much again each time keeps repeated decoding linear in the element's size.
        buffer.fill(max(CHUNK, min(held, MAX_ELEMENT - held)))


def _skip(buffer: _Buffer, start: int) -> tuple[int, int, None]:
    depth, quoted = 0, False
    while True:
        match = (_IN_STRING if quoted else _STRUCTURE).search(buffer.text, buffer.pos)
        if not match:
            end = len(buffer.text)
            if quoted and (end - len(buffer.text.rstrip("\\"))) % 2:
                end -= 1  # keep a backslash with the character it escapes
            buffer.advance(max(buffer.pos, end))
            if not buffer.fill():
                raise ExportError(_DAMAGED)
            continue
        token = match.group()
        buffer.advance(match.end())
        if quoted:
            quoted = token != '"'
        elif token == '"':
            quoted = True
        else:
            depth += 1 if token in "{[" else -1
        if depth <= 0 and not quoted:
            return start, buffer.offset - start, None


# --- Gemini "My Activity.html" -----------------------------------------------------------


def iter_cards(stream) -> Iterator[tuple[int, int, str | None]]:
    """(byte offset, byte length, html) for each activity card; None for one over MAX_ELEMENT."""
    source = _Source(stream)
    buffer, base, started, oversize = b"", 0, False, None
    while True:
        chunk = source.read(CHUNK)
        buffer += chunk
        while True:
            if not started:
                at = buffer.find(_CARD)
                if at < 0:
                    drop = max(0, len(buffer) - len(_CARD) + 1)
                    buffer, base = buffer[drop:], base + drop
                    break
                buffer, base, started = buffer[at:], base + at, True
            at = buffer.find(_CARD, 0 if oversize is not None else 1)
            if at < 0:
                break
            if oversize is not None:
                yield oversize, base + at - oversize, None
                oversize = None
            else:
                yield base, at, buffer[:at].decode("utf-8", "replace")
            buffer, base = buffer[at:], base + at
        if not chunk:
            break
        if started and (oversize is not None or len(buffer) > MAX_ELEMENT):
            oversize = base if oversize is None else oversize
            drop = len(buffer) - len(_CARD) + 1
            buffer, base = buffer[drop:], base + drop
    if oversize is not None:
        yield oversize, base + len(buffer) - oversize, None
    elif started and buffer:
        yield base, len(buffer), buffer.decode("utf-8", "replace")


def read_spans(path: Path, member: str | None, spans: list[tuple[int, int]]) -> Iterator[tuple[int, bytes]]:
    """(offset, bytes) for each span, in one forward pass."""
    with opened(path, member) as stream:
        for start, length in sorted(spans):
            stream.seek(start)
            yield start, stream.read(length)
