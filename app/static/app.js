/* DataWorks 批量入湖 —— 原生 JS（无框架、无外链） */
(function () {
  "use strict";
  const $ = (sel, root) => (root || document).querySelector(sel);
  const $$ = (sel, root) => Array.from((root || document).querySelectorAll(sel));
  const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  let toastTimer = null;
  function toast(msg, isError) {
    const el = $("#toast");
    if (!el) return;
    el.textContent = msg;
    el.classList.toggle("error", !!isError);
    el.classList.add("show");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => el.classList.remove("show"), 2400);
  }

  async function api(url, opts) {
    const res = await fetch(url, Object.assign({ headers: { Accept: "application/json" } }, opts || {}));
    let data = null;
    const text = await res.text();
    try { data = text ? JSON.parse(text) : null; } catch (e) { data = text; }
    if (!res.ok) {
      const detail = data && data.detail ? data.detail : (typeof data === "string" ? data : "请求失败");
      throw new Error(detail);
    }
    return data;
  }

  /* ================= 首页：文件队列 ================= */
  function initHome() {
    const form = $("#new-task-form");
    if (!form) return;
    const input = $("#files");
    const dropzone = $("#dropzone");
    const listEl = $("#file-list");
    const hint = $("#queue-hint");
    let queue = [];

    function renderQueue() {
      listEl.innerHTML = queue.map((f, i) =>
        `<span class="file-pill">${esc(f.name)}<button type="button" class="rm" data-i="${i}" title="移除">×</button></span>`
      ).join("");
      hint.textContent = queue.length ? `已选 ${queue.length} 个文件，点击「开始分析」提交` : "未选择文件";
    }
    function addFiles(files) {
      Array.from(files || []).forEach((f) => {
        if (!f || !f.name) return;
        if (queue.some((x) => x.name === f.name && x.size === f.size)) return;
        queue.push(f);
      });
      renderQueue();
    }
    listEl.addEventListener("click", (e) => {
      const btn = e.target.closest(".rm");
      if (!btn) return;
      queue.splice(Number(btn.dataset.i), 1);
      renderQueue();
    });
    input.addEventListener("change", () => { addFiles(input.files); input.value = ""; });
    ["dragenter", "dragover"].forEach((ev) => dropzone.addEventListener(ev, (e) => { e.preventDefault(); dropzone.classList.add("dragover"); }));
    ["dragleave", "drop"].forEach((ev) => dropzone.addEventListener(ev, (e) => { e.preventDefault(); dropzone.classList.remove("dragover"); }));
    dropzone.addEventListener("drop", (e) => { if (e.dataTransfer && e.dataTransfer.files) addFiles(e.dataTransfer.files); });

    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      if (!queue.length) { toast("请先选择或拖入需求文档（.xlsx / zip）", true); return; }
      const btn = $("#btn-start");
      btn.disabled = true;
      btn.innerHTML = '<span class="spinner"></span> 上传中…';
      try {
        const fd = new FormData();
        fd.append("task_type", "ingest");
        queue.forEach((f) => fd.append("files", f, f.name));
        const res = await fetch("/tasks?format=json", { method: "POST", body: fd, headers: { Accept: "application/json" } });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || "上传失败");
        window.location.href = "/tasks/" + data.task_id;
      } catch (err) {
        toast("上传失败：" + err.message, true);
        btn.disabled = false;
        btn.textContent = "开始分析";
      }
    });
  }

  /* ================= 任务列表：删除 ================= */
  function initTasksPage() {
    $$('[data-action="delete-task"]').forEach((btn) => {
      btn.addEventListener("click", async () => {
        if (!confirm("确认删除该任务及其全部产物？此操作不可恢复。")) return;
        try {
          await api("/tasks/" + btn.dataset.task, { method: "DELETE" });
          window.location.reload();
        } catch (err) { toast("删除失败：" + err.message, true); }
      });
    });
  }

  /* ================= 任务页 ================= */
  function initTaskPage() {
    const state = window.__TASK__ || {};
    const isIngest = !!window.__IS_INGEST__;
    const taskId = state.id;
    const PLAN_TOKENS = ["建表", "建视图", "日DI", "月DI", "增量DI", "全量DI", "小时DI", "重抽"];
    let status = state;
    let columns = [], rows = [], visibleRows = [];
    let sel = null; // {r1,c1,r2,c2} indexes into visibleRows / columns
    let filterState = "all";
    let searchText = "";
    let systemFilter = "";
    let pollTimer = null;
    let lastStatus = state.status;

    const phaseOrder = ["parse", "validate", "enrich", "provision", "plan", "assemble", "package"];

    function updateHeader(st) {
      const badge = $("#status-badge");
      badge.className = "badge st-" + st.status;
      badge.textContent = st.status_text;
      $("#status-sentence").textContent = st.status_sentence;
      const errorCard = $("#error-card");
      if (st.status === "failed") {
        errorCard.classList.remove("hidden");
        $("#error-text").textContent = st.error || "处理失败，请重试。";
      } else {
        errorCard.classList.add("hidden");
      }
      const fill = $("#progress-fill");
      if (fill) fill.style.width = Math.max(0, Math.min(100, st.percent || 0)) + "%";
      const steps = $$("#progress-steps .progress-step");
      const curIdx = phaseOrder.indexOf(st.phase);
      steps.forEach((el, i) => {
        el.className = "progress-step";
        if (st.status === "review" || st.status === "ready" || st.phase === "done") { el.classList.add("done"); return; }
        if (st.status === "failed") {
          if (i < (curIdx < 0 ? 0 : curIdx)) el.classList.add("done");
          else if (i === (curIdx < 0 ? 0 : curIdx)) el.classList.add("error");
          return;
        }
        if (i < curIdx) el.classList.add("done");
        else if (i === curIdx) el.classList.add("active");
      });
      const dl = $("#btn-download");
      if (dl) dl.disabled = !(st.status === "review" || st.status === "ready");
    }

    async function refreshStatus() {
      try {
        status = await api("/tasks/" + taskId + "/status");
        updateHeader(status);
      } catch (e) { /* ignore */ }
      return status;
    }

    function startPolling() {
      if (pollTimer) clearTimeout(pollTimer);
      pollTimer = setTimeout(poll, 1200);
    }
    async function poll() {
      pollTimer = null;
      const st = await refreshStatus();
      if (st.status === "processing") { startPolling(); return; }
      if (isIngest) {
        await loadRows();
        await loadDeliverables();
        updateOverview();
      } else {
        await loadDeliverables();
      }
      if (lastStatus === "processing") {
        toast(st.status === "failed" ? "处理失败：" + (st.error || "") : "已生成");
      }
      lastStatus = st.status;
    }

    async function regenerate(payload) {
      try {
        await api("/tasks/" + taskId + "/regenerate", {
          method: "POST",
          headers: { "Content-Type": "application/json", Accept: "application/json" },
          body: JSON.stringify(payload || {}),
        });
        $("#dirty-bar").classList.add("hidden");
        status = Object.assign({}, status, { dirty: false, status: "processing", status_text: "处理中", status_sentence: "正在重新生成…", percent: 0, phase: "validate" });
        updateHeader(status);
        startPolling();
        toast("已开始重新生成…");
      } catch (e) { toast("重新生成失败：" + e.message, true); }
    }

    /* ---------- 概览 ---------- */
    function computeSummary() {
      const systems = new Set();
      let buildTables = 0, buildViews = 0, diCount = 0, capacity = 0;
      rows.forEach((r) => {
        if (r.state === "skipped") return;
        if (r.system_abbr_name) systems.add(r.system_abbr_name);
        const p = r.plan || "";
        if (p.includes("建表")) { buildTables += 1; capacity += Number(r.estimated_capacity_gb || 0); }
        if (p.includes("建视图")) buildViews += 1;
        if (/日DI|月DI|增量DI|全量DI|小时DI/.test(p)) diCount += 1;
      });
      const counts = status.counts || { ok: 0, assumed: 0, skipped: 0, edited: 0, review_count: 0 };
      return {
        systems: systems.size,
        tables: rows.length,
        buildTables, buildViews, diCount,
        capacity,
        assumed: counts.assumed || 0,
        skipped: counts.skipped || 0,
        edited: counts.edited || 0,
        ok: counts.ok || 0,
        review: (counts.assumed || 0) + (counts.skipped || 0),
      };
    }

    function updateOverview() {
      if (!isIngest) return;
      const s = computeSummary();
      const cards = [
        ["系统数", s.systems, ""],
        ["需求表数", s.tables, ""],
        ["新建表", s.buildTables, ""],
        ["新建视图", s.buildViews, ""],
        ["DI 节点", s.diCount, ""],
        ["预估总容量(GB)", s.capacity ? s.capacity.toFixed(1) : "0", ""],
        ["系统推定", s.assumed, s.assumed ? "warn" : ""],
        ["未生成", s.skipped, s.skipped ? "err" : ""],
      ];
      $("#stat-grid").innerHTML = cards.map(([k, v, cls]) =>
        `<div class="stat ${cls}"><div class="k">${esc(k)}</div><div class="v">${esc(v)}</div></div>`
      ).join("");

      const next = $("#next-step");
      next.className = "next-step";
      next.innerHTML = "";
      const mkBtn = (text, fn) => { const b = document.createElement("button"); b.className = "btn btn-sm"; b.textContent = text; b.addEventListener("click", fn); return b; };
      if (status.status === "failed") {
        next.innerHTML = `<span>处理失败：${esc(status.error || "")}</span>`;
        next.appendChild(mkBtn("重试", () => retryTask()));
      } else if (status.status === "processing") {
        next.innerHTML = `<span><span class="spinner"></span> 正在处理：${esc(status.phase_label || "处理中")}…</span>`;
      } else if (s.skipped > 0) {
        next.innerHTML = `<span>有 ${s.skipped} 行未生成，先处理它们；其余 ${s.ok + s.assumed + s.edited} 行已进入交付包。</span>`;
        next.appendChild(mkBtn("去处理", () => { switchTab("rows"); setFilter("skipped"); }));
      } else if (s.assumed > 0) {
        next.innerHTML = `<span>已生成全部产物；有 ${s.assumed} 项为系统推定，建议快速复核。</span>`;
        next.appendChild(mkBtn("查看推定项", () => { switchTab("rows"); setFilter("assumed"); }));
      } else {
        next.className = "next-step ready";
        next.innerHTML = `<span>可直接下载交付包；工单号提单后回来登记即可。</span>`;
        next.appendChild(mkBtn("下载交付包", () => { window.location.href = "/tasks/" + taskId + "/download"; }));
      }

      const rc = $("#tab-review-count");
      if (s.review > 0) { rc.textContent = s.review; rc.classList.remove("hidden"); } else { rc.classList.add("hidden"); }

      // 警告（如未配置 ODPS 凭据）
      const warnBox = $("#overview-warnings");
      if (warnBox) {
        const warns = status.warnings || [];
        const odpsWarn = warns.find((w) => /ODPS|凭据/.test(w));
        warnBox.innerHTML = odpsWarn ? `<div class="notice-bar">${esc(odpsWarn)}</div>` : "";
      }

      // 入湖配置来源
      const cfgSourceEl = $("#cfg-source");
      if (cfgSourceEl) {
        const labels = { direct: "MaxCompute 只读直查", cache: "系统聚合（快照）", upload: "上传的 tables.cfg" };
        cfgSourceEl.textContent = labels[status.cfg_source] || (status.cfg_source || "自动生成");
      }

      updateDiscardButton();

      // 工单信息（不覆盖正在输入的内容）
      const tk = status.tickets || {};
      const setVal = (sel, val) => { const el = $(sel); if (el && document.activeElement !== el) el.value = val || ""; };
      setVal("#perm-ticket", tk.perm_ticket);
      setVal("#net-ticket", tk.net_ticket);
      setVal("#proj-ticket", tk.proj_ticket);

      // 开通事项
      const items = status.provision_items || [];
      const card = $("#provision-card");
      if (items.length) {
        card.classList.remove("hidden");
        const labels = { ready: "已具备", needed: "需申请", pending: "待确认" };
        $("#provision-list").innerHTML = items.map((it) => {
          const checked = it.status === "needed" ? "checked" : "";
          const cls = it.status === "ready" ? "st-ok" : (it.status === "needed" ? "st-needed" : "st-pending");
          return `<div class="prov-item">
            <div style="min-width:0">
              <div><strong>${esc(it.system_abbr)}</strong> · ${esc(it.label)} <span class="badge ${cls}">${labels[it.status] || it.status}</span></div>
              <div class="muted small">${esc(it.reason || "")}</div>
            </div>
            <label class="toggle"><input type="checkbox" data-prov-key="${esc(it.key)}" ${checked}> 需要申请</label>
          </div>`;
        }).join("");
        $$("#provision-list input[data-prov-key]").forEach((cb) => {
          cb.addEventListener("change", async () => {
            try {
              await api("/tasks/" + taskId + "/provision-items", {
                method: "PATCH",
                headers: { "Content-Type": "application/json", Accept: "application/json" },
                body: JSON.stringify({ items: [{ key: cb.dataset.provKey, needed: cb.checked }] }),
              });
              toast("已保存开通项，正在重新生成…");
              status.status = "processing";
              updateHeader(status);
              startPolling();
            } catch (e) { toast("保存失败：" + e.message, true); cb.checked = !cb.checked; }
          });
        });
      } else {
        card.classList.add("hidden");
      }
    }

    function updateDiscardButton() {
      const btn = $("#btn-discard");
      if (!btn) return;
      const edited = (status.counts || {}).edited || rows.filter((r) => r.state === "edited").length;
      btn.classList.toggle("hidden", !(status.dirty || edited > 0));
    }

    /* ---------- 总表 ---------- */
    const stateLabels = { ok: "自动完成", assumed: "系统推定", skipped: "未生成", edited: "已修改" };

    function cellText(col, row) {
      const v = row[col.key];
      if (col.type === "bool") return v ? "是" : "否";
      if (col.type === "state") return stateLabels[v] || v || "";
      if (col.type === "select") {
        const opt = (col.options || []).find((o) => String(o.value) === String(v));
        if (opt) return opt.label;
      }
      if (typeof v === "number") return String(v);
      return v == null ? "" : String(v);
    }

    function renderSheet() {
      const table = $("#sheet");
      const total = rows.length;
      const counts = { all: total, assumed: 0, skipped: 0, edited: 0, ok: 0 };
      rows.forEach((r) => { if (counts[r.state] != null) counts[r.state] += 1; });
      counts.attention = counts.assumed + counts.skipped;
      $("#n-all").textContent = counts.all;
      $("#n-attention").textContent = counts.attention;
      $("#n-assumed").textContent = counts.assumed;
      $("#n-skipped").textContent = counts.skipped;
      $("#n-edited").textContent = counts.edited;
      $("#n-ok").textContent = counts.ok;

      const systems = Array.from(new Set(rows.map((r) => r.system_abbr_name).filter(Boolean))).sort();
      const selSys = $("#row-system");
      const curSys = selSys.value;
      selSys.innerHTML = '<option value="">全部系统</option>' + systems.map((s) => `<option value="${esc(s)}">${esc(s)}</option>`).join("");
      selSys.value = curSys || "";

      const q = searchText.trim().toLowerCase();
      visibleRows = rows.filter((r) => {
        if (filterState === "attention") { if (!(r.state === "assumed" || r.state === "skipped")) return false; }
        else if (filterState !== "all" && r.state !== filterState) return false;
        if (systemFilter && (r.system_abbr_name || "") !== systemFilter) return false;
        if (q) {
          const hay = [r.req_no, r.system_abbr_name, r.source_database_name, r.source_table_name, r.plan, r.state_reason].join(" ").toLowerCase();
          if (!hay.includes(q)) return false;
        }
        return true;
      });

      const cols = columns;
      let html = "<colgroup>";
      html += '<col style="width:44px"><col style="width:42px">';
      cols.forEach((c) => { html += `<col style="width:${c.width || 120}px">`; });
      html += "</colgroup><thead><tr>";
      html += '<th class="row-head">#</th><th class="row-actions"></th>';
      cols.forEach((c, ci) => {
        html += `<th data-ci="${ci}" title="${esc(c.help || c.label)}"><span class="th-label">${esc(c.label)}</span><span class="col-resizer" data-ci="${ci}"></span></th>`;
      });
      html += "</tr></thead><tbody>";
      if (!visibleRows.length) {
        html += `<tr><td colspan="${cols.length + 2}"><div class="empty">${rows.length ? "没有符合筛选条件的行" : "暂无需求行"}</div></td></tr>`;
      }
      visibleRows.forEach((r, ri) => {
        html += `<tr data-key="${esc(r.key)}" data-ri="${ri}" class="state-${esc(r.state)}">`;
        html += `<td class="row-head" data-ri="${ri}">${ri + 1}</td>`;
        html += `<td class="row-actions"><button class="btn btn-ghost btn-xs" data-row-menu="${ri}" title="更多操作">⋯</button></td>`;
        cols.forEach((c, ci) => {
          const editable = c.editable ? "1" : "0";
          const cls = c.editable ? "editable" : "readonly";
          let content = "";
          if (c.type === "state") {
            content = `<span class="badge st-${esc(r.state)}">${esc(stateLabels[r.state] || r.state)}</span>`;
          } else if (c.type === "plan" && r.plan) {
            content = `<span class="plan-tokens">${r.plan.split("，").map((t) => `<span class="plan-token">${esc(t)}</span>`).join("")}</span>`;
          } else {
            content = esc(cellText(c, r));
          }
          const title = c.key === "state_reason" ? esc(r.state_reason || "") : esc(cellText(c, r));
          html += `<td class="${cls}" data-ri="${ri}" data-ci="${ci}" data-col="${esc(c.key)}" data-editable="${editable}" title="${title}"><span class="cell-inner">${content}</span></td>`;
        });
        html += "</tr>";
      });
      html += "</tbody>";
      table.innerHTML = html;
      sel = null;
      hideFillHandle();
      bindSheetEvents();
      updateDiscardButton();
    }

    function colByCi(ci) { return columns[ci]; }
    function selectedRange() {
      if (!sel) return null;
      return { r1: Math.min(sel.r1, sel.r2), r2: Math.max(sel.r1, sel.r2), c1: Math.min(sel.c1, sel.c2), c2: Math.max(sel.c1, sel.c2) };
    }
    function paintSelection() {
      $$("#sheet td.sel").forEach((td) => td.classList.remove("sel"));
      const rng = selectedRange();
      if (!rng) { hideFillHandle(); return; }
      $$("#sheet tbody tr").forEach((tr, ri) => {
        if (ri < rng.r1 || ri > rng.r2) return;
        $$("td[data-ci]", tr).forEach((td) => {
          const ci = Number(td.dataset.ci);
          if (ci >= rng.c1 && ci <= rng.c2) td.classList.add("sel");
        });
      });
      positionFillHandle(rng);
    }
    function positionFillHandle(rng) {
      const handle = $("#fill-handle");
      const cell = $(`#sheet tbody tr[data-ri="${rng.r2}"] td[data-ci="${rng.c2}"]`);
      if (!cell) { handle.classList.add("hidden"); return; }
      const wrap = $("#sheet-wrap");
      const cr = cell.getBoundingClientRect();
      const wr = wrap.getBoundingClientRect();
      handle.style.left = (cr.right - wr.left + wrap.scrollLeft - 5) + "px";
      handle.style.top = (cr.bottom - wr.top + wrap.scrollTop - 5) + "px";
      handle.classList.remove("hidden");
    }
    function hideFillHandle() { $("#fill-handle").classList.add("hidden"); }

    function bindSheetEvents() {
      const table = $("#sheet");
      let dragging = false;
      table.querySelectorAll("td[data-ri][data-ci]").forEach((td) => {
        td.addEventListener("mousedown", (e) => {
          if (e.button !== 0) return;
          if (e.target.closest(".cell-editor")) return;
          const ri = Number(td.dataset.ri), ci = Number(td.dataset.ci);
          dragging = true;
          if (e.shiftKey && sel) sel.r2 = ri, sel.c2 = ci;
          else sel = { r1: ri, c1: ci, r2: ri, c2: ci };
          paintSelection();
          e.preventDefault();
        });
        td.addEventListener("mouseenter", () => {
          if (!dragging || !sel) return;
          sel.r2 = Number(td.dataset.ri);
          sel.c2 = Number(td.dataset.ci);
          paintSelection();
        });
        td.addEventListener("dblclick", () => startEdit(td));
      });
      document.addEventListener("mouseup", () => { dragging = false; }, { once: false });

      table.querySelectorAll("th[data-ci]").forEach((th) => {
        th.addEventListener("mousedown", (e) => {
          if (e.target.closest(".col-resizer")) return;
          const ci = Number(th.dataset.ci);
          if (e.shiftKey && sel) sel.c2 = ci;
          else sel = { r1: 0, c1: ci, r2: Math.max(visibleRows.length - 1, 0), c2: ci };
          paintSelection();
        });
      });
      table.querySelectorAll("td.row-head").forEach((td) => {
        td.addEventListener("mousedown", (e) => {
          const ri = Number(td.dataset.ri);
          if (e.shiftKey && sel) sel.r2 = ri;
          else sel = { r1: ri, c1: 0, r2: ri, c2: columns.length - 1 };
          paintSelection();
        });
      });
      table.querySelectorAll(".col-resizer").forEach((rs) => {
        rs.addEventListener("mousedown", (e) => {
          e.preventDefault(); e.stopPropagation();
          const ci = Number(rs.dataset.ci);
          const colgroupCols = table.querySelectorAll("colgroup col");
          const colEl = colgroupCols[ci + 2];
          const def = colByCi(ci);
          const startX = e.clientX;
          const startW = def.width || 120;
          const move = (ev) => {
            const w = Math.max(60, startW + ev.clientX - startX);
            def.width = w;
            if (colEl) colEl.style.width = w + "px";
          };
          const up = () => { document.removeEventListener("mousemove", move); document.removeEventListener("mouseup", up); };
          document.addEventListener("mousemove", move);
          document.addEventListener("mouseup", up);
        });
      });
      table.querySelectorAll("[data-row-menu]").forEach((btn) => {
        btn.addEventListener("click", (e) => { e.stopPropagation(); openRowMenu(btn, Number(btn.dataset.rowMenu)); });
      });
      // 键盘
      $("#sheet-wrap").onkeydown = null;
    }

    /* 单元格编辑 */
    function startEdit(td) {
      if (td.dataset.editable !== "1") return;
      const ri = Number(td.dataset.ri), ci = Number(td.dataset.ci);
      const row = visibleRows[ri];
      const col = colByCi(ci);
      if (!row || !col) return;
      if (col.type === "plan") { openPlanPop(td, row); return; }
      if (td.querySelector(".cell-editor")) return;
      const original = row[col.key] == null ? "" : row[col.key];
      let editor;
      if (col.type === "select") {
        editor = document.createElement("select");
        (col.options || []).forEach((opt) => {
          const o = document.createElement("option");
          o.value = opt.value;
          o.textContent = opt.label;
          editor.appendChild(o);
        });
        editor.value = String(original);
      } else {
        editor = document.createElement("input");
        editor.type = col.type === "number" ? "number" : "text";
        editor.value = String(original);
      }
      editor.className = "cell-editor";
      const inner = td.querySelector(".cell-inner") || td;
      inner.innerHTML = "";
      inner.appendChild(editor);
      editor.focus();
      if (editor.select) editor.select();
      let done = false;
      const finish = async (commit) => {
        if (done) return; done = true;
        if (!commit) { renderSheet(); return; }
        const value = editor.value;
        if (String(value) === String(original)) { renderSheet(); return; }
        try {
          await patchField(row.key, col.key, value);
          await loadRows();
        } catch (e) {
          toast(e.message, true);
          renderSheet();
        }
      };
      editor.addEventListener("keydown", (ev) => {
        if (ev.key === "Enter") { ev.preventDefault(); finish(true); }
        else if (ev.key === "Escape") { ev.preventDefault(); finish(false); }
      });
      editor.addEventListener("blur", () => finish(true));
    }

    function openPlanPop(td, row) {
      closePlanPop();
      const pop = document.createElement("div");
      pop.className = "plan-pop";
      pop.id = "plan-pop";
      const cur = new Set(String(row.plan || "").split("，").filter(Boolean));
      pop.innerHTML = PLAN_TOKENS.map((t) =>
        `<label><input type="checkbox" value="${t}" ${cur.has(t) ? "checked" : ""}> ${t}</label>`
      ).join("") + `<div class="actions"><button class="btn btn-ghost btn-xs" data-act="cancel">取消</button><button class="btn btn-xs" data-act="ok">确定</button></div>`;
      document.body.appendChild(pop);
      const r = td.getBoundingClientRect();
      pop.style.left = Math.min(r.left, window.innerWidth - 200) + "px";
      pop.style.top = Math.min(r.bottom + 4, window.innerHeight - 240) + "px";
      pop.addEventListener("click", async (e) => {
        e.stopPropagation();
        const act = e.target.closest("[data-act]");
        if (!act) return;
        if (act.dataset.act === "cancel") { closePlanPop(); return; }
        const tokens = $$("input[type=checkbox]:checked", pop).map((i) => i.value);
        closePlanPop();
        if (!tokens.length) { toast("初步方案至少选择一项", true); return; }
        const ordered = PLAN_TOKENS.filter((t) => tokens.includes(t));
        const value = ordered.join("，");
        if (value === row.plan) return;
        try {
          await patchField(row.key, "plan", value);
          await loadRows();
        } catch (err) { toast(err.message, true); }
      });
      setTimeout(() => document.addEventListener("mousedown", closePlanPopOnce), 0);
    }
    function closePlanPopOnce(e) { if (!e.target.closest("#plan-pop")) closePlanPop(); }
    function closePlanPop() {
      const p = $("#plan-pop");
      if (p) p.remove();
      document.removeEventListener("mousedown", closePlanPopOnce);
    }

    async function patchField(key, field, value) {
      const res = await api("/tasks/" + taskId + "/rows", {
        method: "PATCH",
        headers: { "Content-Type": "application/json", Accept: "application/json" },
        body: JSON.stringify({ updates: [{ key, field, value }] }),
      });
      status.dirty = true;
      $("#dirty-bar").classList.remove("hidden");
      updateDiscardButton();
      return res;
    }
    async function patchSkip(key, skip) {
      await api("/tasks/" + taskId + "/rows", {
        method: "PATCH",
        headers: { "Content-Type": "application/json", Accept: "application/json" },
        body: JSON.stringify(skip ? { skip: [key] } : { unskip: [key] }),
      });
      $("#dirty-bar").classList.remove("hidden");
    }

    /* 向下填充 */
    async function fillDown() {
      const rng = selectedRange();
      if (!rng) { toast("请先框选要填充的区域（含首行）", true); return; }
      if (rng.r2 <= rng.r1) { toast("请向下框选至少两行，或拖拽填充柄", true); return; }
      const updates = [];
      for (let ci = rng.c1; ci <= rng.c2; ci++) {
        const col = colByCi(ci);
        if (!col.editable) continue;
        const srcRow = visibleRows[rng.r1];
        const value = srcRow[col.key];
        for (let ri = rng.r1 + 1; ri <= rng.r2; ri++) {
          const row = visibleRows[ri];
          updates.push({ key: row.key, field: col.key, value: (value == null ? "" : value) });
        }
      }
      if (!updates.length) { toast("所选区域没有可编辑列", true); return; }
      try {
        await api("/tasks/" + taskId + "/rows", {
          method: "PATCH",
          headers: { "Content-Type": "application/json", Accept: "application/json" },
          body: JSON.stringify({ updates }),
        });
        $("#dirty-bar").classList.remove("hidden");
        await loadRows();
        toast("已填充 " + updates.length + " 个单元格");
      } catch (e) { toast(e.message, true); }
    }

    function initFillHandle() {
      const handle = $("#fill-handle");
      let active = false;
      handle.addEventListener("pointerdown", (e) => {
        e.preventDefault(); e.stopPropagation();
        active = true;
        handle.setPointerCapture && handle.setPointerCapture(e.pointerId);
      });
      document.addEventListener("pointermove", (e) => {
        if (!active || !sel) return;
        const el = document.elementFromPoint(e.clientX, e.clientY);
        const td = el && el.closest ? el.closest("#sheet tbody td[data-ci]") : null;
        if (!td) return;
        sel.r2 = Number(td.dataset.ri);
        sel.c2 = Math.max(sel.c1, Math.min(sel.c2, Number(td.dataset.ci)));
        paintSelection();
      });
      document.addEventListener("pointerup", async () => {
        if (!active) return;
        active = false;
        const rng = selectedRange();
        if (!rng || rng.r2 <= rng.r1) return;
        const updates = [];
        for (let ci = rng.c1; ci <= rng.c2; ci++) {
          const col = colByCi(ci);
          if (!col.editable) continue;
          const value = visibleRows[rng.r1][col.key];
          for (let ri = rng.r1 + 1; ri <= rng.r2; ri++) {
            updates.push({ key: visibleRows[ri].key, field: col.key, value: value == null ? "" : value });
          }
        }
        if (!updates.length) return;
        try {
          await api("/tasks/" + taskId + "/rows", {
            method: "PATCH",
            headers: { "Content-Type": "application/json", Accept: "application/json" },
            body: JSON.stringify({ updates }),
          });
          $("#dirty-bar").classList.remove("hidden");
          await loadRows();
          toast("已填充");
        } catch (e) { toast(e.message, true); }
      });
    }

    /* 行菜单 / 抽屉 */
    function openRowMenu(btn, ri) {
      $$(".row-menu").forEach((m) => m.remove());
      const row = visibleRows[ri];
      if (!row) return;
      const menu = document.createElement("div");
      menu.className = "row-menu";
      const isManualSkip = row.state === "skipped" && (row.state_reason || "").includes("手动跳过");
      menu.innerHTML = `<button data-act="detail">查看详情</button>
        <button data-act="${isManualSkip ? "unskip" : "skip"}">${isManualSkip ? "恢复此行" : "跳过此行"}</button>`;
      document.body.appendChild(menu);
      const r = btn.getBoundingClientRect();
      menu.style.left = Math.min(r.left, window.innerWidth - 160) + "px";
      menu.style.top = (r.bottom + 4) + "px";
      menu.addEventListener("click", async (e) => {
        const act = e.target.closest("[data-act]");
        if (!act) return;
        menu.remove();
        if (act.dataset.act === "detail") openDrawer(row);
        else if (act.dataset.act === "skip") { try { await patchSkip(row.key, true); await loadRows(); toast("已跳过该行（记得应用并重新生成）"); } catch (err) { toast(err.message, true); } }
        else if (act.dataset.act === "unskip") { try { await patchSkip(row.key, false); await loadRows(); toast("已恢复该行（记得应用并重新生成）"); } catch (err) { toast(err.message, true); } }
      });
      setTimeout(() => document.addEventListener("mousedown", function once(ev) { if (!ev.target.closest(".row-menu")) { menu.remove(); document.removeEventListener("mousedown", once); } }), 0);
    }

    async function openDrawer(row) {
      $("#drawer-mask").classList.remove("hidden");
      $("#drawer").classList.remove("hidden");
      $("#drawer-title").textContent = "行详情 · " + (row.source_table_name || row.req_no || "");
      const body = $("#drawer-body");
      const kv = (k, v) => `<div class="k">${esc(k)}</div><div class="v">${esc(v == null || v === "" ? "—" : v)}</div>`;
      body.innerHTML = `
        <div class="drawer-section"><h4>状态</h4><div><span class="badge st-${esc(row.state)}">${esc(stateLabels[row.state] || row.state)}</span> <span class="muted small">${esc(row.state_reason || "")}</span></div></div>
        <div class="drawer-section"><h4>来源</h4><div class="kv">
          ${kv("需求号", row.req_no)}${kv("来源文件", row.source_file)}${kv("Excel 行号", row.source_row_no)}${kv("系统中文名", row.system_name)}${kv("系统英文简称", row.system_abbr_name)}
        </div></div>
        <div class="drawer-section"><h4>湖内元数据快照</h4><div class="kv">
          ${kv("湖内项目", row.lake_project_name)}${kv("湖内表名(预估)", row.lake_table_name_estimated)}${kv("湖内视图名", row.lake_view_name)}${kv("任务节点", row.lake_task_name)}${kv("当前最大分区", row.lake_latest_partition_name)}${kv("源数据量", row.source_row_num)}${kv("湖内数据量", row.lake_row_num)}${kv("平均物理GB", row.average_physical_gb)}${kv("是否已入湖", row.in_lake ? "是" : "否")}${kv("是否有视图", row.has_view ? "是" : "否")}
        </div></div>
        <div class="drawer-section"><h4>自动判定依据</h4>
          ${row.assumptions && row.assumptions.length ? `<ul class="assumption-list">${row.assumptions.map((a) => `<li>${esc(a)}</li>`).join("")}</ul>` : '<div class="muted small">无（全部为自动完成，无推定）</div>'}
        </div>
        <div class="drawer-section"><h4>生成预览</h4><div id="drawer-preview" class="muted small">加载中…</div></div>
      `;
      try {
        const data = await api("/tasks/" + taskId + "/row-preview?key=" + encodeURIComponent(row.key));
        const p = data.preview || {};
        const parts = [];
        if (p.create_sql) parts.push(`<div class="small muted">建表语句</div><pre class="code-block">${esc(p.create_sql)}</pre>`);
        if (p.view_sql) parts.push(`<div class="small muted" style="margin-top:8px">视图语句</div><pre class="code-block">${esc(p.view_sql)}</pre>`);
        if (p.node_name || p.cron) parts.push(`<div class="kv" style="margin-top:8px">${kv("DI 节点", p.node_name)}${kv("定时(小时)", p.cron)}</div>`);
        $("#drawer-preview").innerHTML = parts.length ? parts.join("") : '<span class="muted small">该行尚未生成配置（可能未生成或被跳过）</span>';
      } catch (e) {
        $("#drawer-preview").innerHTML = `<span class="muted small">${esc(e.message)}</span>`;
      }
    }
    function closeDrawer() {
      $("#drawer-mask").classList.add("hidden");
      $("#drawer").classList.add("hidden");
    }

    /* 数据加载 */
    async function loadRows() {
      try {
        const data = await api("/tasks/" + taskId + "/rows");
        columns = data.columns || [];
        rows = data.rows || [];
        renderSheet();
        updateOverview();
      } catch (e) { /* ignore on first load */ }
    }

    let deliverCache = [];
    async function loadDeliverables() {
      try {
        const data = await api("/tasks/" + taskId + "/deliverables");
        deliverCache = data.deliverables || [];
        renderDeliverables(data.groups || []);
      } catch (e) { /* ignore */ }
    }
    function zipSummaryText(it) {
      const z = it.zip_summary;
      if (!z || !z.workflows || !z.workflows.length) return "";
      const names = z.workflows.map((w) => `${w.name}（${w.nodes} 节点）`).join("、");
      return ` · ${z.workflows.length} 个工作流 / ${z.nodes} 个节点：${names}`;
    }
    function sizeText(n) {
      if (n == null) return "";
      if (n < 1024) return n + " B";
      if (n < 1024 * 1024) return (n / 1024).toFixed(1) + " KB";
      return (n / 1024 / 1024).toFixed(1) + " MB";
    }
    function renderDeliverables(groups) {
      const wrap = $("#deliver-groups");
      if (!groups.length) {
        wrap.innerHTML = '<div class="empty">暂无可查看的交付物。若任务仍在处理中，稍后会自动刷新。</div>';
        return;
      }
      wrap.innerHTML = groups.map((g) => `
        <div class="deliver-group">
          <h3>${esc(g.group)}</h3>
          ${g.items.map((it, idx) => `
            <div class="deliver-item" data-path="${esc(it.path)}">
              <div class="deliver-row">
                <div style="min-width:0">
                  <div class="deliver-name">${esc(it.title)}</div>
                  <div class="deliver-meta">${esc(it.desc || "")}${it.size != null ? " · " + sizeText(it.size) : ""}${zipSummaryText(it)}</div>
                </div>
                <div class="deliver-actions">
                  ${it.previewable ? `<button class="btn btn-ghost btn-sm" data-preview="${esc(it.path)}">预览</button>` : ""}
                  ${it.previewable ? `<button class="btn btn-ghost btn-sm" data-copy="${esc(it.path)}">复制</button>` : ""}
                  <a class="btn btn-ghost btn-sm" href="${esc(it.url)}">下载</a>
                </div>
              </div>
              <div class="deliver-preview hidden"></div>
            </div>`).join("")}
        </div>`).join("");
      $$("[data-preview]", wrap).forEach((btn) => btn.addEventListener("click", () => togglePreview(btn.closest(".deliver-item"))));
      $$("[data-copy]", wrap).forEach((btn) => btn.addEventListener("click", async () => {
        try {
          const text = await fetch("/tasks/" + taskId + "/preview?path=" + encodeURIComponent(btn.dataset.copy)).then((r) => r.text());
          await copyText(text);
          toast("已复制");
        } catch (e) { toast("复制失败：" + e.message, true); }
      }));
    }
    async function copyText(text) {
      if (navigator.clipboard && navigator.clipboard.writeText) { await navigator.clipboard.writeText(text); return; }
      const ta = document.createElement("textarea");
      ta.value = text; document.body.appendChild(ta); ta.select();
      document.execCommand("copy"); ta.remove();
    }
    async function togglePreview(item) {
      const box = $(".deliver-preview", item);
      if (!box.classList.contains("hidden")) { box.classList.add("hidden"); box.innerHTML = ""; return; }
      const path = item.dataset.path;
      box.classList.remove("hidden");
      box.innerHTML = '<div class="muted small">加载中…</div>';
      try {
        const text = await fetch("/tasks/" + taskId + "/preview?path=" + encodeURIComponent(path)).then((r) => {
          if (!r.ok) throw new Error("预览失败");
          return r.text();
        });
        box.innerHTML = `<pre class="code-block">${esc(text)}</pre>`;
      } catch (e) { box.innerHTML = `<div class="muted small">${esc(e.message)}</div>`; }
    }

    /* Tab / filter */
    function switchTab(name) {
      $$(".tab").forEach((t) => t.classList.toggle("active", t.dataset.tab === name));
      ["overview", "rows", "deliver"].forEach((k) => {
        const el = $("#tab-" + k);
        if (el) el.classList.toggle("hidden", k !== name);
      });
      location.hash = name;
    }
    function setFilter(f) {
      filterState = f;
      $$(".chip[data-filter]").forEach((c) => c.classList.toggle("active", c.dataset.filter === f));
      renderSheet();
    }

    /* 动作绑定 */
    function retryTask() {
      api("/tasks/" + taskId + "/retry", { method: "POST" }).then(() => {
        toast("已提交重试");
        status = Object.assign({}, status, { status: "processing" });
        updateHeader(status);
        startPolling();
      }).catch((e) => toast("重试失败：" + e.message, true));
    }

    function bindActions() {
      $$(".tab").forEach((t) => t.addEventListener("click", () => switchTab(t.dataset.tab)));
      const initialTab = (location.hash || "").replace("#", "");
      if (initialTab && $("#tab-" + initialTab)) switchTab(initialTab);
      window.addEventListener("hashchange", () => {
        const h = (location.hash || "").replace("#", "");
        if (h && $("#tab-" + h)) switchTab(h);
      });

      const dlBtn = $("#btn-download");
      if (dlBtn) dlBtn.addEventListener("click", () => { if (status.status === "processing") { toast("仍在处理中，请稍候"); return; } window.location.href = "/tasks/" + taskId + "/download"; });
      const dlBtn2 = $("#btn-download-2"); if (dlBtn2) dlBtn2.addEventListener("click", () => { window.location.href = "/tasks/" + taskId + "/download"; });
      const retryBtn = $("#btn-retry"); if (retryBtn) retryBtn.addEventListener("click", retryTask);
      const retryInline = $("#btn-retry-inline"); if (retryInline) retryInline.addEventListener("click", retryTask);
      const delBtn = $("#btn-delete");
      if (delBtn) delBtn.addEventListener("click", async () => {
        if (!confirm("确认删除该任务及其全部产物？")) return;
        try { await api("/tasks/" + taskId, { method: "DELETE" }); window.location.href = "/tasks"; }
        catch (e) { toast("删除失败：" + e.message, true); }
      });
      const refreshMeta = $("#btn-refresh-meta");
      if (refreshMeta) refreshMeta.addEventListener("click", () => {
        if (!confirm("刷新元数据将忽略缓存重新查询湖内元数据，继续？")) return;
        regenerate({ refresh_metadata: true });
      });

      if (isIngest) {
        $$(".chip[data-filter]").forEach((c) => c.addEventListener("click", () => setFilter(c.dataset.filter)));
        const search = $("#row-search");
        search.addEventListener("input", () => { searchText = search.value; renderSheet(); });
        const sysSel = $("#row-system");
        sysSel.addEventListener("change", () => { systemFilter = sysSel.value; renderSheet(); });
        const fillBtn = $("#btn-fill-down"); if (fillBtn) fillBtn.addEventListener("click", fillDown);
        const regen1 = $("#btn-regenerate"); if (regen1) regen1.addEventListener("click", () => regenerate({}));
        const regen2 = $("#btn-regenerate-2"); if (regen2) regen2.addEventListener("click", () => regenerate({}));
        const discardBtn = $("#btn-discard");
        if (discardBtn) discardBtn.addEventListener("click", async () => {
          if (!confirm("放弃总表上的全部人工修改（字段与跳过）并重新生成？工单号与开通项不受影响。")) return;
          try {
            await api("/tasks/" + taskId + "/discard", { method: "POST" });
            status = Object.assign({}, status, { status: "processing", status_text: "处理中", status_sentence: "正在重新生成…", dirty: false });
            updateHeader(status);
            startPolling();
            toast("已放弃修改，正在重新生成…");
          } catch (e) { toast("操作失败：" + e.message, true); }
        });
        const cfgFile = $("#cfg-file");
        if (cfgFile) cfgFile.addEventListener("change", () => {
          const f = cfgFile.files && cfgFile.files[0];
          const label = $("#cfg-file-name");
          if (label) label.textContent = f ? f.name : "未选择文件";
        });
        const saveTickets = $("#btn-save-tickets");
        if (saveTickets) saveTickets.addEventListener("click", async () => {
          try {
            await api("/tasks/" + taskId + "/tickets", {
              method: "POST",
              headers: { "Content-Type": "application/json", Accept: "application/json" },
              body: JSON.stringify({
                perm_ticket: $("#perm-ticket").value.trim(),
                net_ticket: $("#net-ticket").value.trim(),
                proj_ticket: $("#proj-ticket").value.trim(),
              }),
            });
            toast("已更新工单号文案");
            await refreshStatus();
            await loadDeliverables();
          } catch (e) { toast("保存失败：" + e.message, true); }
        });
        document.addEventListener("keydown", (e) => {
          if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "d") {
            if (!$("#tab-rows").classList.contains("hidden")) { e.preventDefault(); fillDown(); }
          } else if (e.key === "Enter" && sel && $("#tab-rows").classList.contains("hidden") === false) {
            if (document.activeElement && /INPUT|SELECT|TEXTAREA/.test(document.activeElement.tagName)) return;
            const rng = selectedRange();
            if (rng && rng.r1 === rng.r2 && rng.c1 === rng.c2) {
              const td = $(`#sheet tbody tr[data-ri="${rng.r1}"] td[data-ci="${rng.c1}"]`);
              if (td) { e.preventDefault(); startEdit(td); }
            }
          } else if (e.key === "Escape") {
            closePlanPop(); closeDrawer();
          }
        });
        $("#drawer-close").addEventListener("click", closeDrawer);
        $("#drawer-mask").addEventListener("click", closeDrawer);
        initFillHandle();
      }
    }

    /* 启动 */
    updateHeader(status);
    bindActions();
    if (isIngest) {
      loadRows();
      loadDeliverables();
      updateOverview();
      if (status.status === "processing") startPolling();
    } else {
      loadDeliverables();
      if (status.status === "processing") startPolling();
    }
    document.addEventListener("mousedown", () => { /* close stray menus */ }, true);
    window.addEventListener("click", (e) => {
      if (!e.target.closest(".row-menu") && !e.target.closest("[data-row-menu]")) $$(".row-menu").forEach((m) => m.remove());
    });
  }

  document.addEventListener("DOMContentLoaded", () => {
    const page = window.__PAGE__;
    if (page === "home") initHome();
    else if (page === "tasks") initTasksPage();
    else if (page === "task") initTaskPage();
  });
})();
