"""Reading the LLM settings from the environment and .env. Never reads the real .env."""

import pytest

from apollo_debrief import settings
from apollo_debrief.settings import ConfigError, load_llm_settings

URL, MODEL, KEY = "LLM_BASE_URL", "LLM_MODEL", "LLM_API_KEY"


@pytest.fixture(autouse=True)
def env_file(tmp_path, monkeypatch):
    """A temporary .env path (no file yet) and no LLM_* variables in the environment."""
    path = tmp_path / ".env"
    monkeypatch.setattr(settings, "ENV_FILE", path)
    for name in (URL, MODEL, KEY):
        monkeypatch.delenv(name, raising=False)
    return path


def test_nothing_set_gives_none(env_file):
    assert load_llm_settings() is None
    env_file.write_text(f"{URL}=\n{MODEL}=\n{KEY}=\n", encoding="utf-8")
    assert load_llm_settings() is None


def test_read_from_env_file(env_file):
    env_file.write_text(f"{URL}=http://localhost:1/v1\n{MODEL}=m\n{KEY}=a${{HOME}}b\nOTHER=x\n", encoding="utf-8")
    llm = load_llm_settings()
    assert (llm.base_url, llm.model) == ("http://localhost:1/v1", "m")
    assert llm.api_key.get_secret_value() == "a${HOME}b"


def test_environment_wins_over_env_file(env_file, monkeypatch):
    env_file.write_text(f"{URL}=http://localhost:1/v1\n{MODEL}=from-file\n{KEY}=secret\n", encoding="utf-8")
    monkeypatch.setenv(MODEL, "from-env")
    monkeypatch.setenv(KEY, "")
    llm = load_llm_settings()
    assert llm.base_url == "http://localhost:1/v1"
    assert llm.model == "from-env"
    assert llm.api_key is None


@pytest.mark.parametrize("text, problem", [
    (f"{URL}=http://localhost:1/v1\n{KEY}=top-secret\n", MODEL),
    (f"{MODEL}=m\n{KEY}=top-secret\n", URL),
    (f"{URL}=localhost:1/v1\n{MODEL}=m\n{KEY}=top-secret\n", URL),
])
def test_invalid_settings_name_the_variable_but_not_the_key(env_file, text, problem):
    env_file.write_text(text, encoding="utf-8")
    with pytest.raises(ConfigError, match=problem) as e:
        load_llm_settings()
    assert "top-secret" not in str(e.value)


def test_key_is_masked_when_printed(monkeypatch):
    monkeypatch.setenv(URL, "http://localhost:1/v1")
    monkeypatch.setenv(MODEL, "m")
    monkeypatch.setenv(KEY, "top-secret")
    llm = load_llm_settings()
    assert "top-secret" not in f"{llm} {llm!r} {llm.model_dump_json()}"


def test_not_utf8_env_file(env_file):
    env_file.write_bytes(b"LLM_MODEL=\xff\n")
    with pytest.raises(ConfigError, match="not UTF-8"):
        load_llm_settings()


def test_env_file_cannot_be_opened(monkeypatch):
    def refuse(*args, **kwargs):
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(settings, "dotenv_values", refuse)
    with pytest.raises(ConfigError, match=r"\.env cannot be opened \(Permission denied\)"):
        load_llm_settings()
