from __future__ import annotations

import json
import time
import zipfile
from datetime import datetime
from pathlib import Path

from app import config, pipeline, storage
from app.metadata import provider as provider_mod
from app.metadata.cache import MetadataCache
from app.services import rowview
from app.services import package as package_service
from app.services import tables_cfg as tcfg
from app.tests.fakes import FakeProvider, make_req_xlsx, sample_row


def _setup_task(task_id: str, task_type: str = "ingest", params: dict | None = None) -> Path:
    storage.create_task(task_id, task_type, params or {"warnings": []})
    return storage.task_dir(task_id) / "input"


def _requirement_path(task_id: str, name: str = "cp20itgms-261204-001_Fr需求.xlsx", rows=None) -> Path:
    inp = _setup_task(task_id)
    return make_req_xlsx(inp / name, rows or [sample_row()])


def _deliver(task_id: str) -> Path:
    return storage.task_dir(task_id) / "out" / "deliver"


def _provider(**kwargs) -> FakeProvider:
    return FakeProvider(**kwargs)


def test_ingest_auto_end_to_end_zero_click(isolated_data):
    _requirement_path("t1")
    pipeline.run_ingest("t1", provider=_provider())
    task = storage.get_task("t1")
    assert task.status == config.STATUS_READY, task.errors
    assert task.params["counts"]["ok"] == 1
    assert task.params["phase"] == "done"

    deliver = _deliver("t1")
    names = {p.relative_to(deliver).as_posix() for p in deliver.rglob("*") if p.is_file()}
    assert "00_操作指引.md" in names
    assert "manifest.json" in names
    assert any(n.startswith("02_建表与视图/建表与视图_") for n in names)
    assert any(n.startswith("03_DataWorks包/ods_testsys__") for n in names)
    assert any(n.startswith("04_工单文案/工单话术_") for n in names)
    assert any(n.endswith(".docx") for n in names)
    # 数据源/项目空间均已具备 → 不生成 01_开通申请
    assert not any(n.startswith("01_开通申请/") for n in names)
    guide = (deliver / "00_操作指引.md").read_text(encoding="utf-8")
    assert "本次无需申请开通" in guide

    # 交付包 zip 合法且 POSIX 路径
    from app.services import deliverables

    bundle = deliverables.build_bundle_zip(task)
    assert bundle and bundle.exists()
    with zipfile.ZipFile(bundle) as zf:
        znames = zf.namelist()
        assert "00_操作指引.md" in znames
        assert all("\\" not in n for n in znames)


def test_missing_metadata_goes_review_with_skipped_list_and_env_apply(isolated_data):
    inp = _setup_task("t2")
    make_req_xlsx(inp / "cp20itgms-261204-001_Fr需求.xlsx", [sample_row()])
    pipeline.run_ingest("t2", provider=_provider(metadata=[], projects={"ods_other"}))
    task = storage.get_task("t2")
    assert task.status == config.STATUS_REVIEW
    counts = task.params["counts"]
    assert counts["skipped"] == 1
    rows = rowview.build_rows("t2")
    assert rows[0]["state"] == config.ROW_SKIPPED
    assert "未匹配到湖内元数据" in rows[0]["state_reason"]

    prov = {i["key"]: i["status"] for i in task.params["provision_items"]}
    assert prov["testsys||project"] == "needed"
    assert prov["testsys|testdb|datasource"] == "pending"

    deliver = _deliver("t2")
    names = {p.relative_to(deliver).as_posix() for p in deliver.rglob("*") if p.is_file()}
    assert "05_待处理清单.md" in names
    apply_names = [n for n in names if n.startswith("01_开通申请/")]
    assert apply_names and all("环境需求申请单" in n for n in apply_names)
    assert not any("只读账号" in n or "数据源清单" in n for n in apply_names)
    # 未登记工单号时不得出现「待回填」
    for n in apply_names:
        if n.endswith(".txt"):
            text = (deliver / n).read_text(encoding="utf-8")
            assert "待回填" not in text and "工单号" not in text


