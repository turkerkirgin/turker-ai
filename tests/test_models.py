"""GGUF headers, fit estimates, catalog, Hugging Face listings and the library."""

import httpx
import pytest
from helpers import SMALL_INFO, computer, make_gguf, mock_client

from turkerai import compat, gguf, hardware, library
from turkerai.errors import AppError
from turkerai.hardware import GIB
from turkerai.huggingface import HuggingFace, file_url, group_files, parse_repo


def test_header_gives_model_dimensions():
    info = gguf.summarize(gguf.parse_header(make_gguf()))
    assert (info["arch"], info["layers"], info["context"], info["kv_heads"], info["key_length"]) == ("qwen35", 32, 32768, 4, 128)


def test_cut_off_header_gives_the_keys_read_so_far():
    assert gguf.parse_header(make_gguf()[:120])["general.architecture"] == "qwen35"


def test_other_files_are_refused():
    with pytest.raises(ValueError, match="GGUF"):
        gguf.parse_header(b"PK\x03\x04 zip")


def test_sliding_window_layers_need_less_memory():
    info = gguf.summarize(gguf.parse_header(make_gguf(
        qwen35__attention__sliding_window=1024, qwen35__attention__sliding_window_pattern=[1, 1, 1, 0] * 8)))
    assert info["window_layers"] == 24
    assert compat.kv_bytes(info, 32768) < compat.kv_bytes(SMALL_INFO, 32768) / 2


def test_small_model_runs_on_the_card_and_huge_model_does_not_fit():
    laptop = computer(ram=16, video=8)
    small = compat.estimate(int(2.7 * GIB), SMALL_INFO, laptop)
    huge = compat.estimate(60 * GIB, SMALL_INFO, laptop)
    assert (small["place"], small["level"]) == ("gpu", "great")
    assert (huge["place"], huge["level"], huge["speed"]) == ("none", "no", 0)


def test_model_larger_than_the_card_is_split_and_slower():
    laptop = computer(ram=32, video=8)
    split = compat.estimate(14 * GIB, SMALL_INFO, laptop)
    assert split["place"] == "split"
    assert split["speed"] < compat.estimate(4 * GIB, SMALL_INFO, laptop)["speed"]


def test_without_a_card_the_processor_is_used():
    assert compat.estimate(2 * GIB, SMALL_INFO, computer(ram=16))["place"] == "cpu"


def test_apple_memory_is_not_counted_twice():
    mac = computer(ram=16, video=11, name="Apple M4 GPU", vendor="apple", system="macos", arch="arm64")
    assert compat.estimate(14 * GIB, SMALL_INFO, mac)["level"] == "no"


def test_context_grows_only_while_the_model_stays_on_the_card():
    assert compat.best_context(2 * GIB, SMALL_INFO, computer(video=24)) == 32768
    assert compat.best_context(int(6.2 * GIB), SMALL_INFO, computer(video=8)) < 32768


def test_chosen_file_is_the_best_quality_that_runs_well():
    files = [{"name": quant, "quant": quant, "size": size * GIB} for quant, size in
             (("Q2_K", 2), ("Q4_K_M", 4), ("Q8_0", 12), ("F16", 40))]
    assert compat.choose_file(files, SMALL_INFO, computer(video=8))["name"] == "Q4_K_M"
    assert compat.choose_file(files, SMALL_INFO, computer(ram=4)) is None


@pytest.mark.parametrize(("ram", "video"), [(8, 0), (16, 0), (16, 8), (64, 24)])
def test_every_common_computer_gets_a_suggestion(ram, video):
    models = library.catalog_with_fit(computer(ram=ram, video=video))
    picks = {model["pick"]: model for model in models if model["pick"]}
    best = next(file for file in picks["best"]["files"] if file["name"] == picks["best"]["best"])
    assert best["fit"]["level"] != "no"


def test_catalog_entries_are_complete_and_pinned():
    for model in library.load_catalog()["models"]:
        assert {"tr", "en"} <= set(model["about"]) and model["license"]
        assert len(model["revision"]) == 40
        assert all(len(part["sha256"]) == 64 for file in model["files"] for part in file["parts"])


