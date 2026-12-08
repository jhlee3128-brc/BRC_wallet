/* ==========================================================================
   CYBER//WATCH [BTC] — Frontend Application & Native SVG Neural DAG Engine
   ========================================================================== */

const state = {
  activeWallet: "",
  activeWalletMeta: null,
  activeTab: "overview",
  unit: "BTC", // 'BTC' or 'SATS'
  privacyMode: false,
  nodeStatus: null,
  wallets: [],
  overview: null,
  transactions: [],
  addresses: [],
  currentReceiveAddress: "",
  utxos: [],
  selectedOutpoints: new Set(),
  unsignedPsbt: null,
  collectedSignedPsbts: [],
  inspectedPsbt: null,
  newWalletMode: "easy",
  newWalletSigners: [{ key: "", fingerprint: "", derivation_path: "" }],
  txSort: { key: "timestamp", dir: "desc" },
  utxoSort: { key: "timestamp", dir: "desc" },
  flow: {
    nodes: [],
    edges: [],
    visibleNodes: [],
    selectedNodeId: null,
    selectedTxFilter: "ALL",
    filter: "ALL",
    focusOutpoint: null,
    focusTxid: null,
    panX: 40,
    panY: 40,
    zoom: 1.0,
    isDragging: false,
    dragStartX: 0,
    dragStartY: 0,
  },
};

// -----------------------------
// Formatting & Privacy Helpers
// -----------------------------
function fmtSats(sats) {
  if (state.privacyMode) return "██,███,███ sats";
  return `${Number(sats || 0).toLocaleString("ko-KR")} sats`;
}

function formatBtcDigits(btcVal) {
  const [intPart, decPart = "00000000"] = Number(btcVal || 0).toFixed(8).split(".");
  return `${intPart}.${decPart.slice(0, 4)}\u2009${decPart.slice(4)}`;
}

function fmtBtc(btcVal) {
  if (state.privacyMode) return "██.████\u2009████ BTC";
  return `${formatBtcDigits(btcVal)} BTC`;
}

function fmtPrimaryAmount(sats) {
  if (state.privacyMode) return "██.████\u2009████";
  const s = Number(sats || 0);
  if (state.unit === "SATS") {
    return `${s.toLocaleString("ko-KR")} sats`;
  }
  return `${formatBtcDigits(s / 100_000_000)} BTC`;
}

function fmtDualAmount(sats) {
  if (state.privacyMode) return "██.████\u2009████ BTC (██,███ sats)";
  const s = Number(sats || 0);
  return `${formatBtcDigits(s / 100_000_000)} BTC (${s.toLocaleString("ko-KR")} sats)`;
}

function fmtTime(ts) {
  if (!ts) return "미확정 (Mempool)";
  const d = new Date(ts * 1000);
  const pad = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

function shortHex(str, head = 10, tail = 6) {
  if (!str) return "-";
  if (str.length <= head + tail + 3) return str;
  return `${str.slice(0, head)}…${str.slice(-tail)}`;
}

function escHtml(val) {
  return String(val ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

window.clearInputField = function (id) {
  const el = document.getElementById(id);
  if (!el) return;
  el.value = "";
  el.dispatchEvent(new Event("input", { bubbles: true }));
  el.focus();
};

const _ALLOWED_TAG_CLASSES = new Set(["Unknown", "Non-KYC", "KYC", "P2P", "Mining", "Mixed"]);

function tagBadgeHtml(tag, isMixed = false) {
  const rawTag = isMixed || tag === "Mixed" ? "Mixed" : (tag || "Unknown");
  const cls = _ALLOWED_TAG_CLASSES.has(rawTag) ? rawTag : "Unknown";
  return `<span class="cyber-badge tag-${cls}">${escHtml(rawTag)}</span>`;
}

function showToast(msg, isError = false) {
  const box = document.getElementById("toast-container");
  const el = document.createElement("div");
  el.className = `cyber-toast ${isError ? "error" : ""}`;
  const raw = String(msg ?? "");
  const rendered = window.t ? window.t(raw) : raw;
  el.textContent = rendered;
  if (el.firstChild) {
    el.firstChild.__brcOrig = raw;
    el.firstChild.__brcLast = rendered;
  }
  box.appendChild(el);
  setTimeout(() => el.remove(), 3800);
}

async function copyText(text, label = "클립보드") {
  if (!text) return;
  try {
    await navigator.clipboard.writeText(text);
    showToast(`[COPIED] ${label} 복사 완료`);
  } catch (_) {
    const ta = document.createElement("textarea");
    ta.value = text;
    document.body.appendChild(ta);
    ta.select();
    document.execCommand("copy");
    ta.remove();
    showToast(`[COPIED] ${label} 복사 완료`);
  }
}

let networkEpoch = 0;
let lastServerNetworkEpoch = 0;
let isSwitchingNetwork = false;
let pendingNetworkMode = null;
let networkAbortController = typeof AbortController !== "undefined" ? new AbortController() : null;
let statusAbortController = null;
let isPollingStatus = false;
let isScanActive = false;
let consecutiveStatusFailures = 0;
// Node-load friendly polling: fast only while a blockchain scan runs, paused while the tab is hidden
const POLL_MS_SCANNING = 8000;
const POLL_MS_IDLE = 30000;
const POLL_MS_RETRY = 5000;

function abortNetworkRequests() {
  networkEpoch += 1;
  consecutiveStatusFailures = 0;
  if (statusAbortController) {
    try { statusAbortController.abort(); } catch (_) {}
    statusAbortController = null;
  }
  if (networkAbortController) {
    try { networkAbortController.abort(); } catch (_) {}
  }
  networkAbortController = typeof AbortController !== "undefined" ? new AbortController() : null;
}

async function apiCall(path, options = {}) {
  const method = (options.method || "GET").toUpperCase();
  const signal =
    options.signal !== undefined
      ? options.signal
      : method === "GET" && path !== "/api/node/status"
      ? networkAbortController?.signal
      : undefined;
  const res = await fetch(path, {
    ...options,
    signal,
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
  });
  const data = await res.json().catch(() => ({}));
  if (res.status === 423) {
    showVaultLockModal(Boolean(data.initialized));
  }
  if (!res.ok) {
    throw new Error(data.detail || data.message || `API 오류 (${res.status})`);
  }
  return data;
}

function showVaultLockModal(initialized = true) {
  state.vaultInitialized = initialized;
  state.vaultLocked = true;
  const modal = document.getElementById("modal-vault-lock");
  if (!modal) return;
  const titleEl = document.getElementById("vault-lock-title");
  const confirmBox = document.getElementById("vault-pw-confirm-box");
  const btn = document.getElementById("btn-vault-unlock");
  if (!initialized) {
    if (titleEl) titleEl.textContent = "VAULT SETUP";
    confirmBox?.classList.remove("hidden");
    if (btn) btn.textContent = "비밀번호 설정";
  } else {
    if (titleEl) titleEl.textContent = "VAULT LOCKED";
    confirmBox?.classList.add("hidden");
    if (btn) btn.textContent = "잠금 해제";
  }
  if (window.applyI18n) window.applyI18n(modal);
  modal.classList.remove("hidden");
  setTimeout(() => document.getElementById("vault-pw-input")?.focus(), 50);
}

async function submitVaultUnlock() {
  const pw = (document.getElementById("vault-pw-input")?.value || "").trim();
  const pw2 = (document.getElementById("vault-pw-confirm")?.value || "").trim();
  if (pw.length < 4) {
    showToast("마스터 비밀번호는 4자 이상이어야 합니다.", true);
    return;
  }
  if (!state.vaultInitialized && pw !== pw2) {
    showToast("비밀번호 확인이 일치하지 않습니다.", true);
    return;
  }
  try {
    await apiCall("/api/auth/unlock", {
      method: "POST",
      body: JSON.stringify({ password: pw }),
    });
    state.vaultLocked = false;
    state.vaultInitialized = true;
    document.getElementById("vault-pw-input").value = "";
    document.getElementById("vault-pw-confirm").value = "";
    document.getElementById("modal-vault-lock")?.classList.add("hidden");
    const unlockCoreOk = await loadNodeStatus();
    if (unlockCoreOk) {
      await loadWallets();
    }
    showToast("[VAULT_UNLOCKED] 볼트 잠금 해제 완료");
  } catch (e) {
    showToast(`잠금 해제 실패: ${e.message}`, true);
  }
}

async function lockVaultNow() {
  try {
    const res = await apiCall("/api/auth/lock", { method: "POST" });
    clearDisconnectedWalletState();
    showVaultLockModal(Boolean(res.initialized));
    showToast("[VAULT_LOCKED] 볼트가 잠겼습니다");
  } catch (e) {
    showToast(`볼트 잠금 실패: ${e.message}`, true);
  }
}

async function submitChangeVaultPassword() {
  const cur = (document.getElementById("pw-chg-current")?.value || "").trim();
  const nxt = (document.getElementById("pw-chg-new")?.value || "").trim();
  const conf = (document.getElementById("pw-chg-confirm")?.value || "").trim();
  if (!cur || nxt.length < 4) {
    showToast("마스터 비밀번호는 4자 이상이어야 합니다.", true);
    return;
  }
  if (nxt !== conf) {
    showToast("비밀번호 확인이 일치하지 않습니다.", true);
    return;
  }
  try {
    await apiCall("/api/auth/change-password", {
      method: "POST",
      body: JSON.stringify({ current_password: cur, new_password: nxt }),
    });
    document.getElementById("pw-chg-current").value = "";
    document.getElementById("pw-chg-new").value = "";
    document.getElementById("pw-chg-confirm").value = "";
    showToast("[VAULT_REKEYED] 마스터 비밀번호 변경 완료");
  } catch (e) {
    showToast(`비밀번호 변경 실패: ${e.message}`, true);
  }
}

// -----------------------------
// Navigation & Header Controls
// -----------------------------
const TAB_TITLES = {
  overview: "대시보드",
  transactions: "거래 내역",
  receive: "받기",
  psbt: "보내기",
  utxos: "UTXO 관리",
  flow: "UTXO Flow",
};

async function switchTab(tabName, opts = {}) {
  state.activeTab = tabName;
  document.querySelectorAll(".nav-item").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.tab === tabName);
  });
  document.querySelectorAll(".tab-pane").forEach((pane) => {
    pane.classList.toggle("hidden", pane.id !== `tab-${tabName}`);
  });
  document.getElementById("topbar-tab-title").textContent = TAB_TITLES[tabName] || tabName.toUpperCase();

  if (!state.activeWallet) return;
  if (tabName === "overview") await loadOverview();
  if (tabName === "transactions") await loadTransactions();
  if (tabName === "receive") await loadReceiveTab();
  if (tabName === "utxos") await loadUtxos();
  if (tabName === "flow") await loadFlowGraph(opts.focusOutpoint || null, opts.focusTxid || null);
  if (tabName === "psbt") await loadPsbtTab();
}

function parseMfpList(mfpStr) {
  if (!mfpStr) return [];
  return String(mfpStr)
    .split(",")
    .map((s) => s.trim())
    .filter(Boolean);
}

function formatMfpCompactText(mfpStr) {
  const list = parseMfpList(mfpStr);
  if (list.length === 0) return "";
  if (list.length === 1) return list[0];
  return `${list[0]} +${list.length - 1}`;
}

function renderMfpBadgeHtml(mfpStr, withPrefix = false) {
  const list = parseMfpList(mfpStr);
  if (list.length === 0) {
    return withPrefix
      ? `<span class="cyber-badge tag-Unknown mfp-pill">MFP: 미포함</span>`
      : `<span style="color:var(--text-dim);">미포함</span>`;
  }
  const fullList = list.join(" · ");
  const head = withPrefix ? `MFP: ${list[0]}` : list[0];
  if (list.length === 1) {
    return `<span class="cyber-badge badge-green mfp-pill" title="MFP: ${escHtml(fullList)}">${escHtml(head)}</span>`;
  }
  return `<span class="cyber-badge badge-green mfp-pill has-more" data-mfp-full="${escHtml(fullList)}" title="MFP (${list.length}): ${escHtml(fullList)}">${escHtml(head)}<span class="mfp-more-count">+${list.length - 1}</span></span>`;
}

(function initMfpFloatingTooltip() {
  let tipEl = null;
  function ensureTip() {
    if (!tipEl) {
      tipEl = document.createElement("div");
      tipEl.className = "mfp-floating-tooltip";
      document.body.appendChild(tipEl);
    }
    return tipEl;
  }
  document.addEventListener("mouseover", (e) => {
    const target = e.target && e.target.closest ? e.target.closest("[data-mfp-full]") : null;
    if (!target) return;
    const text = target.getAttribute("data-mfp-full");
    if (!text) return;
    const el = ensureTip();
    el.textContent = `MFP: ${text}`;
    const rect = target.getBoundingClientRect();
    const cx = Math.max(120, Math.min(window.innerWidth - 120, rect.left + rect.width / 2));
    el.style.left = `${cx}px`;
    el.style.top = `${Math.max(36, rect.top - 8)}px`;
    el.classList.add("visible");
  });
  document.addEventListener("mouseout", (e) => {
    const target = e.target && e.target.closest ? e.target.closest("[data-mfp-full]") : null;
    if (!target || !tipEl) return;
    if (e.relatedTarget && target.contains(e.relatedTarget)) return;
    tipEl.classList.remove("visible");
  });
  window.addEventListener("scroll", () => { if (tipEl) tipEl.classList.remove("visible"); }, true);
})();

function updateTopbarSummary() {
  const wNameEl = document.getElementById("ov-wallet-name");
  const wTypeEl = document.getElementById("ov-wallet-type");
  const wMfpEl = document.getElementById("ov-wallet-mfp");
  const balEl = document.getElementById("topbar-balance-val");

  if (state.activeWalletMeta) {
    const dispName = state.activeWalletMeta.display_name || state.activeWalletMeta.name;
    const typeLabel = state.activeWalletMeta.label_badge || state.activeWalletMeta.address_type;
    if (wNameEl) {
      wNameEl.textContent = dispName;
      wNameEl.title = dispName;
    }
    if (wTypeEl) {
      wTypeEl.textContent = typeLabel;
      wTypeEl.title = typeLabel;
    }
    if (wMfpEl) {
      const mfpList = parseMfpList(state.activeWalletMeta.mfp);
      if (mfpList.length > 0) {
        const fullList = mfpList.join(" · ");
        wMfpEl.className = `cyber-badge badge-green mfp-pill${mfpList.length > 1 ? " has-more" : ""}`;
        if (mfpList.length > 1) {
          wMfpEl.innerHTML = `${escHtml(`MFP: ${mfpList[0]}`)}<span class="mfp-more-count">+${mfpList.length - 1}</span>`;
          wMfpEl.setAttribute("data-mfp-full", fullList);
          wMfpEl.title = `MFP (${mfpList.length}): ${fullList}`;
        } else {
          wMfpEl.textContent = `MFP: ${mfpList[0]}`;
          wMfpEl.removeAttribute("data-mfp-full");
          wMfpEl.title = `MFP: ${fullList}`;
        }
      } else {
        wMfpEl.textContent = "MFP: 미포함";
        wMfpEl.className = "cyber-badge tag-Unknown mfp-pill";
        wMfpEl.removeAttribute("data-mfp-full");
        wMfpEl.title = "Master Fingerprint";
      }
    }
  } else {
    if (wNameEl) {
      wNameEl.textContent = "-";
      wNameEl.title = "";
    }
    if (wTypeEl) {
      wTypeEl.textContent = "-";
      wTypeEl.title = "";
    }
    if (wMfpEl) {
      wMfpEl.textContent = "MFP: -";
      wMfpEl.className = "cyber-badge mfp-pill";
      wMfpEl.removeAttribute("data-mfp-full");
      wMfpEl.title = "Master Fingerprint";
    }
  }

  const totalAllSats =
    state.overview?.total_all_wallets?.trusted_sats ??
    state.overview?.balances?.trusted_sats ??
    0;
  balEl.textContent = fmtPrimaryAmount(totalAllSats);
}

function clearDisconnectedWalletState() {
  state.wallets = [];
  state.activeWallet = null;
  state.activeWalletMeta = null;
  state.overview = null;
  state.transactions = [];
  state.utxos = [];
  state.selectedOutpoints.clear();
  state.currentReceiveAddress = "";
  state.flow.nodes = [];
  state.flow.edges = [];
  state.flow.selectedNodeId = null;

  updateScanBanner(null);
  updateTopbarSummary();

  const sel = document.getElementById("wallet-select");
  const psbtSel = document.getElementById("psbt-wallet-select");
  if (sel) sel.innerHTML = `<option value="">(등록된 지갑 없음 — + 버튼 클릭)</option>`;
  if (psbtSel) psbtSel.innerHTML = `<option value="">(등록된 지갑 없음 — + 버튼 클릭)</option>`;

  const tBtc = document.getElementById("ov-trusted-btc");
  const tSats = document.getElementById("ov-trusted-sats");
  if (tBtc) tBtc.textContent = fmtBtc(0);
  if (tSats) tSats.textContent = fmtSats(0);

  const ovBody = document.getElementById("ov-portfolio-body");
  if (ovBody) {
    ovBody.innerHTML = `<tr><td colspan="7" style="text-align:center;color:var(--text-muted);padding:18px;">등록된 지갑이 없습니다.</td></tr>`;
  }
  const txBody = document.getElementById("tx-table-body");
  if (txBody) {
    txBody.innerHTML = `<tr><td colspan="7" style="text-align:center;color:var(--text-muted);padding:20px;">조건에 맞는 거래 내역이 없습니다.</td></tr>`;
  }
  const recAddr = document.getElementById("rec-display-address");
  const recIdx = document.getElementById("rec-index-badge");
  const recUri = document.getElementById("rec-bip21-uri");
  const recImg = document.getElementById("rec-qr-img");
  const recPh = document.getElementById("rec-qr-placeholder");
  const recBody = document.getElementById("rec-addresses-body");
  if (recAddr) recAddr.textContent = "주소 미선택";
  if (recIdx) recIdx.textContent = "순번 #-";
  if (recUri) recUri.textContent = "";
  if (recImg) recImg.style.display = "none";
  if (recPh) recPh.style.display = "flex";
  if (recBody) {
    recBody.innerHTML = `<tr><td colspan="6" style="text-align:center;color:var(--text-muted);padding:18px;">발급된 주소 내역이 없습니다.</td></tr>`;
  }
  const utxoBody = document.getElementById("utxo-table-body");
  const utxoSum = document.getElementById("utxo-selected-summary");
  if (utxoBody) {
    utxoBody.innerHTML = `<tr><td colspan="9" style="text-align:center;color:var(--text-muted);padding:20px;">보유 중인 UTXO가 없습니다.</td></tr>`;
  }
  if (utxoSum) utxoSum.textContent = "선택됨: 0개 (0 sats)";
  document.getElementById("utxo-coincontrol-warning")?.classList.add("hidden");

  const psbtChecklist = document.getElementById("psbt-utxo-checklist");
  const psbtCount = document.getElementById("psbt-coincontrol-count");
  if (psbtChecklist) {
    psbtChecklist.innerHTML = `<div style="color:var(--neon-crimson);font-size:12px;">사용 가능한 미동결 UTXO가 없습니다.</div>`;
  }
  if (psbtCount) psbtCount.textContent = "자동 선택";
  document.getElementById("psbt-contamination-banner")?.classList.add("hidden");

  const edgesLayer = document.getElementById("flow-edges-layer");
  const nodesLayer = document.getElementById("flow-nodes-layer");
  if (edgesLayer) edgesLayer.innerHTML = "";
  if (nodesLayer) nodesLayer.innerHTML = "";
}

function renderPortfolioScanStatusHtml(loaded, scanning) {
  if (!loaded) {
    return `<span class="cyber-badge tag-Unknown">언로드 (클릭 시 로드)</span>`;
  }
  if (scanning && typeof scanning === "object") {
    const pct = Math.min(100, Math.max(0, Number(scanning.progress || 0) * 100)).toFixed(1);
    return `
      <div style="display:flex;flex-direction:column;gap:4px;min-width:110px;">
        <span class="cyber-badge badge-yellow">스캔 중 ${pct}%</span>
        <div style="height:4px;background:var(--bg-input);border:1px solid var(--border-dim);overflow:hidden;">
          <div style="height:100%;width:${pct}%;background:var(--neon-amber, var(--neon-cyan));transition:width 0.25s ease;"></div>
        </div>
      </div>
    `;
  }
  return `<span class="cyber-badge badge-green">완료</span>`;
}

function syncDashboardWalletScanStatus(walletName, scanning) {
  if (!walletName) return;
  const portfolio = state.overview?.portfolio;
  if (Array.isArray(portfolio)) {
    const item = portfolio.find((p) => p.name === walletName);
    if (item) {
      item.scanning = scanning && typeof scanning === "object" ? scanning : null;
    }
  }
  const tbody = document.getElementById("ov-portfolio-body");
  if (!tbody) return;
  const row = Array.from(tbody.querySelectorAll("tr[data-wallet]")).find(
    (tr) => tr.dataset.wallet === walletName
  );
  if (!row) return;
  const cell = row.querySelector('td[data-role="scan-status"]');
  if (!cell) return;
  cell.innerHTML = renderPortfolioScanStatusHtml(true, scanning);
  window.applyI18n?.(cell);
}

function updateScanBanner(scanning) {
  const banner = document.getElementById("scan-progress-banner");
  const txt = document.getElementById("scan-progress-text");
  const fill = document.getElementById("scan-progress-fill");
  const activeScanning = !!(scanning && typeof scanning === "object");
  const otherScanning = Boolean(
    (state.overview?.portfolio || []).some(
      (p) => p.name !== state.activeWallet && p.scanning && typeof p.scanning === "object"
    )
  );
  isScanActive = activeScanning || otherScanning;
  if (activeScanning) {
    const pct = Math.min(100, Math.max(0, Number(scanning.progress || 0) * 100)).toFixed(2);
    const dur = scanning.duration || 0;
    banner.classList.remove("hidden");
    txt.textContent = `[SCANNING_BLOCKS] 블록체인 스캔 진행 중... ${pct}% 완료 (경과: ${dur}초)`;
    fill.style.width = `${pct}%`;
  } else {
    banner.classList.add("hidden");
  }
  if (state.activeWallet) {
    syncDashboardWalletScanStatus(state.activeWallet, scanning);
  }
}

function updateNetworkModeUI(net) {
  if (!net) return;
  const activeMode = net.mode === "vpn" ? "vpn" : "local";
  const host = net.host || "";
  document.querySelectorAll("#network-mode-switch .net-mode-btn").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.mode === activeMode);
  });
  const sw = document.getElementById("network-mode-switch");
  if (sw) {
    sw.title = host;
  }
  if (net.needs_setup && !state._promptedNodeSetup) {
    state._promptedNodeSetup = true;
    openNodeConfigModal();
  }
}

async function openNodeConfigModal() {
  const modal = document.getElementById("modal-node-config");
  if (!modal) return;
  try {
    const cfg = await apiCall("/api/node/config");
    document.getElementById("nc-local-host").value = cfg.local_host || "umbrel.local";
    document.getElementById("nc-vpn-host").value = cfg.vpn_host || "";
    document.getElementById("nc-rpc-port").value = cfg.rpc_port || 8332;
    document.getElementById("nc-electrs-port").value = cfg.electrs_port || 50001;
    document.getElementById("nc-rpc-user").value = cfg.rpc_user || "umbrel";
    const passInput = document.getElementById("nc-rpc-pass");
    passInput.value = "";
    passInput.placeholder = cfg.has_password ? "변경 시에만 입력" : "RPC 비밀번호 입력";
    if (window.applyI18n) window.applyI18n(modal);
  } catch (_) {}
  modal.classList.remove("hidden");
}

function closeNodeConfigModal() {
  const modal = document.getElementById("modal-node-config");
  if (modal) modal.classList.add("hidden");
}

async function saveNodeConfig() {
  const payload = {
    local_host: document.getElementById("nc-local-host").value.trim() || "umbrel.local",
    vpn_host: document.getElementById("nc-vpn-host").value.trim(),
    rpc_port: Number(document.getElementById("nc-rpc-port").value) || 8332,
    electrs_port: Number(document.getElementById("nc-electrs-port").value) || 50001,
    rpc_user: document.getElementById("nc-rpc-user").value.trim() || "umbrel",
    rpc_pass: document.getElementById("nc-rpc-pass").value.trim() || null,
  };
  try {
    abortNetworkRequests();
    const myEpoch = networkEpoch;
    const saved = await apiCall("/api/node/config", {
      method: "POST",
      body: JSON.stringify(payload),
    });
    if (saved?.network?.epoch) {
      lastServerNetworkEpoch = Math.max(lastServerNetworkEpoch, Number(saved.network.epoch));
      updateNetworkModeUI(saved.network);
    }
    closeNodeConfigModal();
    const unlockCoreOk = await loadNodeStatus({ expectedEpoch: myEpoch });
    if (unlockCoreOk && myEpoch === networkEpoch) {
      await loadWallets(null, { expectedEpoch: myEpoch });
    }
    showToast("[NODE_CONFIG] 노드 연결 설정 저장 완료");
  } catch (e) {
    if (e?.name === "AbortError") return;
    showToast(`노드 설정 저장 실패: ${e.message}`, true);
  }
}

// -----------------------------
// Node Status & Wallet List
// -----------------------------
let nodeStatusReqSeq = 0;
let walletsReqSeq = 0;

