"""Serve the bound MaSTr1325 worksheet in the loopback dashboard."""

from hashlib import sha256
from pathlib import Path

from fastapi import APIRouter, HTTPException, Response
from fastapi.responses import HTMLResponse

from hydroshield.duplicate_review_worksheet import render_accessible_decision_worksheet


REVIEW_HEADERS = {
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
    "Content-Security-Policy": (
        "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; "
        "img-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'self'"
    ),
}


def duplicate_review_router(review_dir: Path | None) -> APIRouter:
    router = APIRouter(prefix="/duplicate-review", include_in_schema=False)
    document = (
        '<!doctype html><html lang="en"><meta charset="utf-8">'
        '<title>Review pack unavailable</title><h1>Review pack unavailable</h1>'
        '<p>Start the local dashboard with the MaSTr1325 review directory.</p></html>'
    )
    sheets: dict[str, tuple[Path, str]] = {}
    if review_dir is not None:
        review_dir = review_dir.resolve()
        document, evidence = render_accessible_decision_worksheet(
            review_csv=review_dir / "DUPLICATE_REVIEW.csv",
            summary_path=review_dir / "DUPLICATE_REVIEW_SUMMARY.json",
        )
        sheets = {
            sheet["path"]: (review_dir / sheet["path"], sheet["sha256"])
            for sheet in evidence["contact_sheets"]
            if Path(sheet["path"]).suffix == ".png"
        }
        if len(sheets) != len(evidence["contact_sheets"]):
            raise ValueError("the dashboard review pack requires distinct PNG contact sheets")

    @router.get("/")
    def worksheet() -> HTMLResponse:
        return HTMLResponse(
            document,
            status_code=200 if sheets else 404,
            headers=REVIEW_HEADERS,
        )

    @router.get("/{relative_path:path}")
    def contact_sheet(relative_path: str) -> Response:
        binding = sheets.get(relative_path)
        if review_dir is None or binding is None:
            raise HTTPException(404, "Unknown contact sheet")
        source, digest = binding
        try:
            path = source.resolve(strict=True)
            if not path.is_relative_to(review_dir):
                raise HTTPException(404, "Unknown contact sheet")
            content = path.read_bytes()
        except OSError as error:
            raise HTTPException(404, "Contact sheet unavailable") from error
        if sha256(content).hexdigest() != digest:
            raise HTTPException(409, "Contact sheet changed. Restart with the updated review pack.")
        return Response(content, media_type="image/png", headers=REVIEW_HEADERS)

    return router