def test_edit_requirement_and_plan_field_regenerate(isolated_data):
    _requirement_path("t3")
    prov = _provider()
    pipeline.run_ingest("t3", provider=prov)
    assert storage.get_task("t3").status == config.STATUS_READY
    key = rowview.build_rows("t3")[0]["key"]

    # 方案字段修改：从 plan 起重算（不查 ODPS）
    res = pipeline.save_row_patches("t3", updates=[{"key": key, "field": "cront", "value": "7"}])
    assert res["earliest_phase"] == "plan"
    pipeline.regenerate_task("t3", provider=prov)
    task = storage.get_task("t3")
    assert task.status == config.STATUS_READY
    cfg = (storage.task_dir("t3") / "tables_cfg" / "tables.cfg").read_text(encoding="utf-8")
    assert cfg.split("#")[13] == "7"
    row = rowview.build_rows("t3")[0]
    assert row["state"] == config.ROW_EDITED

    # 需求字段改为测试环境 → 行变为未生成（review）
    res2 = pipeline.save_row_patches("t3", updates=[{"key": key, "field": "environment", "value": 2}])
    assert res2["earliest_phase"] == "validate"
    pipeline.regenerate_task("t3", provider=prov)
    task = storage.get_task("t3")
    assert task.status == config.STATUS_REVIEW
    assert task.params["counts"]["skipped"] == 1
    row2 = rowview.build_rows("t3")[0]
    assert row2["state"] == config.ROW_SKIPPED and "环境" in row2["state_reason"]

    # 改回生产 → 重新 ready
    pipeline.save_row_patches("t3", updates=[{"key": key, "field": "environment", "value": 1}])
    pipeline.regenerate_task("t3", provider=prov)
    task = storage.get_task("t3")
    assert task.params["counts"]["skipped"] == 0
    assert task.params["counts"]["edited"] == 1


def test_refresh_metadata_recomputes(isolated_data):
    inp = _setup_task("t4")
    make_req_xlsx(inp / "cp20itgms-261204-001_Fr需求.xlsx", [sample_row()])
    pipeline.run_ingest("t4", provider=_provider(metadata=[]))
    assert storage.get_task("t4").status == config.STATUS_REVIEW
    pipeline.regenerate_task("t4", refresh_metadata=True, provider=_provider())
    task = storage.get_task("t4")
    assert task.status == config.STATUS_READY
    assert task.params["counts"]["skipped"] == 0


def test_provision_items_override_and_ticket_post_hoc_keeps_zip(isolated_data):
    inp = _setup_task("t5")
    make_req_xlsx(inp / "cp20itgms-261204-001_Fr需求.xlsx", [sample_row()])
    prov = _provider()
    pipeline.run_ingest("t5", provider=prov)
    assert storage.get_task("t5").status == config.STATUS_READY
    key = rowview.build_rows("t5")[0]["key"]

    # 用户勾选「需要申请只读账号」→ 生成账号申请单
    pipeline.save_provision_items("t5", [{"key": "testsys|testdb|account", "needed": True}])
    pipeline.regenerate_task("t5", start_phase="provision", provider=prov)
    assert (storage.task_dir("t5") / "apply" / "创建只读账号(MySQL)--cp20itgms-261204-001.txt").exists()
    zips = list((_deliver("t5") / "03_DataWorks包").glob("*.zip"))
    zip_before = zips[0].read_bytes()

    # 提单后登记工单号：只追加文本，不重打 DataWorks zip
    pipeline.save_tickets("t5", perm_ticket="P100")
    txt = (storage.task_dir("t5") / "apply" / "创建只读账号(MySQL)--cp20itgms-261204-001.txt").read_text(
        encoding="utf-8"
    )
    assert "工单号：P100" in txt
    assert zips[0].read_bytes() == zip_before
    _ = key


