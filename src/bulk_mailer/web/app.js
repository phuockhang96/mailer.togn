/* mailer.togn — Frontend controller talking to pywebview Python API */
(() => {
  "use strict";

  const state = {
    presets: [],
    accounts: [],
    excelColumns: [],
    recipients: [],
    template: { subject: "", body: "", is_html: false },
    placeholderConfig: { allow_empty_fallback: false },
    sendConfig: { mode: "round_robin", selected_account_id: "", delay_min_seconds: 2, delay_max_seconds: 5 },
    welcomeVinaTemplate: null,
    sampleHtmlTemplate: null,
    editingAccountId: null,
    editingRecId: null,
    selectedRecIds: new Set(),
    recFilter: "all",
    recSearch: "",
    previewIndex: 0,
    previewTimer: null,
    pollTimer: null,
    autoBounceTimer: null,
    wasSending: false,
    wasCheckingBounces: false,
  };

  const $ = (id) => document.getElementById(id);
  const api = () => window.pywebview && window.pywebview.api;

  function escapeHtml(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function showToast(message, type = "info") {
    const container = $("toastContainer");
    const el = document.createElement("div");
    el.className = `toast ${type}`;
    el.textContent = message;
    container.appendChild(el);
    setTimeout(() => {
      el.style.opacity = "0";
      setTimeout(() => el.remove(), 220);
    }, 3600);
  }

  function confirmDialog(title, message, okLabel = "Đồng ý") {
    return new Promise((resolve) => {
      $("confirmTitle").textContent = title;
      $("confirmMessage").textContent = message;
      $("btnConfirmYes").textContent = okLabel;
      const modal = $("confirmModal");
      modal.classList.add("open");

      const cleanup = (answer) => {
        modal.classList.remove("open");
        $("btnConfirmYes").onclick = null;
        $("btnConfirmNo").onclick = null;
        resolve(answer);
      };
      $("btnConfirmYes").onclick = () => cleanup(true);
      $("btnConfirmNo").onclick = () => cleanup(false);
    });
  }

  // ------------------------------------------------------------------
  // Navigation & Theme
  // ------------------------------------------------------------------
  function initNavigation() {
    document.querySelectorAll(".nav-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const tab = btn.dataset.tab;
        document.querySelectorAll(".nav-btn").forEach((b) => b.classList.toggle("active", b === btn));
        document.querySelectorAll(".view-section").forEach((s) => s.classList.toggle("active", s.id === `tab-${tab}`));
        if (tab === "composer") {
          renderColumnChips();
          refreshPreview();
        } else if (tab === "send") {
          renderSendAccountDropdown();
        } else if (tab === "recipients") {
          renderRecipientsTable();
        }
      });
    });

    const savedTheme = localStorage.getItem("mailer_togn_theme") || "light";
    applyTheme(savedTheme);
    document.querySelectorAll("[data-theme-set]").forEach((btn) => {
      btn.addEventListener("click", () => applyTheme(btn.dataset.themeSet));
    });
  }

  function applyTheme(theme) {
    document.documentElement.setAttribute("data-theme", theme);
    localStorage.setItem("mailer_togn_theme", theme);
    document.querySelectorAll("[data-theme-set]").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.themeSet === theme);
    });
  }

  function updateGlobalCounts() {
    const enabled = state.accounts.filter((a) => a.enabled);
    const capacity = enabled.reduce((acc, a) => acc + (Number(a.max_per_run) || 0), 0);

    $("navAccBadge").textContent = String(enabled.length);
    $("navRecBadge").textContent = String(state.recipients.length);
    $("sideEnabledAcc").textContent = String(enabled.length);
    $("sideRecCount").textContent = String(state.recipients.length);

    $("kpiTotalAcc").textContent = String(state.accounts.length);
    $("kpiEnabledAcc").textContent = String(enabled.length);
    $("kpiCapacity").textContent = String(capacity);
    $("accListCountBadge").textContent = `${state.accounts.length} tài khoản`;
  }

  // ------------------------------------------------------------------
  // TAB 1: ACCOUNTS
  // ------------------------------------------------------------------
  function getSelectedSecurity() {
    const active = document.querySelector("#accSecuritySeg .seg-btn.active");
    return active ? active.dataset.val : "SSL";
  }

  function setSelectedSecurity(val) {
    document.querySelectorAll("#accSecuritySeg .seg-btn").forEach((b) => {
      b.classList.toggle("active", b.dataset.val === val);
    });
  }

  function initAccountsUI() {
    document.querySelectorAll("#accSecuritySeg .seg-btn").forEach((btn) => {
      btn.addEventListener("click", () => setSelectedSecurity(btn.dataset.val));
    });

    $("accPreset").addEventListener("change", () => {
      const preset = state.presets.find((p) => p.name === $("accPreset").value);
      if (preset) applyPreset(preset);
    });

    $("btnTogglePw").addEventListener("click", () => {
      const inp = $("accPassword");
      inp.type = inp.type === "password" ? "text" : "password";
    });

    $("btnResetAccForm").addEventListener("click", resetAccountForm);
    $("btnSaveAcc").addEventListener("click", handleSaveAccount);
    $("btnTestAcc").addEventListener("click", handleTestFormAccount);
  }

  function applyPreset(preset) {
    $("accPresetNote").textContent = preset.note || "";
    $("accHost").value = preset.smtp_host || "";
    $("accPort").value = String(preset.smtp_port || 465);
    setSelectedSecurity(preset.security || "SSL");
  }

  function resetAccountForm() {
    state.editingAccountId = null;
    $("accFormTitle").textContent = "Thêm tài khoản mới";
    $("accEmail").value = "";
    $("accDisplayName").value = "";
    $("accPassword").value = "";
    $("accPassword").placeholder = "16 ký tự từ Google/Microsoft Account";
    $("accUsername").value = "";
    $("accMaxRun").value = "100";
    $("accEnabled").checked = true;
    hideBanner("accTestBanner");
    if (state.presets.length) {
      $("accPreset").value = state.presets[0].name;
      applyPreset(state.presets[0]);
    }
  }

  function collectAccountPayload() {
    return {
      id: state.editingAccountId || "",
      email: $("accEmail").value.trim(),
      display_name: $("accDisplayName").value.trim(),
      password: $("accPassword").value,
      smtp_host: $("accHost").value.trim(),
      smtp_port: $("accPort").value.trim(),
      security: getSelectedSecurity(),
      username: $("accUsername").value.trim(),
      max_per_run: $("accMaxRun").value.trim(),
      enabled: $("accEnabled").checked,
    };
  }

  function showBanner(id, text, type) {
    const el = $(id);
    el.className = `status-banner show ${type}`;
    el.textContent = text;
  }

  function hideBanner(id) {
    const el = $(id);
    el.className = "status-banner";
    el.textContent = "";
  }

  async function handleSaveAccount() {
    const res = await api().save_account(collectAccountPayload());
    if (!res.ok) {
      showBanner("accTestBanner", res.error || "Thông tin chưa hợp lệ.", "danger");
      return;
    }
    state.accounts = res.accounts;
    resetAccountForm();
    renderAccountsList();
    updateGlobalCounts();
    renderSendAccountDropdown();
    showToast("Đã lưu tài khoản an toàn.", "success");
  }

  async function handleTestFormAccount() {
    const btn = $("btnTestAcc");
    btn.disabled = true;
    showBanner("accTestBanner", "Đang kiểm tra kết nối SMTP...", "info");
    try {
      const res = await api().test_account_connection(collectAccountPayload());
      showBanner("accTestBanner", res.message, res.ok ? "success" : "danger");
    } finally {
      btn.disabled = false;
    }
  }

  async function testSavedAccount(acc) {
    showBanner("accTestBanner", `Đang kiểm tra ${acc.email}...`, "info");
    const res = await api().test_account_connection(acc);
    showBanner("accTestBanner", res.message, res.ok ? "success" : "danger");
    showToast(res.ok ? `Kết nối ${acc.email} thành công!` : res.message, res.ok ? "success" : "danger");
  }

  function editAccount(acc) {
    state.editingAccountId = acc.id;
    $("accFormTitle").textContent = `Chỉnh sửa: ${acc.email}`;
    $("accEmail").value = acc.email;
    $("accDisplayName").value = acc.display_name || "";
    $("accPassword").value = "";
    $("accPassword").placeholder = "Để trống để giữ nguyên mật khẩu đã lưu";
    $("accHost").value = acc.smtp_host;
    $("accPort").value = String(acc.smtp_port);
    setSelectedSecurity(acc.security);
    $("accUsername").value = acc.username || "";
    $("accMaxRun").value = String(acc.max_per_run);
    $("accEnabled").checked = Boolean(acc.enabled);
    hideBanner("accTestBanner");
  }

  async function deleteAccount(acc) {
    const ok = await confirmDialog("Xóa tài khoản gửi", `Bạn có chắc muốn xóa tài khoản ${acc.email}?`, "Xóa");
    if (!ok) return;
    const res = await api().delete_account(acc.id);
    if (res.ok) {
      state.accounts = res.accounts;
      if (state.editingAccountId === acc.id) resetAccountForm();
      renderAccountsList();
      updateGlobalCounts();
      renderSendAccountDropdown();
      showToast(res.warning || `Đã xóa ${acc.email}.`, res.warning ? "info" : "success");
    }
  }

  function renderAccountsList() {
    const container = $("accountList");
    if (!state.accounts.length) {
      container.innerHTML = `
        <div class="empty-state">
          <svg width="34" height="34" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" aria-hidden="true"><rect width="20" height="16" x="2" y="4" rx="2"/><path d="m22 7-8.97 5.7a1.94 1.94 0 0 1-2.06 0L2 7"/></svg>
          <div>Chưa có tài khoản gửi nào.<br>Thêm Gmail hoặc Outlook ở khung bên trái để bắt đầu.</div>
        </div>`;
      return;
    }

    container.innerHTML = "";
    state.accounts.forEach((acc) => {
      const card = document.createElement("div");
      card.className = "glass-subcard account-card";
      const pwBadge = acc.has_password
        ? `<span class="badge success">Đã lưu Vault</span>`
        : `<span class="badge danger">Thiếu mật khẩu</span>`;

      card.innerHTML = `
        <div style="min-width:0">
          <div class="account-title">
            <span>${escapeHtml(acc.email)}</span>
            ${acc.display_name ? `<span class="badge neutral">${escapeHtml(acc.display_name)}</span>` : ""}
            ${pwBadge}
          </div>
          <div class="account-meta">${escapeHtml(acc.smtp_host)}:${acc.smtp_port} (${escapeHtml(acc.security)}) • Tối đa ${acc.max_per_run} mail/đợt</div>
        </div>
        <div class="btn-row" style="flex-shrink:0">
          <label class="switch" title="Bật/tắt tài khoản">
            <input type="checkbox" ${acc.enabled ? "checked" : ""}>
            <span class="slider"></span>
          </label>
          <button class="btn btn-secondary btn-sm" data-act="test" type="button">Test</button>
          <button class="btn btn-secondary btn-sm" data-act="edit" type="button">Sửa</button>
          <button class="icon-btn danger" data-act="del" type="button" aria-label="Xóa tài khoản">
            <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polyline points="3 6 5 6 21 6"/><path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/></svg>
          </button>
        </div>`;

      card.querySelector('input[type="checkbox"]').addEventListener("change", async (e) => {
        const res = await api().toggle_account(acc.id, e.target.checked);
        if (res.ok) {
          state.accounts = res.accounts;
          updateGlobalCounts();
          renderSendAccountDropdown();
        }
      });
      card.querySelector('[data-act="test"]').addEventListener("click", () => testSavedAccount(acc));
      card.querySelector('[data-act="edit"]').addEventListener("click", () => editAccount(acc));
      card.querySelector('[data-act="del"]').addEventListener("click", () => deleteAccount(acc));
      container.appendChild(card);
    });
  }

  // ------------------------------------------------------------------
  // TAB 2: RECIPIENTS / EXCEL
  // ------------------------------------------------------------------
  function initRecipientsUI() {
    $("btnImportExcel").addEventListener("click", handleImportExcel);
    $("btnExportSample").addEventListener("click", handleExportSample);
    $("btnAddRecModal").addEventListener("click", () => openRecModal(null));
    $("btnCloseRecModal").addEventListener("click", closeRecModal);
    $("btnCancelRecModal").addEventListener("click", closeRecModal);
    $("btnSaveRecModal").addEventListener("click", handleSaveRecModal);
    $("btnDeleteSelectedRecs").addEventListener("click", handleDeleteSelectedRecs);
    $("btnClearRecs").addEventListener("click", handleClearRecs);

    $("recSearchInput").addEventListener("input", (e) => {
      state.recSearch = e.target.value.trim().toLowerCase();
      renderRecipientsTable();
    });

    document.querySelectorAll("#recFilterSeg .seg-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.recFilter = btn.dataset.filter;
        document.querySelectorAll("#recFilterSeg .seg-btn").forEach((b) => b.classList.toggle("active", b === btn));
        renderRecipientsTable();
      });
    });
  }

  async function handleImportExcel() {
    let replaceExisting = true;
    if (state.recipients.length > 0) {
      replaceExisting = await confirmDialog(
        "Nạp danh sách Excel mới",
        `Hiện đang có ${state.recipients.length} dòng. Bạn muốn thay thế toàn bộ danh sách cũ?`,
        "Thay thế danh sách cũ"
      );
    }
    const res = await api().pick_and_import_excel(replaceExisting);
    if (res.cancelled) return;
    if (!res.ok) {
      showToast(res.error || "Không thể nạp file Excel.", "danger");
      return;
    }
    state.excelColumns = res.excelColumns;
    state.recipients = res.recipients;
    state.selectedRecIds.clear();
    state.previewIndex = 0;
    renderRecipientsTable();
    renderColumnChips();
    updateGlobalCounts();
    showToast(`Đã nạp thành công ${res.importedCount} dòng Excel!`, "success");
  }

  async function handleExportSample() {
    const res = await api().export_sample_excel();
    if (res.cancelled) return;
    if (res.ok) showToast(`Đã lưu file mẫu tại ${res.path}`, "success");
    else showToast(res.error || "Lỗi lưu file mẫu.", "danger");
  }

  function openRecModal(rec) {
    state.editingRecId = rec ? rec.id : null;
    $("recModalTitle").textContent = rec ? "Chỉnh sửa thông tin người nhận" : "Thêm người nhận thủ công";
    hideBanner("recModalError");

    const cols = state.excelColumns.length ? state.excelColumns : ["Họ và tên", "Số CMND/CCCD", "Ngày tháng năm sinh", "Tên công ty", "Email cty"];
    const fieldsEl = $("recModalFields");
    fieldsEl.innerHTML = "";

    cols.forEach((col, idx) => {
      const div = document.createElement("div");
      div.className = idx === cols.length - 1 && cols.length % 2 === 1 ? "field full" : "field";
      const val = rec ? (rec.columns[col] ?? (col === "Email cty" ? rec.email : "")) : "";
      div.innerHTML = `
        <label for="recField_${idx}">${escapeHtml(col)}</label>
        <input class="input" id="recField_${idx}" data-col="${escapeHtml(col)}" value="${escapeHtml(val)}">`;
      fieldsEl.appendChild(div);
    });

    // Guarantee explicit Email input if Excel didn't have "Email cty"
    const hasEmailCol = cols.some((c) => c.toLowerCase().includes("mail"));
    if (!hasEmailCol) {
      const div = document.createElement("div");
      div.className = "field full";
      div.innerHTML = `
        <label for="recFieldEmail">Email nhận *</label>
        <input class="input" id="recFieldEmail" data-col="__email__" value="${escapeHtml(rec ? rec.email : "")}">`;
      fieldsEl.appendChild(div);
    }

    $("recModal").classList.add("open");
  }

  function closeRecModal() {
    $("recModal").classList.remove("open");
    state.editingRecId = null;
  }

  async function handleSaveRecModal() {
    const colsObj = {};
    let email = "";
    let fullName = "";
    let contractNumber = "";

    document.querySelectorAll("#recModalFields input").forEach((inp) => {
      const col = inp.dataset.col;
      const val = inp.value.trim();
      if (col === "__email__") {
        email = val;
      } else {
        colsObj[col] = val;
        const low = col.toLowerCase();
        if (!email && low.includes("mail")) email = val;
        if (!fullName && (low.includes("tên") && !low.includes("công ty"))) fullName = val;
        if (!contractNumber && (low.includes("cccd") || low.includes("cmnd") || low.includes("hợp đồng"))) contractNumber = val;
      }
    });

    const res = await api().upsert_recipient({
      id: state.editingRecId || "",
      email,
      full_name: fullName,
      contract_number: contractNumber,
      columns: colsObj,
    });
    if (!res.ok) {
      showBanner("recModalError", res.error || "Thông tin chưa hợp lệ.", "danger");
      return;
    }
    state.recipients = res.recipients;
    state.excelColumns = res.excelColumns;
    closeRecModal();
    renderRecipientsTable();
    updateGlobalCounts();
    showToast("Đã lưu thông tin người nhận.", "success");
  }

  async function handleDeleteSelectedRecs() {
    if (!state.selectedRecIds.size) return;
    const ok = await confirmDialog("Xóa dòng đã chọn", `Xóa ${state.selectedRecIds.size} dòng khỏi danh sách?`, "Xóa");
    if (!ok) return;
    const res = await api().delete_recipients(Array.from(state.selectedRecIds));
    if (res.ok) {
      state.recipients = res.recipients;
      state.selectedRecIds.clear();
      renderRecipientsTable();
      updateGlobalCounts();
      showToast("Đã xóa các dòng đã chọn.", "success");
    }
  }

  async function handleClearRecs() {
    if (!state.recipients.length) return;
    const ok = await confirmDialog("Xóa toàn bộ danh sách", "Bạn muốn xóa sạch toàn bộ dữ liệu Excel đang nạp?", "Xóa tất cả");
    if (!ok) return;
    const res = await api().clear_recipients();
    if (res.ok) {
      state.recipients = [];
      state.excelColumns = res.excelColumns;
      state.selectedRecIds.clear();
      renderRecipientsTable();
      renderColumnChips();
      updateGlobalCounts();
      showToast("Đã xóa toàn bộ danh sách.", "info");
    }
  }

  function renderRecipientsTable() {
    const validCount = state.recipients.filter((r) => r.valid).length;
    const invalidCount = state.recipients.length - validCount;
    $("fltAll").textContent = String(state.recipients.length);
    $("fltValid").textContent = String(validCount);
    $("fltInvalid").textContent = String(invalidCount);
    $("btnDeleteSelectedRecs").disabled = state.selectedRecIds.size === 0;

    const cols = state.excelColumns.length ? state.excelColumns : ["Họ và tên", "Số CMND/CCCD", "Ngày tháng năm sinh", "Tên công ty", "Email cty"];
    $("recTableHead").innerHTML = `
      <tr>
        <th style="width:36px"><input type="checkbox" id="chkAllRecs" aria-label="Chọn tất cả"></th>
        <th style="width:42px">#</th>
        ${cols.map((c) => `<th>${escapeHtml(c)}</th>`).join("")}
        <th>Trạng thái</th>
        <th style="width:76px">Thao tác</th>
      </tr>`;

    const filtered = state.recipients.filter((rec) => {
      if (state.recFilter === "valid" && !rec.valid) return false;
      if (state.recFilter === "invalid" && rec.valid) return false;
      if (state.recSearch) {
        const hay = `${rec.email} ${rec.full_name} ${rec.contract_number} ${Object.values(rec.columns || {}).join(" ")}`.toLowerCase();
        if (!hay.includes(state.recSearch)) return false;
      }
      return true;
    });

    const tbody = $("recTableBody");
    if (!filtered.length) {
      tbody.innerHTML = `
        <tr><td colspan="${cols.length + 4}">
          <div class="empty-state">
            <svg width="34" height="34" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" aria-hidden="true"><path d="M14.5 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7.5L14.5 2z"/><polyline points="14 2 14 8 20 8"/></svg>
            <div>${state.recipients.length ? "Không tìm thấy dòng nào khớp bộ lọc." : "Chưa có dữ liệu. Bấm “Nạp file Excel / CSV” ở góc trên bên phải."}</div>
          </div>
        </td></tr>`;
      return;
    }

    tbody.innerHTML = "";
    filtered.forEach((rec, idx) => {
      const tr = document.createElement("tr");
      const badge = rec.valid
        ? `<span class="badge success">Sẵn sàng</span>`
        : `<span class="badge danger" title="${escapeHtml(rec.issue)}">${escapeHtml(rec.issue)}</span>`;
      const cells = cols.map((c) => {
        const val = rec.columns[c] ?? "";
        const isMono = /cccd|cmnd|mail|ngày|hợp đồng/i.test(c);
        return `<td class="${isMono ? "mono" : ""}">${escapeHtml(val)}</td>`;
      }).join("");

      tr.innerHTML = `
        <td><input type="checkbox" class="rec-chk" ${state.selectedRecIds.has(rec.id) ? "checked" : ""}></td>
        <td class="mono">${idx + 1}</td>
        ${cells}
        <td>${badge}</td>
        <td>
          <button class="btn btn-secondary btn-sm" data-edit="1" type="button">Sửa</button>
        </td>`;

      tr.querySelector(".rec-chk").addEventListener("change", (e) => {
        if (e.target.checked) state.selectedRecIds.add(rec.id);
        else state.selectedRecIds.delete(rec.id);
        $("btnDeleteSelectedRecs").disabled = state.selectedRecIds.size === 0;
      });
      tr.querySelector('[data-edit="1"]').addEventListener("click", () => openRecModal(rec));
      tbody.appendChild(tr);
    });

    const chkAll = $("chkAllRecs");
    if (chkAll) {
      chkAll.checked = filtered.length > 0 && filtered.every((r) => state.selectedRecIds.has(r.id));
      chkAll.addEventListener("change", (e) => {
        filtered.forEach((r) => {
          if (e.target.checked) state.selectedRecIds.add(r.id);
          else state.selectedRecIds.delete(r.id);
        });
        renderRecipientsTable();
      });
    }
  }

  // ------------------------------------------------------------------
  // TAB 3: COMPOSER & LIVE PREVIEW
  // ------------------------------------------------------------------
  function initComposerUI() {
    $("tplSubject").addEventListener("input", schedulePreview);
    $("tplBody").addEventListener("input", schedulePreview);
    $("tplAllowEmpty").addEventListener("change", refreshPreview);

    document.querySelectorAll("#tplFormatSeg .seg-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.template.is_html = btn.dataset.fmt === "html";
        document.querySelectorAll("#tplFormatSeg .seg-btn").forEach((b) => b.classList.toggle("active", b === btn));
        refreshPreview();
      });
    });

    $("btnLoadWelcomeVina").addEventListener("click", () => {
      if (!state.welcomeVinaTemplate) return;
      applyTemplateToInputs(state.welcomeVinaTemplate);
      refreshPreview();
      showToast("Đã nạp mẫu Welcome Vina DTC.", "info");
    });

    $("btnLoadHtmlSample").addEventListener("click", () => {
      if (!state.sampleHtmlTemplate) return;
      applyTemplateToInputs(state.sampleHtmlTemplate);
      refreshPreview();
      showToast("Đã nạp mẫu HTML đẹp.", "info");
    });

    $("btnSaveTemplate").addEventListener("click", async () => {
      const payload = collectTemplatePayload();
      const res = await api().save_template(payload);
      if (res.ok) {
        state.recipients = res.recipients;
        renderRecipientsTable();
        showToast("Đã lưu mẫu nội dung email.", "success");
      }
    });

    $("btnPrevPreview").addEventListener("click", () => {
      if (state.recipients.length) {
        state.previewIndex = (state.previewIndex - 1 + state.recipients.length) % state.recipients.length;
      }
      refreshPreview();
    });

    $("btnNextPreview").addEventListener("click", () => {
      if (state.recipients.length) {
        state.previewIndex = (state.previewIndex + 1) % state.recipients.length;
      }
      refreshPreview();
    });
  }

  function applyTemplateToInputs(tpl) {
    state.template = { ...tpl };
    $("tplSubject").value = tpl.subject || "";
    $("tplBody").value = tpl.body || "";
    document.querySelectorAll("#tplFormatSeg .seg-btn").forEach((b) => {
      b.classList.toggle("active", (b.dataset.fmt === "html") === Boolean(tpl.is_html));
    });
  }

  function collectTemplatePayload() {
    return {
      subject: $("tplSubject").value,
      body: $("tplBody").value,
      is_html: document.querySelector("#tplFormatSeg .seg-btn.active")?.dataset.fmt === "html",
      allow_empty_fallback: $("tplAllowEmpty").checked,
    };
  }

  function insertAtCursor(el, text) {
    const start = el.selectionStart ?? el.value.length;
    const end = el.selectionEnd ?? el.value.length;
    el.value = el.value.slice(0, start) + text + el.value.slice(end);
    el.selectionStart = el.selectionEnd = start + text.length;
    el.focus();
  }

  function renderColumnChips() {
    const container = $("excelColumnChips");
    const cols = state.excelColumns.length ? state.excelColumns : ["Họ và tên", "Số CMND/CCCD", "Ngày tháng năm sinh", "Tên công ty", "Email cty"];
    container.innerHTML = "";
    cols.forEach((col) => {
      const token = `[${col}]`;
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "chip-btn";
      btn.textContent = `+ ${token}`;
      btn.addEventListener("click", (e) => {
        insertAtCursor(e.shiftKey ? $("tplSubject") : $("tplBody"), token);
        refreshPreview();
      });
      container.appendChild(btn);
    });
  }

  function schedulePreview() {
    clearTimeout(state.previewTimer);
    state.previewTimer = setTimeout(refreshPreview, 160);
  }

  async function refreshPreview() {
    if (!api()) return;
    const payload = { ...collectTemplatePayload(), index: state.previewIndex };
    const res = await api().preview_email(payload);

    $("previewCounter").textContent = res.isSample
      ? "Dữ liệu mẫu"
      : `Dòng ${res.index + 1} / ${res.total}`;
    $("pvFrom").textContent = res.senderEmail || "—";
    $("pvTo").textContent = res.recipientEmail || "—";
    $("matchedTokensText").textContent = res.usedTokens?.length
      ? `Biến đang khớp tự động: ${res.usedTokens.join(", ")}`
      : "Chưa có biến nào trong mẫu.";

    if (!res.ok) {
      showBanner("previewErrorBanner", res.error || "Không thể xem trước.", "danger");
      $("pvSubject").textContent = "—";
      $("pvPlain").style.display = "block";
      $("pvPlain").textContent = res.error || "";
      $("pvHtmlFrame").style.display = "none";
      return;
    }

    hideBanner("previewErrorBanner");
    $("pvSubject").textContent = res.subject || "(Không tiêu đề)";

    if (res.isHtml) {
      $("pvPlain").style.display = "none";
      const frame = $("pvHtmlFrame");
      frame.style.display = "block";
      frame.srcdoc = res.safeHtml || "";
    } else {
      $("pvHtmlFrame").style.display = "none";
      $("pvPlain").style.display = "block";
      $("pvPlain").textContent = res.body || "";
    }
  }

  // ------------------------------------------------------------------
  // TAB 4: BULK SEND & BOUNCE CHECK
  // ------------------------------------------------------------------
  function initSendUI() {
    document.querySelectorAll('input[name="sendMode"]').forEach((radio) => {
      radio.addEventListener("change", () => {
        $("sendSingleAcc").disabled = radio.value !== "single";
      });
    });

    $("btnStartSend").addEventListener("click", () => handleStartSend(false));
    $("btnRetryFailed").addEventListener("click", () => handleStartSend(true));
    $("btnPauseSend").addEventListener("click", async () => {
      const res = await api().toggle_pause();
      if (res.ok) $("btnPauseSend").textContent = res.paused ? "Tiếp tục" : "Tạm dừng";
    });
    $("btnCancelSend").addEventListener("click", async () => {
      const ok = await confirmDialog("Hủy đợt gửi", "Dừng gửi các email còn lại trong đợt này?", "Dừng gửi");
      if (ok) await api().cancel_sending();
    });
    $("btnCheckBounce").addEventListener("click", () => triggerBounceCheck());
    $("btnExportReport").addEventListener("click", async () => {
      const res = await api().export_report();
      if (res.cancelled) return;
      if (res.ok) showToast(`Đã xuất báo cáo tại ${res.path}`, "success");
      else showToast(res.error || "Lỗi xuất báo cáo.", "danger");
    });
  }

  function renderSendAccountDropdown() {
    const enabled = state.accounts.filter((a) => a.enabled);
    const select = $("sendSingleAcc");
    select.innerHTML = "";
    if (!enabled.length) {
      select.innerHTML = `<option value="">(Chưa bật tài khoản)</option>`;
      return;
    }
    enabled.forEach((acc) => {
      const opt = document.createElement("option");
      opt.value = acc.id;
      opt.textContent = `${acc.email} (${acc.smtp_host})`;
      if (acc.id === state.sendConfig.selected_account_id) opt.selected = true;
      select.appendChild(opt);
    });
  }

  async function handleStartSend(retryFailedOnly) {
    const enabledCount = state.accounts.filter((a) => a.enabled).length;
    if (!enabledCount) {
      showToast("Hãy thêm và bật ít nhất 1 tài khoản gửi ở Tab 1.", "danger");
      return;
    }
    if (!state.recipients.length) {
      showToast("Hãy nạp file Excel ở Tab 2 trước khi gửi.", "danger");
      return;
    }

    const mode = document.querySelector('input[name="sendMode"]:checked')?.value || "round_robin";
    const ok = await confirmDialog(
      retryFailedOnly ? "Gửi lại email lỗi / Bounce" : "Xác nhận gửi hàng loạt",
      `Chế độ: ${mode === "round_robin" ? `Xoay vòng ${enabledCount} tài khoản` : "1 tài khoản cố định"}\nDelay: ${$("sendDelayMin").value}s – ${$("sendDelayMax").value}s\n\nBắt đầu gửi ngay?`,
      "Bắt đầu gửi"
    );
    if (!ok) return;

    clearTimeout(state.autoBounceTimer);
    const res = await api().start_sending({
      mode,
      selected_account_id: $("sendSingleAcc").value,
      delay_min_seconds: $("sendDelayMin").value,
      delay_max_seconds: $("sendDelayMax").value,
      auto_check_bounce: $("sendAutoBounce").checked,
      retry_failed_only: retryFailedOnly,
      template: collectTemplatePayload(),
    });
    if (!res.ok) {
      showToast(res.error || "Không thể bắt đầu gửi.", "danger");
      return;
    }

    state.wasSending = true;
    startPollingSendStatus();
    showToast(`Bắt đầu gửi ${res.total} email...`, "info");
  }

  async function triggerBounceCheck() {
    clearTimeout(state.autoBounceTimer);
    const res = await api().check_bounces_now();
    if (!res.ok) {
      showToast(res.error || "Không thể kiểm tra Bounce.", "danger");
      return;
    }
    state.wasCheckingBounces = true;
    startPollingSendStatus();
    showToast("Đang quét Hộp thư đến (IMAP) tìm mail bị trả lại...", "info");
  }

  function startPollingSendStatus() {
    clearInterval(state.pollTimer);
    pollSendStatusOnce();
    state.pollTimer = setInterval(pollSendStatusOnce, 350);
  }

  async function pollSendStatusOnce() {
    const st = await api().get_send_status();
    renderSendStatus(st);

    if (state.wasSending && !st.isSending) {
      state.wasSending = false;
      if (st.lastError) {
        showToast(`Lỗi đợt gửi: ${st.lastError}`, "danger");
      } else if (st.sent > 0 && st.autoBouncePending) {
        $("sendStatusText").textContent = `Đã đẩy ${st.sent}/${st.total} mail lên SMTP. Tự động quét Bounce sau 15 giây...`;
        state.autoBounceTimer = setTimeout(() => triggerBounceCheck(), 15000);
      } else {
        showToast(`Hoàn tất gửi: ${st.sent}/${st.total} email.`, "success");
      }
    }

    if (state.wasCheckingBounces && !st.isCheckingBounces) {
      state.wasCheckingBounces = false;
      if (st.bounceWarnings?.length) {
        showToast(`Cảnh báo IMAP: ${st.bounceWarnings[0]}`, "danger");
      } else if (st.bounced > 0) {
        showToast(`Phát hiện ${st.bounced} email bị trả lại (Bounce)!`, "danger");
      } else {
        showToast("Đã quét IMAP xong — chưa phát hiện mail nào bị trả lại.", "success");
      }
    }

    if (!st.isSending && !st.isCheckingBounces) {
      clearInterval(state.pollTimer);
      state.pollTimer = null;
    }
  }

  function renderSendStatus(st) {
    const pct = st.total > 0 ? Math.round((st.processed / st.total) * 100) : 0;
    $("sendProgressFill").style.width = `${pct}%`;
    $("statProcessed").textContent = `${st.processed} / ${st.total}`;
    $("statSent").textContent = String(st.sent);
    $("statBounced").textContent = String(st.bounced);
    $("statFailed").textContent = String(st.failed + st.cancelled);

    $("btnStartSend").disabled = st.isSending || st.isCheckingBounces;
    $("btnPauseSend").disabled = !st.isSending;
    $("btnPauseSend").textContent = st.isPaused ? "Tiếp tục" : "Tạm dừng";
    $("btnCancelSend").disabled = !st.isSending;
    $("btnCheckBounce").disabled = st.isSending || st.isCheckingBounces || (st.sent + st.bounced === 0);
    $("btnRetryFailed").disabled = st.isSending || st.isCheckingBounces || (st.failed + st.bounced + st.cancelled === 0);
    $("btnExportReport").disabled = st.isSending || st.results.length === 0;

    if (st.isSending) {
      $("sendStatusText").textContent = st.isPaused
        ? `Đang tạm dừng (${st.processed}/${st.total})...`
        : `Đang gửi ${st.processed}/${st.total} email...`;
    } else if (st.isCheckingBounces) {
      $("sendStatusText").textContent = "Đang quét Hộp thư đến (IMAP) tìm thư báo lỗi 550 / Bounce...";
    } else if (st.total > 0) {
      $("sendStatusText").textContent = `Tổng: ${st.total} • Thành công: ${st.sent} • Bị trả lại (Bounce): ${st.bounced} • Lỗi/Hủy: ${st.failed + st.cancelled}`;
    }

    const tbody = $("sendLogBody");
    if (!st.results.length) {
      tbody.innerHTML = `<tr><td colspan="7"><div class="empty-state">Chưa có lịch sử gửi trong phiên này.</div></td></tr>`;
      return;
    }

    const badgeMap = {
      sent: `<span class="badge success">Đã gửi đi</span>`,
      bounced: `<span class="badge warning">Bị trả lại (Bounce)</span>`,
      failed: `<span class="badge danger">Thất bại</span>`,
      cancelled: `<span class="badge neutral">Đã hủy</span>`,
    };

    tbody.innerHTML = st.results.map((r, idx) => `
      <tr>
        <td class="mono">${idx + 1}</td>
        <td class="mono">${escapeHtml(r.recipient_email)}</td>
        <td>${escapeHtml(r.recipient_name)}</td>
        <td class="mono">${escapeHtml(r.contract_number)}</td>
        <td class="mono">${escapeHtml(r.sender_email)}</td>
        <td>${badgeMap[r.status] || escapeHtml(r.status)}</td>
        <td style="color:var(--color-danger)">${escapeHtml(r.error_message)}</td>
      </tr>`).join("");
  }

  // ------------------------------------------------------------------
  // Bootstrap
  // ------------------------------------------------------------------
  async function bootstrap() {
    initNavigation();
    initAccountsUI();
    initRecipientsUI();
    initComposerUI();
    initSendUI();

    const data = await api().get_initial_state();
    $("brandVersion").textContent = `v${data.version} • Pro Studio`;
    state.presets = data.presets || [];
    state.accounts = data.accounts || [];
    state.excelColumns = data.excelColumns || [];
    state.recipients = data.recipients || [];
    state.template = data.template;
    state.placeholderConfig = data.placeholderConfig;
    state.sendConfig = data.sendConfig;
    state.welcomeVinaTemplate = data.welcomeVinaTemplate;
    state.sampleHtmlTemplate = data.sampleHtmlTemplate;

    const presetSelect = $("accPreset");
    presetSelect.innerHTML = state.presets.map((p) => `<option value="${escapeHtml(p.name)}">${escapeHtml(p.name)}</option>`).join("");
    if (state.presets.length) applyPreset(state.presets[0]);

    applyTemplateToInputs(state.template);
    $("tplAllowEmpty").checked = Boolean(state.placeholderConfig.allow_empty_fallback);
    $("sendDelayMin").value = String(state.sendConfig.delay_min_seconds ?? 2);
    $("sendDelayMax").value = String(state.sendConfig.delay_max_seconds ?? 5);
    const modeRadio = document.querySelector(`input[name="sendMode"][value="${state.sendConfig.mode}"]`);
    if (modeRadio) modeRadio.checked = true;
    $("sendSingleAcc").disabled = state.sendConfig.mode !== "single";

    renderAccountsList();
    renderRecipientsTable();
    renderColumnChips();
    renderSendAccountDropdown();
    updateGlobalCounts();
    refreshPreview();
  }

  window.addEventListener("pywebviewready", bootstrap);
})();