function hasWalletSelectorOptions() {
  const sel = document.getElementById("wallet-select");
  if (!sel) return false;
  return Array.from(sel.options).some((opt) => Boolean(opt.value));
}

function renderWalletSelectors(wallets, selectedName = null) {
  const sel = document.getElementById("wallet-select");
  const psbtSel = document.getElementById("psbt-wallet-select");
  if (!sel) return;
  sel.innerHTML = "";
  if (psbtSel) psbtSel.innerHTML = "";

  if (!wallets || wallets.length === 0) {
    sel.innerHTML = `<option value="">(등록된 지갑 없음 — + 버튼 클릭)</option>`;
    if (psbtSel) psbtSel.innerHTML = `<option value="">(등록된 지갑 없음 — + 버튼 클릭)</option>`;
    return;
  }

  wallets.forEach((w) => {
    const opt = document.createElement("option");
    opt.value = w.name;
    const compactMfp = formatMfpCompactText(w.mfp);
    opt.textContent = `${w.display_name || w.name} [${compactMfp || "MFP 미포함"}]`;
    sel.appendChild(opt);
    if (psbtSel) psbtSel.appendChild(opt.cloneNode(true));
  });

  if (selectedName && wallets.some((w) => w.name === selectedName)) {
    sel.value = selectedName;
    if (psbtSel) psbtSel.value = selectedName;
  }
}

function _markNodeOfflineUI() {
  const led = document.getElementById("node-led");
  if (led) led.className = "led-dot";
  const pill = document.getElementById("node-status-pill");
  if (pill) pill.title = "노드 오프라인";
  const cEl = document.getElementById("ov-core-height");
  const eEl = document.getElementById("ov-electrs-height");
  const sEl = document.getElementById("ov-sync-progress");
  if (cEl) {
    cEl.textContent = "연결 실패";
    cEl.style.color = "var(--neon-crimson)";
  }
  if (eEl) {
    eEl.textContent = "연결 실패";
    eEl.style.color = "var(--neon-crimson)";
  }
  if (sEl) sEl.textContent = "-";
}

async function loadNodeStatus(opts = {}) {
  const expectedEpoch = opts.expectedEpoch !== undefined ? opts.expectedEpoch : networkEpoch;
  const isPoll = Boolean(opts.isPoll);
  if (statusAbortController) {
    try { statusAbortController.abort(); } catch (_) {}
  }
  statusAbortController = typeof AbortController !== "undefined" ? new AbortController() : null;
  const reqSeq = ++nodeStatusReqSeq;
  try {
    const data = await apiCall("/api/node/status", {
      signal: statusAbortController?.signal,
    });
    const respEpoch = Number(data?.network?.epoch || 0);
    if (
      reqSeq !== nodeStatusReqSeq ||
      expectedEpoch !== networkEpoch ||
      data?.network?.stale ||
      (respEpoch > 0 && respEpoch < lastServerNetworkEpoch)
    ) {
      return false;
    }
    if (respEpoch > 0) {
      lastServerNetworkEpoch = Math.max(lastServerNetworkEpoch, respEpoch);
    }
    state.nodeStatus = data;
    if (data.locked) {
      clearDisconnectedWalletState();
      showVaultLockModal(Boolean(data.initialized));
      return false;
    }
    updateNetworkModeUI(data.network);
    updatePresetFeeButtons();

    const led = document.getElementById("node-led");
    const statusTxt = document.getElementById("node-status-text");

    const coreOk = Boolean(data.core?.connected);
    const electrsOk = Boolean(data.electrs?.connected);
    const hasLoadedWallet = Boolean(state.activeWallet || (state.wallets && state.wallets.length > 0));
    if (!coreOk && isPoll && hasLoadedWallet && consecutiveStatusFailures < 1) {
      // Tolerate a single transient VPN/scan timeout without wiping the wallet selector
      consecutiveStatusFailures += 1;
      led.className = "led-dot warn";
      const pill = document.getElementById("node-status-pill");
      if (pill) pill.title = "노드 응답 지연 — 5초 후 재확인 중...";
      return false;
    }
    consecutiveStatusFailures = coreOk ? 0 : consecutiveStatusFailures + 1;

    led.className = "led-dot " + (coreOk && electrsOk ? "online" : coreOk ? "warn" : "");
    statusTxt.textContent = "Core · Electrs";
    const pill = document.getElementById("node-status-pill");
    if (pill) {
      pill.title =
        coreOk && electrsOk
          ? "Core · Electrs 연결됨"
          : coreOk
          ? "Core 연결됨 · Electrs 오프라인"
          : "노드 오프라인";
    }

    // Overview cards
    document.getElementById("ov-core-height").textContent = coreOk
      ? `#${Number(data.core.blocks).toLocaleString()}`
      : "연결 실패";
    document.getElementById("ov-core-height").style.color = coreOk ? "var(--neon-green)" : "var(--neon-crimson)";

    document.getElementById("ov-electrs-height").textContent = electrsOk
      ? `#${Number(data.electrs.height).toLocaleString()}`
      : "연결 실패";
    document.getElementById("ov-electrs-height").style.color = electrsOk ? "var(--neon-cyan)" : "var(--neon-crimson)";

    document.getElementById("ov-sync-progress").textContent = coreOk ? `${data.core.progress}%` : "-";

    document.getElementById("ov-fee-fast").textContent = data.fees?.fast ?? "--";
    document.getElementById("ov-fee-medium").textContent = data.fees?.medium ?? "--";
    document.getElementById("ov-fee-slow").textContent = data.fees?.slow ?? "--";

    if (!coreOk) {
      clearDisconnectedWalletState();
    }
    return coreOk;
  } catch (e) {
    if (e?.name === "AbortError" || reqSeq !== nodeStatusReqSeq || expectedEpoch !== networkEpoch) {
      return false;
    }
    console.warn("Node status check failed:", e);
    const hasLoadedWallet = Boolean(state.activeWallet || (state.wallets && state.wallets.length > 0));
    if (isPoll && hasLoadedWallet && consecutiveStatusFailures < 1) {
      consecutiveStatusFailures += 1;
      const led = document.getElementById("node-led");
      if (led) led.className = "led-dot warn";
      const pill = document.getElementById("node-status-pill");
      if (pill) pill.title = "노드 응답 지연 — 5초 후 재확인 중...";
      return false;
    }
    consecutiveStatusFailures += 1;
    _markNodeOfflineUI();
    clearDisconnectedWalletState();
    return false;
  }
}

async function loadWallets(preferredWallet = null, opts = {}) {
  const expectedEpoch = opts.expectedEpoch !== undefined ? opts.expectedEpoch : networkEpoch;
  const reqSeq = ++walletsReqSeq;
  try {
    const data = await apiCall("/api/wallets", {
      signal: networkAbortController?.signal,
    });
    if (reqSeq !== walletsReqSeq || expectedEpoch !== networkEpoch) {
      return;
    }
    state.wallets = data.wallets || [];

    if (state.wallets.length === 0) {
      clearDisconnectedWalletState();
      return;
    }

    const target =
      preferredWallet ||
      (state.activeWallet && state.wallets.some((w) => w.name === state.activeWallet)
        ? state.activeWallet
        : data.default_wallet || state.wallets[0].name);

    renderWalletSelectors(state.wallets, target);
    await selectWallet(target, { expectedEpoch });
  } catch (e) {
    if (e?.name === "AbortError" || reqSeq !== walletsReqSeq || expectedEpoch !== networkEpoch) {
      return;
    }
    showToast(`지갑 목록 로드 실패: ${e.message}`, true);
  }
}

async function selectWallet(walletName, opts = {}) {
  if (!walletName) return;
  const expectedEpoch = opts.expectedEpoch !== undefined ? opts.expectedEpoch : networkEpoch;
  try {
    const res = await apiCall("/api/wallets/select", {
      method: "POST",
      body: JSON.stringify({ name: walletName }),
      signal: networkAbortController?.signal,
    });
    if (expectedEpoch !== networkEpoch) {
      return;
    }
    state.activeWallet = walletName;
    state.activeWalletMeta = res.wallet;
    state.flow.selectedNodeId = null;
    if (!hasWalletSelectorOptions() && state.wallets.length > 0) {
      renderWalletSelectors(state.wallets, walletName);
    }
    const sel = document.getElementById("wallet-select");
    const psbtSel = document.getElementById("psbt-wallet-select");
    if (sel && sel.value !== walletName) sel.value = walletName;
    if (psbtSel && psbtSel.value !== walletName) psbtSel.value = walletName;
    state.selectedOutpoints.clear();
    updateScanBanner(res.scanning);
    updateTopbarSummary();
    await switchTab(state.activeTab);
  } catch (e) {
    if (e?.name === "AbortError" || expectedEpoch !== networkEpoch) {
      return;
    }
    showToast(`지갑 전환 실패: ${e.message}`, true);
  }
}

// -----------------------------
// TAB 1: OVERVIEW
// -----------------------------
const TAG_COLORS = {
  "Non-KYC": "#00FF9D",
  KYC: "#FF00A0",
  P2P: "#00F0FF",
  Mining: "#FF9900",
  Mixed: "#FCEB00",
  Unknown: "#8B9BB4",
};

const TAG_COLORS_LIGHT = {
  "Non-KYC": "#047857",
  KYC: "#BE185D",
  P2P: "#0369A1",
  Mining: "#B45309",
  Mixed: "#B45309",
  Unknown: "#475569",
};

async function loadOverview() {
  if (!state.activeWallet) return;
  try {
    const data = await apiCall(`/api/wallets/${encodeURIComponent(state.activeWallet)}/overview`);
    state.overview = data;
    state.activeWalletMeta = data.wallet;
    updateScanBanner(data.scanning);
    updateTopbarSummary();

    const b = data.balances;
    document.getElementById("ov-trusted-btc").textContent = fmtBtc(b.trusted_btc);
    document.getElementById("ov-trusted-sats").textContent = fmtSats(b.trusted_sats);

    // All-Wallet Portfolio Summary Table
    const tbody = document.getElementById("ov-portfolio-body");
    if (tbody) {
      tbody.innerHTML = "";
      const portfolio = data.portfolio || [];
      if (portfolio.length > 0 && !hasWalletSelectorOptions()) {
        if (state.wallets.length === 0) {
          state.wallets = portfolio;
        }
        renderWalletSelectors(state.wallets, state.activeWallet);
      }
      if (portfolio.length === 0) {
        tbody.innerHTML = `<tr><td colspan="7" style="text-align:center;color:var(--text-muted);padding:18px;">등록된 지갑이 없습니다.</td></tr>`;
      } else {
        portfolio.forEach((pw) => {
          const isCurrent = pw.name === state.activeWallet;
          const tr = document.createElement("tr");
          tr.dataset.wallet = pw.name;
          tr.style.cursor = "pointer";
          if (isCurrent) {
            tr.style.background = "rgba(0, 240, 255, 0.08)";
            tr.style.borderLeft = "3px solid var(--neon-cyan)";
          }
          tr.onclick = () => {
            if (pw.name !== state.activeWallet) {
              document.getElementById("wallet-select").value = pw.name;
              selectWallet(pw.name);
            }
          };

          const scanHtml = renderPortfolioScanStatusHtml(pw.loaded, pw.scanning);

          tr.innerHTML = `
            <td class="mono" style="font-weight:700;">
              ${escHtml(pw.display_name || pw.name)}
            </td>
            <td><span class="cyber-badge badge-orange">${escHtml(pw.label_badge)}</span></td>
            <td class="mono">${renderMfpBadgeHtml(pw.mfp, false)}</td>
            <td class="mono" style="font-weight:700;color:var(--neon-green);">${fmtDualAmount(pw.trusted_sats)}</td>
            <td class="mono" style="min-width:130px;">
              <div style="display:flex;align-items:center;gap:8px;">
                <div style="flex:1;height:6px;background:var(--bg-input);border:1px solid var(--border-dim);overflow:hidden;">
                  <div style="height:100%;width:${pw.percent}%;background:var(--neon-cyan);"></div>
                </div>
                <span style="width:44px;text-align:right;">${pw.percent}%</span>
              </div>
            </td>
            <td class="mono">${pw.loaded ? `${pw.utxo_count}개` : "-"}</td>
            <td data-role="scan-status">${scanHtml}</td>
          `;
          tbody.appendChild(tr);
        });
        const anyScanning = portfolio.some((p) => p.scanning && typeof p.scanning === "object");
        if (anyScanning && !isScanActive) {
          isScanActive = true;
          window.rescheduleNodeStatusPoll?.();
        }
      }
    }
  } catch (e) {
    if (e?.name === "AbortError") return;
    showToast(`대시보드 조회 실패: ${e.message}`, true);
  }
}

// -----------------------------
// TAB 2: TRANSACTIONS & DETAIL MODAL
// -----------------------------
async function loadTransactions() {
  if (!state.activeWallet) return;
  try {
    const data = await apiCall(`/api/wallets/${encodeURIComponent(state.activeWallet)}/transactions`);
    state.transactions = data.transactions || [];
    renderTransactionsTable();
  } catch (e) {
    if (e?.name === "AbortError") return;
    showToast(`거래 내역 로드 실패: ${e.message}`, true);
  }
}

window.setTxSort = function (key) {
  if (state.txSort.key === key) {
    state.txSort.dir = state.txSort.dir === "desc" ? "asc" : "desc";
  } else {
    state.txSort.key = key;
    state.txSort.dir = "desc";
  }
  const labels = { timestamp: "일시 / 블록", abs_sats: "금액 (BTC)" };
  document.querySelectorAll(".tx-sort-th").forEach((th) => {
    const k = th.dataset.sort;
    const active = k === state.txSort.key;
    th.style.color = active ? "var(--neon-cyan)" : "";
    th.textContent = active ? `${labels[k]} ${state.txSort.dir === "desc" ? "▼" : "▲"}` : labels[k];
  });
  renderTransactionsTable();
};