def test_tables_cfg_upload_override(isolated_data):
    _requirement_path("t6")
    prov = _provider()
    pipeline.run_ingest("t6", provider=prov)
    assert storage.get_task("t6").status == config.STATUS_READY

    uploaded = (
        "testsys#mysql#testdb#testschema#t_order#人工覆盖表注释#id!name#i!#主键!名称#99###"
        "id#0#建表，日DI#需要建表；需要配置日DI#10.5#测试系统\n"
    )
    upload_path = storage.task_dir("t6") / "tables_cfg" / "uploaded_tables.cfg"
    upload_path.write_text(uploaded, encoding="utf-8")
    pipeline.regenerate_task("t6", start_phase="assemble", provider=prov)
    task = storage.get_task("t6")
    assert task.status == config.STATUS_READY, task.errors
    assert task.params.get("cfg_source") == "upload"
    cfg = (storage.task_dir("t6") / "tables_cfg" / "tables.cfg").read_text(encoding="utf-8")
    assert "人工覆盖表注释" in cfg
    sql_files = list(_deliver("t6").rglob("建表与视图_*.sql"))
    assert sql_files and "人工覆盖表注释" in sql_files[0].read_text(encoding="utf-8")


def test_doc_hash_reuse_and_deterministic_package(isolated_data):
    _requirement_path("t7")
    prov = _provider()
    pipeline.run_ingest("t7", provider=prov)
    task7 = storage.get_task("t7")
    assert task7.status == config.STATUS_READY
    assert storage.load_doc_cache(task7.doc_hash, "parse") is not None

    inp8 = _setup_task("t8")
    src = storage.task_dir("t7") / "input" / "cp20itgms-261204-001_Fr需求.xlsx"
    (inp8 / src.name).write_bytes(src.read_bytes())
    pipeline.run_ingest("t8", provider=prov)
    assert storage.get_task("t8").doc_hash == task7.doc_hash

    cfg_rows = tcfg.parse_tables_cfg(storage.task_dir("t7") / "tables_cfg" / "tables.cfg")
    run_time = datetime(2026, 12, 22, 9, 0, 0)
    package_service.package(cfg_rows, isolated_data / "d1", run_time, "sha")
    package_service.package(cfg_rows, isolated_data / "d2", run_time, "sha")
    z1 = next((isolated_data / "d1").rglob("03_DataWorks包/ods_*.zip")).read_bytes()
    z2 = next((isolated_data / "d2").rglob("03_DataWorks包/ods_*.zip")).read_bytes()
    assert z1 == z2


def test_submit_task_runs_in_background(isolated_data, monkeypatch):
    _requirement_path("t9")
    prov = _provider()
    monkeypatch.setattr(provider_mod, "get_provider", lambda: prov)
    pipeline.submit_task("t9", "ingest")
    deadline = time.time() + 10
    task = storage.get_task("t9")
    while time.time() < deadline:
        task = storage.get_task("t9")
        if task.status in (config.STATUS_READY, config.STATUS_REVIEW, config.STATUS_FAILED):
            break
        time.sleep(0.05)
    assert task.status in (config.STATUS_READY, config.STATUS_REVIEW), task.errors


def test_metadata_cache_isolated(isolated_data):
    cache = MetadataCache()
    cache.set("mysql|db|s|t", {"foo": "bar"}, "2026-12-22T10:00:00")
    reloaded = MetadataCache()
    assert reloaded.get("mysql|db|s|t")["record"] == {"foo": "bar"}
    assert reloaded.get("mysql|db|s|t")["queried_at"] == "2026-12-22T10:00:00"


def test_error_manifest_counts_and_guide(isolated_data):
    _requirement_path("t10")
    pipeline.run_ingest("t10", provider=_provider())
    manifest = json.loads((_deliver("t10") / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["counts"]["ok"] == 1
    assert manifest["counts"]["skipped"] == 0
    assert manifest["cfg_source"] == "direct"
    assert any(f["path"] == "00_操作指引.md" for f in manifest["files"])
