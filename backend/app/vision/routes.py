"""Inert compatibility router; canonical routes live in ``backend.app.main``.

The discarded prototype accepted unauthenticated uploads and bypassed release,
scope, calibration and audit gates. Keeping an empty router preserves import
compatibility without exposing a second inference path.
"""

from fastapi import APIRouter


router = APIRouter()