window.exportTransactionsCsv = function () {
  const rows = state.transactions || [];
  if (rows.length === 0) {
    showToast("내보낼 거래 내역이 없습니다.", true);
    return;
  }
  const esc = (v) => `"${String(v ?? "").replace(/"/g, '""')}"`;
  const trCsv = (s) => (window.t ? window.t(s) : s);
  const header = [
    trCsv("일시"),
    trCsv("블록"),
    trCsv("구분"),
    "TXID",
    trCsv("출처 태그"),
    `${trCsv("금액")} (BTC)`,
    `${trCsv("수수료")} (sats)`,
    trCsv("메모"),
  ];
  const lines = [header.map(esc).join(",")];
  rows.forEach((tx) => {
    const dirLabel = trCsv(tx.direction === "self" ? "내부" : tx.direction === "receive" ? "입금" : "출금");
    const btcSigned =
      tx.direction === "receive"
        ? (tx.abs_sats / 100_000_000).toFixed(8)
        : (-((tx.abs_sats + (tx.fee_sats || 0)) / 100_000_000)).toFixed(8);
    lines.push(
      [
        fmtTime(tx.timestamp),
        tx.block_height ? `#${tx.block_height}` : "Mempool",
        dirLabel,
        tx.txid,
        tx.source_tag || "Unknown",
        btcSigned,
        tx.fee_sats || 0,
        tx.memo || "",
      ]
        .map(esc)
        .join(",")
    );
  });
  const blob = new Blob(["\uFEFF" + lines.join("\n")], { type: "text/csv;charset=utf-8;" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  const wName = (state.activeWalletMeta?.display_name || state.activeWallet || "vault").replace(/\s+/g, "_");
  a.href = url;
  a.download = `${wName}_transactions_${new Date().toISOString().slice(0, 10)}.csv`;
  a.click();
  URL.revokeObjectURL(url);
  showToast("[CSV_EXPORT] 거래 내역 CSV 파일이 저장되었습니다.");
};

function renderTransactionsTable() {
  const q = (document.getElementById("tx-search-input")?.value || "").trim().toLowerCase();
  const tbody = document.getElementById("tx-table-body");
  tbody.innerHTML = "";

  const filtered = state.transactions.filter((tx) => {
    if (!q) return true;
    return (
      tx.txid.toLowerCase().includes(q) ||
      (tx.memo || "").toLowerCase().includes(q) ||
      (tx.source_tag || "").toLowerCase().includes(q) ||
      String(tx.block_height || "").includes(q) ||
      (tx.addresses || []).some((a) => a.toLowerCase().includes(q))
    );
  });

  const { key, dir } = state.txSort;
  filtered.sort((a, b) => {
    const va = Number(a[key] || 0);
    const vb = Number(b[key] || 0);
    return dir === "desc" ? vb - va : va - vb;
  });

  if (filtered.length === 0) {
    tbody.innerHTML = `<tr><td colspan="7" style="text-align:center;color:var(--text-muted);padding:20px;">조건에 맞는 거래 내역이 없습니다.</td></tr>`;
    return;
  }

  filtered.forEach((tx) => {
    const isRec = tx.direction === "receive";
    const isSelf = tx.direction === "self";
    const tr = document.createElement("tr");
    if (tx.is_mixed) tr.classList.add("mixed-row");
    const blkText = tx.block_height ? `#${Number(tx.block_height).toLocaleString()}` : "Mempool";

    const si = tx.self_info;
    const dirBadge = isSelf
      ? `<span class="cyber-badge badge-cyan">${escHtml(si ? si.subtype : "내부")}</span>`
      : isRec
      ? '<span class="cyber-badge badge-green">입금</span>'
      : '<span class="cyber-badge badge-crimson">출금</span>';

    let amtHtml = "";
    if (isSelf) {
      const extOut = si?.external_out_sats || 0;
      const netLoss = extOut + (tx.fee_sats || 0);
      const extText = extOut > 0 ? ` · 외부 출금 ${fmtBtc(extOut / 100_000_000)}` : "";
      const destHtml =
        si && si.dests && si.dests.length > 0
          ? si.dests
              .map(
                (d) =>
                  `<div style="font-size:10.5px;color:var(--text-muted);">→ ${d.is_change ? "거스름돈" : "입금"}${
                    d.index !== null && d.index !== undefined ? ` #${d.index}` : ""
                  } (${shortHex(d.address, 8, 5)}) <strong style="color:var(--neon-green);">${fmtBtc(d.sats / 100_000_000)}</strong></div>`
              )
              .join("")
          : "";
      amtHtml = `
        <div style="font-weight:700;color:var(--neon-crimson);">-${fmtBtc(netLoss / 100_000_000)}</div>
        <div style="font-size:11px;color:var(--text-muted);">이동 ${fmtBtc(tx.abs_sats / 100_000_000)} · <span style="color:var(--neon-orange);">수수료 ${fmtBtc((tx.fee_sats || 0) / 100_000_000)}</span>${extText}</div>
        ${destHtml}
      `;
    } else if (isRec) {
      amtHtml = `<div style="color:var(--neon-green);font-weight:700;">+${fmtBtc(tx.abs_sats / 100_000_000)}</div>`;
    } else {
      const totalSpent = tx.abs_sats + (tx.fee_sats || 0);
      const detailLine =
        tx.fee_sats > 0
          ? `<div style="font-size:11px;color:var(--text-muted);">송금 ${fmtBtc(tx.abs_sats / 100_000_000)} · <span style="color:var(--neon-orange);">수수료 ${fmtBtc(tx.fee_sats / 100_000_000)}</span></div>`
          : "";
      amtHtml = `<div style="color:var(--neon-crimson);font-weight:700;">-${fmtBtc(totalSpent / 100_000_000)}</div>${detailLine}`;
    }

    const safeTxid = escHtml(tx.txid);
    const safeTag = escHtml(tx.source_tag || "Unknown");
    tr.innerHTML = `
      <td class="mono">
        <div>${fmtTime(tx.timestamp)}</div>
        <div style="font-size:11px;color:var(--neon-cyan);">${blkText}</div>
      </td>
      <td>${dirBadge}</td>
      <td class="mono">
        <a href="javascript:void(0)" style="color:var(--neon-cyan);text-decoration:none;font-weight:700;" onclick="openTxDetailModal('${safeTxid}')">${escHtml(shortHex(tx.txid, 12, 8))}</a>
        <button class="cyber-btn sm" style="margin-left:6px;padding:2px 6px;" onclick="copyText('${safeTxid}', 'TXID')">복사</button>
      </td>
      <td>
        <span class="inline-edit-trigger" onclick="openInlineTxTag(this, '${safeTxid}', '${safeTag}')" title="클릭하여 태그 수정">
          ${tagBadgeHtml(tx.source_tag, tx.is_mixed)}
        </span>
      </td>
      <td class="mono">${amtHtml}</td>
      <td>
        <span class="inline-edit-trigger ${!tx.memo ? "muted" : ""}" onclick="openInlineTxMemo(this, '${safeTxid}')" data-memo="${escHtml(tx.memo || "")}" title="클릭하여 메모 편집">
          ${tx.memo ? escHtml(tx.memo) : "메모 추가"}
        </span>
      </td>
      <td>
        <button class="cyber-btn sm" onclick="openTxDetailModal('${safeTxid}')">상세</button>
        <button class="cyber-btn sm orange" onclick="switchTab('flow', {focusTxid: '${safeTxid}'})">Flow</button>
        ${
          (!tx.confirmations || tx.confirmations === 0) && (tx.direction === "send" || tx.direction === "self")
            ? `<button class="cyber-btn sm crimson" onclick="openRbfModal('${safeTxid}')">RBF</button>`
            : ""
        }
      </td>
    `;
    tbody.appendChild(tr);
  });
}

window.openInlineTxTag = function (el, txid, currentTag) {
  if (el.querySelector("select")) return;
  const sel = document.createElement("select");
  sel.className = "cyber-select";
  sel.style.width = "116px";
  sel.style.padding = "3px 6px";
  sel.style.fontSize = "11px";
  ["Unknown", "Non-KYC", "KYC", "P2P", "Mining", "Mixed"].forEach((t) => {
    const opt = document.createElement("option");
    opt.value = t;
    opt.textContent = t;
    if (t === currentTag) opt.selected = true;
    sel.appendChild(opt);
  });
  let saved = false;
  sel.addEventListener("change", () => {
    saved = true;
    updateTxMetaInline(txid, sel.value, null);
  });
  sel.addEventListener("blur", () => {
    if (!saved) renderTransactionsTable();
  });
  el.innerHTML = "";
  el.appendChild(sel);
  sel.focus();
};

window.openInlineTxMemo = function (el, txid) {
  if (el.querySelector("input")) return;
  const currentMemo = el.getAttribute("data-memo") || "";
  const inp = document.createElement("input");
  inp.type = "text";
  inp.className = "cyber-input";
  inp.style.width = "150px";
  inp.style.padding = "3px 8px";
  inp.style.fontSize = "11px";
  inp.value = currentMemo;
  inp.placeholder = "메모 입력 후 Enter";
  let saved = false;
  const commit = () => {
    if (saved) return;
    saved = true;
    if (inp.value !== currentMemo) {
      updateTxMetaInline(txid, null, inp.value);
    } else {
      renderTransactionsTable();
    }
  };
  inp.addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      commit();
      inp.blur();
    } else if (e.key === "Escape") {
      saved = true;
      renderTransactionsTable();
    }
  });
  inp.addEventListener("blur", commit);
  el.innerHTML = "";
  el.appendChild(inp);
  inp.focus();
};

async function updateTxMetaInline(txid, sourceTag, memo) {
  try {
    const payload = { txid };
    if (sourceTag !== null) payload.source_tag = sourceTag;
    if (memo !== null) payload.memo = memo;
    await apiCall(`/api/wallets/${encodeURIComponent(state.activeWallet)}/txs/meta`, {
      method: "POST",
      body: JSON.stringify(payload),
    });
    showToast(`[PROPAGATED] 거래 라벨 저장 및 하위 계보 전파 완료`);
    await loadTransactions();
  } catch (e) {
    showToast(`거래 메타데이터 저장 실패: ${e.message}`, true);
  }
}

async function openTxDetailModal(txid) {
  const modal = document.getElementById("modal-tx-detail");
  const body = document.getElementById("tx-detail-body");
  modal.classList.remove("hidden");
  body.innerHTML = `<div class="mono" style="padding:20px;color:var(--neon-cyan);">트랜잭션 상세 데이터를 디코딩하는 중... (${escHtml(txid)})</div>`;

  document.getElementById("btn-txmodal-open-flow").onclick = () => {
    modal.classList.add("hidden");
    switchTab("flow", { focusTxid: txid });
  };

  try {
    const d = await apiCall(`/api/wallets/${encodeURIComponent(state.activeWallet)}/transactions/${encodeURIComponent(txid)}`);
    body.innerHTML = `
      <div style="background:var(--bg-input);padding:12px;border:1px solid var(--border-mid);margin-bottom:14px;">
        <div class="hud-micro-label">TRANSACTION_ID</div>
        <div class="mono" style="font-size:13px;font-weight:700;color:var(--neon-cyan);word-break:break-all;">
          ${escHtml(d.txid)}
          <button class="cyber-btn sm" style="margin-left:8px;" onclick="copyText('${escHtml(d.txid)}', 'TXID')">복사</button>
        </div>
      </div>
      <div class="grid-3" style="margin-bottom:14px;">
        <div style="background:var(--bg-input);padding:10px;border:1px solid var(--border-dim);">
          <div class="hud-micro-label">CONFIRMATIONS / TIME</div>
          <div class="mono">${d.confirmations}회 컨펌 (${fmtTime(d.timestamp)})</div>
        </div>
        <div style="background:var(--bg-input);padding:10px;border:1px solid var(--border-dim);">
          <div class="hud-micro-label">SIZE / WEIGHT</div>
          <div class="mono">${d.vsize} vB (${d.weight} WU)</div>
        </div>
        <div style="background:var(--bg-input);padding:10px;border:1px solid var(--border-dim);">
          <div class="hud-micro-label">FEE / FEE_RATE</div>
          <div class="mono" style="color:var(--neon-orange);">${fmtSats(d.fee_sats)} (${d.fee_rate_sat_vb} sat/vB)</div>
        </div>
      </div>
      <div class="grid-2">
        <div>
          <div class="hud-micro-label" style="color:var(--neon-orange);">INPUTS (VIN: ${d.inputs.length}개 / 합계 ${fmtSats(d.total_in_sats)})</div>
          <div style="display:flex;flex-direction:column;gap:8px;max-height:280px;overflow-y:auto;">
            ${d.inputs
              .map(
                (vin) => `
              <div style="background:var(--bg-input);padding:9px;border:1px solid var(--border-dim);">
                <div style="display:flex;justify-content:space-between;align-items:center;">
                  <span class="mono" style="font-size:11px;color:var(--text-muted);">${escHtml(shortHex(vin.outpoint || vin.txid, 12, 6))}</span>
                  ${tagBadgeHtml(vin.source_tag, vin.is_mixed)}
                </div>
                <div class="mono" style="font-size:11.5px;margin-top:4px;word-break:break-all;">${escHtml(vin.address || "External / Unknown")}</div>
                <div class="mono" style="font-size:12px;font-weight:700;color:var(--neon-orange);margin-top:4px;">${fmtDualAmount(vin.sats)}</div>
              </div>
            `
              )
              .join("")}
          </div>
        </div>
        <div>
          <div class="hud-micro-label" style="color:var(--neon-green);">OUTPUTS (VOUT: ${d.outputs.length}개 / 합계 ${fmtSats(d.total_out_sats)})</div>
          <div style="display:flex;flex-direction:column;gap:8px;max-height:280px;overflow-y:auto;">
            ${d.outputs
              .map(
                (vout) => `
              <div style="background:var(--bg-input);padding:9px;border:1px solid ${
                vout.is_mine ? (vout.is_change ? "var(--neon-cyan)" : "var(--neon-green)") : "var(--border-dim)"
              };">
                <div style="display:flex;justify-content:space-between;align-items:center;">
                  <span class="mono" style="font-size:11px;">
                    #${vout.vout}
                    ${
                      vout.is_op_return
                        ? '<span class="cyber-badge badge-yellow">OP_RETURN</span>'
                        : vout.is_mine
                        ? vout.is_change
                          ? '<span class="cyber-badge badge-cyan">내 거스름돈</span>'
                          : '<span class="cyber-badge badge-green">내 입금</span>'
                        : '<span class="cyber-badge">외부 주소</span>'
                    }
                  </span>
                  ${tagBadgeHtml(vout.source_tag, vout.is_mixed)}
                </div>
                <div class="mono" style="font-size:11.5px;margin-top:4px;word-break:break-all;">${
                  vout.is_op_return
                    ? `<span style="color:var(--neon-yellow);">${escHtml(vout.op_return_text || "(empty)")}</span>`
                    : escHtml(vout.address || "Non-standard")
                }</div>
                <div class="mono" style="font-size:12px;font-weight:700;color:var(--neon-green);margin-top:4px;">${fmtDualAmount(vout.sats)}</div>
              </div>
            `
              )
              .join("")}
          </div>
        </div>
      </div>
    `;
  } catch (e) {
    if (e?.name === "AbortError") {
      modal.classList.add("hidden");
      return;
    }
    body.innerHTML = `<div class="hazard-banner">트랜잭션 조회 실패: ${escHtml(e.message)}</div>`;
  }
}

// -----------------------------
// TAB 3: RECEIVE & BIP21 QR
// -----------------------------
async function loadReceiveTab() {
  if (!state.activeWallet) return;
  try {
    const data = await apiCall(`/api/wallets/${encodeURIComponent(state.activeWallet)}/addresses`);
    state.addresses = data.addresses || [];

    renderAddressesTable();
    const targetAddr = data.next_unused_receive || state.addresses.find((a) => !a.is_change);
    if (targetAddr) {
      await selectReceiveAddressForQr(
        targetAddr.address,
        targetAddr.source_tag,
        targetAddr.memo,
        targetAddr.derivation_index,
        targetAddr.hdkeypath
      );
    }
  } catch (e) {
    if (e?.name === "AbortError") return;
    showToast(`입금 주소 목록 조회 실패: ${e.message}`, true);
  }
}

async function generateNewReceiveAddress() {
  if (!state.activeWallet) return;
  const tag = document.getElementById("rec-source-tag").value;
  const memo = document.getElementById("rec-memo-input").value.trim();
  try {
    const res = await apiCall(`/api/wallets/${encodeURIComponent(state.activeWallet)}/receive`, {
      method: "POST",
      body: JSON.stringify({ source_tag: tag, memo, force_new: true }),
    });
    const idxStr = res.derivation_index !== null && res.derivation_index !== undefined ? `#${res.derivation_index}` : "";
    showToast(`[NEW_ADDRESS] 새 미사용 주소 ${idxStr} 발급 및 태그(${tag}) 등록 완료`);
    await selectReceiveAddressForQr(res.address, res.source_tag, res.memo, res.derivation_index, res.hdkeypath);
    await loadReceiveTab();
  } catch (e) {
    showToast(`새 주소 발급 실패: ${e.message}`, true);
  }
}

function buildBip21Uri(address) {
  if (!address) return "";
  const raw = parseFloat(document.getElementById("rec-amount-btc").value || "0");
  const unit = document.getElementById("rec-amount-unit")?.value || "BTC";
  const amtBtc = unit === "SATS" ? raw / 100_000_000 : raw;
  const memo = document.getElementById("rec-memo-input").value.trim();
  const params = new URLSearchParams();
  if (amtBtc > 0) params.set("amount", amtBtc.toFixed(8));
  if (memo) params.set("label", memo);
  const qs = params.toString();
  return qs ? `bitcoin:${address}?${qs}` : `bitcoin:${address}`;
}

async function selectReceiveAddressForQr(address, tag = "Non-KYC", memo = "", derivationIndex = null, hdkeypath = "") {
  state.currentReceiveAddress = address;
  document.getElementById("rec-display-address").textContent = address;
  const idxBadge = document.getElementById("rec-index-badge");
  if (idxBadge) {
    const idxLabel = derivationIndex !== null && derivationIndex !== undefined ? `#${derivationIndex}` : "#-";
    idxBadge.textContent = hdkeypath ? `순번 ${idxLabel} (${hdkeypath})` : `순번 ${idxLabel}`;
  }
  const badge = document.getElementById("rec-current-tag-badge");
  badge.className = `cyber-badge tag-${tag || "Unknown"}`;
  badge.textContent = tag || "Unknown";
  document.getElementById("rec-memo-input").value = memo || "";
  await refreshReceiveQr();
}

async function refreshReceiveQr() {
  if (!state.currentReceiveAddress) return;
  const uri = buildBip21Uri(state.currentReceiveAddress);
  document.getElementById("rec-bip21-uri").textContent = uri;
  try {
    const qr = await apiCall(`/api/qr?data=${encodeURIComponent(uri)}`);
    const img = document.getElementById("rec-qr-img");
    const ph = document.getElementById("rec-qr-placeholder");
    if (qr.data_url) {
      img.src = qr.data_url;
      img.style.display = "block";
      ph.style.display = "none";
    }
  } catch (e) {
    console.warn("QR generation error:", e);
  }
}

function renderAddressesTable() {
  const tbody = document.getElementById("rec-addresses-body");
  tbody.innerHTML = "";
  if (state.addresses.length === 0) {
    tbody.innerHTML = `<tr><td colspan="6" style="text-align:center;color:var(--text-muted);padding:18px;">발급된 주소 내역이 없습니다.</td></tr>`;
    return;
  }
  state.addresses.forEach((item) => {
    const tr = document.createElement("tr");
    const idxLabel = item.derivation_index !== null && item.derivation_index !== undefined ? `#${item.derivation_index}` : "";
    const isUsed = item.tx_count > 0;
    if (isUsed) tr.style.opacity = "0.75";
    tr.innerHTML = `
      <td>
        <span class="cyber-badge ${item.is_change ? "badge-cyan" : "badge-orange"}">
          ${item.is_change ? "거스름돈" : "입금"} ${idxLabel}
        </span>
        <span class="cyber-badge ${isUsed ? "tag-Unknown" : "badge-green"}" style="font-size:9.5px;margin-left:4px;">
          ${isUsed ? "사용됨" : "미사용"}
        </span>
      </td>
      <td class="mono">
        <a href="javascript:void(0)" class="addr-qr-link" style="color:var(--neon-cyan);text-decoration:none;">
          ${escHtml(item.address)}
        </a>
        <button class="cyber-btn sm addr-copy-btn" style="margin-left:6px;padding:2px 6px;">복사</button>
      </td>
      <td>${tagBadgeHtml(item.source_tag)}</td>
      <td>${escHtml(item.memo) || "-"}</td>
      <td class="mono" style="color:${item.received_sats > 0 ? "var(--neon-green)" : "var(--text-muted)"};">
        ${fmtDualAmount(item.received_sats)}
      </td>
      <td class="mono">${item.tx_count}건</td>
    `;
    const link = tr.querySelector(".addr-qr-link");
    if (link) {
      link.addEventListener("click", () => {
        selectReceiveAddressForQr(
          item.address,
          item.source_tag,
          item.memo || "",
          item.derivation_index ?? null,
          item.hdkeypath || ""
        );
      });
    }
    const copyBtn = tr.querySelector(".addr-copy-btn");
    if (copyBtn) {
      copyBtn.addEventListener("click", () => copyText(item.address, "주소"));
    }
    tbody.appendChild(tr);
  });
}

// -----------------------------
// TAB 4: UTXO VAULT & COIN CONTROL
// -----------------------------
async function loadUtxos() {
  if (!state.activeWallet) return;
  try {
    const data = await apiCall(`/api/wallets/${encodeURIComponent(state.activeWallet)}/utxos`);
    state.utxos = data.utxos || [];
    renderUtxosTable();
  } catch (e) {
    if (e?.name === "AbortError") return;
    showToast(`UTXO 목록 조회 실패: ${e.message}`, true);
  }
}

function updateUtxoCoinControlSummary() {
  const sumEl = document.getElementById("utxo-selected-summary");
  const warnEl = document.getElementById("utxo-coincontrol-warning");

  let totalSats = 0;
  const tags = new Set();
  let hasMixed = false;

  state.utxos.forEach((u) => {
    if (state.selectedOutpoints.has(u.outpoint)) {
      totalSats += u.sats;
      if (u.is_mixed || u.source_tag === "Mixed") hasMixed = true;
      else if (u.source_tag && u.source_tag !== "Unknown") tags.add(u.source_tag);
    }
  });

  sumEl.textContent = `선택됨: ${state.selectedOutpoints.size}개 (${fmtDualAmount(totalSats)})`;

  if (hasMixed || tags.size > 1) {
    const tStr = Array.from(tags).concat(hasMixed ? ["Mixed"] : []).join(" + ");
    warnEl.classList.remove("hidden");
    warnEl.textContent = `[경고: 자금 혼합 오염] 선택한 UTXO에 서로 다른 출처 태그(${tStr})가 함께 포함되어 있습니다. 병합 송금 시 온체인 공통 입력 휴리스틱(CIOH)으로 두 자금의 연결성이 노출됩니다.`;
  } else {
    warnEl.classList.add("hidden");
  }
}

window.setUtxoSort = function (key) {
  if (state.utxoSort.key === key) {
    state.utxoSort.dir = state.utxoSort.dir === "desc" ? "asc" : "desc";
  } else {
    state.utxoSort.key = key;
    state.utxoSort.dir = "desc";
  }
  const labels = { sats: "금액 (sats / BTC)", timestamp: "일시 / 블록" };
  document.querySelectorAll(".utxo-sort-th").forEach((th) => {
    const k = th.dataset.sort;
    const active = k === state.utxoSort.key;
    th.style.color = active ? "var(--neon-cyan)" : "";
    th.textContent = active ? `${labels[k]} ${state.utxoSort.dir === "desc" ? "▼" : "▲"}` : labels[k];
  });
  renderUtxosTable();
};

function renderUtxosTable() {
  const tbody = document.getElementById("utxo-table-body");
  tbody.innerHTML = "";
  updateUtxoCoinControlSummary();

  if (state.utxos.length === 0) {
    tbody.innerHTML = `<tr><td colspan="9" style="text-align:center;color:var(--text-muted);padding:20px;">보유 중인 UTXO가 없습니다.</td></tr>`;
    return;
  }

  const { key, dir } = state.utxoSort;
  const sortedUtxos = [...state.utxos].sort((a, b) => {
    const va = Number(a[key] || 0);
    const vb = Number(b[key] || 0);
    return dir === "desc" ? vb - va : va - vb;
  });

  sortedUtxos.forEach((u) => {
    const tr = document.createElement("tr");
    if (u.frozen) tr.classList.add("frozen-row");
    else if (u.is_mixed) tr.classList.add("mixed-row");

    const checked = state.selectedOutpoints.has(u.outpoint) ? "checked" : "";
    const disabled = u.frozen ? "disabled" : "";
    const blkText = u.block_height ? `#${Number(u.block_height).toLocaleString()}` : "Mempool";

    const safeOp = escHtml(u.outpoint);
    const safeTxid = escHtml(u.txid);
    const safeTag = escHtml(u.source_tag || "Unknown");
    tr.innerHTML = `
      <td>
        <input type="checkbox" ${checked} ${disabled}
          onchange="toggleSelectUtxo('${safeOp}', this.checked)" />
      </td>
      <td>
        ${
          u.frozen
            ? '<span class="cyber-badge badge-crimson">FROZEN</span>'
            : u.is_mixed
            ? '<span class="cyber-badge badge-yellow">MIXED</span>'
            : '<span class="cyber-badge badge-green">ACTIVE</span>'
        }
      </td>
      <td class="mono">
        <div>${fmtTime(u.timestamp)}</div>
        <div style="font-size:11px;color:var(--neon-cyan);">${blkText}</div>
      </td>
      <td class="mono">
        <a href="javascript:void(0)" style="color:var(--neon-cyan);text-decoration:none;" title="${safeOp}" onclick="openTxDetailModal('${safeTxid}')">${escHtml(shortHex(u.txid, 10, 6))}:${u.vout}</a>
      </td>
      <td class="mono">
        <div>${escHtml(shortHex(u.address, 12, 8))}</div>
        <span class="cyber-badge ${u.is_change ? "badge-cyan" : "badge-orange"}">
          ${u.is_change ? "거스름돈" : "입금"}${u.derivation_index !== null && u.derivation_index !== undefined ? " #" + u.derivation_index : ""}
        </span>
      </td>
      <td>
        <div style="display:flex;align-items:center;gap:6px;">
          <span class="inline-edit-trigger" onclick="openInlineUtxoTag(this, '${safeOp}', '${safeTag}')" title="클릭하여 태그 수정">
            ${tagBadgeHtml(u.source_tag, u.is_mixed)}
          </span>
          ${u.inherited_from ? `<span class="mono" style="font-size:11px;color:var(--neon-yellow);" title="상속 계보: ${escHtml(u.inherited_from)}">↳상속</span>` : ""}
        </div>
      </td>
      <td>
        <span class="inline-edit-trigger ${!u.memo ? "muted" : ""}" onclick="openInlineUtxoMemo(this, '${safeOp}')" data-memo="${escHtml(u.memo || "")}" title="클릭하여 메모 편집">
          ${u.memo ? escHtml(u.memo) : "메모 추가"}
        </span>
      </td>
      <td class="mono" style="font-weight:700;color:var(--neon-green);">
        <div>${fmtSats(u.sats)}</div>
        <div style="font-size:11px;color:var(--text-muted);">${fmtBtc(u.btc)}</div>
      </td>
      <td>
        <div style="display:flex;gap:6px;">
          <button class="cyber-btn sm ${u.frozen ? "" : "crimson"}"
            onclick="updateUtxoMetaInline('${safeOp}', null, null, ${!u.frozen})">
            ${u.frozen ? "해제" : "동결"}
          </button>
          <button class="cyber-btn sm orange"
            onclick="switchTab('flow', {focusOutpoint: '${safeOp}'})">
            Flow
          </button>
        </div>
      </td>
    `;
    tbody.appendChild(tr);
  });
}

window.openInlineUtxoTag = function (el, outpoint, currentTag) {
  if (el.querySelector("select")) return;
  const sel = document.createElement("select");
  sel.className = "cyber-select";
  sel.style.width = "116px";
  sel.style.padding = "3px 6px";
  sel.style.fontSize = "11px";
  ["Unknown", "Non-KYC", "KYC", "P2P", "Mining", "Mixed"].forEach((t) => {
    const opt = document.createElement("option");
    opt.value = t;
    opt.textContent = t;
    if (t === currentTag) opt.selected = true;
    sel.appendChild(opt);
  });
  let saved = false;
  sel.addEventListener("change", () => {
    saved = true;
    updateUtxoMetaInline(outpoint, sel.value, null, null);
  });
  sel.addEventListener("blur", () => {
    if (!saved) renderUtxosTable();
  });
  el.innerHTML = "";
  el.appendChild(sel);
  sel.focus();
};

window.openInlineUtxoMemo = function (el, outpoint) {
  if (el.querySelector("input")) return;
  const currentMemo = el.getAttribute("data-memo") || "";
  const inp = document.createElement("input");
  inp.type = "text";
  inp.className = "cyber-input";
  inp.style.width = "145px";
  inp.style.padding = "3px 8px";
  inp.style.fontSize = "11px";
  inp.value = currentMemo;
  inp.placeholder = "메모 입력 후 Enter";
  let saved = false;
  const commit = () => {
    if (saved) return;
    saved = true;
    if (inp.value !== currentMemo) {
      updateUtxoMetaInline(outpoint, null, inp.value, null);
    } else {
      renderUtxosTable();
    }
  };
  inp.addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      commit();
      inp.blur();
    } else if (e.key === "Escape") {
      saved = true;
      renderUtxosTable();
    }
  });
  inp.addEventListener("blur", commit);
  el.innerHTML = "";
  el.appendChild(inp);
  inp.focus();
};

function toggleSelectUtxo(outpoint, isChecked) {
  if (isChecked) state.selectedOutpoints.add(outpoint);
  else state.selectedOutpoints.delete(outpoint);
  updateUtxoCoinControlSummary();
}

async function updateUtxoMetaInline(outpoint, sourceTag, memo, frozen) {
  try {
    const payload = { outpoint };
    if (sourceTag !== null) payload.source_tag = sourceTag;
    if (memo !== null) payload.memo = memo;
    if (frozen !== null) {
      payload.frozen = frozen;
      if (frozen) state.selectedOutpoints.delete(outpoint);
    }
    await apiCall(`/api/wallets/${encodeURIComponent(state.activeWallet)}/utxos/meta`, {
      method: "POST",
      body: JSON.stringify(payload),
    });
    showToast(`[UTXO_UPDATED] 메타데이터 저장 및 하위 계보 자동 전파 완료`);
    if (state.activeTab === "utxos") await loadUtxos();
    if (state.activeTab === "flow") await loadFlowGraph(state.flow.focusOutpoint, state.flow.focusTxid);
  } catch (e) {
    showToast(`UTXO 업데이트 실패: ${e.message}`, true);
  }
}

let reshapeMode = "equal";
let reshapeCustomBtc = ["0.001"];

function getSelectedUtxoTotalSats() {
  let sum = 0;
  state.utxos.forEach((u) => {
    if (state.selectedOutpoints.has(u.outpoint)) sum += u.sats;
  });
  return sum;
}

function openReshapeModal() {
  if (state.selectedOutpoints.size === 0) {
    showToast("재구성할 UTXO를 1개 이상 선택하세요.", true);
    return;
  }
  const totalSats = getSelectedUtxoTotalSats();
  document.getElementById("reshape-summary").textContent = `선택된 UTXO ${state.selectedOutpoints.size}개 · 총합 ${fmtDualAmount(totalSats)}`;

  const medFee = state.nodeStatus?.fees?.medium || 6.0;
  document.getElementById("reshape-feerate-slider").value = medFee;
  document.getElementById("reshape-feerate-val").textContent = medFee;

  reshapeCustomBtc = ["0.00100000"];
  renderReshapeCustomRows();
  switchReshapeMode(state.selectedOutpoints.size > 1 ? "consolidate" : "equal");
  document.getElementById("modal-reshape-utxos").classList.remove("hidden");
}

window.switchReshapeMode = function (mode) {
  reshapeMode = mode;
  ["consolidate", "equal", "custom"].forEach((m) => {
    document.getElementById(`reshape-tab-${m}`).classList.toggle("primary", m === mode);
    document.getElementById(`reshape-pane-${m}`).classList.toggle("hidden", m !== mode);
  });
  updateReshapePreview();
};

function renderReshapeCustomRows() {
  const box = document.getElementById("reshape-custom-rows");
  box.innerHTML = "";
  reshapeCustomBtc.forEach((val, idx) => {
    const row = document.createElement("div");
    row.style.cssText = "display:flex;gap:8px;align-items:center;";
    row.innerHTML = `
      <span class="mono" style="width:28px;color:var(--text-muted);">#${idx + 1}</span>
      <input type="number" step="0.00000001" min="0" class="cyber-input" value="${val}"
        oninput="reshapeCustomBtc[${idx}]=this.value; updateReshapePreview();" placeholder="BTC 수량" />
      ${
        reshapeCustomBtc.length > 1
          ? `<button type="button" class="cyber-btn sm crimson" onclick="removeReshapeCustomRow(${idx})">✕</button>`
          : ""
      }
    `;
    box.appendChild(row);
  });
}

window.addReshapeCustomRow = function () {
  reshapeCustomBtc.push("0.00100000");
  renderReshapeCustomRows();
  updateReshapePreview();
};

window.removeReshapeCustomRow = function (idx) {
  reshapeCustomBtc.splice(idx, 1);
  renderReshapeCustomRows();
  updateReshapePreview();
};

window.updateReshapePreview = function () {
  const totalSats = getSelectedUtxoTotalSats();
  const feeRate = parseFloat(document.getElementById("reshape-feerate-slider").value || "6");
  const inCount = state.selectedOutpoints.size;

  if (reshapeMode === "equal") {
    const n = Math.max(2, Math.min(20, parseInt(document.getElementById("reshape-split-count").value || "2", 10)));
    const estFee = Math.round((inCount * 68 + n * 34 + 12) * feeRate) + 50;
    const each = Math.max(0, Math.floor((totalSats - estFee) / n));
    document.getElementById("reshape-equal-preview").textContent =
      `예상 결과: 각 ${fmtDualAmount(each)} × ${n}개 (예상 수수료 약 ${fmtSats(estFee)})`;
  } else if (reshapeMode === "custom") {
    const customSats = reshapeCustomBtc.reduce((acc, v) => acc + Math.round(parseFloat(v || "0") * 100_000_000), 0);
    const estFee = Math.round((inCount * 68 + (reshapeCustomBtc.length + 1) * 34 + 12) * feeRate) + 50;
    const rem = totalSats - customSats - estFee;
    document.getElementById("reshape-custom-preview").textContent =
      rem >= 0
        ? `지정 합계: ${fmtSats(customSats)} · 거스름돈 UTXO: 약 ${fmtSats(rem)} (예상 수수료 약 ${fmtSats(estFee)})`
        : `[경고] 지정 합계가 선택된 총액보다 ${fmtSats(Math.abs(rem))} 초과했습니다.`;
  }
};

async function submitReshapeUtxos() {
  const feeRate = parseFloat(document.getElementById("reshape-feerate-slider").value || "6");
  const splitCount = parseInt(document.getElementById("reshape-split-count").value || "2", 10);
  const customSats = reshapeCustomBtc.map((v) => Math.round(parseFloat(v || "0") * 100_000_000));

  try {
    const res = await apiCall(`/api/wallets/${encodeURIComponent(state.activeWallet)}/utxos/reshape`, {
      method: "POST",
      body: JSON.stringify({
        selected_outpoints: Array.from(state.selectedOutpoints),
        mode: reshapeMode,
        split_count: splitCount,
        custom_amounts_sats: customSats,
        fee_rate_sat_vb: feeRate,
      }),
    });

    document.getElementById("modal-reshape-utxos").classList.add("hidden");
    state.unsignedPsbt = res;
    state.psbtStep = 2;
    await switchTab("psbt");

    document.getElementById("psbt-unsigned-b64").value = res.psbt_base64;
    document.getElementById("psbt-created-fee-info").textContent =
      `수수료 ${fmtSats(res.fee_sats)} (${res.effective_fee_rate} sat/vB, ${res.vsize} vB)`;

    renderStep2PsbtQr(res);

    renderPsbtPreviewCard({
      title: "UTXO 재구성 PSBT 입출력 미리보기",
      inputs: res.inputs,
      outputs: res.outputs,
      fee_sats: res.fee_sats,
      vsize: res.vsize,
      fee_rate: res.effective_fee_rate,
    });
    showToast("[RESHAPE_PSBT] UTXO 재구성 PSBT가 생성되었습니다. 서명 후 브로드캐스트하세요.");
  } catch (e) {
    showToast(`UTXO 재구성 실패: ${e.message}`, true);
  }
}

// -----------------------------
// TAB 5: UTXO FLOW — NATIVE SVG CYBERPUNK NEURAL DAG ENGINE
// -----------------------------
const NODE_W = 248;
const NODE_H = 104;
const COL_GAP = 340;
const ROW_GAP = 132;

async function loadFlowGraph(focusOutpoint = null, focusTxid = null) {
  if (!state.activeWallet) return;
  state.flow.focusOutpoint = focusOutpoint;
  state.flow.focusTxid = focusTxid;

  const focusBadge = document.getElementById("flow-focus-indicator");
  const clearBtn = document.getElementById("btn-flow-clear-focus");
  if (focusOutpoint || focusTxid) {
    focusBadge.classList.remove("hidden");
    clearBtn.classList.remove("hidden");
    focusBadge.textContent = focusOutpoint
      ? `FOCUS UTXO: ${shortHex(focusOutpoint, 10, 6)}`
      : `FOCUS TX: ${shortHex(focusTxid, 10, 6)}`;
  } else {
    focusBadge.classList.add("hidden");
    clearBtn.classList.add("hidden");
  }

  try {
    const qs = new URLSearchParams();
    if (focusOutpoint) qs.set("focus_outpoint", focusOutpoint);
    if (focusTxid) qs.set("focus_txid", focusTxid);
    const data = await apiCall(
      `/api/wallets/${encodeURIComponent(state.activeWallet)}/flow?${qs.toString()}`
    );
    state.flow.nodes = data.nodes || [];
    state.flow.edges = data.edges || [];

    // Populate Transaction Lineage Selector (#flow-tx-select)
    const txSel = document.getElementById("flow-tx-select");
    const txNodes = state.flow.nodes
      .filter((n) => n.kind === "tx")
      .sort((a, b) => (b.timestamp || 0) - (a.timestamp || 0));

    if (txSel) {
      txSel.innerHTML = `<option value="ALL">전체 거래 흐름 보기 (${txNodes.length}건)</option>`;
      txNodes.forEach((tn) => {
        const opt = document.createElement("option");
        opt.value = tn.txid;
        const blkStr = tn.block_height ? `#${Number(tn.block_height).toLocaleString()}` : "Mempool";
        opt.textContent = `${blkStr} · ${fmtTime(tn.timestamp).slice(0, 10)} · ${shortHex(tn.txid, 8, 4)}`;
        txSel.appendChild(opt);
      });
    }

    if (focusOutpoint) {
      state.flow.selectedNodeId = `out:${focusOutpoint}`;
      const fNode = state.flow.nodes.find((n) => n.id === state.flow.selectedNodeId);
      state.flow.selectedTxFilter = fNode?.txid || "ALL";
    } else if (focusTxid) {
      state.flow.selectedNodeId = `tx:${focusTxid}`;
      state.flow.selectedTxFilter = focusTxid;
    } else {
      state.flow.selectedTxFilter = "ALL";
    }
    if (txSel) txSel.value = state.flow.selectedTxFilter;

    layoutAndRenderDAG(true);
    updateFlowInspector();
  } catch (e) {
    if (e?.name === "AbortError") return;
    showToast(`UTXO Flow 그래프 로드 실패: ${e.message}`, true);
  }
}

function _buildFlowAdj(nodes, edges) {
  const nodeMap = new Map();
  const parentsMap = new Map();
  const childrenMap = new Map();
  for (let i = 0; i < nodes.length; i++) {
    const id = nodes[i].id;
    nodeMap.set(id, nodes[i]);
    parentsMap.set(id, []);
    childrenMap.set(id, []);
  }
  for (let i = 0; i < edges.length; i++) {
    const e = edges[i];
    if (nodeMap.has(e.source) && nodeMap.has(e.target)) {
      childrenMap.get(e.source).push(e.target);
      parentsMap.get(e.target).push(e.source);
    }
  }
  return { nodeMap, parentsMap, childrenMap };
}

function getConnectedLineageSet(startIds, adjOrEdges) {
  let parentsMap;
  let childrenMap;
  if (Array.isArray(adjOrEdges)) {
    parentsMap = new Map();
    childrenMap = new Map();
    for (let i = 0; i < adjOrEdges.length; i++) {
      const e = adjOrEdges[i];
      if (!childrenMap.has(e.source)) childrenMap.set(e.source, []);
      childrenMap.get(e.source).push(e.target);
      if (!parentsMap.has(e.target)) parentsMap.set(e.target, []);
      parentsMap.get(e.target).push(e.source);
    }
  } else {
    parentsMap = adjOrEdges.parentsMap;
    childrenMap = adjOrEdges.childrenMap;
  }

  const seeds = Array.isArray(startIds) ? startIds : [startIds];
  const visited = new Set(seeds);

  // Upstream ancestors (single multi-source BFS)
  const upQ = [...seeds];
  for (let head = 0; head < upQ.length; head++) {
    const cur = upQ[head];
    const pList = parentsMap.get(cur) || [];
    for (let i = 0; i < pList.length; i++) {
      const nb = pList[i];
      if (!visited.has(nb)) {
        visited.add(nb);
        upQ.push(nb);
      }
    }
  }

  // Downstream descendants (single multi-source BFS)
  const downQ = [...seeds];
  for (let head = 0; head < downQ.length; head++) {
    const cur = downQ[head];
    const cList = childrenMap.get(cur) || [];
    for (let i = 0; i < cList.length; i++) {
      const nb = cList[i];
      if (!visited.has(nb)) {
        visited.add(nb);
        downQ.push(nb);
      }
    }
  }
  return visited;
}

function _computeFlowHighlightSet(nodes, adj) {
  if (state.flow.selectedNodeId && adj.nodeMap.has(state.flow.selectedNodeId)) {
    return getConnectedLineageSet(state.flow.selectedNodeId, adj);
  }
  if (state.flow.filter !== "ALL") {
    const seeds = [];
    for (let i = 0; i < nodes.length; i++) {
      const n = nodes[i];
      const match =
        (state.flow.filter === "UNSPENT" && n.is_unspent) ||
        (state.flow.filter === "Mixed" && (n.is_mixed || n.source_tag === "Mixed")) ||
        n.source_tag === state.flow.filter;
      if (match) seeds.push(n.id);
    }
    return seeds.length > 0 ? getConnectedLineageSet(seeds, adj) : new Set();
  }
  return null;
}

function updateFlowSelectionHighlight() {
  const nodes = state.flow.visibleNodes || [];
  const adj = state.flow._visibleAdj;
  if (!adj) return;
  const highlightedSet = _computeFlowHighlightSet(nodes, adj);
  const edgesLayer = document.getElementById("flow-edges-layer");
  const nodesLayer = document.getElementById("flow-nodes-layer");
  if (edgesLayer) {
    edgesLayer.querySelectorAll(".dag-edge").forEach((path) => {
      const src = path.getAttribute("data-src");
      const dst = path.getAttribute("data-dst");
      const isDimmed = Boolean(highlightedSet && (!highlightedSet.has(src) || !highlightedSet.has(dst)));
      path.classList.toggle("dimmed", isDimmed);
    });
  }
  if (nodesLayer) {
    nodesLayer.querySelectorAll(".dag-node-group").forEach((g) => {
      const id = g.getAttribute("data-node-id");
      const isSelected = state.flow.selectedNodeId === id;
      const isDimmed = Boolean(highlightedSet && !highlightedSet.has(id));
      g.classList.toggle("selected", isSelected);
      g.classList.toggle("dimmed", isDimmed);
      const frame = g.querySelector(".node-outer-frame");
      if (frame) {
        const n = adj.nodeMap.get(id);
        frame.setAttribute("stroke-width", isSelected ? "2.6" : n?.kind === "tx" ? "2" : "1.5");
      }
    });
  }
}

function computeSugiyamaLayout(nodes, edges) {
  if (nodes.length === 0) return;

  const nodeMap = new Map();
  nodes.forEach((n) => nodeMap.set(n.id, n));

  const inDegree = new Map();
  const parents = new Map();
  const children = new Map();
  nodes.forEach((n) => {
    inDegree.set(n.id, 0);
    parents.set(n.id, []);
    children.set(n.id, []);
  });

  edges.forEach((e) => {
    if (nodeMap.has(e.source) && nodeMap.has(e.target)) {
      inDegree.set(e.target, (inDegree.get(e.target) || 0) + 1);
      parents.get(e.target).push(e.source);
      children.get(e.source).push(e.target);
    }
  });

  // Longest-path rank assignment (Left = Past inputs, Right = Future outputs)
  const rank = new Map();
  nodes.forEach((n) => rank.set(n.id, 0));

  for (let iter = 0; iter < nodes.length + 6; iter++) {
    let changed = false;
    edges.forEach((e) => {
      if (!nodeMap.has(e.source) || !nodeMap.has(e.target)) return;
      const rSrc = rank.get(e.source) || 0;
      const rDst = rank.get(e.target) || 0;
      if (rDst <= rSrc) {
        rank.set(e.target, rSrc + 1);
        changed = true;
      }
    });
    if (!changed) break;
  }

  // Pull dangling inputs snug to their immediate target transaction (target_rank - 1)
  nodes.forEach((n) => {
    const pList = parents.get(n.id) || [];
    const cList = children.get(n.id) || [];
    if (pList.length === 0 && cList.length > 0) {
      const minChildRank = Math.min(...cList.map((cid) => rank.get(cid) || 1));
      rank.set(n.id, Math.max(0, minChildRank - 1));
    }
  });

  // Group by rank column
  const cols = new Map();
  nodes.forEach((n) => {
    const r = rank.get(n.id) || 0;
    if (!cols.has(r)) cols.set(r, []);
    cols.get(r).push(n);
  });

  const sortedRanks = Array.from(cols.keys()).sort((a, b) => a - b);

  // Initial vertical order within each column
  sortedRanks.forEach((r) => {
    const list = cols.get(r);
    list.sort((a, b) => {
      if (a.txid === b.txid && a.vout !== undefined && b.vout !== undefined) {
        return a.vout - b.vout;
      }
      return (a.timestamp || 0) - (b.timestamp || 0);
    });
    list.forEach((n, idx) => {
      n.colIndex = r;
      n.rowIndex = idx;
    });
  });

  // Barycenter heuristic sweep (forward & backward) to minimize edge crossings
  for (let sweep = 0; sweep < 3; sweep++) {
    sortedRanks.forEach((r) => {
      const list = cols.get(r);
      list.forEach((n) => {
        const pList = parents.get(n.id) || [];
        if (pList.length > 0) {
          const avg = pList.reduce((acc, pid) => acc + (nodeMap.get(pid)?.rowIndex ?? 0), 0) / pList.length;
          n.bary = avg + (n.vout || 0) * 0.01;
        } else {
          n.bary = n.rowIndex;
        }
      });
      list.sort((a, b) => a.bary - b.bary);
      list.forEach((n, idx) => (n.rowIndex = idx));
    });
  }

  // Center columns vertically relative to the tallest column
  const maxRows = Math.max(...sortedRanks.map((r) => cols.get(r).length), 1);
  const totalHeight = maxRows * ROW_GAP;

  sortedRanks.forEach((r, normColIdx) => {
    const list = cols.get(r);
    const colHeight = list.length * ROW_GAP;
    const topOffset = Math.max(20, (totalHeight - colHeight) / 2);
    list.forEach((n, idx) => {
      n.x = 40 + normColIdx * COL_GAP;
      n.y = topOffset + idx * ROW_GAP;
    });
  });
}

function getActiveTheme() {
  return document.body.dataset.theme || "cyberpunk";
}

function isLightPastelTheme() {
  const t = getActiveTheme();
  return t === "dawn-silk" || t === "cloud-peach";
}

function applyTheme(themeName) {
  const t = themeName || "dawn-silk";
  document.body.dataset.theme = t;
  localStorage.setItem("cyberwatch_theme", t);
  const sel = document.getElementById("theme-select");
  if (sel && sel.value !== t) sel.value = t;
  if (state.activeTab === "flow") {
    layoutAndRenderDAG(false);
    updateFlowInspector();
  }
}

function getNodeVisualTheme(n) {
  const t = getActiveTheme();
  const isLight = isLightPastelTheme();
  const mainText = isLight ? "#232136" : "#E4E6F0";

  if (t === "cyberpunk") {
    if (n.kind === "tx") {
      if (n.is_mixed || n.source_tag === "Mixed")
        return { stroke: "#FCEB00", bg: "#171408", headerBg: "#2B250C", roleText: "TX // MIXED", textCol: "#FCEB00", mainText };
      return { stroke: "#00F0FF", bg: "#0B1220", headerBg: "#122138", roleText: "TX // TRANSACTION", textCol: "#7CE8FF", mainText };
    }
    if (n.kind === "coinbase") return { stroke: "#FF9900", bg: "#191108", headerBg: "#2D1E0B", roleText: "COINBASE // MINING", textCol: "#FFB347", mainText };
    if (n.frozen) return { stroke: "#FF2A6D", bg: "#1B0B14", headerBg: "#331224", roleText: "FROZEN // UTXO", textCol: "#FF6B9B", mainText };
    if (n.is_mixed || n.source_tag === "Mixed") return { stroke: "#FCEB00", bg: "#171408", headerBg: "#2B250C", roleText: "MIXED // CONTAMINATED", textCol: "#FCEB00", mainText };
    if (n.is_unspent) return { stroke: "#00FF9D", bg: "#081915", headerBg: "#0F2E26", roleText: n.is_change ? "UTXO // CHANGE (UNSPENT)" : "UTXO // ACTIVE (UNSPENT)", textCol: "#00FF9D", mainText, doubleBorder: true };
    if (n.role === "wallet_change") return { stroke: "#00F0FF", bg: "#091824", headerBg: "#112B40", roleText: "CHANGE // INTERNAL (/1/*)", textCol: "#5CEBFF", mainText };
    if (n.role === "wallet_receive") return { stroke: "#FF9900", bg: "#191209", headerBg: "#2E200E", roleText: "RECEIVE // DEPOSIT (/0/*)", textCol: "#FFB347", mainText };
    return { stroke: "#475874", bg: "#0E1422", headerBg: "#182238", roleText: n.role === "external_input" ? "EXT_IN // PREVIOUS" : "EXT_OUT // EXTERNAL", textCol: "#94A3B8", mainText };
  }

  if (t === "cloud-peach") {
    if (n.kind === "tx") {
      if (n.is_mixed || n.source_tag === "Mixed")
        return { stroke: "#D4932A", bg: "#FDF8EE", headerBg: "#FAECD0", roleText: "TX // MIXED", textCol: "#A86E14", mainText };
      return { stroke: "#7C6F64", bg: "#F7F3EE", headerBg: "#EAE2D7", roleText: "TX // TRANSACTION", textCol: "#5E5248", mainText };
    }
    if (n.kind === "coinbase") return { stroke: "#E07A5F", bg: "#FDF6F3", headerBg: "#FAE4DD", roleText: "COINBASE // MINING", textCol: "#BA5238", mainText };
    if (n.frozen) return { stroke: "#D15B5B", bg: "#FDF4F4", headerBg: "#F9E0E0", roleText: "FROZEN // UTXO", textCol: "#A83B3B", mainText };
    if (n.is_mixed || n.source_tag === "Mixed") return { stroke: "#D4932A", bg: "#FDF8EE", headerBg: "#FAECD0", roleText: "MIXED // CONTAMINATED", textCol: "#A86E14", mainText };
    if (n.is_unspent) return { stroke: "#5B9A6E", bg: "#F4FAF6", headerBg: "#DFF0E4", roleText: n.is_change ? "UTXO // CHANGE (UNSPENT)" : "UTXO // ACTIVE (UNSPENT)", textCol: "#3B754D", mainText, doubleBorder: true };
    if (n.role === "wallet_change") return { stroke: "#0D9488", bg: "#F0FDFA", headerBg: "#CCFBF1", roleText: "CHANGE // INTERNAL (/1/*)", textCol: "#0F766E", mainText };
    if (n.role === "wallet_receive") return { stroke: "#E07A5F", bg: "#FDF6F3", headerBg: "#FAE4DD", roleText: "RECEIVE // DEPOSIT (/0/*)", textCol: "#BA5238", mainText };
    return { stroke: "#A89F95", bg: "#FCF8F5", headerBg: "#F2E8DF", roleText: n.role === "external_input" ? "EXT_IN // PREVIOUS" : "EXT_OUT // EXTERNAL", textCol: "#706459", mainText };
  }

  if (t === "twilight-velvet") {
    if (n.kind === "tx") {
      if (n.is_mixed || n.source_tag === "Mixed")
        return { stroke: "#F9E2AF", bg: "#292623", headerBg: "#3B352B", roleText: "TX // MIXED", textCol: "#F9E2AF", mainText };
      return { stroke: "#94A3B8", bg: "#1E2433", headerBg: "#2A3247", roleText: "TX // TRANSACTION", textCol: "#CBD5E1", mainText };
    }
    if (n.kind === "coinbase") return { stroke: "#FAB387", bg: "#2B2424", headerBg: "#3D302D", roleText: "COINBASE // MINING", textCol: "#FAB387", mainText };
    if (n.frozen) return { stroke: "#F38BA8", bg: "#2C2029", headerBg: "#402A37", roleText: "FROZEN // UTXO", textCol: "#F38BA8", mainText };
    if (n.is_mixed || n.source_tag === "Mixed") return { stroke: "#F9E2AF", bg: "#292623", headerBg: "#3B352B", roleText: "MIXED // CONTAMINATED", textCol: "#F9E2AF", mainText };
    if (n.is_unspent) return { stroke: "#A6E3A1", bg: "#1E2B26", headerBg: "#293D34", roleText: n.is_change ? "UTXO // CHANGE (UNSPENT)" : "UTXO // ACTIVE (UNSPENT)", textCol: "#A6E3A1", mainText, doubleBorder: true };
    if (n.role === "wallet_change") return { stroke: "#2DD4BF", bg: "#172A2E", headerBg: "#1F3B40", roleText: "CHANGE // INTERNAL (/1/*)", textCol: "#5EEAD4", mainText };
    if (n.role === "wallet_receive") return { stroke: "#FAB387", bg: "#2B2424", headerBg: "#3D302D", roleText: "RECEIVE // DEPOSIT (/0/*)", textCol: "#FAB387", mainText };
    return { stroke: "#585E7A", bg: "#202434", headerBg: "#2B3045", roleText: n.role === "external_input" ? "EXT_IN // PREVIOUS" : "EXT_OUT // EXTERNAL", textCol: "#A6ADC8", mainText };
  }

  // Default: dawn-silk
  if (n.kind === "tx") {
    if (n.is_mixed || n.source_tag === "Mixed")
      return { stroke: "#D99B16", bg: "#FEF9EC", headerBg: "#FDEFC8", roleText: "TX // MIXED", textCol: "#B47B09", mainText };
    return { stroke: "#64748B", bg: "#F4F6FA", headerBg: "#E2E8F0", roleText: "TX // TRANSACTION", textCol: "#475569", mainText };
  }
  if (n.kind === "coinbase") return { stroke: "#D97706", bg: "#FFFBEB", headerBg: "#FEF3C7", roleText: "COINBASE // MINING", textCol: "#B45309", mainText };
  if (n.frozen) return { stroke: "#E11D48", bg: "#FFF1F2", headerBg: "#FFE4E6", roleText: "FROZEN // UTXO", textCol: "#BE123C", mainText };
  if (n.is_mixed || n.source_tag === "Mixed") return { stroke: "#D99B16", bg: "#FEF9EC", headerBg: "#FDEFC8", roleText: "MIXED // CONTAMINATED", textCol: "#B47B09", mainText };
  if (n.is_unspent) return { stroke: "#10B981", bg: "#F2FCF8", headerBg: "#D7F7EA", roleText: n.is_change ? "UTXO // CHANGE (UNSPENT)" : "UTXO // ACTIVE (UNSPENT)", textCol: "#047857", mainText, doubleBorder: true };
  if (n.role === "wallet_change") return { stroke: "#0D9488", bg: "#F0FDFA", headerBg: "#CCFBF1", roleText: "CHANGE // INTERNAL (/1/*)", textCol: "#0F766E", mainText };
  if (n.role === "wallet_receive") return { stroke: "#D97706", bg: "#FFFBEB", headerBg: "#FEF3C7", roleText: "RECEIVE // DEPOSIT (/0/*)", textCol: "#B45309", mainText };
  return { stroke: "#94A3B8", bg: "#F8FAFC", headerBg: "#E2E8F0", roleText: n.role === "external_input" ? "EXT_IN // PREVIOUS" : "EXT_OUT // EXTERNAL", textCol: "#475569", mainText };
}

function getEdgeColorAndMarker(e) {
  if (e.is_mixed || e.source_tag === "Mixed") return { color: "#F59E0B", marker: "url(#arrow-yellow)" };
  if (e.source_tag === "KYC") return { color: "#F43F5E", marker: "url(#arrow-magenta)" };
  if (e.source_tag === "Non-KYC") return { color: "#10B981", marker: "url(#arrow-green)" };
  if (e.source_tag === "P2P") return { color: "#0EA5E9", marker: "url(#arrow-cyan)" };
  if (e.source_tag === "Mining") return { color: "#F59E0B", marker: "url(#arrow-yellow)" };
  return { color: "#94A3B8", marker: "url(#arrow-gray)" };
}

function chamferPath(w, h, cut = 10) {
  return `M 0 0 L ${w - cut} 0 L ${w} ${cut} L ${w} ${h} L ${cut} ${h} L 0 ${h - cut} Z`;
}

function txHexagonPath(w, h, apex = 20) {
  const mid = h / 2;
  return `M ${apex} 0 L ${w - apex} 0 L ${w} ${mid} L ${w - apex} ${h} L ${apex} ${h} L 0 ${mid} Z`;
}

function layoutAndRenderDAG(autoFit = false) {
  const allNodes = state.flow.nodes;
  const allEdges = state.flow.edges;
  const edgesLayer = document.getElementById("flow-edges-layer");
  const nodesLayer = document.getElementById("flow-nodes-layer");
  edgesLayer.innerHTML = "";
  nodesLayer.innerHTML = "";

  let nodes = allNodes;
  let edges = allEdges;
  if (state.flow.selectedTxFilter && state.flow.selectedTxFilter !== "ALL") {
    const fullAdj = _buildFlowAdj(allNodes, allEdges);
    const compSet = getConnectedLineageSet(`tx:${state.flow.selectedTxFilter}`, fullAdj);
    if (compSet.size > 0) {
      nodes = allNodes.filter((n) => compSet.has(n.id));
      edges = allEdges.filter((e) => compSet.has(e.source) && compSet.has(e.target));
    }
  }
  state.flow.visibleNodes = nodes;

  if (nodes.length === 0) {
    state.flow._visibleAdj = null;
    nodesLayer.innerHTML = `<text x="80" y="100" fill="#7E92B2" font-family="monospace" font-size="14">[NO_TRANSACTION_FLOW] 아직 지갑에 표시할 트랜잭션 흐름이 없습니다.</text>`;
    return;
  }

  // Group into connected components and lay out vertically with generous separation
  const visibleNodeMap = new Map(nodes.map((n) => [n.id, n]));
  const adj = new Map(nodes.map((n) => [n.id, []]));
  edges.forEach((e) => {
    if (adj.has(e.source) && adj.has(e.target)) {
      adj.get(e.source).push(e.target);
      adj.get(e.target).push(e.source);
    }
  });
  const visited = new Set();
  const components = [];
  nodes.forEach((n) => {
    if (visited.has(n.id)) return;
    const compNodes = [];
    const q = [n.id];
    visited.add(n.id);
    for (let head = 0; head < q.length; head++) {
      const cur = q[head];
      const nodeObj = visibleNodeMap.get(cur);
      if (nodeObj) compNodes.push(nodeObj);
      const neighbors = adj.get(cur) || [];
      for (let i = 0; i < neighbors.length; i++) {
        const nb = neighbors[i];
        if (!visited.has(nb)) {
          visited.add(nb);
          q.push(nb);
        }
      }
    }
    const compSet = new Set(compNodes.map((cn) => cn.id));
    const compEdges = edges.filter((e) => compSet.has(e.source) && compSet.has(e.target));
    components.push({ nodes: compNodes, edges: compEdges });
  });

  // Sort components newest-first by max timestamp
  const maxTs = (arr) => {
    let m = 0;
    for (let i = 0; i < arr.length; i++) {
      const t = arr[i].timestamp || 0;
      if (t > m) m = t;
    }
    return m;
  };
  components.sort((a, b) => maxTs(b.nodes) - maxTs(a.nodes));

  let yCursor = 30;
  components.forEach((comp) => {
    computeSugiyamaLayout(comp.nodes, comp.edges);
    let minY = Infinity;
    let maxY = -Infinity;
    for (let i = 0; i < comp.nodes.length; i++) {
      const ny = comp.nodes[i].y || 0;
      if (ny < minY) minY = ny;
      if (ny + NODE_H > maxY) maxY = ny + NODE_H;
    }
    if (!isFinite(minY)) minY = 0;
    if (!isFinite(maxY)) maxY = NODE_H;
    const shiftY = yCursor - minY;
    comp.nodes.forEach((n) => {
      n.y += shiftY;
    });
    yCursor += maxY - minY + 68;
  });

  const visibleAdj = _buildFlowAdj(nodes, edges);
  state.flow._visibleAdj = visibleAdj;
  const nodeMap = visibleAdj.nodeMap;
  const highlightedSet = _computeFlowHighlightSet(nodes, visibleAdj);

  // 1. Render Cubic Bezier Circuit Edges (batched via DocumentFragment)
  const svgNS = "http://www.w3.org/2000/svg";
  const edgesFrag = document.createDocumentFragment();
  edges.forEach((e) => {
    const src = nodeMap.get(e.source);
    const dst = nodeMap.get(e.target);
    if (!src || !dst) return;

    const x1 = src.x + NODE_W;
    const y1 = src.y + NODE_H / 2;
    const x2 = dst.x;
    const y2 = dst.y + NODE_H / 2;
    const dx = Math.max(50, Math.abs(x2 - x1) * 0.5);

    const pathData = `M ${x1} ${y1} C ${x1 + dx} ${y1}, ${x2 - dx} ${y2}, ${x2} ${y2}`;
    const styleInfo = getEdgeColorAndMarker(e);
    const isDimmed = highlightedSet && (!highlightedSet.has(src.id) || !highlightedSet.has(dst.id));

    const g = document.createElementNS(svgNS, "g");
    const path = document.createElementNS(svgNS, "path");
    path.setAttribute("d", pathData);
    path.setAttribute("stroke", styleInfo.color);
    path.setAttribute("marker-end", styleInfo.marker);
    path.setAttribute("data-src", src.id);
    path.setAttribute("data-dst", dst.id);
    path.setAttribute("class", `dag-edge ${isDimmed ? "dimmed" : ""}`);
    g.appendChild(path);
    edgesFrag.appendChild(g);
  });
  edgesLayer.appendChild(edgesFrag);

  // 2. Render Cyberpunk Chamfered SVG Nodes (batched via DocumentFragment)
  const nodesFrag = document.createDocumentFragment();
  nodes.forEach((n) => {
    const theme = getNodeVisualTheme(n);
    const isSelected = state.flow.selectedNodeId === n.id;
    const isDimmed = highlightedSet && !highlightedSet.has(n.id);

    const g = document.createElementNS(svgNS, "g");
    g.setAttribute("transform", `translate(${n.x}, ${n.y})`);
    g.setAttribute("data-node-id", n.id);
    g.setAttribute("class", `dag-node-group ${isSelected ? "selected" : ""} ${isDimmed ? "dimmed" : ""}`);
    g.style.color = theme.stroke;

    g.addEventListener("click", (ev) => {
      ev.stopPropagation();
      state.flow.selectedNodeId = n.id;
      updateFlowSelectionHighlight();
      updateFlowInspector();
    });

    // Double outer border for currently unspent UTXOs
    if (theme.doubleBorder) {
      const outerGlow = document.createElementNS(svgNS, "path");
      outerGlow.setAttribute("d", chamferPath(NODE_W + 8, NODE_H + 8, 12));
      outerGlow.setAttribute("transform", "translate(-4, -4)");
      outerGlow.setAttribute("fill", "none");
      outerGlow.setAttribute("stroke", theme.stroke);
      outerGlow.setAttribute("stroke-width", "1.4");
      outerGlow.setAttribute("stroke-dasharray", "5 3");
      g.appendChild(outerGlow);
    }

    const isTxNode = n.kind === "tx";
    const padX = isTxNode ? 24 : 12;

    // Main Card Body (TX = pointed Hexagon Hub; UTXO/Address = Chamfered Card)
    const frame = document.createElementNS(svgNS, "path");
    frame.setAttribute("d", isTxNode ? txHexagonPath(NODE_W, NODE_H, 20) : chamferPath(NODE_W, NODE_H, 10));
    frame.setAttribute("fill", theme.bg);
    frame.setAttribute("stroke", theme.stroke);
    frame.setAttribute("stroke-width", isSelected ? "2.6" : isTxNode ? "2" : "1.5");
    frame.setAttribute("class", "node-outer-frame");
    g.appendChild(frame);

    // Header Strip
    const headerRect = document.createElementNS(svgNS, "path");
    headerRect.setAttribute(
      "d",
      isTxNode
        ? `M 20 1 L ${NODE_W - 20} 1 L ${NODE_W - 10} 25 L 10 25 Z`
        : `M 1 1 L ${NODE_W - 10} 1 L ${NODE_W - 1} 10 L ${NODE_W - 1} 25 L 1 25 Z`
    );
    headerRect.setAttribute("fill", theme.headerBg);
    g.appendChild(headerRect);

    // Role Title
    const roleTxt = document.createElementNS(svgNS, "text");
    roleTxt.setAttribute("x", String(isTxNode ? 22 : 10));
    roleTxt.setAttribute("y", "17");
    roleTxt.setAttribute("fill", theme.textCol);
    roleTxt.setAttribute("font-family", "JetBrains Mono, monospace");
    roleTxt.setAttribute("font-size", "10");
    roleTxt.setAttribute("font-weight", "700");
    roleTxt.textContent = theme.roleText;
    g.appendChild(roleTxt);

    // Tag Pill in top-right of node
    const tagStr = n.is_mixed || n.source_tag === "Mixed" ? "MIXED" : (n.source_tag || "Unknown");
    const tagPalette = isLightPastelTheme() ? TAG_COLORS_LIGHT : TAG_COLORS;
    const tagCol = tagPalette[n.is_mixed ? "Mixed" : (n.source_tag || "Unknown")] || "#64748B";
    const tagTxt = document.createElementNS(svgNS, "text");
    tagTxt.setAttribute("x", String(NODE_W - (isTxNode ? 22 : 10)));
    tagTxt.setAttribute("y", "17");
    tagTxt.setAttribute("text-anchor", "end");
    tagTxt.setAttribute("fill", tagCol);
    tagTxt.setAttribute("font-family", "JetBrains Mono, monospace");
    tagTxt.setAttribute("font-size", "10");
    tagTxt.setAttribute("font-weight", "800");
    tagTxt.textContent = `[${tagStr}]`;
    g.appendChild(tagTxt);

    // Primary Label (Address or TXID)
    const mainLbl = document.createElementNS(svgNS, "text");
    mainLbl.setAttribute("x", String(padX));
    mainLbl.setAttribute("y", "46");
    mainLbl.setAttribute("fill", theme.mainText || "#232136");
    mainLbl.setAttribute("font-family", "JetBrains Mono, monospace");
    mainLbl.setAttribute("font-size", "12");
    mainLbl.setAttribute("font-weight", "700");
    mainLbl.textContent = isTxNode ? `TX: ${shortHex(n.txid, 9, 5)}` : shortHex(n.address || n.outpoint, 14, 8);
    g.appendChild(mainLbl);

    // Amount or Tx Confirmations
    const subLbl = document.createElementNS(svgNS, "text");
    subLbl.setAttribute("x", String(padX));
    subLbl.setAttribute("y", "66");
    subLbl.setAttribute("fill", n.kind === "tx" ? "#94A3B8" : theme.textCol);
    subLbl.setAttribute("font-family", "JetBrains Mono, monospace");
    subLbl.setAttribute("font-size", "11.5");
    subLbl.setAttribute("font-weight", "700");
    if (n.kind === "tx") {
      const blkStr = n.block_height ? `#${Number(n.block_height).toLocaleString()}` : "Mempool";
      subLbl.textContent = `${blkStr} · ${fmtTime(n.timestamp).slice(0, 16)}`;
    } else {
      subLbl.textContent = n.sats ? fmtDualAmount(n.sats) : "외부 입력 (클릭하여 역추적)";
    }
    g.appendChild(subLbl);

    // Memo or Block/Outpoint Footer (truncate when trace button occupies right side)
    const hasTraceBtn = Boolean(n.can_trace_backward || n.can_trace_forward);
    const footLbl = document.createElementNS(svgNS, "text");
    footLbl.setAttribute("x", "12");
    footLbl.setAttribute("y", "87");
    footLbl.setAttribute("fill", "#7E92B2");
    footLbl.setAttribute("font-family", "JetBrains Mono, monospace");
    footLbl.setAttribute("font-size", "10");
    const blkMini = n.block_height ? `#${Number(n.block_height).toLocaleString()}` : "";
    if (hasTraceBtn) {
      footLbl.textContent = n.memo ? `${n.memo.slice(0, 12)}` : (blkMini || (n.outpoint ? `#${n.txid.slice(0, 6)}:${n.vout}` : ""));
    } else {
      footLbl.textContent = n.memo ? `${n.memo.slice(0, 18)}` : `${blkMini ? blkMini + " · " : ""}${n.outpoint ? "#" + n.vout : ""}`;
    }
    g.appendChild(footLbl);

    const lightCanvas = isLightPastelTheme();
    // Embedded Interactive [+ 이전 출처 추적] Button on External Inputs
    if (n.can_trace_backward) {
      const btnG = document.createElementNS(svgNS, "g");
      btnG.setAttribute("class", "dag-trace-btn");
      btnG.setAttribute("transform", n.can_trace_forward ? "translate(10, 72)" : `translate(${NODE_W - 114}, 72)`);
      btnG.addEventListener("click", (ev) => {
        ev.stopPropagation();
        traceBackwardNode(n);
      });
      const r = document.createElementNS(svgNS, "rect");
      r.setAttribute("width", "104");
      r.setAttribute("height", "22");
      r.setAttribute("fill", lightCanvas ? "#E0F2FE" : "#07131E");
      r.setAttribute("stroke", lightCanvas ? "#0284C7" : "#00F0FF");
      const t = document.createElementNS(svgNS, "text");
      t.setAttribute("x", "52");
      t.setAttribute("y", "15");
      t.setAttribute("text-anchor", "middle");
      t.setAttribute("fill", lightCanvas ? "#0369A1" : "#00F0FF");
      t.setAttribute("font-family", "JetBrains Mono, monospace");
      t.setAttribute("font-size", "9.5");
      t.setAttribute("font-weight", "700");
      t.textContent = "← + 이전 출처 추적";
      btnG.appendChild(r);
      btnG.appendChild(t);
      g.appendChild(btnG);
    }

    // Embedded Interactive [+ 이후 이동 추적] Button on External/Spent Outputs
    if (n.can_trace_forward) {
      const btnG = document.createElementNS(svgNS, "g");
      btnG.setAttribute("class", "dag-trace-btn");
      btnG.setAttribute("transform", `translate(${NODE_W - 114}, 72)`);
      btnG.addEventListener("click", (ev) => {
        ev.stopPropagation();
        traceForwardNode(n);
      });
      const r = document.createElementNS(svgNS, "rect");
      r.setAttribute("width", "104");
      r.setAttribute("height", "22");
      r.setAttribute("fill", lightCanvas ? "#FEF3C7" : "#1A1005");
      r.setAttribute("stroke", lightCanvas ? "#D97706" : "#FF9900");
      const t = document.createElementNS(svgNS, "text");
      t.setAttribute("x", "52");
      t.setAttribute("y", "15");
      t.setAttribute("text-anchor", "middle");
      t.setAttribute("fill", lightCanvas ? "#B45309" : "#FF9900");
      t.setAttribute("font-family", "JetBrains Mono, monospace");
      t.setAttribute("font-size", "9.5");
      t.setAttribute("font-weight", "700");
      t.textContent = "+ 이후 이동 추적 →";
      btnG.appendChild(r);
      btnG.appendChild(t);
      g.appendChild(btnG);
    }

    nodesFrag.appendChild(g);
  });
  nodesLayer.appendChild(nodesFrag);

  if (autoFit) {
    fitFlowToViewport();
  } else {
    applyFlowViewportTransform();
  }
}

function applyFlowViewportTransform() {
  const vp = document.getElementById("flow-viewport");
  if (vp) {
    vp.setAttribute("transform", `translate(${state.flow.panX}, ${state.flow.panY}) scale(${state.flow.zoom})`);
  }
}

function fitFlowToViewport() {
  const box = document.getElementById("flow-canvas-box");
  const nodes = state.flow.visibleNodes?.length ? state.flow.visibleNodes : state.flow.nodes;
  if (!box || nodes.length === 0) return;

  let minX = Infinity;
  let maxX = -Infinity;
  let minY = Infinity;
  let maxY = -Infinity;
  for (let i = 0; i < nodes.length; i++) {
    const x = nodes[i].x || 0;
    const y = nodes[i].y || 0;
    if (x < minX) minX = x;
    if (x + NODE_W > maxX) maxX = x + NODE_W;
    if (y < minY) minY = y;
    if (y + NODE_H > maxY) maxY = y + NODE_H;
  }

  const graphW = Math.max(400, maxX - minX + 80);
  const graphH = Math.max(300, maxY - minY + 100);
  const boxW = box.clientWidth || 900;
  const boxH = (box.clientHeight || 560) - 45;

  const scale = Math.min(1.15, Math.max(0.32, Math.min(boxW / graphW, boxH / graphH)));
  state.flow.zoom = Number(scale.toFixed(2));
  state.flow.panX = Math.round((boxW - (maxX - minX) * state.flow.zoom) / 2 - minX * state.flow.zoom);
  state.flow.panY = Math.round((boxH - (maxY - minY) * state.flow.zoom) / 2 - minY * state.flow.zoom);
  applyFlowViewportTransform();
}

function mergeGraphDelta(newNodes, newEdges) {
  const existingNodes = new Map(state.flow.nodes.map((n) => [n.id, n]));
  newNodes.forEach((nn) => {
    if (existingNodes.has(nn.id)) {
      const cur = existingNodes.get(nn.id);
      existingNodes.set(nn.id, {
        ...cur,
        ...nn,
        sats: nn.sats || cur.sats,
        address: nn.address || cur.address,
      });
    } else {
      existingNodes.set(nn.id, nn);
    }
  });
  state.flow.nodes = Array.from(existingNodes.values());

  const existingEdges = new Map(state.flow.edges.map((e) => [e.id, e]));
  newEdges.forEach((ne) => existingEdges.set(ne.id, ne));
  state.flow.edges = Array.from(existingEdges.values());
}

async function traceBackwardNode(node) {
  if (!node?.txid) return;
  try {
    showToast(`[TRACE_BACKWARD] 과거 트랜잭션(${shortHex(node.txid, 8, 4)}) 역추적 중...`);
    const res = await apiCall(`/api/wallets/${encodeURIComponent(state.activeWallet)}/flow/trace-backward`, {
      method: "POST",
      body: JSON.stringify({ txid: node.txid, vout: node.vout }),
    });
    node.can_trace_backward = false;
    mergeGraphDelta(res.nodes || [], res.edges || []);
    layoutAndRenderDAG(false);
    updateFlowInspector();
    showToast(`[TRACE_COMPLETE] 과거 1단계 부모 트랜잭션 및 입력 노드가 왼쪽으로 확장되었습니다.`);
  } catch (e) {
    showToast(`이전 출처 역추적 실패: ${e.message}`, true);
  }
}

async function traceForwardNode(node) {
  if (!node?.txid || node.vout === undefined) return;
  try {
    showToast(`[ELECTRS_FORWARD] 스크립트 해시 기반 이후 소비 이력 조회 중...`);
    const res = await apiCall(`/api/wallets/${encodeURIComponent(state.activeWallet)}/flow/trace-forward`, {
      method: "POST",
      body: JSON.stringify({
        txid: node.txid,
        vout: node.vout,
        address: node.address || "",
        script_hex: node.script_hex || "",
      }),
    });
    if (!res.spent) {
      node.can_trace_forward = false;
      layoutAndRenderDAG(false);
      updateFlowInspector();
      showToast(res.message || "아직 소비되지 않은 출력입니다.");
      return;
    }
    node.can_trace_forward = false;
    mergeGraphDelta(res.nodes || [], res.edges || []);
    layoutAndRenderDAG(false);
    updateFlowInspector();
    showToast(`[TRACE_COMPLETE] 이후 소비 트랜잭션(${shortHex(res.spending_txid, 8, 4)})이 오른쪽으로 확장되었습니다.`);
  } catch (e) {
    showToast(`이후 이동 추적 실패: ${e.message}`, true);
  }
}

function updateFlowInspector() {
  const emptyBox = document.getElementById("flow-inspector-empty");
  const contentBox = document.getElementById("flow-inspector-content");
  const node = state.flow.nodes.find((n) => n.id === state.flow.selectedNodeId);

  if (!node) {
    emptyBox.classList.remove("hidden");
    contentBox.classList.add("hidden");
    return;
  }

  emptyBox.classList.add("hidden");
  contentBox.classList.remove("hidden");

  const theme = getNodeVisualTheme(node);
  document.getElementById("insp-badges").innerHTML = `
    <span class="cyber-badge" style="border-color:${theme.stroke};color:${theme.textCol};">${theme.roleText}</span>
    ${tagBadgeHtml(node.source_tag, node.is_mixed)}
    ${node.frozen ? '<span class="cyber-badge badge-crimson">FROZEN</span>' : ""}
  `;

  document.getElementById("insp-id").textContent = node.kind === "tx" ? node.txid : (node.outpoint || node.txid);

  const addrBox = document.getElementById("insp-addr-box");
  if (node.address) {
    addrBox.classList.remove("hidden");
    document.getElementById("insp-address").textContent = node.address;
  } else {
    addrBox.classList.add("hidden");
  }

  document.getElementById("insp-amount").textContent =
    node.kind === "tx" ? `${node.vsize || "-"} vB` : fmtDualAmount(node.sats || 0);
  const blkText = node.block_height ? `블록 #${Number(node.block_height).toLocaleString()}` : "Mempool";
  document.getElementById("insp-confs").textContent =
    node.confirmations !== undefined ? `${node.confirmations}회 (${blkText})` : blkText;

  const inhBox = document.getElementById("insp-inherited-box");
  if (node.inherited_from) {
    inhBox.classList.remove("hidden");
    document.getElementById("insp-inherited").textContent = node.inherited_from;
  } else {
    inhBox.classList.add("hidden");
  }

  document.getElementById("insp-tag-select").value = node.is_mixed ? "Mixed" : (node.source_tag || "Unknown");
  document.getElementById("insp-memo-input").value = node.memo || "";

  // Save Meta & Auto-propagate button
  document.getElementById("btn-insp-save-meta").onclick = async () => {
    const newTag = document.getElementById("insp-tag-select").value;
    const newMemo = document.getElementById("insp-memo-input").value.trim();
    if (node.kind === "tx") {
      await updateTxMetaInline(node.txid, newTag, newMemo);
      await loadFlowGraph(state.flow.focusOutpoint, state.flow.focusTxid);
    } else if (node.outpoint) {
      await updateUtxoMetaInline(node.outpoint, newTag, newMemo, null);
    }
  };

  // UTXO Freeze & Spend buttons
  const utxoAct = document.getElementById("insp-utxo-actions");
  if (node.kind === "output" && node.is_unspent && node.outpoint) {
    utxoAct.classList.remove("hidden");
    const freezeBtn = document.getElementById("btn-insp-freeze");
    freezeBtn.textContent = node.frozen ? "UTXO 동결 해제 (Unfreeze)" : "UTXO 동결 (Freeze)";
    freezeBtn.onclick = async () => {
      await updateUtxoMetaInline(node.outpoint, null, null, !node.frozen);
    };

    const spendBtn = document.getElementById("btn-insp-spend");
    spendBtn.disabled = Boolean(node.frozen);
    spendBtn.onclick = () => {
      if (node.frozen) return;
      state.selectedOutpoints.clear();
      state.selectedOutpoints.add(node.outpoint);
      switchTab("psbt");
    };
  } else {
    utxoAct.classList.add("hidden");
  }

  // Backward / Forward trace buttons in inspector
  const traceAct = document.getElementById("insp-trace-actions");
  const backBtn = document.getElementById("btn-insp-trace-back");
  const fwdBtn = document.getElementById("btn-insp-trace-fwd");
  if (node.can_trace_backward) {
    backBtn.classList.remove("hidden");
    backBtn.onclick = () => traceBackwardNode(node);
  } else {
    backBtn.classList.add("hidden");
  }
  if (node.can_trace_forward) {
    fwdBtn.classList.remove("hidden");
    fwdBtn.onclick = () => traceForwardNode(node);
  } else {
    fwdBtn.classList.add("hidden");
  }
  if (traceAct) {
    traceAct.classList.toggle("hidden", !node.can_trace_backward && !node.can_trace_forward);
  }
}

// -----------------------------
// TAB 6: PSBT DECK (CREATE / COMBINE / BROADCAST)
// -----------------------------
let psbtUrAnimTimer = null;
let psbtQrMode = "ur";
let psbtUrFrames = [];
let psbtUrIndex = 0;
let psbtUrSpeedMs = 550;
let psbtUrPaused = false;

function stopUrQrAnimation() {
  if (psbtUrAnimTimer) {
    clearInterval(psbtUrAnimTimer);
    psbtUrAnimTimer = null;
  }
}

function renderCurrentUrFrame() {
  if (!psbtUrFrames.length) return;
  const img = document.getElementById("psbt-ur-anim-img");
  const infoEl = document.getElementById("psbt-ur-frame-info");
  const fr = psbtUrFrames[psbtUrIndex];
  if (img && fr?.qr_data_url) img.src = fr.qr_data_url;
  if (infoEl) infoEl.textContent = `UR 프레임 ${psbtUrIndex + 1} / ${psbtUrFrames.length}`;
}

function startUrQrTimer() {
  stopUrQrAnimation();
  if (psbtUrPaused || psbtUrFrames.length <= 1) return;
  psbtUrAnimTimer = setInterval(() => {
    psbtUrIndex = (psbtUrIndex + 1) % psbtUrFrames.length;
    renderCurrentUrFrame();
  }, psbtUrSpeedMs);
}

window.setUrQrSpeed = function (ms) {
  psbtUrSpeedMs = ms;
  document.querySelectorAll(".ur-speed-btn").forEach((b) => {
    b.classList.toggle("primary", Number(b.dataset.ms) === ms);
  });
  startUrQrTimer();
};

window.toggleUrQrPause = function () {
  psbtUrPaused = !psbtUrPaused;
  const btn = document.getElementById("btn-ur-pause");
  if (btn) btn.textContent = psbtUrPaused ? "재생" : "일시정지";
  startUrQrTimer();
};

window.stepUrQrFrame = function () {
  if (!psbtUrFrames.length) return;
  psbtUrPaused = true;
  const btn = document.getElementById("btn-ur-pause");
  if (btn) btn.textContent = "재생";
  stopUrQrAnimation();
  psbtUrIndex = (psbtUrIndex + 1) % psbtUrFrames.length;
  renderCurrentUrFrame();
};

window.setPsbtQrMode = async function (mode) {
  psbtQrMode = mode;
  document.getElementById("btn-qr-mode-static")?.classList.toggle("primary", mode === "static");
  document.getElementById("btn-qr-mode-ur")?.classList.toggle("primary", mode === "ur");
  if (state.unsignedPsbt) {
    await renderStep2PsbtQr(state.unsignedPsbt);
  }
};

async function renderStep2PsbtQr(res) {
  stopUrQrAnimation();
  const qrBox = document.getElementById("psbt-qr-container");
  const infoEl = document.getElementById("psbt-ur-frame-info");
  const ctrlEl = document.getElementById("psbt-ur-controls");
  if (!qrBox) return;

  const useUr = psbtQrMode === "ur" || (res.qr && res.qr.too_large);
  if (useUr && psbtQrMode !== "ur") {
    psbtQrMode = "ur";
    document.getElementById("btn-qr-mode-static")?.classList.remove("primary");
    document.getElementById("btn-qr-mode-ur")?.classList.add("primary");
  }

  if (!useUr) {
    ctrlEl?.classList.add("hidden");
    if (infoEl) infoEl.textContent = "단일 Base64 QR";
    if (res.qr && res.qr.data_url) {
      qrBox.innerHTML = `<div class="qr-neon-frame" style="margin-top:8px;"><div class="qr-white-pad"><img src="${res.qr.data_url}" alt="PSBT QR" /></div></div>`;
    } else {
      qrBox.innerHTML = `<div class="mono" style="font-size:11.5px;color:var(--neon-yellow);margin-top:6px;">${escHtml(res.qr?.message || "")}</div>`;
    }
    return;
  }

  if (infoEl) infoEl.textContent = "UR 프레임 생성 중...";
  try {
    const ur = await apiCall("/api/psbt/ur-encode", {
      method: "POST",
      body: JSON.stringify({ psbt_base64: res.psbt_base64, max_fragment_len: 75 }),
    });
    psbtUrFrames = ur.frames || [];
    psbtUrIndex = 0;
    psbtUrPaused = false;
    const pauseBtn = document.getElementById("btn-ur-pause");
    if (pauseBtn) pauseBtn.textContent = "일시정지";
    if (psbtUrFrames.length === 0) return;

    ctrlEl?.classList.toggle("hidden", psbtUrFrames.length <= 1);
    qrBox.innerHTML = `<div class="qr-neon-frame" style="margin-top:8px;"><div class="qr-white-pad"><img id="psbt-ur-anim-img" src="${psbtUrFrames[0].qr_data_url}" alt="UR PSBT QR" /></div></div>`;
    renderCurrentUrFrame();
    startUrQrTimer();
  } catch (e) {
    ctrlEl?.classList.add("hidden");
    if (infoEl) infoEl.textContent = "UR 생성 실패";
    qrBox.innerHTML = `<div class="mono" style="font-size:11.5px;color:var(--neon-crimson);">${escHtml(e.message)}</div>`;
  }
}

window.setPsbtStep = function (stepNum) {
  state.psbtStep = stepNum;
  [1, 2, 3].forEach((n) => {
    const pane = document.getElementById(`psbt-step-pane-${n}`);
    const ind = document.getElementById(`psbt-step-ind-${n}`);
    const lbl = document.getElementById(`psbt-step-label-${n}`);
    if (pane) pane.classList.toggle("hidden", n !== stepNum);
    if (ind) ind.style.borderColor = n === stepNum ? "var(--neon-cyan)" : "var(--border-mid)";
    if (lbl) lbl.style.color = n === stepNum ? "var(--neon-cyan)" : "var(--text-muted)";
  });
  if (stepNum !== 2) {
    stopUrQrAnimation();
  } else if (state.unsignedPsbt && psbtQrMode === "ur" && !psbtUrAnimTimer) {
    renderStep2PsbtQr(state.unsignedPsbt);
  }
  if (stepNum !== 1) {
    document.getElementById("btn-rec-qr-stop")?.click();
  }
  if (stepNum !== 3) {
    document.getElementById("btn-psbt-qr-stop")?.click();
  }
};

window.resetPsbtFlow = function () {
  state.unsignedPsbt = null;
  state.inspectedPsbt = null;
  state.collectedSignedPsbts = [];
  state.selectedOutpoints.clear();

  document.getElementById("psbt-recipient").value = "";
  document.getElementById("psbt-addr-valid-badge").textContent = "";
  const amtEl = document.getElementById("psbt-amount");
  amtEl.value = "";
  amtEl.disabled = false;
  document.getElementById("psbt-send-max").checked = false;
  const opRet = document.getElementById("psbt-op-return");
  if (opRet) opRet.value = "";
  const opBytes = document.getElementById("psbt-op-return-bytes");
  if (opBytes) {
    opBytes.textContent = "0 / 80 bytes";
    opBytes.style.color = "var(--text-muted)";
  }
  document.getElementById("psbt-unsigned-b64").value = "";
  document.getElementById("psbt-created-fee-info").textContent = "";
  document.getElementById("psbt-qr-container").innerHTML =
    `<div style="color:var(--text-muted);font-size:13px;padding:24px 0;">먼저 STEP 01에서 미서명 PSBT를 생성하세요.</div>`;
  document.getElementById("psbt-signed-input").value = "";
  document.getElementById("psbt-file-input").value = "";
  const fnEl = document.getElementById("psbt-file-name");
  if (fnEl) fnEl.textContent = "선택된 파일 없음";
  document.getElementById("psbt-sig-progress-badge").textContent = "대기 중";
  document.getElementById("psbt-broadcast-box").classList.add("hidden");
  document.getElementById("psbt-broadcast-result").innerHTML = "";
  const bcastBtn = document.getElementById("btn-broadcast-psbt");
  if (bcastBtn) bcastBtn.disabled = false;
  document.getElementById("psbt-contamination-banner").classList.add("hidden");
  document.getElementById("psbt-preview-box").innerHTML = "입출력 미리보기 대기";
  document.getElementById("psbt-preview-box-step2").innerHTML = "입출력 미리보기 대기";

  renderPsbtCoinControlChecklist();
  checkPsbtLiveContamination();
  setPsbtStep(1);
  showToast("[RESET] 보내기 작업이 초기화되었습니다.");
};

async function loadPsbtTab() {
  if (!state.activeWallet) return;
  try {
    setPsbtStep(state.psbtStep || 1);
    const data = await apiCall(`/api/wallets/${encodeURIComponent(state.activeWallet)}/utxos`);
    state.utxos = data.utxos || [];

    if (state.nodeStatus?.fees?.medium) {
      const slider = document.getElementById("psbt-feerate-slider");
      slider.value = state.nodeStatus.fees.medium;
      document.getElementById("psbt-feerate-display").textContent = state.nodeStatus.fees.medium;
    }
    updatePresetFeeButtons();

    renderPsbtCoinControlChecklist();
    checkPsbtLiveContamination();
  } catch (e) {
    showToast(`PSBT 탭 로드 실패: ${e.message}`, true);
  }
}

function getPresetFeeRate(level) {
  return state.nodeStatus?.fees?.[level] || (level === "fast" ? 12 : level === "medium" ? 6 : 2);
}

function updatePresetFeeButtons() {
  const labels = { slow: "느림", medium: "보통", fast: "빠름" };
  for (const level of ["slow", "medium", "fast"]) {
    const btn = document.getElementById(`btn-fee-${level}`);
    if (btn) btn.textContent = `${labels[level]} ${getPresetFeeRate(level)} sat/vB`;
  }
}

function applyPresetFee(level) {
  const rate = getPresetFeeRate(level);
  document.getElementById("psbt-feerate-slider").value = rate;
  document.getElementById("psbt-feerate-display").textContent = rate;
}

function renderPsbtCoinControlChecklist() {
  const box = document.getElementById("psbt-utxo-checklist");
  box.innerHTML = "";
  const unlocked = state.utxos.filter((u) => !u.frozen);

  if (unlocked.length === 0) {
    box.innerHTML = `<div style="color:var(--neon-crimson);font-size:12px;">사용 가능한 미동결 UTXO가 없습니다.</div>`;
    return;
  }

  unlocked.forEach((u) => {
    const row = document.createElement("label");
    row.style.display = "flex";
    row.style.alignItems = "center";
    row.style.justifyContent = "space-between";
    row.style.padding = "6px 4px";
    row.style.borderBottom = "1px solid var(--border-dim)";
    row.style.cursor = "pointer";
    const checked = state.selectedOutpoints.has(u.outpoint) ? "checked" : "";
    row.innerHTML = `
      <div style="display:flex;align-items:center;gap:8px;">
        <input type="checkbox" ${checked} onchange="togglePsbtUtxo('${u.outpoint}', this.checked)" />
        <span class="mono" style="font-size:11.5px;">${shortHex(u.txid, 8, 4)}:${u.vout}</span>
        ${tagBadgeHtml(u.source_tag, u.is_mixed)}
        <span style="font-size:11px;color:var(--text-muted);">${escHtml(u.memo)}</span>
      </div>
      <span class="mono" style="font-weight:700;color:var(--neon-green);font-size:12px;">${fmtSats(u.sats)}</span>
    `;
    box.appendChild(row);
  });
}

function togglePsbtUtxo(outpoint, isChecked) {
  if (isChecked) state.selectedOutpoints.add(outpoint);
  else state.selectedOutpoints.delete(outpoint);
  checkPsbtLiveContamination();
}

function checkPsbtLiveContamination() {
  const countEl = document.getElementById("psbt-coincontrol-count");
  const banner = document.getElementById("psbt-contamination-banner");

  if (state.selectedOutpoints.size === 0) {
    countEl.textContent = "자동 UTXO 선택 (동결 제외)";
    banner.classList.add("hidden");
    return;
  }

  let sumSats = 0;
  const tags = new Set();
  let hasMixed = false;

  state.utxos.forEach((u) => {
    if (state.selectedOutpoints.has(u.outpoint)) {
      sumSats += u.sats;
      if (u.is_mixed || u.source_tag === "Mixed") hasMixed = true;
      else if (u.source_tag && u.source_tag !== "Unknown") tags.add(u.source_tag);
    }
  });

  countEl.textContent = `수동 선택: ${state.selectedOutpoints.size}개 (${fmtSats(sumSats)})`;

  if (hasMixed || tags.size > 1) {
    const tStr = Array.from(tags).concat(hasMixed ? ["Mixed"] : []).join(" + ");
    banner.classList.remove("hidden");
    banner.textContent = `[경고: 자금 혼합 오염] 서로 다른 출처(${tStr})의 UTXO가 병합되어 온체인 연결성이 노출됩니다.`;
  } else {
    banner.classList.add("hidden");
  }
}

async function createUnsignedPsbt() {
  const recipient = document.getElementById("psbt-recipient").value.trim();
  const sendMax = document.getElementById("psbt-send-max").checked;
  const rawAmt = parseFloat(document.getElementById("psbt-amount").value || "0");
  const feeRate = parseFloat(document.getElementById("psbt-feerate-slider").value || "5");
  const opReturnText = (document.getElementById("psbt-op-return")?.value || "").trim();

  if (!recipient) {
    showToast("받는 비트코인 주소를 입력하세요.", true);
    return;
  }

  if (opReturnText && new TextEncoder().encode(opReturnText).length > 80) {
    showToast("OP_RETURN 메시지는 UTF-8 기준 80바이트 이하로 입력하세요.", true);
    return;
  }

  const amtUnit = document.getElementById("psbt-amount-unit")?.value || "SATS";
  const amountSats = amtUnit === "SATS" ? Math.round(rawAmt) : Math.round(rawAmt * 100_000_000);
  if (!sendMax && amountSats < 294) {
    showToast("송금 금액은 최소 더스트 한도(294 sats) 이상이어야 합니다.", true);
    return;
  }

  try {
    const res = await apiCall(`/api/wallets/${encodeURIComponent(state.activeWallet)}/psbt/create`, {
      method: "POST",
      body: JSON.stringify({
        recipient_address: recipient,
        amount_sats: amountSats,
        send_max: sendMax,
        fee_rate_sat_vb: feeRate,
        selected_outpoints: Array.from(state.selectedOutpoints),
        op_return_text: opReturnText,
      }),
    });
    state.unsignedPsbt = res;

    document.getElementById("psbt-unsigned-b64").value = res.psbt_base64;
    document.getElementById("psbt-created-fee-info").textContent =
      `수수료 ${fmtSats(res.fee_sats)} (${res.effective_fee_rate} sat/vB, ${res.vsize} vB)`;

    const banner = document.getElementById("psbt-contamination-banner");
    if (res.contamination_warning) {
      banner.classList.remove("hidden");
      banner.textContent = `[경고] ${res.contamination_warning}`;
    }

    // QR display (Static or Animated UR)
    renderStep2PsbtQr(res);

    renderPsbtPreviewCard({
      title: "미서명 PSBT 입출력 미리보기",
      inputs: res.inputs,
      outputs: res.outputs,
      fee_sats: res.fee_sats,
      vsize: res.vsize,
      fee_rate: res.effective_fee_rate,
    });
    setPsbtStep(2);
    showToast(`[PSBT_CREATED] 미서명 PSBT 생성 완료`);
  } catch (e) {
    showToast(`PSBT 생성 실패: ${e.message}`, true);
  }
}

let rbfTargetTxid = "";
window.openRbfModal = function (txid) {
  rbfTargetTxid = txid;
  document.getElementById("rbf-txid-display").textContent = `대상 TXID: ${txid}`;
  const fastFee = Math.max(5, Math.ceil((state.nodeStatus?.fees?.fast || 12) * 1.5));
  document.getElementById("rbf-feerate-slider").value = fastFee;
  document.getElementById("rbf-feerate-val").textContent = fastFee;
  document.getElementById("modal-rbf").classList.remove("hidden");
};

window.submitRbfPsbt = async function () {
  if (!state.activeWallet || !rbfTargetTxid) return;
  const feeRate = parseFloat(document.getElementById("rbf-feerate-slider").value || "15");
  try {
    const res = await apiCall(`/api/wallets/${encodeURIComponent(state.activeWallet)}/psbt/bumpfee`, {
      method: "POST",
      body: JSON.stringify({ txid: rbfTargetTxid, fee_rate_sat_vb: feeRate }),
    });
    document.getElementById("modal-rbf").classList.add("hidden");
    state.unsignedPsbt = res;
    state.psbtStep = 2;
    await switchTab("psbt");

    document.getElementById("psbt-unsigned-b64").value = res.psbt_base64;
    document.getElementById("psbt-created-fee-info").textContent =
      `기존 ${fmtSats(res.orig_fee_sats || 0)} → 인상 ${fmtSats(res.fee_sats)} (${res.effective_fee_rate} sat/vB)`;

    renderStep2PsbtQr(res);

    renderPsbtPreviewCard({
      title: "RBF 수수료 인상 PSBT 입출력 미리보기",
      inputs: res.inputs,
      outputs: res.outputs,
      fee_sats: res.fee_sats,
      vsize: res.vsize,
      fee_rate: res.effective_fee_rate,
    });
    showToast("[RBF_PSBT] 수수료 인상 PSBT가 생성되었습니다. 콜드월렛으로 서명 후 브로드캐스트하세요.");
  } catch (e) {
    showToast(`RBF PSBT 생성 실패: ${e.message}`, true);
  }
};

function renderPsbtPreviewCard({ title, inputs, outputs, fee_sats, vsize, fee_rate }) {
  const html = `
    <div class="mono" style="color:var(--neon-cyan);font-weight:700;margin-bottom:8px;">${escHtml(title)}</div>
    <div style="margin-bottom:10px;">
      <div class="hud-micro-label" style="color:var(--neon-orange);">입력 (INPUTS: ${inputs.length}개)</div>
      ${inputs
        .map(
          (inp) => `
        <div style="display:flex;justify-content:space-between;padding:5px 0;border-bottom:1px dashed var(--border-dim);">
          <span class="mono" style="font-size:11.5px;">${escHtml(shortHex(inp.outpoint, 10, 6))} ${tagBadgeHtml(inp.source_tag)}</span>
          <span class="mono" style="font-weight:700;">${fmtSats(inp.sats)}</span>
        </div>
      `
        )
        .join("")}
    </div>
    <div style="margin-bottom:10px;">
      <div class="hud-micro-label" style="color:var(--neon-green);">출력 (OUTPUTS: ${outputs.length}개)</div>
      ${outputs
        .map(
          (out) => `
        <div style="display:flex;justify-content:space-between;padding:5px 0;border-bottom:1px dashed var(--border-dim);">
          <span class="mono" style="font-size:11.5px;">
            ${
              out.is_op_return
                ? `<span class="cyber-badge badge-yellow">OP_RETURN</span> ${escHtml(out.op_return_text || "(empty)")}`
                : `${escHtml(shortHex(out.address, 12, 8))} ${
                    out.is_change
                      ? '<span class="cyber-badge badge-cyan">내 거스름돈</span>'
                      : '<span class="cyber-badge badge-orange">받는 주소</span>'
                  }`
            }
          </span>
          <span class="mono" style="font-weight:700;color:var(--neon-green);">${fmtSats(out.sats)}</span>
        </div>
      `
        )
        .join("")}
    </div>
    <div style="display:flex;justify-content:space-between;padding-top:6px;font-weight:700;" class="mono">
      <span style="color:var(--text-muted);">최종 네트워크 수수료 (${vsize} vB / ${fee_rate} sat/vB):</span>
      <span style="color:var(--neon-orange);">${fmtDualAmount(fee_sats)}</span>
    </div>
  `;
  const box = document.getElementById("psbt-preview-box");
  const box2 = document.getElementById("psbt-preview-box-step2");
  if (box) box.innerHTML = html;
  if (box2) box2.innerHTML = html;
}

function downloadUnsignedPsbtFile() {
  if (!state.unsignedPsbt?.psbt_base64) return;
  const binStr = atob(state.unsignedPsbt.psbt_base64);
  const bytes = new Uint8Array(binStr.length);
  for (let i = 0; i < binStr.length; i++) bytes[i] = binStr.charCodeAt(i);
  const blob = new Blob([bytes], { type: "application/octet-stream" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `${state.activeWallet}_unsigned_${Date.now()}.psbt`;
  a.click();
  URL.revokeObjectURL(url);
}

async function handlePsbtFilesUpload(fileList) {
  for (const file of fileList) {
    const buf = await file.arrayBuffer();
    const bytes = new Uint8Array(buf);
    // Check if binary PSBT magic 0x70736274ff ("psbt\xff")
    if (bytes.length > 5 && bytes[0] === 0x70 && bytes[1] === 0x73 && bytes[2] === 0x62 && bytes[3] === 0x74 && bytes[4] === 0xff) {
      let binary = "";
      bytes.forEach((b) => (binary += String.fromCharCode(b)));
      state.collectedSignedPsbts.push(btoa(binary));
    } else {
      const txt = new TextDecoder().decode(bytes).trim();
      if (txt) state.collectedSignedPsbts.push(txt);
    }
  }
  await inspectAndCombineSignedPsbts();
}

async function inspectAndCombineSignedPsbts() {
  const pasted = document.getElementById("psbt-signed-input").value.trim();
  const newlyAdded = [];
  if (pasted) {
    pasted
      .split(/\r?\n/)
      .map((s) => s.trim())
      .filter(Boolean)
      .forEach((part) => {
        if (!state.collectedSignedPsbts.includes(part)) {
          state.collectedSignedPsbts.push(part);
          newlyAdded.push(part);
        }
      });
    document.getElementById("psbt-signed-input").value = "";
  }
  if (state.collectedSignedPsbts.length === 0) {
    showToast("서명된 PSBT 파일을 업로드하거나 Base64/Hex를 붙여넣으세요.", true);
    return;
  }

  try {
    const res = await apiCall(`/api/wallets/${encodeURIComponent(state.activeWallet)}/psbt/inspect`, {
      method: "POST",
      body: JSON.stringify({
        psbts: state.collectedSignedPsbts,
        unsigned_psbt: state.unsignedPsbt?.psbt_base64 || null,
      }),
    });
    state.inspectedPsbt = res;
    document.getElementById("psbt-step-ind-3").style.borderColor = "var(--neon-green)";

    const badge = document.getElementById("psbt-sig-progress-badge");
    badge.textContent = `${res.signatures_collected} / ${res.m_required} 서명 완료 (${state.collectedSignedPsbts.length}개 파일 병합됨)`;
    badge.className = `cyber-badge ${res.ready_to_broadcast ? "badge-green" : "badge-yellow"}`;

    renderPsbtPreviewCard({
      title: `서명 검증 완료 (${res.signatures_collected}/${res.m_required} 서명) — TXID: ${shortHex(res.txid, 10, 6)}`,
      inputs: res.inputs,
      outputs: res.outputs,
      fee_sats: res.fee_sats,
      vsize: res.vsize,
      fee_rate: res.fee_rate_sat_vb,
    });

    const bcastBox = document.getElementById("psbt-broadcast-box");
    const bcastBtn = document.getElementById("btn-broadcast-psbt");
    if (bcastBtn) bcastBtn.disabled = false;
    document.getElementById("psbt-broadcast-result").innerHTML = "";
    if (res.ready_to_broadcast) {
      bcastBox.classList.remove("hidden");
    } else {
      bcastBox.classList.add("hidden");
      showToast(`현재 ${res.signatures_collected}/${res.m_required} 서명 완료. 추가 서명자의 .psbt 파일을 업로드하면 자동 병합됩니다.`);
    }
  } catch (e) {
    if (newlyAdded.length > 0) {
      state.collectedSignedPsbts = state.collectedSignedPsbts.filter((p) => !newlyAdded.includes(p));
    }
    showToast(`PSBT 검증/병합 실패: ${e.message}`, true);
  }
}

async function broadcastFinalPsbt() {
  if (!state.inspectedPsbt?.psbt_base64) return;
  const btn = document.getElementById("btn-broadcast-psbt");
  if (btn && btn.disabled) return;
  if (btn) btn.disabled = true;
  try {
    const res = await apiCall(`/api/wallets/${encodeURIComponent(state.activeWallet)}/psbt/broadcast`, {
      method: "POST",
      body: JSON.stringify({ psbt: state.inspectedPsbt.psbt_base64 }),
    });
    const resBox = document.getElementById("psbt-broadcast-result");
    resBox.innerHTML = `<span style="color:var(--neon-green);">[BROADCAST_SUCCESS] 브로드캐스트 성공! TXID: ${escHtml(res.txid)}</span>`;
    state.selectedOutpoints.clear();
    state.unsignedPsbt = null;
    state.collectedSignedPsbts = [];
    state.inspectedPsbt = null;
    showToast(`[BROADCAST_SUCCESS] 트랜잭션 전송 완료!`);
    await loadOverview();
  } catch (e) {
    if (btn) btn.disabled = false;
    showToast(`브로드캐스트 실패: ${e.message}`, true);
  }
}

// -----------------------------
// MODAL: NEW WATCH-ONLY WALLET
// -----------------------------
function switchNewWalletMode(mode) {
  state.newWalletMode = mode;
  document.getElementById("nw-tab-easy").classList.toggle("primary", mode === "easy");
  document.getElementById("nw-tab-adv").classList.toggle("primary", mode === "advanced");
  document.getElementById("nw-pane-easy").classList.toggle("hidden", mode !== "easy");
  document.getElementById("nw-pane-adv").classList.toggle("hidden", mode !== "advanced");
}

function isMultisigScriptType(st) {
  if (!st) return false;
  if (st.includes("multisig")) return true;
  if (st === "auto" && (state.autoDetectedMultisig || state.newWalletSigners.length > 1)) return true;
  return false;
}

function renderNewWalletSigners() {
  const st = document.getElementById("nw-script-type").value;
  const isMulti = isMultisigScriptType(st);

  document.getElementById("nw-multisig-m-box").classList.toggle("hidden", !isMulti);
  document.getElementById("btn-nw-add-signer").classList.toggle("hidden", !isMulti);

  if (!isMulti && state.newWalletSigners.length > 1) {
    state.newWalletSigners = [state.newWalletSigners[0]];
  } else if (isMulti && state.newWalletSigners.length < 2) {
    state.newWalletSigners.push({ key: "", fingerprint: "", derivation_path: "" });
  }

  const box = document.getElementById("nw-signers-container");
  box.innerHTML = "";

  state.newWalletSigners.forEach((s, idx) => {
    const card = document.createElement("div");
    card.style.background = "var(--bg-input)";
    card.style.border = "1px solid var(--border-mid)";
    card.style.padding = "10px";
    card.innerHTML = `
      <div class="hud-micro-label">
        <span>${isMulti ? `서명자 #${idx + 1}` : "단일서명 확장 공개키"}</span>
        <div style="display:flex;gap:6px;align-items:center;">
          <button type="button" class="cyber-btn sm" onclick="startQrScanner(${idx})">QR 스캔</button>
          <button type="button" class="cyber-btn sm" onclick="triggerQrImage(${idx})">QR 이미지</button>
          ${
            isMulti || Boolean(s.key || s.fingerprint || s.derivation_path)
              ? `<button type="button" class="cyber-btn sm crimson" onclick="removeSignerRow(${idx})">삭제</button>`
              : ""
          }
        </div>
      </div>
      <input type="text" class="cyber-input" style="margin-bottom:8px;" autocomplete="off" spellcheck="false"
        placeholder="xpub... / zpub... / ypub... / Zpub... / Ypub..."
        value="${escHtml(s.key)}"
        oninput="updateSignerField(${idx}, 'key', this.value)" />
      <div class="grid-2">
        <input type="text" class="cyber-input" autocomplete="off" spellcheck="false" placeholder="선택: 마스터 핑거프린트 (예: 73c5da0a)"
          value="${escHtml(s.fingerprint)}"
          oninput="updateSignerField(${idx}, 'fingerprint', this.value)" />
        <input type="text" class="cyber-input" autocomplete="off" spellcheck="false" placeholder="선택: 파생 경로 (예: 84h/0h/0h)"
          value="${escHtml(s.derivation_path)}"
          oninput="updateSignerField(${idx}, 'derivation_path', this.value)" />
      </div>
    `;
    box.appendChild(card);
  });
}

window.removeSignerRow = function (idx) {
  state.newWalletSigners.splice(idx, 1);
  if (state.newWalletSigners.length === 0) {
    state.newWalletSigners.push({ key: "", fingerprint: "", derivation_path: "" });
  }
  const st = document.getElementById("nw-script-type").value;
  const hasAnyContent = state.newWalletSigners.some(
    (s) => Boolean((s.key || "").trim() || (s.fingerprint || "").trim() || (s.derivation_path || "").trim())
  );
  if (st === "auto" && !hasAnyContent) {
    state.autoDetectedMultisig = false;
    state.newWalletSigners = [{ key: "", fingerprint: "", derivation_path: "" }];
    document.getElementById("nw-auto-detected-info")?.classList.add("hidden");
    document.getElementById("nw-prefix-warning")?.classList.add("hidden");
  }
  renderNewWalletSigners();
  if (state.newWalletSigners[0]?.key) {
    updateSignerField(0, "key", state.newWalletSigners[0].key);
  }
};

let qrStream = null;
let qrTimer = null;
let qrTargetSignerIdx = 0;

window.stopQrScanner = function () {
  if (qrTimer) {
    clearInterval(qrTimer);
    qrTimer = null;
  }
  if (qrStream) {
    qrStream.getTracks().forEach((t) => t.stop());
    qrStream = null;
  }
  const box = document.getElementById("nw-qr-scanner-box");
  if (box) box.classList.add("hidden");
};

function applyDecodedQrResult(idx, res) {
  if (Array.isArray(res.signers) && res.signers.length >= 2) {
    state.autoDetectedMultisig = true;
    if (res.detected_script_type) {
      document.getElementById("nw-script-type").value = res.detected_script_type;
    }
    if (res.m_required) {
      document.getElementById("nw-m-required").value = String(res.m_required);
    }
    state.newWalletSigners = res.signers.map((s) => ({
      key: s.key || "",
      fingerprint: s.fingerprint || "",
      derivation_path: s.derivation_path || "",
    }));
    renderNewWalletSigners();
    updateSignerField(0, "key", state.newWalletSigners[0].key);
    showToast(`[QR_SCANNED] 하드월렛 공개키 인식 완료`);
    return;
  }
  if (!res.key) {
    showToast("QR에서 유효한 xpub/ypub/zpub을 찾지 못했습니다.", true);
    return;
  }
  state.newWalletSigners[idx].key = res.key;
  if (res.fingerprint) state.newWalletSigners[idx].fingerprint = res.fingerprint;
  if (res.derivation_path) state.newWalletSigners[idx].derivation_path = res.derivation_path;
  if (res.is_multisig) {
    state.autoDetectedMultisig = true;
    const sel = document.getElementById("nw-script-type");
    if (sel && sel.value === "auto" && res.detected_script_type) {
      sel.value = res.detected_script_type;
    }
  }
  renderNewWalletSigners();
  updateSignerField(idx, "key", res.key);
  showToast(`[QR_SCANNED] 하드월렛 공개키 인식 완료`);
}

let selectedCameraId = localStorage.getItem("cyberwatch_camera_id") || "";

function getVideoConstraints() {
  if (selectedCameraId) {
    return { deviceId: { exact: selectedCameraId }, width: { ideal: 1280 }, height: { ideal: 720 } };
  }
  return { facingMode: "environment", width: { ideal: 1280 }, height: { ideal: 720 } };
}

async function openCameraStream() {
  try {
    return await navigator.mediaDevices.getUserMedia({ video: getVideoConstraints() });
  } catch (err) {
    if (selectedCameraId) {
      selectedCameraId = "";
      localStorage.removeItem("cyberwatch_camera_id");
      return await navigator.mediaDevices.getUserMedia({
        video: { facingMode: "environment", width: { ideal: 1280 }, height: { ideal: 720 } },
      });
    }
    throw err;
  }
}

async function populateAllCameraSelects() {
  if (!navigator.mediaDevices?.enumerateDevices) return;
  try {
    const devices = await navigator.mediaDevices.enumerateDevices();
    const cams = devices.filter((d) => d.kind === "videoinput");
    document.querySelectorAll(".camera-select").forEach((sel) => {
      sel.innerHTML = "";
      if (cams.length === 0) {
        const opt = document.createElement("option");
        opt.value = "";
        opt.textContent = "카메라 없음";
        sel.appendChild(opt);
        return;
      }
      cams.forEach((cam, idx) => {
        const opt = document.createElement("option");
        opt.value = cam.deviceId;
        opt.textContent = cam.label || `카메라 #${idx + 1}`;
        if (cam.deviceId === selectedCameraId) opt.selected = true;
        sel.appendChild(opt);
      });
      if (!selectedCameraId && cams[0]?.deviceId) {
        sel.value = cams[0].deviceId;
      }
    });
  } catch (_) {}
}

