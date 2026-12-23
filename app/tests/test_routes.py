from __future__ import annotations

import json
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import config, pipeline, storage
from app.metadata import provider as provider_mod
from app.tests.fakes import FakeProvider, make_req_xlsx, sample_row


class SyncExecutor:
    def submit(self, fn, *args, **kwargs):
        fn(*args, **kwargs)


@pytest.fixture
def client(isolated_data, monkeypatch):
    from app.main import app

    monkeypatch.setattr(pipeline, "_executor", SyncExecutor())
    return TestClient(app)


def _xlsx(tmp_path: Path, name: str = "cp20itgms-261204-001_Fr需求.xlsx") -> bytes:
    path = make_req_xlsx(tmp_path / name, [sample_row()])
    return path.read_bytes()


def _create_ingest(client, tmp_path, provider, name="cp20itgms-261204-001_Fr需求.xlsx"):
    provider_mod.set_provider(provider)
    resp = client.post(
        "/tasks?format=json",
        data={"task_type": "ingest"},
        files={"files": (name, _xlsx(tmp_path, name), "application/octet-stream")},
    )
    assert resp.status_code == 200
    return resp.json()["task_id"]


def test_index_page_and_tasks_page(client):
    resp = client.get("/")
    assert resp.status_code == 200
    assert "上传需求文档" in resp.text
    assert "工具箱" in resp.text
    assert "仅开通" in resp.text  # 说明没有该入口
    assert client.get("/tasks").status_code == 200


