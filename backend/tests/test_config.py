import os

from app import config


def test_load_env_reads_file_without_overriding_shell(tmp_path, monkeypatch):
    env_file = tmp_path / ".env"
    env_file.write_text(
        '# comment\nRHAI_TEST_NEW="from-file"\nRHAI_TEST_SHELL=from-file # inline\n'
        "RHAI_TEST_HASH='a#b' # trailing\nRHAI_TEST_EMPTY=    # nothing\n",
        encoding="utf-8",
    )
    monkeypatch.delenv("RHAI_TEST_NEW", raising=False)
    monkeypatch.delenv("RHAI_TEST_HASH", raising=False)
    monkeypatch.delenv("RHAI_TEST_EMPTY", raising=False)
    monkeypatch.setenv("RHAI_TEST_SHELL", "from-shell")

    config._load_env(env_file)

    assert os.environ["RHAI_TEST_NEW"] == "from-file"
    assert os.environ["RHAI_TEST_SHELL"] == "from-shell"
    assert os.environ["RHAI_TEST_HASH"] == "a#b"
    assert os.environ["RHAI_TEST_EMPTY"] == ""


def test_load_env_ignores_missing_file(tmp_path):
    config._load_env(tmp_path / "missing.env")
