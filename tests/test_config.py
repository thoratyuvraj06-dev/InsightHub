"""Settings: where private things are kept, and which value wins."""

from pathlib import Path

import pytest

from insighthub import config
from insighthub.storage import Storage


def load(tmp_path):
    return config.load_settings(tmp_path / "no-such-file")


@pytest.fixture
def private(tmp_path, monkeypatch):
    folder = tmp_path / "private"
    monkeypatch.setattr(config, "private_folder", lambda: folder)
    return folder


def test_on_windows_keys_and_database_stay_out_of_the_project(tmp_path, monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "AppData" / "Local"))
    assert config.private_folder() == tmp_path / "AppData" / "Local" / "InsightHub"
    assert Path(load(tmp_path).database_url.removeprefix("sqlite:///")).parent == config.private_folder()


def test_elsewhere_they_are_in_the_data_folder_that_git_ignores(monkeypatch):
    monkeypatch.delenv("LOCALAPPDATA", raising=False)
    assert config.private_folder() == config.ROOT / "data"
    assert "data/" in (config.ROOT / ".gitignore").read_text().splitlines()


def test_the_folder_for_the_database_is_made_when_it_is_missing(tmp_path, monkeypatch, private):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    assert not private.exists()
    Storage(load(tmp_path).database_url)  # for example on a server that has just copied the project from GitHub
    assert (private / "insighthub.db").exists()


def test_a_database_in_the_settings_wins(tmp_path, monkeypatch, private):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{(tmp_path / 'mine.db').as_posix()}")
    assert load(tmp_path).database_url.endswith("/mine.db")


@pytest.mark.parametrize("start", ["postgres://", "postgresql://", "postgresql+psycopg://"])
def test_a_postgres_address_works_the_way_hosting_services_write_it(start, tmp_path, monkeypatch, private):
    rest = "me:pw@ep-cool-name-123.eu.aws.neon.tech/db?sslmode=require&channel_binding=require"
    monkeypatch.setenv("DATABASE_URL", start + rest)
    assert load(tmp_path).database_url == "postgresql+psycopg://" + rest


def test_a_key_saved_in_the_app_wins_over_the_env_file(tmp_path, monkeypatch, private):
    monkeypatch.delenv("FRED_API_KEY", raising=False)
    env_file = tmp_path / ".env"
    env_file.write_text("FRED_API_KEY=from-the-file\nMAX_STORIES_PER_AGENT=3\n")
    assert config.load_settings(env_file).fred_api_key == "from-the-file"
    config.save_setting("FRED_API_KEY", 'it\'s "from" the#app')
    monkeypatch.setenv("FRED_API_KEY", "left over from another program")  # the next start only has what is in the file
    settings = config.load_settings(env_file)
    assert settings.fred_api_key == 'it\'s "from" the#app' and settings.max_stories_per_agent == 3
    with pytest.raises(ValueError):
        config.save_setting("DATABASE_URL", "sqlite:///elsewhere.db")


def test_a_short_password_is_refused(tmp_path, monkeypatch, private):
    monkeypatch.setenv("APP_PASSWORD", "1234567")
    with pytest.raises(ValueError, match="at least 8"):
        load(tmp_path)
