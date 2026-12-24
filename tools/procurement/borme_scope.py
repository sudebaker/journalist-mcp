"""Resolve BORME routing without granting the caller a URL or filesystem path."""

import os
import re
from datetime import date


def route(raw, start, end):
    province = raw.get("borme_province")
    configured = any(
        os.getenv(k)
        for k in ("BORME_READ_DSN", "BORME_ARCHIVE", "BORME_DEFAULT_PROVINCE")
    )
    mode = raw.get(
        "borme_mode", "archive" if configured or province is not None else None
    )
    if mode is None and "borme_mode" not in raw:
        return {}
    if mode == "online":
        if (
            province is not None
            or not start
            or not end
            or not 0 <= (date.fromisoformat(end) - date.fromisoformat(start)).days < 3
        ):
            raise ValueError(
                "online requires 1-3 publication days and no provincial filter"
            )
        return {"borme_mode": mode}
    if mode != "archive":
        raise ValueError("borme_mode must be archive or online")
    if province is None:
        province = os.getenv("BORME_DEFAULT_PROVINCE")
    if not isinstance(province, str) or not re.fullmatch(
        r"0[1-9]|[1-4][0-9]|5[0-2]", province
    ):
        raise ValueError("provide borme_province, a two-digit registry province")
    if bool(start) != bool(end) or (
        start
        and not 0 <= (date.fromisoformat(end) - date.fromisoformat(start)).days < 366
    ):
        raise ValueError("archive requires both dates (1-366 days) or neither")
    return {"borme_mode": mode, "borme_province": province}