window.startQrScanner = async function (idx) {
  stopQrScanner();
  qrTargetSignerIdx = idx;
  const box = document.getElementById("nw-qr-scanner-box");
  const video = document.getElementById("nw-qr-video");
  const titleEl = document.getElementById("nw-qr-scanner-title");
  titleEl.textContent = `서명자 #${idx + 1} 하드월렛 QR을 카메라에 비춰주세요`;
  const sessionId = `nwqr_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`;

  try {
    qrStream = await openCameraStream();
    video.srcObject = qrStream;
    box.classList.remove("hidden");
    await populateAllCameraSelects();

    const canvas = document.createElement("canvas");
    let busy = false;
    qrTimer = setInterval(async () => {
      if (busy || !video.videoWidth || !video.videoHeight) return;
      busy = true;
      try {
        canvas.width = video.videoWidth;
        canvas.height = video.videoHeight;
        canvas.getContext("2d").drawImage(video, 0, 0);
        const dataUrl = canvas.toDataURL("image/jpeg", 0.88);
        const res = await apiCall("/api/qr/decode-base64", {
          method: "POST",
          body: JSON.stringify({ image_base64: dataUrl, session_id: sessionId }),
        });
        if (res.found) {
          if (res.is_ur && res.complete === false) {
            const pct = Math.round((res.progress || 0) * 100);
            titleEl.textContent = `서명자 #${idx + 1} 애니메이션 UR 수집 중: ${res.received || 0}/${res.total || "?"} (${pct}%)`;
          } else {
            stopQrScanner();
            applyDecodedQrResult(qrTargetSignerIdx, res);
          }
        }
      } catch (_) {
      } finally {
        busy = false;
      }
    }, 260);
  } catch (e) {
    showToast(`웹캠 접근 실패: ${e.message} — 'QR 이미지' 버튼을 사용하세요.`, true);
  }
};

