"""Decode source text only. JSON, manifests and submission protocols stay strict UTF-8."""
from pathlib import Path


def decode_source(data: bytes) -> tuple[str, str]:
    if b'\0' in data:
        raise UnicodeDecodeError('utf-8', data, data.index(0), data.index(0) + 1, 'binary file')
    try:
        return data.decode('utf-8'), 'utf-8'
    except UnicodeDecodeError:
        text = data.decode('gb18030')
        if text.encode('gb18030') != data:
            raise
        return text, 'gb18030'


def read_source(path: Path) -> str:
    text, _ = decode_source(path.read_bytes())
    return text.replace('\r\n', '\n').replace('\r', '\n')
