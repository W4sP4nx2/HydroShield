"""The launcher may create local credentials once and must reuse them safely."""
import stat

import pytest

from backend.cluster import local, profile


def volumes(folder):
    return {folder.name + "_records", folder.name + "_sessions"}


def test_profile_survives_restart_and_ignores_ambient_settings(tmp_path, monkeypatch):
    folder = tmp_path / "hs-unit"
    monkeypatch.setenv("DATABASE_URL", "unused")
    monkeypatch.setenv("HYDROSHIELD_JWT_SECRET", "unused")
    with profile.locked(folder):
        keys, digest = profile.credentials(folder, set())
        profile.initialized(folder, digest)
        assert stat.S_IMODE(folder.stat().st_mode) == 0o700
        assert stat.S_IMODE((folder / ".env").stat().st_mode) == 0o600
    with profile.locked(folder):
        again, after = profile.credentials(folder, volumes(folder))
        assert after == digest
        assert len(set(again.values())) == len(keys)
        env, compose, docker = local.setup(folder, again)
        assert env["DATABASE_URL"].startswith("postgresql://hydroshield:")
        assert env["HYDROSHIELD_JWT_SECRET"] != "unused"
        assert compose[compose.index("-p") + 1] == folder.name
        assert not set(profile.KEYS[:2]).intersection(env)
        assert not any(name.startswith("HYDROSHIELD_") for name in docker)


def test_test_profile_is_independent(tmp_path):
    projects = []
    for n in (1, 2):
        folder = tmp_path / f"hs-test-{n}"
        with profile.locked(folder):
            keys, digest = profile.credentials(folder, set())
            _, compose, docker = local.setup(folder, keys, tests=True)
            assert (docker["HS_DB_PORT"], docker["HS_CACHE_PORT"]) == ("18884", "18885")
            projects.append((compose, digest))
    assert projects[0][0] != projects[1][0] and projects[0][1] != projects[1][1]


def test_exclusive_launcher(tmp_path):
    folder = tmp_path / "hs-unit"
    with profile.locked(folder), pytest.raises(profile.ProfileError, match="Another launcher"):
        with profile.locked(folder):
            pytest.fail("Two launchers own the profile")


@pytest.mark.parametrize("remaining", [set(), {"hs-unit_records"}, {"hs-unit_sessions"}])
def test_missing_volumes_block_restart(tmp_path, remaining):
    folder = tmp_path / "hs-unit"
    with profile.locked(folder):
        _, digest = profile.credentials(folder, set())
        profile.initialized(folder, digest)
        with pytest.raises(profile.ProfileError, match="volume"):
            profile.credentials(folder, remaining)


def test_never_replace_lost_keys(tmp_path):
    folder = tmp_path / "hs-unit"
    with profile.locked(folder):
        with pytest.raises(profile.ProfileError, match="Restore"):
            profile.credentials(folder, volumes(folder))
        assert not (folder / ".env").exists()


@pytest.mark.parametrize("fault", ["permissions", "truncated", "substituted", "symlink"])
def test_broken_credentials_rejected(tmp_path, fault):
    folder = tmp_path / "hs-unit"
    path = folder / ".env"
    with profile.locked(folder):
        _, digest = profile.credentials(folder, set())
        profile.initialized(folder, digest)
        if fault == "permissions":
            path.chmod(0o644)
        elif fault == "truncated":
            path.write_text("INCOMPLETE=\n")
        elif fault == "substituted":
            other = tmp_path / "other"
            with profile.locked(other):
                profile.credentials(other, set())
                (other / ".env").replace(path)
        else:
            path.rename(folder / "private")
            path.symlink_to(folder / "private")
        with pytest.raises(profile.ProfileError):
            profile.credentials(folder, volumes(folder))
