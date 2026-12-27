"""Text helpers, storage, settings and stores."""

import sqlite3

import pytest

from turkerai.db import Database
from turkerai.errors import AppError, NotFound
from turkerai.settings import Settings
from turkerai.stores import Memories, Projects, clean_base_url
from turkerai.textutil import fold, is_looping, safe_filename, shorten


@pytest.mark.parametrize("text", ["ISPARTA", "ısparta", "İsparta", "isparta"])
def test_fold_merges_all_turkish_i_letters(text):
    assert fold(text) == "isparta"


@pytest.mark.parametrize(("name", "expected"), [
    ("../../etc/passwd", "passwd"), (r"C:\x\rapor.pdf", "rapor.pdf"), ("a:b?.txt", "a_b_.txt"),
    ("CON.txt", "_CON.txt"), ("..", "file"), ("", "file"), ("fatura ğüş.pdf", "fatura ğüş.pdf")])
def test_safe_filename_removes_paths_and_reserved_names(name, expected):
    assert safe_filename(name) == expected


def test_shorten_keeps_short_text_and_cuts_long_text():
    assert shorten("a  b", 10) == "a b"
    assert shorten("x" * 20, 10) == "x" * 9 + "…"


def test_looping_text_is_found_but_tables_and_normal_text_are_not():
    assert is_looping("başla " + "aynı cümle tekrar. " * 40)
    assert not is_looping("-" * 2000)
    assert not is_looping(" ".join(str(number) for number in range(900)))


def test_newer_database_is_refused_instead_of_damaged(paths):
    con = sqlite3.connect(paths.database)
    con.execute("PRAGMA user_version=999")
    con.close()
    with pytest.raises(RuntimeError, match="newer"):
        Database(paths.database)


def test_failed_transaction_changes_nothing(db):
    with pytest.raises(sqlite3.IntegrityError):
        db.run_many([("INSERT INTO memories VALUES ('a','x',1)", ()), ("INSERT INTO memories VALUES ('a','y',1)", ())])
    assert db.all("SELECT * FROM memories") == []


def test_settings_have_defaults_and_hide_secrets(db):
    settings = Settings(db)
    settings.update({"theme": "dark", "hf_token": "hf_gizli"})
    public = settings.public()
    assert public["theme"] == "dark"
    assert public["hf_token"] is True
    assert public["idle_minutes"] == 15


@pytest.mark.parametrize("change", [
    {"yok": 1}, {"theme": "pembe"}, {"idle_minutes": "15"}, {"idle_minutes": -1}, {"offline": 1},
    {"about_me": "x" * 9000}, {"models_dir": "goreli/yol"}])
def test_bad_settings_are_refused_and_nothing_is_saved(db, change):
    settings = Settings(db)
    with pytest.raises(AppError):
        settings.update({"language": "tr", **change})
    assert settings.get("language") == ""


def test_models_folder_is_created_and_enabling_the_api_makes_a_key(db, tmp_path):
    settings = Settings(db)
    settings.update({"models_dir": str(tmp_path / "yeni"), "api_enabled": True})
    assert (tmp_path / "yeni").is_dir()
    assert settings.get("api_key").startswith("tai-")


def test_store_create_change_and_remove(db):
    projects = Projects(db)
    made = projects.create({"name": "Ev", "instructions": ""})
    assert projects.update(made["id"], {"name": "Bahçe"})["name"] == "Bahçe"
    projects.remove(made["id"])
    with pytest.raises(NotFound):
        projects.get(made["id"])


def test_same_memory_is_saved_once(db):
    memories = Memories(db)
    memories.add("Vejetaryen")
    memories.add("Vejetaryen")
    assert memories.texts() == ["Vejetaryen"]


@pytest.mark.parametrize(("given", "expected"), [
    ("http://127.0.0.1:11434", "http://127.0.0.1:11434/v1"), ("https://x.com/v1/", "https://x.com/v1"),
    ("https://x.com/api/v1/chat/completions", "https://x.com/api/v1")])
def test_connection_addresses_are_completed(given, expected):
    assert clean_base_url(given) == expected


def test_connection_address_needs_http():
    with pytest.raises(AppError):
        clean_base_url("file:///etc/passwd")
