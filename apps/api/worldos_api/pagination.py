import base64
import binascii
import json

from worldos_api.errors import ProblemError

DEFAULT_LIMIT = 50
MAX_LIMIT = 200


def encode_cursor(seq: int) -> str:
    raw = json.dumps({"v": 1, "s": seq}, separators=(",", ":")).encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def decode_cursor(cursor: str | None) -> int:
    """Return the sequence number after which to continue. 0 = start."""
    if cursor is None:
        return 0
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        data = json.loads(base64.urlsafe_b64decode(padded.encode()))
        seq = data["s"]
        if data.get("v") != 1 or not isinstance(seq, int) or isinstance(seq, bool) or seq < 0:
            raise ValueError
    except (ValueError, KeyError, TypeError, binascii.Error) as exc:
        raise ProblemError(400, "bad_request", "invalid cursor") from exc
    return seq
