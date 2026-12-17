"""Request checks shared by the agent routes."""

from __future__ import annotations

import json

from flask import request


class RequestError(Exception):
    def __init__(self, status: int, message: str, retry_after: int | None = None) -> None:
        super().__init__(message)
        self.status, self.message, self.retry_after = status, message, retry_after


def read_body(fields: set[str]) -> dict:
    if not request.is_json and request.mimetype != "application/a2a+json":
        raise RequestError(415, "Send JSON.")
    try:
        data = json.loads(request.get_data())
    except ValueError:
        raise RequestError(400, "The JSON could not be read.") from None
    if not isinstance(data, dict) or not data.keys() <= fields:
        raise RequestError(400, "The request has unexpected fields.")
    return data


def read_text(data: dict, name: str, limit: int, *, required: bool = True) -> str:
    value = data.get(name, "")
    if not isinstance(value, str) or len(value) > limit or (required and not value.strip()):
        raise RequestError(400, f"`{name}` must be text of at most {limit} characters.")
    return value.strip()