window.triggerQrImage = function (idx) {
  qrTargetSignerIdx = idx;
  const inp = document.getElementById("nw-qr-file-input");
  inp.value = "";
  inp.click();
};

window.updateSignerField = async function (idx, field, val) {
  state.newWalletSigners[idx][field] = val;
  const primaryKey = (state.newWalletSigners[0]?.key || "").trim();
  const primaryPath = (state.newWalletSigners[0]?.derivation_path || "").trim();
  if (primaryKey.length > 20) {
    const st = document.getElementById("nw-script-type").value;
    try {
      const res = await apiCall("/api/wallets/validate-key", {
        method: "POST",
        body: JSON.stringify({
          script_type: st,
          key: primaryKey,
          derivation_path: primaryPath,
          signer_count: state.newWalletSigners.length,
        }),
      });
      const warnBox = document.getElementById("nw-prefix-warning");
      const autoBox = document.getElementById("nw-auto-detected-info");
      if (res.detected_label) {
        autoBox.classList.remove("hidden");
        autoBox.textContent = `자동 판별됨: ${res.detected_label}`;
        state.autoDetectedMultisig = Boolean(res.is_multisig);
        if (res.is_multisig) {
          const sel = document.getElementById("nw-script-type");
          if (sel && sel.value === "auto" && res.detected_script_type) {
            sel.value = res.detected_script_type;
          }
          if (state.newWalletSigners.length < 2) {
            renderNewWalletSigners();
          } else {
            document.getElementById("nw-multisig-m-box").classList.remove("hidden");
            document.getElementById("btn-nw-add-signer").classList.remove("hidden");
          }
        }
      } else {
        autoBox.classList.add("hidden");
      }
      if (!res.valid || res.warning) {
        warnBox.classList.remove("hidden");
        warnBox.textContent = res.warning || "유효하지 않은 공개키입니다.";
      } else {
        warnBox.classList.add("hidden");
      }
    } catch (_) {}
  }
};