def test_nvidia_smi_output_is_read_and_noise_is_skipped():
    cards = hardware.parse_nvidia_smi("NVIDIA GeForce RTX 4060, 8188, 7000, 610.91\nFailed to start\n")
    assert [(card.name, card.driver) for card in cards] == [("NVIDIA GeForce RTX 4060", "610.91")]


def test_real_computer_can_be_scanned(tmp_path):
    found = hardware.scan(tmp_path / "yok" / "daha", True)
    assert found.ram > 0 and found.disk_free > 0 and found.cpu
    assert found.as_dict()["system"] in ("windows", "macos", "linux")


@pytest.mark.parametrize(("name", "integrated"), [
    ("Intel(R) Iris(R) Xe Graphics", True), ("AMD Radeon(TM) Graphics", True), ("AMD Radeon RX 7800 XT", False),
    ("Intel(R) Arc(TM) B580 Graphics", False),
    ("Intel(R) Arc(TM) Graphics", True), ("Intel(R) Arc(TM) 140V GPU (16GB)", True), ("AMD Radeon 780M Graphics", True),
    ("Intel(R) Graphics", True), ("NVIDIA GeForce RTX 4060", False)])
def test_integrated_chips_are_told_apart(name, integrated):
    assert bool(hardware.INTEGRATED.search(name)) is integrated


@pytest.mark.parametrize(("text", "repo"), [
    ("https://huggingface.co/unsloth/Qwen3-GGUF/tree/main?x=1", "unsloth/Qwen3-GGUF"), ("a/b", "a/b"), ("a/../b", None),
    ("sadece", None)])
def test_pasted_links_become_repositories(text, repo):
    assert parse_repo(text) == repo


def tree(*items):
    return [{"type": "file", "path": path, "size": size, "lfs": {"oid": "0" * 64}} for path, size in items]


def test_listing_joins_shards_and_skips_helpers():
    found = group_files(tree(("M-Q4_K_M.gguf", 4), ("M-Q8_0-00001-of-00002.gguf", 5), ("M-Q8_0-00002-of-00002.gguf", 6),
                             ("M-F16-00001-of-00003.gguf", 1), ("mmproj-F16.gguf", 2), ("mmproj-F32.gguf", 1), ("imatrix.gguf", 1),
                             ("README.md", 1)))
    assert [(file["quant"], file["size"], len(file["parts"])) for file in found["files"]] == [("Q4_K_M", 4, 1), ("Q8_0", 11, 2)]
    assert found["vision"]["path"] == "mmproj-F16.gguf"


def hub(status=200, files=(("M-Q4_K_M.gguf", 4),), seen=None):
    def handler(request):
        if seen is not None:
            seen.append(request)
        path = request.url.path
        if status != 200:
            return httpx.Response(status)
        if path.endswith("/tree/" + "a" * 40):
            return httpx.Response(200, json=tree(*files))
        if path == "/api/models":
            return httpx.Response(200, json=[{"id": "o/M", "pipeline_tag": "text-generation"}, {"id": "o/tts", "pipeline_tag": "text-to-speech"}])
        if path.startswith("/api/models/"):
            return httpx.Response(200, json={"sha": "a" * 40, "cardData": {"license": ["mit", "x"]}})
        return httpx.Response(206, content=make_gguf())
    return HuggingFace(lambda: "hf_x", mock_client(handler))


async def test_search_hides_models_that_cannot_chat():
    assert [item["repo"] for item in await hub().search("m")] == ["o/M"]


async def test_details_read_files_license_and_dimensions():
    found = await hub().details("o/M")
    assert (found["license"], found["info"]["layers"], found["revision"]) == ("mit, x", 32, "a" * 40)


@pytest.mark.parametrize(("status", "code"), [(401, "gated"), (404, "repo_not_found"), (500, "hub_unreachable")])
async def test_hub_errors_are_named(status, code):
    with pytest.raises(AppError) as error:
        await hub(status).details("o/M")
    assert error.value.code == code


async def test_repository_without_gguf_is_named():
    with pytest.raises(AppError) as error:
        await hub(files=(("model.safetensors", 4),)).details("o/M")
    assert error.value.code == "no_gguf"


