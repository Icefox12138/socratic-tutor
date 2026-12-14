"""Tests for the optional rotating file log (`--log-file`)."""
import logging
import os

from app import logsetup
from _tmp import TemporaryDirectory  # noqa: E402


def _read(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def _uvicorn_handler_count():
    return len(logging.getLogger("uvicorn.access").handlers)


def test_disabled_returns_none(monkeypatch):
    monkeypatch.delenv("SOCRATIC_LOG_FILE", raising=False)
    assert logsetup.configure("") is None
    assert logsetup.current_path() is None


def test_writes_uvicorn_access_lines(monkeypatch):
    monkeypatch.delenv("SOCRATIC_LOG_FILE", raising=False)
    with TemporaryDirectory() as directory:
        path = os.path.join(directory, "logs", "sidecar.log")
        assert logsetup.configure(path, "info") == path
        logging.getLogger("uvicorn.access").info("GET /v1/health 200")
        logsetup.reset()
        text = _read(path)
    assert "GET /v1/health 200" in text
    assert "uvicorn.access" in text


def test_same_path_is_idempotent(monkeypatch):
    monkeypatch.delenv("SOCRATIC_LOG_FILE", raising=False)
    with TemporaryDirectory() as directory:
        path = os.path.join(directory, "sidecar.log")
        logsetup.configure(path)
        before = _uvicorn_handler_count()
        logsetup.configure(path)
        after = _uvicorn_handler_count()
        logsetup.reset()
    assert after == before


def test_switching_path_replaces_handler(monkeypatch):
    monkeypatch.delenv("SOCRATIC_LOG_FILE", raising=False)
    with TemporaryDirectory() as directory:
        first = os.path.join(directory, "first.log")
        second = os.path.join(directory, "second.log")
        logsetup.configure(first)
        logging.getLogger("uvicorn.error").info("to-first")
        logsetup.configure(second)
        logging.getLogger("uvicorn.error").info("to-second")
        logsetup.reset()
        first_text = _read(first)
        second_text = _read(second)
    assert "to-first" in first_text
    assert "to-second" not in first_text
    assert "to-second" in second_text


def test_env_var_is_the_default(monkeypatch):
    with TemporaryDirectory() as directory:
        path = os.path.join(directory, "env.log")
        monkeypatch.setenv("SOCRATIC_LOG_FILE", path)
        try:
            assert logsetup.configure() == path
            logging.getLogger("uvicorn").info("via-env")
        finally:
            logsetup.reset()
        assert "via-env" in _read(path)


def test_cli_flag_sets_the_env_var(monkeypatch):
    from app import __main__ as cli

    monkeypatch.delenv("SOCRATIC_LOG_FILE", raising=False)
    monkeypatch.delenv("SOCRATIC_LOG_LEVEL", raising=False)
    args = cli.build_parser().parse_args(
        ["--log-file", "logs/rel.log", "--log-level", "debug"])
    cli.configure_environment(args)
    try:
        assert os.environ["SOCRATIC_LOG_FILE"] == os.path.abspath("logs/rel.log")
        assert os.environ["SOCRATIC_LOG_LEVEL"] == "debug"
    finally:
        os.environ.pop("SOCRATIC_LOG_FILE", None)
        os.environ.pop("SOCRATIC_LOG_LEVEL", None)
