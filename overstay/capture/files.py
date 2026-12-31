"""Files of one capture folder: bounded, inside that folder, and identified by their hash."""

import codecs
import hashlib
from dataclasses import dataclass
from pathlib import Path

from ..errors import InputError
from ..loader import MAX_BYTES, check_file_name, decode, read_bytes
from .budget import Budget

MAX_EXPORT_BYTES = 8 * MAX_BYTES


@dataclass(frozen=True)
class SourceFile:
    name: str
    text: str
    sha256: str

    def origin(self, data: str, **more) -> dict:
        return {"file": self.name, "sha256": self.sha256, "data": data, **more}


def read_file(folder: Path, name: object, where: str, limit: int = MAX_BYTES,
              budget: Budget | None = None) -> SourceFile:
    """``budget`` is shared by all files of one capture. No file is read past what is left."""
    budget = budget or Budget(folder.name)
    path = folder / check_file_name(name, where)
    if path.is_symlink():
        raise InputError("links are not followed; copy the file into the folder", path.name)
    data = read_bytes(path, min(limit, budget.left("input_bytes")))
    if len(data) > limit:
        raise InputError(f"input is larger than {limit} bytes", path.name)
    budget.take("input_bytes", len(data))
    return SourceFile(path.name, _text(data, path.name, limit), hashlib.sha256(data).hexdigest())


def _text(data: bytes, name: str, limit: int) -> str:
    """UTF-8, or UTF-16 with a byte order mark, which Windows PowerShell writes for ``>``."""
    if data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        try:
            return data.decode("utf-16")
        except UnicodeDecodeError:
            raise InputError("input is not valid UTF-16 text", name) from None
    return decode(data, name, limit)