def test_template_download(client):
    resp = client.get("/template.xlsx")
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith(
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    assert len(resp.content) > 1000


def test_ingest_auto_flow_and_all_endpoints(client, tmp_path):
    prov = FakeProvider()
    provider_mod.set_provider(prov)
    task_id = _create_ingest(client, tmp_path, prov)

    st = client.get(f"/tasks/{task_id}/status").json()
    assert st["status"] == config.STATUS_READY, st
    assert st["counts"]["ok"] == 1
    assert st["deliverables_ready"] is True

    page = client.get(f"/tasks/{task_id}")
    assert page.status_code == 200
    assert "需求与方案" in page.text and "交付物" in page.text
    assert 'class="sheet"' in page.text
    assert "向下填充" in page.text and "系统推定" in page.text

    rows = client.get(f"/tasks/{task_id}/rows").json()
    assert rows["counts"]["ok"] == 1
    labels = [c["label"] for c in rows["columns"]]
    assert "初步方案" in labels and "状态" in labels
    row = rows["rows"][0]
    assert row["state"] == "ok" and row["plan"] == "建表，建视图，日DI"

    dl = client.get(f"/tasks/{task_id}/deliverables").json()
    groups = [g["group"] for g in dl["groups"]]
    assert "00 操作指引" in groups and "02 建表与视图" in groups and "03 DataWorks 包" in groups
    assert "01 开通申请" not in groups
    text_item = next(it for it in dl["deliverables"] if it["previewable"])
    prev = client.get(f"/tasks/{task_id}/preview", params={"path": text_item["path"]})
    assert prev.status_code == 200 and prev.text

    assert client.get(f"/tasks/{task_id}/plan.xlsx").status_code == 200
    cfg = client.get(f"/tasks/{task_id}/tables.cfg")
    assert cfg.status_code == 200 and cfg.text.count("#") >= 17

    rp = client.get(f"/tasks/{task_id}/row-preview", params={"key": row["key"]}).json()
    assert "create table if not exists" in rp["preview"]["create_sql"].lower()
    assert rp["preview"]["node_name"]

    bundle = client.get(f"/tasks/{task_id}/download")
    assert bundle.status_code == 200
    assert bundle.headers["content-type"] == "application/zip"

    item = dl["deliverables"][0]
    art = client.get(f"/tasks/{task_id}/artifacts/{item['path']}")
    assert art.status_code == 200

    # 未生成的申请单返回 404（本次无需申请）
    missing_apply = client.get(f"/tasks/{task_id}/apply/创建只读账号(MySQL)--x.txt")
    assert missing_apply.status_code == 404


def test_patch_rows_and_regenerate(client, tmp_path):
    prov = FakeProvider()
    provider_mod.set_provider(prov)
    task_id = _create_ingest(client, tmp_path, prov)
    key = client.get(f"/tasks/{task_id}/rows").json()["rows"][0]["key"]

    r = client.patch(f"/tasks/{task_id}/rows", json={"updates": [{"key": key, "field": "cront", "value": "9"}]})
    assert r.status_code == 200
    assert r.json() == {"dirty": True, "earliest_phase": "plan"}
    assert client.get(f"/tasks/{task_id}/status").json()["dirty"] is True

    # 非法值 → 400 中文提示
    bad = client.patch(f"/tasks/{task_id}/rows", json={"updates": [{"key": key, "field": "cront", "value": "99"}]})
    assert bad.status_code == 400 and "0–23" in bad.json()["detail"]
    bad2 = client.patch(f"/tasks/{task_id}/rows", json={"updates": [{"key": key, "field": "unknown", "value": "x"}]})
    assert bad2.status_code == 400

    regen = client.post(f"/tasks/{task_id}/regenerate", json={})
    assert regen.status_code == 200
    st = client.get(f"/tasks/{task_id}/status").json()
    assert st["status"] == config.STATUS_READY and st["dirty"] is False
    cfg = client.get(f"/tasks/{task_id}/tables.cfg").text
    assert cfg.split("#")[13] == "9"
    row = client.get(f"/tasks/{task_id}/rows").json()["rows"][0]
    assert row["state"] == "edited"

    # 跳过行 → 未生成 & review
    client.patch(f"/tasks/{task_id}/rows", json={"skip": [key]})
    client.post(f"/tasks/{task_id}/regenerate", json={})
    st = client.get(f"/tasks/{task_id}/status").json()
    assert st["status"] == config.STATUS_REVIEW
    assert st["counts"]["skipped"] == 1
    client.patch(f"/tasks/{task_id}/rows", json={"unskip": [key]})
    client.post(f"/tasks/{task_id}/regenerate", json={})
    assert client.get(f"/tasks/{task_id}/status").json()["status"] in (config.STATUS_READY, config.STATUS_REVIEW)


def test_provision_items_and_tickets(client, tmp_path):
    prov = FakeProvider(metadata=[], projects={"ods_other"})
    provider_mod.set_provider(prov)
    task_id = _create_ingest(client, tmp_path, prov)
    st = client.get(f"/tasks/{task_id}/status").json()
    assert st["status"] == config.STATUS_REVIEW
    items = {i["key"]: i for i in st["provision_items"]}
    assert items["testsys||project"]["status"] == "needed"
    assert items["testsys|testdb|account"]["status"] == "pending"

    # 勾选需要申请只读账号
    r = client.patch(
        f"/tasks/{task_id}/provision-items",
        json={"items": [{"key": "testsys|testdb|account", "needed": True}]},
    )
    assert r.status_code == 200
    apply_txt = storage.task_dir(task_id) / "apply" / "创建只读账号(MySQL)--cp20itgms-261204-001.txt"
    assert apply_txt.exists()
    assert "待回填" not in apply_txt.read_text(encoding="utf-8")

    # 提单后登记工单号
    r2 = client.post(f"/tasks/{task_id}/tickets", json={"perm_ticket": "P9"})
    assert r2.status_code == 200 and r2.json()["tickets"]["perm_ticket"] == "P9"
    assert "工单号：P9" in apply_txt.read_text(encoding="utf-8")


def test_view_merge_via_params(client, monkeypatch):
    prov = FakeProvider(
        m_table=[{"project_name": "ods_pt18nauto", "exploded_table_name": "pt18_src_tbl"}],
        tables={
            ("ods_pt18nauto", "pt18_src_tbl"): {
                "comment": "源表",
                "columns": [{"name": "id", "type": "bigint", "comment": "主键"}],
            }
        },
        task_relations=[
            {"node_project_name": "ods_pt18nauto", "node_name": "n1", "table_name": "pt18_src_tbl"}
        ],
    )
    provider_mod.set_provider(prov)
    resp = client.post(
        "/tasks?format=json",
        data={
            "task_type": "view_merge",
            "v_source_table_list": "src_tbl",
            "v_system_list": "pt18nauto",
        },
    )
    task_id = resp.json()["task_id"]
    detail = client.get(f"/tasks/{task_id}?format=json").json()
    assert detail["status"] == config.STATUS_READY, detail
    assert client.get(f"/tasks/{task_id}/download").status_code == 200
    page = client.get(f"/tasks/{task_id}")
    assert page.status_code == 200 and "合并视图" in page.text


def test_weekly_reextract_and_explore_via_form(client, monkeypatch):
    prov = FakeProvider(
        tables={
            ("ods_pt18nauto", "tbl_a"): {
                "comment": "",
                "columns": [{"name": "id", "type": "bigint"}],
            }
        }
    )
    provider_mod.set_provider(prov)
    resp = client.post(
        "/tasks?format=json",
        data={"task_type": "weekly_reextract", "table_list": "ods_pt18nauto.tbl_a s.src td_a"},
    )
    task_id = resp.json()["task_id"]
    detail = client.get(f"/tasks/{task_id}?format=json").json()
    assert detail["status"] == config.STATUS_READY, detail
    assert client.get(f"/tasks/{task_id}/download").status_code == 200

    resp2 = client.post(
        "/tasks?format=json",
        data={"task_type": "explore", "ver": "20261222", "explore_tables": "sys1#tbl1,sys2#tbl2"},
    )
    task_id2 = resp2.json()["task_id"]
    detail2 = client.get(f"/tasks/{task_id2}?format=json").json()
    assert detail2["status"] == config.STATUS_READY, detail2
    dl = client.get(f"/tasks/{task_id2}/deliverables").json()["deliverables"]
    assert len(dl) == 3


def test_tool_bad_input_shows_failure_and_params_can_be_fixed(client, monkeypatch):
    provider_mod.set_provider(FakeProvider())
    resp = client.post(
        "/tasks?format=json",
        data={"task_type": "weekly_reextract", "table_list": "bad_line_without_parts"},
    )
    task_id = resp.json()["task_id"]
    detail = client.get(f"/tasks/{task_id}?format=json").json()
    assert detail["status"] == config.STATUS_FAILED
    assert "格式" in detail["error"] or "没有有效行" in detail["error"]
    r = client.post(
        f"/tasks/{task_id}/params?format=json",
        data={"table_list": "ods_pt18nauto.tbl_a s.src td_a"},
    )
    assert r.status_code == 200
    detail2 = client.get(f"/tasks/{task_id}?format=json").json()
    assert detail2["status"] in (config.STATUS_READY, config.STATUS_FAILED)


def test_unknown_task_404(client):
    assert client.get("/tasks/nope?format=json").status_code == 404
    assert client.get("/tasks/nope/rows").status_code == 404
    assert client.delete("/tasks/nope").status_code == 404


def test_not_ready_downloads_friendly(client):
    storage.create_task("rawtask", "ingest", {"warnings": []})
    r = client.get("/tasks/rawtask/plan.xlsx", headers={"Accept": "text/html"}, follow_redirects=False)
    assert r.status_code == 303
    assert r.headers["location"].startswith("/tasks/rawtask?notice=")
    page = client.get(r.headers["location"])
    assert page.status_code == 200
    assert "方案设计尚未生成" in page.text
    assert client.get("/tasks/rawtask/plan.xlsx").status_code == 404
    r2 = client.get("/tasks/rawtask/tables.cfg", headers={"Accept": "text/html"}, follow_redirects=False)
    assert r2.status_code == 303
    r3 = client.get("/tasks/rawtask/download", headers={"Accept": "text/html"}, follow_redirects=False)
    assert r3.status_code == 303


def test_upload_multiple_requirement_files(client, tmp_path):
    prov = FakeProvider()
    provider_mod.set_provider(prov)
    data = _xlsx(tmp_path)
    resp = client.post(
        "/tasks?format=json",
        data={"task_type": "ingest"},
        files=[
            ("files", ("aaa111-261221-001_Fr一.xlsx", data, "application/octet-stream")),
            ("files", ("bbb222-261221-002_Fr二.xlsx", data, "application/octet-stream")),
            ("files", ("ccc333-261221-003_Fr三.xlsx", data, "application/octet-stream")),
        ],
    )
    task_id = resp.json()["task_id"]
    names = sorted(p.name for p in (storage.task_dir(task_id) / "input").iterdir() if p.is_file())
    assert names == [
        "aaa111-261221-001_Fr一.xlsx",
        "bbb222-261221-002_Fr二.xlsx",
        "ccc333-261221-003_Fr三.xlsx",
    ]
    rows = client.get(f"/tasks/{task_id}/rows").json()["rows"]
    assert {r["req_no"] for r in rows} == {
        "aaa111-261221-001",
        "bbb222-261221-002",
        "ccc333-261221-003",
    }


def test_upload_duplicate_filename_not_overwritten(client, tmp_path):
    prov = FakeProvider()
    provider_mod.set_provider(prov)
    data = _xlsx(tmp_path)
    resp = client.post(
        "/tasks?format=json",
        data={"task_type": "ingest"},
        files=[
            ("files", ("aaa111-261221-001_Fr一.xlsx", data, "application/octet-stream")),
            ("files", ("aaa111-261221-001_Fr一.xlsx", data, "application/octet-stream")),
        ],
    )
    task_id = resp.json()["task_id"]
    names = sorted(p.name for p in (storage.task_dir(task_id) / "input").iterdir() if p.is_file())
    assert names == ["aaa111-261221-001_Fr一.xlsx"]


def test_upload_tables_cfg_endpoint(client, tmp_path):
    prov = FakeProvider()
    provider_mod.set_provider(prov)
    task_id = _create_ingest(client, tmp_path, prov)
    assert client.get(f"/tasks/{task_id}/status").json()["status"] == config.STATUS_READY
    uploaded = (
        "testsys#mysql#testdb#testschema#t_order#上传表注释#id!name#i!#主键!名称#99###"
        "id#0#建表，日DI#需要建表；需要配置日DI#10.5#测试系统\n"
    ).encode("utf-8")
    resp2 = client.post(
        f"/tasks/{task_id}/tables_cfg?format=json",
        files={"file": ("tables.cfg", uploaded, "text/plain")},
    )
    assert resp2.status_code == 200
    assert client.get(f"/tasks/{task_id}/status").json()["status"] == config.STATUS_READY
    assert "上传表注释" in client.get(f"/tasks/{task_id}/tables.cfg").text


def test_delete_task(client, tmp_path):
    prov = FakeProvider()
    provider_mod.set_provider(prov)
    task_id = _create_ingest(client, tmp_path, prov)
    assert client.delete(f"/tasks/{task_id}").status_code == 200
    assert client.get(f"/tasks/{task_id}/status").status_code == 404
    assert not (config.DATA_DIR / task_id).exists()


def test_discard_row_changes(client, tmp_path):
    prov = FakeProvider()
    provider_mod.set_provider(prov)
    task_id = _create_ingest(client, tmp_path, prov)
    key = client.get(f"/tasks/{task_id}/rows").json()["rows"][0]["key"]
    client.patch(f"/tasks/{task_id}/rows", json={"updates": [{"key": key, "field": "cront", "value": "9"}]})
    client.post(f"/tasks/{task_id}/regenerate", json={})
    assert client.get(f"/tasks/{task_id}/tables.cfg").text.split("#")[13] == "9"

    r = client.post(f"/tasks/{task_id}/discard?format=json")
    assert r.status_code == 200
    st = client.get(f"/tasks/{task_id}/status").json()
    assert st["dirty"] is False
    assert st["counts"]["edited"] == 0
    assert client.get(f"/tasks/{task_id}/tables.cfg").text.split("#")[13] == "0"


def test_zip_summary_and_warnings_in_status(client, tmp_path):
    prov = FakeProvider()
    provider_mod.set_provider(prov)
    task_id = _create_ingest(client, tmp_path, prov)
    dl = client.get(f"/tasks/{task_id}/deliverables").json()["deliverables"]
    zip_item = next(d for d in dl if d["kind"] == "zip")
    zs = zip_item["zip_summary"]
    assert zs["files"] >= 2
    assert zs["nodes"] >= 1
    assert any(w["nodes"] == 1 for w in zs["workflows"])
    assert any("oneclickOdps" in w["name"] for w in zs["workflows"])

    st = client.get(f"/tasks/{task_id}/status").json()
    assert isinstance(st["warnings"], list)
