from __future__ import annotations

import pytest

from backend.app.auth import AuthorizationError, Role, RoleAuthorizer


def test_roles_enforce_permission_boundaries() -> None:
    authorizer = RoleAuthorizer.from_plaintext_for_tests(
        [
            ("analyst-token", "analyst-1", [Role.ANALYST]),
            ("recorder-token", "recorder-1", [Role.RECORDER]),
        ]
    )
    principal = authorizer.authorize("Bearer analyst-token", "evidence:search")
    assert principal.principal_id == "analyst-1"
    with pytest.raises(AuthorizationError) as error:
        authorizer.authorize("Bearer analyst-token", "review:commit")
    assert error.value.status_code == 403
    assert authorizer.authorize(
        "Bearer recorder-token", "review:commit"
    ).principal_id == "recorder-1"


def test_unconfigured_mode_allows_reads_but_never_writes() -> None:
    authorizer = RoleAuthorizer()
    assert authorizer.authorize(None, "evidence:search").principal_id == "local-read-only"
    with pytest.raises(AuthorizationError) as error:
        authorizer.authorize(None, "review:create")
    assert error.value.status_code == 503