async function submitCreateNewWallet() {
  const btn = document.getElementById("btn-submit-new-wallet");
  if (btn && btn.disabled) return;

  const name = document.getElementById("nw-name").value.trim();
  const st = document.getElementById("nw-script-type").value;
  const mReq = parseInt(document.getElementById("nw-m-required").value || "1", 10);
  const scanRadio = document.querySelector("input[name='nw-scan-mode']:checked")?.value || "zero";

  let scanMode = "now";
  let scanTs = 0;
  if (scanRadio === "zero") {
    scanMode = "zero";
    scanTs = 0;
  } else if (scanRadio === "date") {
    scanMode = "timestamp";
    const dateVal = document.getElementById("nw-scan-date").value;
    if (!dateVal) {
      showToast("스캔 시작 날짜를 선택하세요.", true);
      return;
    }
    scanTs = Math.floor(new Date(dateVal).getTime() / 1000);
  }

  if (btn) {
    btn.disabled = true;
    btn.classList.add("is-loading");
    btn.innerHTML = `<span class="btn-spinner" aria-hidden="true"></span><span>${escHtml(window.t ? window.t("지갑 등록 중...") : "지갑 등록 중...")}</span>`;
  }

  try {
    const res = await apiCall("/api/wallets/create", {
      method: "POST",
      body: JSON.stringify({
        name,
        mode: state.newWalletMode,
        script_type: st,
        m_required: mReq,
        signers: state.newWalletSigners,
        multipath_descriptor: document.getElementById("nw-multipath-desc").value.trim(),
        receive_descriptor: document.getElementById("nw-recv-desc").value.trim(),
        change_descriptor: document.getElementById("nw-change-desc").value.trim(),
        scan_mode: scanMode,
        scan_timestamp: scanTs,
      }),
    });

    document.getElementById("modal-new-wallet").classList.add("hidden");
    const opt = res.scan_optimization || {};
    let scanNote = "";
    if (opt.optimized && opt.first_use_height === null) {
      scanNote = " (과거 거래 없음 — 즉시 완료)";
    } else if (opt.optimized && opt.first_use_height) {
      scanNote = ` (블록 #${Number(opt.first_use_height).toLocaleString()}부터 자동 스캔)`;
    }
    if (res.attached_existing) {
      showToast(`[VAULT_ATTACHED] 기존 노드 지갑 '${name}' 즉시 연결 완료${scanNote}`);
    } else {
      showToast(`[VAULT_CREATED] 워치온리 지갑 '${name}' 등록 완료${scanNote}`);
    }
    if (res.scanning_in_background) {
      isScanActive = true;
      window.rescheduleNodeStatusPoll?.();
    }
    await loadWallets(res.wallet?.name || name);
    renderManageWalletsList();
  } catch (e) {
    showToast(`지갑 생성 실패: ${e.message}`, true);
  } finally {
    if (btn) {
      btn.disabled = false;
      btn.classList.remove("is-loading");
      const rawLabel = "워치온리 지갑 생성 및 등록";
      btn.textContent = window.t ? window.t(rawLabel) : rawLabel;
    }
  }
}