def test_download_plan_keeps_hostile_names_inside_the_folder(tmp_path):
    model = {"repo": "o/M", "revision": "main", "vision": None, "files": [
        {"name": "x", "quant": "Q4", "size": 1, "parts": [{"path": "../../../evil.gguf", "size": 1}]}]}
    plan = library.download_plan(model, "x", tmp_path)
    assert plan["files"][0]["path"] == str(tmp_path / "o--M" / "evil.gguf")
    with pytest.raises(AppError):
        library.download_plan(model, "yok", tmp_path)


def test_file_address_is_escaped():
    assert file_url("o/M", "main", "a b/ç.gguf").endswith("/resolve/main/a%20b/%C3%A7.gguf")


def test_import_folder_finds_models_vision_and_shards(db, tmp_path):
    for name in ("A-Q4_K_M.gguf", "B-Q8_0-00001-of-00002.gguf", "B-Q8_0-00002-of-00002.gguf", "mmproj-F16.gguf"):
        (tmp_path / name).write_bytes(make_gguf())
    found = library.Library(db).import_path(f'"{tmp_path}"')
    assert [(item["quant"], item["vision"]) for item in found] == [("Q4_K_M", False), ("Q8_0", False)]
    assert found[1]["size"] == 2 * found[0]["size"]


def test_vision_part_goes_to_its_own_model_only(db, tmp_path):
    for name in ("Qwen-7B-Q4_0.gguf", "llava-7B-Q4_0.gguf", "mmproj-llava-F16.gguf"):
        (tmp_path / name).write_bytes(make_gguf())
    found = library.Library(db).import_path(str(tmp_path))
    assert {item["name"]: item["vision"] for item in found} == {"Qwen-7B-Q4_0": False, "llava-7B-Q4_0": True}


def test_unplugged_drive_counts_as_full(monkeypatch, tmp_path):
    monkeypatch.setattr(hardware, "_existing_parent", lambda _path: tmp_path / "yok")
    assert hardware.disk_free(tmp_path) == 0


def test_imported_file_stays_on_disk_when_removed(db, tmp_path):
    file = tmp_path / "A.gguf"
    file.write_bytes(make_gguf())
    shelf = library.Library(db)
    shelf.remove(shelf.import_path(str(file))[0]["id"])
    assert file.exists() and shelf.all() == []


async def test_downloaded_model_is_deleted_from_disk(db, tmp_path):
    folder = tmp_path / "o--M"
    folder.mkdir()
    for name in ("M.gguf", "mmproj.gguf"):
        (folder / name).write_bytes(make_gguf())
    shelf = library.Library(db)
    await shelf.register_download({"name": "M", "repo": "o/M", "quant": "Q4", "path": str(folder / "M.gguf"),
                                   "mmproj": str(folder / "mmproj.gguf"), "files": [{"path": str(folder / "M.gguf"), "size": 9}]})
    shelf.remove(shelf.all()[0]["id"])
    assert not folder.exists()


async def test_model_whose_folder_is_gone_can_be_removed(db, tmp_path):
    folder = tmp_path / "o--M"
    folder.mkdir()
    (folder / "M.gguf").write_bytes(make_gguf())
    shelf = library.Library(db)
    await shelf.register_download({"name": "M", "repo": "o/M", "quant": "", "path": str(folder / "M.gguf"), "mmproj": None, "files": []})
    (folder / "M.gguf").unlink()
    folder.rmdir()
    shelf.remove(shelf.all()[0]["id"])
    assert shelf.all() == []


def test_import_errors_are_named(db, tmp_path):
    shelf = library.Library(db)
    (tmp_path / "x.gguf").write_bytes(b"degil")
    for given, code in ((str(tmp_path / "yok"), "path_not_found"), (str(tmp_path / "x.gguf"), "not_a_model")):
        with pytest.raises(AppError) as error:
            shelf.import_path(given)
        assert error.value.code == code
    (tmp_path / "bos").mkdir()
    with pytest.raises(AppError):
        shelf.import_path(str(tmp_path / "bos"))
