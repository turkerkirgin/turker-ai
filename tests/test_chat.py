"""Asking, streaming, branches, tools, files and failures, through the real HTTP interface."""

import asyncio

import pytest
from helpers import ask, events, make_gguf, wait_for

from turkerai import llm
from turkerai.errors import AppError


def test_answer_is_streamed_saved_and_titled(client, model):
    chat = ask(client, "selam")
    question, answer = chat["messages"]
    assert (question["content"], answer["content"], answer["status"]) == ("selam", "Merhaba", "done")
    assert chat["title"] == "Kısa Başlık" and chat["writing"] is None
    assert answer["meta"]["stats"]["speed"] == 50.0
    assert client.get("/api/models").json()["models"][0]["speed"] == 50.0


def test_events_can_be_watched_again_from_any_position(client, model):
    answer = ask(client, "selam")["messages"][-1]
    everything = events(client, answer["id"])
    assert "".join(event["v"] for event in everything if event["t"] == "text") == "Merhaba"
    assert everything[-1]["t"] == "done"
    assert events(client, answer["id"], 3) == everything[3:]


def test_tool_call_split_over_events_is_run(client, model):
    answer = ask(client, "ARAÇ kullan: 6*7")["messages"][-1]
    assert answer["content"] == "Sonuç: 42"
    assert answer["meta"]["tools"][0]["view"] == {"expression": "6*7", "result": "42"}


def test_reasoning_is_kept_apart(client, model):
    answer = ask(client, "DÜŞÜN", think=True)["messages"][-1]
    assert (answer["reasoning"], answer["content"]) == ("hmmiçeride", "cevap")


def test_tool_call_written_as_text_is_removed(client, model):
    answer = ask(client, "SIZINTI")["messages"][-1]
    assert answer["content"] == "Cevap"
    assert any(event["t"] == "replace" for event in events(client, answer["id"]))


def test_endless_repetition_is_stopped(client, model):
    answer = ask(client, "DÖNGÜ")["messages"][-1]
    assert answer["meta"]["looped"] and len(answer["content"]) < 3500


def test_edit_and_retry_make_branches_that_can_be_chosen(client, model):
    chat = ask(client, "bir")
    first = chat["messages"][0]
    edited = ask(client, "iki", chat["id"], parent_id=None)
    assert [message["content"] for message in edited["messages"]] == ["iki", "Merhaba"]
    assert len(edited["messages"][0]["siblings"]) == 2
    back = client.post(f"/api/chats/{chat['id']}/branch/{first['id']}").json()
    assert back["messages"][0]["content"] == "bir" and len(back["messages"]) == 2
    again = client.post(f"/api/messages/{back['messages'][1]['id']}/retry", json={}).json()
    events(client, again["messages"][-1]["id"])
    assert len(again["messages"][-1]["siblings"]) == 2


def test_stop_keeps_what_was_written(client, model):
    chat_id = client.post("/api/chats", json={}).json()["id"]
    client.post(f"/api/chats/{chat_id}/ask", json={"text": "YAVAŞ"})
    assert client.post(f"/api/chats/{chat_id}/ask", json={"text": "x"}).json()["code"] == "already_writing"
    generation = client.app.state.generations.of_chat(chat_id)
    wait_for(lambda: any(event["t"] == "text" for event in generation.events))
    client.post(f"/api/chats/{chat_id}/stop")
    answer = client.get(f"/api/chats/{chat_id}").json()["messages"][-1]
    assert (answer["status"], answer["content"]) == ("stopped", "Merha")


def test_crashed_engine_is_reported_and_the_next_question_works(client, model):
    chat = ask(client, "ÇÖK")
    assert chat["messages"][-1]["meta"]["error"]["code"] == "engine_crashed"
    assert chat["title"] == "ÇÖK"
    assert ask(client, "selam")["messages"][-1]["content"] == "Merhaba"


def test_too_long_question_is_reported(client, model):
    assert ask(client, "TAŞ")["messages"][-1]["meta"]["error"]["code"] == "context_full"


@pytest.mark.parametrize(("name", "code", "context"), [("bellek", None, 4096), ("yabanci", "model_unsupported", 0)])
def test_model_that_does_not_start(client, model, services, tmp_path, name, code, context):
    (tmp_path / f"{name}.gguf").write_bytes(make_gguf())
    other = client.post("/api/models/import", json={"path": str(tmp_path / f"{name}.gguf")}).json()[0]
    answer = ask(client, "selam", model=other["id"])["messages"][-1]
    assert answer["meta"].get("error", {}).get("code") == code
    assert services.runtime.status()["context"] == context


def test_without_a_model_or_engine_the_reason_is_named(client, tmp_path):
    chat_id = client.post("/api/chats", json={}).json()["id"]
    assert client.post(f"/api/chats/{chat_id}/ask", json={"text": "x"}).json()["code"] == "no_model"
    assert client.post(f"/api/chats/{chat_id}/ask", json={"text": " "}).json()["code"] == "empty_message"
    (tmp_path / "a.gguf").write_bytes(make_gguf())
    client.post("/api/models/import", json={"path": str(tmp_path / "a.gguf")})
    assert ask(client, "x", chat_id)["messages"][-1]["meta"]["error"]["code"] == "engine_missing"


def test_model_file_that_disappeared(client, model):
    chat = ask(client, "selam")
    client.post("/api/runtime/unload")
    from pathlib import Path
    Path(model["path"]).unlink()
    assert ask(client, "x", chat["id"], model=model["id"])["messages"][-1]["meta"]["error"]["code"] == "model_file_missing"


@pytest.mark.parametrize(("local", "code"), [(True, "engine_crashed"), (False, "connection_failed")])
async def test_answer_cut_off_by_a_clean_close_is_an_error(local, code):
    async def cut_off(reader, writer):
        await reader.readuntil(b"\r\n\r\n")
        writer.write(b'HTTP/1.1 200 OK\r\nConnection: close\r\n\r\ndata: {"choices": [{"delta": {"content": "Yar"}}]}\n\n')
        await writer.drain()
        writer.close()

    async with await asyncio.start_server(cut_off, "127.0.0.1", 0) as server:
        endpoint = {"base_url": f"http://127.0.0.1:{server.sockets[0].getsockname()[1]}", "api_key": ""}
        with pytest.raises(AppError) as caught:
            await llm.complete(endpoint, {"messages": []}, local=local)
    assert caught.value.code == code