let dragSrcWalletIdx = null;

function renderManageWalletsList() {
  const box = document.getElementById("manage-wallets-list");
  box.innerHTML = "";
  if (state.wallets.length === 0) {
    box.innerHTML = `<div class="mono" style="color:var(--text-muted);padding:12px;">등록된 지갑이 없습니다.</div>`;
    return;
  }
  state.wallets.forEach((w, idx) => {
    const disp = w.display_name || w.name;
    const isQrActive = w.name === activeDescQrWallet;
    const row = document.createElement("div");
    row.draggable = true;
    row.dataset.idx = String(idx);
    row.className = `wallet-manage-row${isQrActive ? " qr-active" : ""}`;

    row.addEventListener("dragstart", (e) => {
      dragSrcWalletIdx = idx;
      row.style.opacity = "0.45";
      e.dataTransfer.effectAllowed = "move";
    });
    row.addEventListener("dragend", () => {
      row.style.opacity = "1";
      dragSrcWalletIdx = null;
    });
    row.addEventListener("dragover", (e) => {
      e.preventDefault();
      e.dataTransfer.dropEffect = "move";
      row.style.borderColor = "var(--neon-cyan)";
    });
    row.addEventListener("dragleave", () => {
      row.style.borderColor = "";
    });
    row.addEventListener("drop", async (e) => {
      e.preventDefault();
      row.style.borderColor = "";
      if (dragSrcWalletIdx === null || dragSrcWalletIdx === idx) return;
      const arr = [...state.wallets];
      const [moved] = arr.splice(dragSrcWalletIdx, 1);
      arr.splice(idx, 0, moved);
      state.wallets = arr;
      renderManageWalletsList();
      try {
        await apiCall("/api/wallets/reorder", {
          method: "POST",
          body: JSON.stringify({ order: arr.map((item) => item.name) }),
        });
        await loadWallets(state.activeWallet);
        showToast("[REORDERED] 지갑 순서가 저장되었습니다.");
      } catch (err) {
        showToast(`순서 저장 실패: ${err.message}`, true);
      }
    });

    row.innerHTML = `
      <div class="wallet-manage-info">
        <span class="mono" style="color:var(--text-dim);font-size:15px;user-select:none;flex-shrink:0;" title="드래그하여 순서 변경">☰</span>
        <div class="wallet-manage-text">
          <div class="mono wallet-manage-name" title="${escHtml(disp)}">${escHtml(disp)}</div>
          <div class="mono wallet-manage-sub">
            <span class="wallet-manage-type" title="${escHtml(w.label_badge)}">${escHtml(w.label_badge)}</span>
            ${w.mfp ? renderMfpBadgeHtml(w.mfp, true) : ""}
          </div>
        </div>
      </div>
      <div class="wallet-manage-actions">
        <button class="cyber-btn sm" data-action="rescan">재스캔</button>
        <button class="cyber-btn sm ${isQrActive ? "primary" : ""}" data-action="qr">QR</button>
        <button class="cyber-btn sm" data-action="export">백업</button>
        <button class="cyber-btn sm" data-action="rename">이름</button>
        <button class="cyber-btn sm crimson" data-action="delete">삭제</button>
      </div>
    `;
    row.querySelector('[data-action="rescan"]')?.addEventListener("click", () => rescanWalletFromManager(w.name, disp));
    row.querySelector('[data-action="qr"]')?.addEventListener("click", () => showWalletDescriptorQr(w.name, disp));
    row.querySelector('[data-action="export"]')?.addEventListener("click", () => exportWalletDescriptor(w.name, disp));
    row.querySelector('[data-action="rename"]')?.addEventListener("click", () => renameWalletFromManager(w.name, disp));
    row.querySelector('[data-action="delete"]')?.addEventListener("click", () => deleteRegisteredWallet(w.name, disp));
    box.appendChild(row);
  });
}

window.rescanWalletFromManager = async function (walletName, displayName) {
  const input = prompt(
    `'${displayName}' 블록체인 재스캔 시작 블록 높이를 입력하세요.\n(0 = 제네시스 블록부터 전체 스캔, 최근 블록만 보려면 예: 850000)`,
    "0"
  );
  if (input === null) return;
  const startHeight = Math.max(0, parseInt(input.trim() || "0", 10) || 0);
  try {
    const res = await apiCall(`/api/wallets/${encodeURIComponent(walletName)}/rescan`, {
      method: "POST",
      body: JSON.stringify({ start_height: startHeight }),
    });
    document.getElementById("modal-manage-wallets").classList.add("hidden");
    if (res && res.skipped) {
      showToast("[RESCAN_SKIPPED] Electrs 기록상 이 지갑 주소의 거래가 없어 재스캔이 필요하지 않습니다.");
      return;
    }
    const realStart = Number(res?.start_height ?? startHeight);
    const optNote = res?.optimized ? " (첫 사용 블록으로 자동 조정)" : "";
    showToast(`[RESCAN_STARTED] 블록 #${realStart.toLocaleString()}부터 재스캔을 시작했습니다.${optNote}`);
    if (walletName === state.activeWallet) {
      isScanActive = true;
      window.rescheduleNodeStatusPoll?.();
      const st = await apiCall(`/api/wallets/${encodeURIComponent(walletName)}/status`).catch(() => null);
      if (st) updateScanBanner(st.scanning);
    }
  } catch (e) {
    showToast(`재스캔 시작 실패: ${e.message}`, true);
  }
};

let descQrData = null;
let descQrTimer = null;
let descQrMode = "static";
let activeDescQrWallet = null;

window.closeWalletDescriptorQr = function () {
  if (descQrTimer) {
    clearInterval(descQrTimer);
    descQrTimer = null;
  }
  activeDescQrWallet = null;
  document.getElementById("manage-desc-qr-panel")?.classList.add("hidden");
  renderManageWalletsList();
};

window.setDescQrMode = function (mode) {
  descQrMode = mode;
  document.getElementById("btn-desc-qr-coconut")?.classList.toggle("primary", mode === "coconut");
  document.getElementById("btn-desc-qr-static")?.classList.toggle("primary", mode === "static");
  document.getElementById("btn-desc-qr-ur")?.classList.toggle("primary", mode === "ur");
  if (descQrTimer) {
    clearInterval(descQrTimer);
    descQrTimer = null;
  }
  if (!descQrData) return;
  const img = document.getElementById("manage-desc-qr-img");
  const status = document.getElementById("manage-desc-qr-status");
  const ta = document.getElementById("manage-desc-qr-text");
  if (ta) {
    ta.value =
      mode === "coconut"
        ? descQrData.coconut_json || descQrData.multipath_descriptor || ""
        : descQrData.multipath_descriptor || descQrData.receive_descriptor || "";
  }
  if (mode === "coconut") {
    img.src = descQrData.qr_coconut || descQrData.qr_static || "";
    status.textContent = "";
    return;
  }
  if (mode === "static") {
    img.src = descQrData.qr_static || "";
    status.textContent = "";
    return;
  }
  const frames =
    (descQrData.ur_account_frames || []).length
      ? descQrData.ur_account_frames
      : (descQrData.ur_output_frames || []).length
      ? descQrData.ur_output_frames
      : descQrData.ur_frames || [];
  if (frames.length === 0) {
    img.src = descQrData.qr_static || "";
    status.textContent = "";
    return;
  }
  let idx = 0;
  const showFrame = () => {
    const f = frames[idx];
    img.src = f.qr_data_url || "";
    status.textContent = `${f.index} / ${f.total}`;
    idx = (idx + 1) % frames.length;
  };
  showFrame();
  if (frames.length > 1) {
    descQrTimer = setInterval(showFrame, 500);
  }
};

window.showWalletDescriptorQr = async function (walletName, displayName) {
  try {
    const data = await apiCall(`/api/wallets/${encodeURIComponent(walletName)}/export-descriptor`);
    descQrData = data;
    activeDescQrWallet = walletName;
    renderManageWalletsList();
    document.getElementById("manage-desc-qr-title").textContent = `${displayName || walletName} — QR`;
    document.getElementById("manage-desc-qr-text").value = data.multipath_descriptor || data.receive_descriptor || "";
    document.getElementById("btn-desc-qr-coconut")?.classList.toggle("hidden", !data.qr_coconut);
    document.getElementById("manage-desc-qr-panel").classList.remove("hidden");
    const defaultMode = data.qr_coconut
      ? "coconut"
      : "static";
    setDescQrMode(defaultMode);
  } catch (e) {
    showToast(`디스크립터 QR 생성 실패: ${e.message}`, true);
  }
};

window.exportWalletDescriptor = async function (walletName, displayName) {
  try {
    const data = await apiCall(`/api/wallets/${encodeURIComponent(walletName)}/export-descriptor`);
    const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${(displayName || walletName).replace(/\s+/g, "_")}_descriptor_backup.json`;
    a.click();
    URL.revokeObjectURL(url);
    showToast("[BACKUP_OK] 지갑 디스크립터 백업 파일이 저장되었습니다.");
  } catch (e) {
    showToast(`디스크립터 백업 실패: ${e.message}`, true);
  }
};

window.renameWalletFromManager = async function (walletName, currentDisplay) {
  const nextName = prompt("새 지갑 표시 이름을 입력하세요:", currentDisplay);
  if (!nextName || !nextName.trim() || nextName.trim() === currentDisplay) return;
  try {
    const res = await apiCall(`/api/wallets/${encodeURIComponent(walletName)}/rename`, {
      method: "POST",
      body: JSON.stringify({ display_name: nextName.trim() }),
    });
    if (walletName === state.activeWallet) {
      state.activeWalletMeta = res.wallet;
    }
    await loadWallets(state.activeWallet);
    renderManageWalletsList();
    showToast(`[RENAMED] 지갑 이름이 변경되었습니다.`);
  } catch (e) {
    showToast(`이름 변경 실패: ${e.message}`, true);
  }
};

window.deleteRegisteredWallet = async function (walletName, displayName) {
  if (!confirm(`정말로 '${displayName}' 지갑을 이 PC에서 삭제하시겠습니까?\n(이 PC의 로컬 메타데이터만 삭제되며 노드 지갑과 다른 PC에는 영향이 없습니다)`)) {
    return;
  }
  try {
    await apiCall(`/api/wallets/${encodeURIComponent(walletName)}`, { method: "DELETE" });
    if (state.activeWallet === walletName) {
      state.activeWallet = "";
      state.activeWalletMeta = null;
    }
    await loadWallets();
    renderManageWalletsList();
    showToast(`[DELETED] '${displayName}' 지갑 삭제 완료`);
  } catch (e) {
    showToast(`지갑 삭제 실패: ${e.message}`, true);
  }
};

// -----------------------------
// Event Listeners & Initialization
// -----------------------------
window.selectDonateAddress = async function (addr) {
  document.getElementById("btn-donate-blink")?.classList.toggle("primary", addr === "boricat@blink.sv");
  document.getElementById("btn-donate-wos")?.classList.toggle("primary", addr === "boricat@walletofsatoshi.com");
  const txtEl = document.getElementById("donate-addr-text");
  if (txtEl) txtEl.textContent = addr;
  try {
    const qr = await apiCall(`/api/qr?data=${encodeURIComponent("lightning:" + addr)}`);
    const img = document.getElementById("donate-qr-img");
    if (img && qr.data_url) img.src = qr.data_url;
  } catch (_) {}
};

window.openDonateModal = function () {
  document.getElementById("modal-donate")?.classList.remove("hidden");
  selectDonateAddress("boricat@blink.sv");
};

window.closeDonateModal = function () {
  document.getElementById("modal-donate")?.classList.add("hidden");
};

document.addEventListener("DOMContentLoaded", async () => {
  // Startup splash screen (dismiss after 1.4s or on click)
  const splash = document.getElementById("app-splash");
  if (splash) {
    let dismissed = false;
    const dismissSplash = () => {
      if (dismissed) return;
      dismissed = true;
      splash.classList.add("fade-out");
      setTimeout(() => splash.remove(), 480);
    };
    splash.addEventListener("click", dismissSplash);
    setTimeout(dismissSplash, 1400);
  }

  // Sidebar navigation
  document.querySelectorAll(".nav-item").forEach((btn) => {
    btn.addEventListener("click", () => switchTab(btn.dataset.tab));
  });

  // Wallet switcher
  document.getElementById("wallet-select").addEventListener("change", (e) => {
    selectWallet(e.target.value);
  });
  document.getElementById("psbt-wallet-select")?.addEventListener("change", (e) => {
    selectWallet(e.target.value);
  });

  // Unit toggle (BTC / SATS)
  document.getElementById("btn-toggle-unit").addEventListener("click", () => {
    state.unit = state.unit === "BTC" ? "SATS" : "BTC";
    updateTopbarSummary();
  });

  // Receive & Send amount unit selectors (BTC / sat)
  document.getElementById("rec-amount-unit").addEventListener("change", (e) => {
    const inp = document.getElementById("rec-amount-btc");
    const val = parseFloat(inp.value || "");
    if (e.target.value === "SATS") {
      inp.step = "1";
      inp.placeholder = "0";
      if (!isNaN(val) && val > 0) inp.value = String(Math.round(val * 100_000_000));
    } else {
      inp.step = "0.00000001";
      inp.placeholder = "0.00000000";
      if (!isNaN(val) && val > 0) inp.value = (val / 100_000_000).toFixed(8);
    }
    refreshReceiveQr();
  });

  document.getElementById("psbt-amount-unit").addEventListener("change", (e) => {
    const inp = document.getElementById("psbt-amount");
    const val = parseFloat(inp.value || "");
    if (e.target.value === "SATS") {
      inp.step = "1";
      inp.placeholder = "sat 단위 입력";
      if (!isNaN(val) && val > 0) inp.value = String(Math.round(val * 100_000_000));
    } else {
      inp.step = "0.00000001";
      inp.placeholder = "BTC 단위 입력 (예: 0.001)";
      if (!isNaN(val) && val > 0) inp.value = (val / 100_000_000).toFixed(8);
    }
  });

  // Privacy stealth mode toggle
  document.getElementById("btn-toggle-privacy").addEventListener("click", () => {
    state.privacyMode = !state.privacyMode;
    updateTopbarSummary();
    switchTab(state.activeTab, {
      focusOutpoint: state.flow.focusOutpoint,
      focusTxid: state.flow.focusTxid,
    });
  });

  // Network mode switch (Local / VPN) — serialized coalescing queue to prevent rapid-toggle races
  document.querySelectorAll("#network-mode-switch .net-mode-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const mode = btn.dataset.mode;
      if (mode !== "local" && mode !== "vpn") return;

      pendingNetworkMode = mode;
      abortNetworkRequests();
      updateNetworkModeUI({ mode, host: state.nodeStatus?.network?.host || "" });

      if (isSwitchingNetwork) return;
      isSwitchingNetwork = true;
      try {
        while (pendingNetworkMode) {
          const targetMode = pendingNetworkMode;
          pendingNetworkMode = null;
          const myEpoch = networkEpoch;
          try {
            const net = await apiCall("/api/node/network", {
              method: "POST",
              body: JSON.stringify({ mode: targetMode }),
            });
            if (net?.epoch) {
              lastServerNetworkEpoch = Math.max(lastServerNetworkEpoch, Number(net.epoch));
            }
            if (pendingNetworkMode || myEpoch !== networkEpoch) {
              continue;
            }
            updateNetworkModeUI(net);
            const coreOk = await loadNodeStatus({ expectedEpoch: myEpoch });
            if (pendingNetworkMode || myEpoch !== networkEpoch) {
              continue;
            }
            if (coreOk) {
              await loadWallets(null, { expectedEpoch: myEpoch });
            }
            if (pendingNetworkMode || myEpoch !== networkEpoch) {
              continue;
            }
            const shownMode = (net.mode || targetMode).toUpperCase();
            showToast(`[NET] ${shownMode} 모드 전환 (${net.host || "-"})`);
          } catch (e) {
            if (e?.name === "AbortError" || pendingNetworkMode || myEpoch !== networkEpoch) {
              continue;
            }
            const actual = state.nodeStatus?.network;
            if (actual) updateNetworkModeUI(actual);
            showToast(`네트워크 전환 실패: ${e.message}`, true);
          }
        }
      } finally {
        isSwitchingNetwork = false;
      }
    });
  });

  // Manual sync refresh
  document.getElementById("btn-refresh-all").addEventListener("click", async () => {
    const myEpoch = networkEpoch;
    const coreOk = await loadNodeStatus({ expectedEpoch: myEpoch });
    if (myEpoch !== networkEpoch) return;
    if (coreOk && (!state.activeWallet || !hasWalletSelectorOptions())) {
      await loadWallets(null, { expectedEpoch: myEpoch });
    } else if (coreOk) {
      await switchTab(state.activeTab, {
        focusOutpoint: state.flow.focusOutpoint,
        focusTxid: state.flow.focusTxid,
      });
    }
    if (coreOk) {
      showToast("[SYNC_OK] 풀노드 및 Electrs 데이터 동기화 완료");
    } else {
      showToast("노드 연결 실패: Core RPC 응답 없음", true);
    }
  });

  // Transactions search
  document.getElementById("tx-search-input").addEventListener("input", () => {
    renderTransactionsTable();
  });

  // Receive tab listeners
  document.getElementById("btn-generate-address").addEventListener("click", generateNewReceiveAddress);
  document.getElementById("rec-amount-btc").addEventListener("input", refreshReceiveQr);
  document.getElementById("rec-memo-input").addEventListener("input", refreshReceiveQr);
  document.getElementById("btn-copy-rec-addr").addEventListener("click", () => {
    copyText(state.currentReceiveAddress, "입금 주소");
  });
  document.getElementById("btn-copy-bip21").addEventListener("click", () => {
    copyText(buildBip21Uri(state.currentReceiveAddress), "BIP21 URI");
  });

  // UTXO Vault listeners
  document.getElementById("utxo-check-all").addEventListener("change", (e) => {
    const checked = e.target.checked;
    state.selectedOutpoints.clear();
    if (checked) {
      state.utxos.forEach((u) => {
        if (!u.frozen) state.selectedOutpoints.add(u.outpoint);
      });
    }
    renderUtxosTable();
  });
  document.getElementById("btn-send-selected-utxos").addEventListener("click", () => {
    switchTab("psbt");
  });

  // UTXO Reshape Modal listeners
  document.getElementById("btn-open-reshape-utxos").addEventListener("click", openReshapeModal);
  document.getElementById("btn-close-reshape").addEventListener("click", () => {
    document.getElementById("modal-reshape-utxos").classList.add("hidden");
  });
  document.getElementById("reshape-feerate-slider").addEventListener("input", (e) => {
    document.getElementById("reshape-feerate-val").textContent = e.target.value;
    updateReshapePreview();
  });
  document.getElementById("btn-submit-reshape").addEventListener("click", submitReshapeUtxos);

  // RBF Modal listeners
  document.getElementById("btn-close-rbf").addEventListener("click", () => {
    document.getElementById("modal-rbf").classList.add("hidden");
  });
  document.getElementById("rbf-feerate-slider").addEventListener("input", (e) => {
    document.getElementById("rbf-feerate-val").textContent = e.target.value;
  });
  document.getElementById("btn-submit-rbf").addEventListener("click", submitRbfPsbt);

  // UTXO Flow filter & pan/zoom listeners
  document.querySelectorAll(".flow-filter-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".flow-filter-btn").forEach((b) => b.classList.remove("primary"));
      btn.classList.add("primary");
      state.flow.filter = btn.dataset.filter;
      state.flow.selectedNodeId = null;
      updateFlowSelectionHighlight();
      updateFlowInspector();
    });
  });

  document.getElementById("flow-tx-select").addEventListener("change", (e) => {
    state.flow.selectedTxFilter = e.target.value;
    state.flow.selectedNodeId = e.target.value === "ALL" ? null : `tx:${e.target.value}`;
    layoutAndRenderDAG(true);
    updateFlowInspector();
  });

  const canvasBox = document.getElementById("flow-canvas-box");
  const zoomAroundCenter = (delta) => {
    const oldZoom = state.flow.zoom;
    const newZoom = Math.min(2.5, Math.max(0.25, Number((oldZoom + delta).toFixed(2))));
    if (newZoom !== oldZoom) {
      const cx = (canvasBox.clientWidth || 900) / 2;
      const cy = (canvasBox.clientHeight || 560) / 2;
      const ratio = newZoom / oldZoom;
      state.flow.panX = cx - (cx - state.flow.panX) * ratio;
      state.flow.panY = cy - (cy - state.flow.panY) * ratio;
      state.flow.zoom = newZoom;
      applyFlowViewportTransform();
    }
  };

  document.getElementById("btn-flow-clear-focus").addEventListener("click", () => {
    state.flow.selectedNodeId = null;
    loadFlowGraph(null, null);
  });
  document.getElementById("btn-flow-zoom-in").addEventListener("click", () => zoomAroundCenter(0.15));
  document.getElementById("btn-flow-zoom-out").addEventListener("click", () => zoomAroundCenter(-0.15));
  document.getElementById("btn-flow-reset-zoom").addEventListener("click", () => {
    fitFlowToViewport();
  });

  let dragMoved = false;
  let downX = 0;
  let downY = 0;

  canvasBox.addEventListener("mousedown", (e) => {
    dragMoved = false;
    if (e.target.closest(".dag-node-group")) return;
    state.flow.isDragging = true;
    downX = e.clientX;
    downY = e.clientY;
    state.flow.dragStartX = e.clientX - state.flow.panX;
    state.flow.dragStartY = e.clientY - state.flow.panY;
  });
  window.addEventListener("mousemove", (e) => {
    if (!state.flow.isDragging) return;
    if (Math.hypot(e.clientX - downX, e.clientY - downY) > 4) {
      dragMoved = true;
    }
    state.flow.panX = e.clientX - state.flow.dragStartX;
    state.flow.panY = e.clientY - state.flow.dragStartY;
    applyFlowViewportTransform();
  });
  window.addEventListener("mouseup", () => {
    state.flow.isDragging = false;
    setTimeout(() => { dragMoved = false; }, 0);
  });
  canvasBox.addEventListener(
    "wheel",
    (e) => {
      e.preventDefault();
      const rect = canvasBox.getBoundingClientRect();
      const mx = e.clientX - rect.left;
      const my = e.clientY - rect.top;
      const oldZoom = state.flow.zoom;
      const delta = e.deltaY < 0 ? 0.12 : -0.12;
      const newZoom = Math.min(2.5, Math.max(0.25, Number((oldZoom + delta).toFixed(2))));
      if (newZoom !== oldZoom) {
        const ratio = newZoom / oldZoom;
        state.flow.panX = mx - (mx - state.flow.panX) * ratio;
        state.flow.panY = my - (my - state.flow.panY) * ratio;
        state.flow.zoom = newZoom;
        applyFlowViewportTransform();
      }
    },
    { passive: false }
  );
  canvasBox.addEventListener("click", (e) => {
    if (dragMoved) {
      dragMoved = false;
      return;
    }
    if (!e.target.closest(".dag-node-group")) {
      state.flow.selectedNodeId = null;
      updateFlowSelectionHighlight();
      updateFlowInspector();
    }
  });

  // PSBT tab listeners
  document.getElementById("psbt-recipient").addEventListener("input", async (e) => {
    const val = e.target.value.trim();
    const badge = document.getElementById("psbt-addr-valid-badge");
    if (!val) {
      badge.textContent = "";
      return;
    }
    try {
      const res = await apiCall(`/api/validate-address?address=${encodeURIComponent(val)}`);
      if (res.isvalid) {
        badge.textContent = "✓ 유효한 주소 (validateaddress OK)";
        badge.style.color = "var(--neon-green)";
      } else {
        badge.textContent = "✕ 유효하지 않은 주소 형식";
        badge.style.color = "var(--neon-crimson)";
      }
    } catch (_) {}
  });

  document.getElementById("psbt-send-max").addEventListener("change", (e) => {
    document.getElementById("psbt-amount").disabled = e.target.checked;
  });

  document.getElementById("psbt-feerate-slider").addEventListener("input", (e) => {
    document.getElementById("psbt-feerate-display").textContent = e.target.value;
  });

  const opRetInput = document.getElementById("psbt-op-return");
  if (opRetInput) {
    opRetInput.addEventListener("input", (e) => {
      const bytes = new TextEncoder().encode(e.target.value.trim()).length;
      const badge = document.getElementById("psbt-op-return-bytes");
      badge.textContent = `${bytes} / 80 bytes`;
      badge.style.color = bytes > 80 ? "var(--neon-crimson)" : "var(--text-muted)";
    });
  }

  document.getElementById("btn-create-psbt").addEventListener("click", createUnsignedPsbt);
  document.getElementById("btn-download-psbt").addEventListener("click", downloadUnsignedPsbtFile);
  document.getElementById("btn-copy-psbt-b64").addEventListener("click", () => {
    copyText(state.unsignedPsbt?.psbt_base64, "PSBT Base64");
  });
  document.getElementById("btn-copy-psbt-hex").addEventListener("click", () => {
    copyText(state.unsignedPsbt?.psbt_hex, "PSBT Hex");
  });

  document.getElementById("psbt-file-input").addEventListener("change", (e) => {
    const fnEl = document.getElementById("psbt-file-name");
    if (e.target.files?.length) {
      if (fnEl) fnEl.textContent = Array.from(e.target.files).map((f) => f.name).join(", ");
      handlePsbtFilesUpload(e.target.files);
    } else if (fnEl) {
      fnEl.textContent = "선택된 파일 없음";
    }
  });
  let psbtPasteTimer = null;
  document.getElementById("psbt-signed-input")?.addEventListener("input", (e) => {
    clearTimeout(psbtPasteTimer);
    const val = (e.target.value || "").trim();
    if (val.length > 20) {
      psbtPasteTimer = setTimeout(() => {
        inspectAndCombineSignedPsbts();
      }, 250);
    }
  });

  // STEP 01 Recipient Address / BIP21 QR Scanner
  let recQrStream = null;
  let recQrTimer = null;
  function stopRecipientQrScanner() {
    if (recQrTimer) {
      clearInterval(recQrTimer);
      recQrTimer = null;
    }
    if (recQrStream) {
      recQrStream.getTracks().forEach((t) => t.stop());
      recQrStream = null;
    }
    document.getElementById("psbt-recipient-qr-box")?.classList.add("hidden");
  }
  function applyScannedRecipientQr(rawText) {
    const clean = (rawText || "").trim();
    if (!clean) {
      showToast("QR에서 유효한 주소를 읽지 못했습니다.", true);
      return;
    }
    let addr = clean;
    let btcAmt = null;
    if (clean.toLowerCase().startsWith("bitcoin:")) {
      const rest = clean.slice(8).replace(/^\/+/, "");
      const qIdx = rest.indexOf("?");
      addr = (qIdx >= 0 ? rest.slice(0, qIdx) : rest).trim();
      if (qIdx >= 0) {
        const params = new URLSearchParams(rest.slice(qIdx + 1));
        for (const k of params.keys()) {
          if (k.toLowerCase().startsWith("req-")) {
            showToast(`지원하지 않는 BIP-21 필수 파라미터(${k})가 포함되어 있습니다.`, true);
            return;
          }
        }
        const rawAmt = (params.get("amount") || "").trim();
        if (rawAmt) {
          if (!/^\d+(\.\d{1,8})?$/.test(rawAmt)) {
            showToast("BIP-21 QR의 금액 형식이 올바르지 않습니다.", true);
            return;
          }
          const aVal = parseFloat(rawAmt);
          if (aVal <= 0 || aVal > 21000000) {
            showToast("BIP-21 QR의 금액 범위가 올바르지 않습니다.", true);
            return;
          }
          btcAmt = aVal;
        }
      }
    }
    const recEl = document.getElementById("psbt-recipient");
    recEl.value = addr;
    recEl.dispatchEvent(new Event("input"));
    if (btcAmt !== null) {
      const amtEl = document.getElementById("psbt-amount");
      const psbtUnit = document.getElementById("psbt-amount-unit")?.value || "SATS";
      amtEl.value = psbtUnit === "SATS" ? Math.round(btcAmt * 100_000_000) : btcAmt.toFixed(8);
      document.getElementById("psbt-send-max").checked = false;
      amtEl.disabled = false;
    }
    showToast("[QR_ADDRESS] 받는 주소 QR 입력 완료");
  }
  document.getElementById("btn-rec-qr-stop").addEventListener("click", stopRecipientQrScanner);
  document.getElementById("btn-rec-qr-scan").addEventListener("click", async () => {
    stopRecipientQrScanner();
    const box = document.getElementById("psbt-recipient-qr-box");
    const video = document.getElementById("psbt-recipient-qr-video");
    try {
      recQrStream = await openCameraStream();
      video.srcObject = recQrStream;
      box.classList.remove("hidden");
      await populateAllCameraSelects();
      const canvas = document.createElement("canvas");
      let busy = false;
      recQrTimer = setInterval(async () => {
        if (busy || !video.videoWidth || !video.videoHeight) return;
        busy = true;
        try {
          canvas.width = video.videoWidth;
          canvas.height = video.videoHeight;
          canvas.getContext("2d").drawImage(video, 0, 0);
          const dataUrl = canvas.toDataURL("image/jpeg", 0.85);
          const res = await apiCall("/api/qr/decode-base64", {
            method: "POST",
            body: JSON.stringify({ image_base64: dataUrl }),
          });
          if (res.found && res.raw_text) {
            stopRecipientQrScanner();
            applyScannedRecipientQr(res.raw_text);
          }
        } catch (_) {
        } finally {
          busy = false;
        }
      }, 400);
    } catch (e) {
      showToast(`웹캠 접근 실패: ${e.message} — 'QR 이미지' 버튼을 사용하세요.`, true);
    }
  });
  document.getElementById("btn-rec-qr-img").addEventListener("click", () => {
    const inp = document.getElementById("psbt-recipient-qr-file");
    inp.value = "";
    inp.click();
  });
  document.getElementById("psbt-recipient-qr-file").addEventListener("change", async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const fd = new FormData();
    fd.append("file", file);
    try {
      const res = await fetch("/api/qr/decode-file", { method: "POST", body: fd });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "QR 인식 실패");
      applyScannedRecipientQr(data.raw_text);
    } catch (err) {
      showToast(`주소 QR 이미지 인식 실패: ${err.message}`, true);
    }
  });

  let psbtQrStream = null;
  let psbtQrTimer = null;
  function stopPsbtQrScanner() {
    if (psbtQrTimer) {
      clearInterval(psbtQrTimer);
      psbtQrTimer = null;
    }
    if (psbtQrStream) {
      psbtQrStream.getTracks().forEach((t) => t.stop());
      psbtQrStream = null;
    }
    document.getElementById("psbt-qr-scanner-box")?.classList.add("hidden");
  }
  function applyScannedPsbtText(rawText) {
    const clean = (rawText || "").trim();
    if (!clean) {
      showToast("QR에서 유효한 PSBT 데이터를 읽지 못했습니다.", true);
      return;
    }
    const ta = document.getElementById("psbt-signed-input");
    ta.value = ta.value.trim() ? `${ta.value.trim()}\n${clean}` : clean;
    showToast("[QR_PSBT] 서명된 PSBT QR 인식 완료");
    inspectAndCombineSignedPsbts();
  }
  document.getElementById("btn-psbt-qr-stop").addEventListener("click", stopPsbtQrScanner);
  document.getElementById("btn-psbt-qr-scan").addEventListener("click", async () => {
    stopPsbtQrScanner();
    const box = document.getElementById("psbt-qr-scanner-box");
    const video = document.getElementById("psbt-qr-video");
    const progEl = document.getElementById("psbt-ur-progress");
    const sessionId = `ur_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`;
    if (progEl) progEl.textContent = "카메라 스캔 대기 중 (정적 QR / 애니메이션 UR 모두 지원)...";
    try {
      psbtQrStream = await openCameraStream();
      video.srcObject = psbtQrStream;
      box.classList.remove("hidden");
      await populateAllCameraSelects();
      const canvas = document.createElement("canvas");
      let busy = false;
      psbtQrTimer = setInterval(async () => {
        if (busy || !video.videoWidth || !video.videoHeight) return;
        busy = true;
        try {
          canvas.width = video.videoWidth;
          canvas.height = video.videoHeight;
          canvas.getContext("2d").drawImage(video, 0, 0);
          const dataUrl = canvas.toDataURL("image/jpeg", 0.92);
          const res = await apiCall("/api/psbt/ur-decode-step", {
            method: "POST",
            body: JSON.stringify({ session_id: sessionId, image_base64: dataUrl }),
          });
          if (res.found) {
            if (res.complete && res.psbt_base64) {
              stopPsbtQrScanner();
              applyScannedPsbtText(res.psbt_base64);
            } else if (progEl) {
              const pct = Math.round((res.progress || 0) * 100);
              progEl.textContent = `애니메이션 QR 수집 중: ${res.received || 0} / ${res.total || "?"} 프레임 (${pct}%)`;
            }
          }
        } catch (err) {
          if (progEl && err?.message) progEl.textContent = `스캔 오류: ${err.message}`;
        } finally {
          busy = false;
        }
      }, 160);
    } catch (e) {
      showToast(`웹캠 접근 실패: ${e.message} — 'QR 이미지' 버튼을 사용하세요.`, true);
    }
  });
  document.getElementById("btn-psbt-qr-img").addEventListener("click", () => {
    const inp = document.getElementById("psbt-qr-file-input");
    inp.value = "";
    inp.click();
  });
  document.getElementById("psbt-qr-file-input").addEventListener("change", async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const fd = new FormData();
    fd.append("file", file);
    try {
      const res = await fetch("/api/qr/decode-file", { method: "POST", body: fd });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "QR 인식 실패");
      applyScannedPsbtText(data.raw_text);
    } catch (err) {
      showToast(`PSBT QR 이미지 인식 실패: ${err.message}`, true);
    }
  });
  document.getElementById("btn-broadcast-psbt").addEventListener("click", broadcastFinalPsbt);

  // New Wallet Modal listeners
  document.getElementById("btn-open-new-wallet").addEventListener("click", () => {
    stopQrScanner();
    document.getElementById("modal-manage-wallets").classList.add("hidden");
    state.autoDetectedMultisig = false;
    switchNewWalletMode("easy");
    document.getElementById("nw-name").value = "";
    document.getElementById("nw-script-type").value = "auto";
    document.getElementById("nw-m-required").value = "2";
    document.getElementById("nw-multipath-desc").value = "";
    document.getElementById("nw-recv-desc").value = "";
    document.getElementById("nw-change-desc").value = "";
    document.querySelectorAll("input[name='nw-scan-mode']").forEach((r) => {
      r.checked = r.value === "zero";
    });
    document.getElementById("nw-date-picker-box")?.classList.add("hidden");
    const dateInp = document.getElementById("nw-scan-date");
    if (dateInp) dateInp.value = "";
    state.newWalletSigners = [{ key: "", fingerprint: "", derivation_path: "" }];
    document.getElementById("nw-prefix-warning").classList.add("hidden");
    document.getElementById("nw-auto-detected-info")?.classList.add("hidden");
    renderNewWalletSigners();
    document.getElementById("modal-new-wallet").classList.remove("hidden");
  });
  document.getElementById("btn-close-new-wallet").addEventListener("click", () => {
    stopQrScanner();
    document.getElementById("modal-new-wallet").classList.add("hidden");
  });
  document.getElementById("nw-qr-file-input").addEventListener("change", async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const fd = new FormData();
    fd.append("file", file);
    try {
      const res = await fetch("/api/qr/decode-file", { method: "POST", body: fd });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "QR 인식 실패");
      applyDecodedQrResult(qrTargetSignerIdx, data);
    } catch (err) {
      showToast(`QR 이미지 인식 실패: ${err.message}`, true);
    }
  });
  document.getElementById("nw-script-type").addEventListener("change", renderNewWalletSigners);
  document.getElementById("btn-nw-add-signer").addEventListener("click", () => {
    state.newWalletSigners.push({ key: "", fingerprint: "", derivation_path: "" });
    renderNewWalletSigners();
  });
  document.querySelectorAll("input[name='nw-scan-mode']").forEach((r) => {
    r.addEventListener("change", (e) => {
      document.getElementById("nw-date-picker-box").classList.toggle("hidden", e.target.value !== "date");
    });
  });
  document.getElementById("btn-submit-new-wallet").addEventListener("click", submitCreateNewWallet);

  // Tx Detail Modal close
  document.getElementById("btn-close-tx-detail").addEventListener("click", () => {
    document.getElementById("modal-tx-detail").classList.add("hidden");
  });

  // Manage Wallets Modal (Order & Delete)
  document.getElementById("btn-manage-wallets").addEventListener("click", () => {
    renderManageWalletsList();
    document.getElementById("modal-manage-wallets").classList.remove("hidden");
  });
  document.getElementById("btn-close-manage-wallets").addEventListener("click", () => {
    closeWalletDescriptorQr();
    document.getElementById("modal-manage-wallets").classList.add("hidden");
  });

  // Camera selector change listeners
  document.querySelectorAll(".camera-select").forEach((sel) => {
    sel.addEventListener("change", (e) => {
      selectedCameraId = e.target.value;
      localStorage.setItem("cyberwatch_camera_id", selectedCameraId);
      document.querySelectorAll(".camera-select").forEach((other) => {
        if (other !== sel) other.value = selectedCameraId;
      });
      if (sel.id === "nw-camera-select" && qrStream) startQrScanner(qrTargetSignerIdx);
      else if (sel.id === "rec-camera-select" && recQrStream) document.getElementById("btn-rec-qr-scan").click();
      else if (sel.id === "psbt-camera-select" && psbtQrStream) document.getElementById("btn-psbt-qr-scan").click();
    });
  });

  // Theme switcher
  const savedTheme = localStorage.getItem("cyberwatch_theme") || "dawn-silk";
  applyTheme(savedTheme);
  document.getElementById("theme-select").addEventListener("change", (e) => {
    applyTheme(e.target.value);
  });

  // Vault lock Enter key support
  document.getElementById("vault-pw-input")?.addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      if (!state.vaultInitialized) {
        document.getElementById("vault-pw-confirm")?.focus();
      } else {
        submitVaultUnlock();
      }
    }
  });
  document.getElementById("vault-pw-confirm")?.addEventListener("keydown", (e) => {
    if (e.key === "Enter") submitVaultUnlock();
  });

  // Initial Boot
  const bootCoreOk = await loadNodeStatus();
  if (!state.vaultLocked && bootCoreOk) {
    await loadWallets();
  }

  // Periodic background status, reconnect recovery & scan progress check (non-overlapping)
  let pollTimer = null;
  async function runNodeStatusPoll() {
    if (document.hidden || state.vaultLocked || isSwitchingNetwork || isPollingStatus) return;
    isPollingStatus = true;
    const pollEpoch = networkEpoch;
    try {
      const coreOk = await loadNodeStatus({ expectedEpoch: pollEpoch, isPoll: true });
      if (pollEpoch === networkEpoch && !isSwitchingNetwork) {
        if (coreOk && (!state.activeWallet || !hasWalletSelectorOptions())) {
          await loadWallets(null, { expectedEpoch: pollEpoch });
        } else if (coreOk && state.activeWallet) {
          const portfolioList = state.overview?.portfolio || [];
          const otherScanning = portfolioList.filter(
            (p) => p.name !== state.activeWallet && p.scanning && typeof p.scanning === "object"
          );
          const prevActiveScanning =
            Boolean(portfolioList.find((p) => p.name === state.activeWallet)?.scanning) ||
            (isScanActive && otherScanning.length === 0);
          let scanJustFinished = false;
          let activeScanNow = prevActiveScanning;
          try {
            const st = await apiCall(`/api/wallets/${encodeURIComponent(state.activeWallet)}/status`);
            if (pollEpoch === networkEpoch) {
              activeScanNow = Boolean(st.scanning && typeof st.scanning === "object");
              updateScanBanner(st.scanning);
              if (prevActiveScanning && !activeScanNow) {
                scanJustFinished = true;
              }
            }
          } catch (_) {}
          for (const pw of otherScanning) {
            if (pollEpoch !== networkEpoch) break;
            try {
              const otherSt = await apiCall(`/api/wallets/${encodeURIComponent(pw.name)}/status`);
              if (pollEpoch === networkEpoch) {
                syncDashboardWalletScanStatus(pw.name, otherSt.scanning);
                if (!(otherSt.scanning && typeof otherSt.scanning === "object")) {
                  scanJustFinished = true;
                }
              }
            } catch (_) {}
          }
          if (pollEpoch === networkEpoch) {
            isScanActive =
              activeScanNow ||
              Boolean((state.overview?.portfolio || []).some((p) => p.scanning && typeof p.scanning === "object"));
            if (scanJustFinished) {
              if (state.activeTab === "overview") await loadOverview();
              else if (["transactions", "utxos", "flow"].includes(state.activeTab)) await switchTab(state.activeTab);
            }
          }
        }
      }
    } finally {
      isPollingStatus = false;
    }
  }
  function scheduleNodeStatusPoll() {
    clearTimeout(pollTimer);
    pollTimer = setTimeout(async () => {
      await runNodeStatusPoll();
      scheduleNodeStatusPoll();
    }, consecutiveStatusFailures > 0 ? POLL_MS_RETRY : (isScanActive ? POLL_MS_SCANNING : POLL_MS_IDLE));
  }
  window.rescheduleNodeStatusPoll = scheduleNodeStatusPoll;
  document.addEventListener("visibilitychange", async () => {
    if (!document.hidden) {
      await runNodeStatusPoll();
      scheduleNodeStatusPoll();
    }
  });
  scheduleNodeStatusPoll();
});
