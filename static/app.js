/**
 * CobraVoz Orchestrator UI + Citas + Pendientes/Adelantos + Real-Time Dock.
 */
(() => {
  const state = {
    currentView: "cobravoz",
    currentCobro: null,
    resumen: null,
    movimientos: [],
    citas: [],
    selectedCategory: null,
    ingresosPeriodo: "dia",
    citaFilter: "todas",
    pendientesTab: "por_cobrar",
    countdownTimer: null,
    eventsWs: null,
  };

  const els = {
    loginGate: document.getElementById("login-gate"),
    salonPulse: document.getElementById("salon-pulse"),
    loginMenuBtn: document.getElementById("login-menu-btn"),
    loginDrawer: document.getElementById("login-drawer"),
    loginDrawerBackdrop: document.getElementById("login-drawer-backdrop"),
    loginDrawerClose: document.getElementById("login-drawer-close"),
    loginForm: document.getElementById("login-form"),
    loginEmail: document.getElementById("login-email"),
    loginPassword: document.getElementById("login-password"),
    loginTogglePw: document.getElementById("login-toggle-pw"),
    loginEyeOpen: document.getElementById("login-eye-open"),
    loginEyeClosed: document.getElementById("login-eye-closed"),
    loginRemember: document.getElementById("login-remember"),
    loginFeedback: document.getElementById("login-feedback"),
    demoAccessBtn: document.getElementById("demo-access-btn"),
    loginForgotBtn: document.getElementById("login-forgot-btn"),
    loginRegisterBtn: document.getElementById("login-register-btn"),
    splash: document.getElementById("splash"),
    sidebar: document.getElementById("sidebar"),
    sidebarToggle: document.getElementById("sidebar-toggle"),
    sidebarBrand: document.getElementById("sidebar-brand"),
    headerLeft: document.getElementById("header-left"),
    goHomeBtn: document.getElementById("go-home-btn"),
    installAppBtn: document.getElementById("install-app-btn"),
    errorBanner: document.getElementById("error-banner"),
    errorTitle: document.getElementById("error-title"),
    errorMessage: document.getElementById("error-message"),
    errorClose: document.getElementById("error-close"),
    badgeCitas: document.getElementById("badge-citas"),
    mbadgeCitas: document.getElementById("mbadge-citas"),
    badgePendientes: document.getElementById("badge-pendientes"),
    mbadgePendientes: document.getElementById("mbadge-pendientes"),
    stateReady: document.getElementById("state-ready"),
    stateActive: document.getElementById("state-active"),
    statePaid: document.getElementById("state-paid"),
    stateCitaOk: document.getElementById("state-cita-ok"),
    voiceOrb: document.getElementById("voice-orb"),
    orbMicIcon: document.getElementById("orb-mic-icon"),
    orbWaves: document.getElementById("orb-waves"),
    voicePillBtn: document.getElementById("voice-pill-btn"),
    voicePillMicIcon: document.getElementById("voice-pill-mic-icon"),
    voicePillPauseIcon: document.getElementById("voice-pill-pause-icon"),
    voicePillPlayIcon: document.getElementById("voice-pill-play-icon"),
    voicePillText: document.getElementById("voice-pill-text"),
    textForm: document.getElementById("text-charge-form"),
    chargeInput: document.getElementById("charge-input"),
    textSubmitBtn: document.getElementById("text-submit-btn"),
    activeCategory: document.getElementById("active-category"),
    activeTipo: document.getElementById("active-tipo"),
    activeAmount: document.getElementById("active-amount"),
    activeConcept: document.getElementById("active-concept"),
    activeClient: document.getElementById("active-client"),
    activeQrImg: document.getElementById("active-qr-img"),
    activeQrPlaceholder: document.getElementById("active-qr-placeholder"),
    activeRef: document.getElementById("active-ref"),
    activeCountdown: document.getElementById("active-countdown"),
    cancelChargeBtn: document.getElementById("cancel-charge-btn"),
    newFromActiveBtn: document.getElementById("new-from-active-btn"),
    paidAmount: document.getElementById("paid-amount"),
    paidConcept: document.getElementById("paid-concept"),
    paidClient: document.getElementById("paid-client"),
    paidCategory: document.getElementById("paid-category"),
    paidRef: document.getElementById("paid-ref"),
    paidTxn: document.getElementById("paid-txn"),
    nextChargeBtn: document.getElementById("next-charge-btn"),
    citaOkServicio: document.getElementById("cita-ok-servicio"),
    citaOkCliente: document.getElementById("cita-ok-cliente"),
    citaOkFecha: document.getElementById("cita-ok-fecha"),
    citaOkCat: document.getElementById("cita-ok-cat"),
    citaOkEstado: document.getElementById("cita-ok-estado"),
    goCitasBtn: document.getElementById("go-citas-btn"),
    doneCitaBtn: document.getElementById("done-cita-btn"),
    ingresosTitle: document.getElementById("ingresos-title"),
    ingresosDate: document.getElementById("ingresos-date"),
    kpiPagado: document.getElementById("kpi-pagado"),
    kpiPendiente: document.getElementById("kpi-pendiente"),
    kpiAdelantos: document.getElementById("kpi-adelantos"),
    viewCategoryBars: document.getElementById("view-category-bars"),
    viewMovementsList: document.getElementById("view-movements-list"),
    viewCitasList: document.getElementById("view-citas-list"),
    viewPendientesList: document.getElementById("view-pendientes-list"),
    editCitaBackdrop: document.getElementById("edit-cita-backdrop"),
    editCitaModal: document.getElementById("edit-cita-modal"),
    editCitaSub: document.getElementById("edit-cita-sub"),
    editCitaClose: document.getElementById("edit-cita-close"),
    editCitaCancel: document.getElementById("edit-cita-cancel"),
    editCitaForm: document.getElementById("edit-cita-form"),
    editCitaDia: document.getElementById("edit-cita-dia"),
    editCitaMes: document.getElementById("edit-cita-mes"),
    editCitaHora: document.getElementById("edit-cita-hora"),
    editCitaErr: document.getElementById("edit-cita-err"),
    editCitaSave: document.getElementById("edit-cita-save"),
  };

  function formatMoney(value) {
    const formatted = new Intl.NumberFormat("es-MX", {
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    }).format(Number(value || 0));
    return `$${formatted}`;
  }

  function showError(title, message) {
    els.errorTitle.textContent = title;
    els.errorMessage.textContent = message;
    els.errorBanner.classList.remove("hidden");
  }

  function hideError() {
    els.errorBanner.classList.add("hidden");
  }

  function switchView(viewName) {
    state.currentView = viewName;
    document.querySelectorAll(".view").forEach((el) => el.classList.add("hidden"));
    const target = document.getElementById(`view-${viewName}`);
    if (target) target.classList.remove("hidden");

    document.querySelectorAll("[data-view]").forEach((btn) => {
      btn.classList.toggle("active", btn.getAttribute("data-view") === viewName);
    });
  }

  function showHarnessState(view) {
    els.stateReady.classList.toggle("hidden", view !== "ready");
    els.stateActive.classList.toggle("hidden", view !== "active");
    els.statePaid.classList.toggle("hidden", view !== "paid");
    els.stateCitaOk.classList.toggle("hidden", view !== "cita");
    if (view !== "active" && state.countdownTimer) {
      clearInterval(state.countdownTimer);
      state.countdownTimer = null;
    }
  }

  function startCountdown(seconds) {
    if (state.countdownTimer) clearInterval(state.countdownTimer);
    if (!seconds || seconds <= 0) {
      els.activeCountdown.textContent = "Sin expiración";
      return;
    }
    let remaining = seconds;
    const render = () => {
      const mins = Math.floor(remaining / 60);
      const secs = String(remaining % 60).padStart(2, "0");
      els.activeCountdown.textContent = `${mins}:${secs}`;
    };
    render();
    state.countdownTimer = setInterval(() => {
      remaining = Math.max(0, remaining - 1);
      render();
      if (remaining === 0) {
        clearInterval(state.countdownTimer);
        state.countdownTimer = null;
      }
    }, 1000);
  }

  function pauseConversationForQr() {
    if (window.CobraVoiceClient.isActive() && !window.CobraVoiceClient.isPaused()) {
      window.CobraVoiceClient.setPaused(true);
      syncVoiceUi(true, true);
      clearLiveCaptionIfActive();
    }
  }

  function renderActiveCobro(cobro) {
    state.currentCobro = cobro;
    pauseConversationForQr();
    hideError();
    switchView("cobravoz");
    els.activeCategory.textContent = cobro.categoria;
    els.activeTipo.classList.toggle("hidden", cobro.tipo !== "adelanto");
    if (cobro.tipo === "adelanto") {
      els.activeTipo.textContent = cobro.cita_fecha
        ? `Adelanto · ${cobro.cita_fecha}`
        : "Adelanto";
    }
    els.activeAmount.textContent = formatMoney(cobro.amount);
    els.activeConcept.textContent = cobro.concept;
    els.activeClient.textContent = cobro.cliente;
    els.activeRef.textContent = cobro.num_ref;

    if (cobro.qr_image_data_url) {
      els.activeQrImg.src = cobro.qr_image_data_url;
      els.activeQrImg.classList.remove("hidden");
      els.activeQrPlaceholder.classList.add("hidden");
    } else {
      els.activeQrImg.classList.add("hidden");
      els.activeQrPlaceholder.classList.remove("hidden");
    }

    startCountdown(cobro.expiration);
    showHarnessState("active");
  }

  function renderPaidCobro(cobro) {
    state.currentCobro = cobro;
    switchView("cobravoz");
    els.paidAmount.textContent = formatMoney(cobro.amount);
    els.paidConcept.textContent = cobro.concept;
    els.paidClient.textContent = cobro.cliente;
    els.paidCategory.textContent = cobro.categoria;
    els.paidRef.textContent = cobro.num_ref;
    els.paidTxn.textContent = cobro.transaction_id || "Confirmado";
    showHarnessState("paid");
  }

  function renderCitaScheduled(cita) {
    hideError();
    switchView("cobravoz");
    els.citaOkServicio.textContent = cita.servicio;
    els.citaOkCliente.textContent = cita.cliente;
    els.citaOkFecha.textContent = cita.fecha_hora;
    els.citaOkCat.textContent = cita.categoria;
    els.citaOkEstado.textContent = cita.estado === "confirmada" ? "Confirmada" : "Agendada";
    showHarnessState("cita");
  }

  function renderCategoryBarsInto(container, porCategoria) {
    container.innerHTML = "";
    porCategoria.forEach((cat) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "cat-row" + (state.selectedCategory === cat.categoria ? " active" : "");
      btn.innerHTML = `
        <div class="cat-row-top">
          <span>${cat.categoria} <span class="mono" style="color:var(--slate-500);font-weight:500;">(${cat.conteo})</span></span>
          <span class="mono">${formatMoney(cat.total)} · ${cat.porcentaje}%</span>
        </div>
        <div class="bar-track"><div class="bar-fill" style="width:${Math.min(100, cat.porcentaje)}%"></div></div>
      `;
      btn.addEventListener("click", () => {
        state.selectedCategory = state.selectedCategory === cat.categoria ? null : cat.categoria;
        renderAllPanels();
      });
      container.appendChild(btn);
    });
  }

  function createEmptyStateItem(message, ctaText) {
    const empty = document.createElement("li");
    empty.className = "empty-state-card";
    empty.innerHTML = `<span class="movement-sub">${message}</span>`;
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "empty-cta-btn";
    btn.textContent = ctaText;
    btn.addEventListener("click", () => {
      switchView("cobravoz");
      showHarnessState("ready");
      if (els.chargeInput) els.chargeInput.focus();
    });
    empty.appendChild(btn);
    return empty;
  }

  function renderMovementsInto(container, items, emptyText) {
    container.innerHTML = "";
    if (items.length === 0) {
      container.appendChild(createEmptyStateItem(emptyText, "Ir a CobraVoz →"));
      return;
    }

    items.forEach((m) => {
      const li = document.createElement("li");
      const isPending = m.estado === "pendiente";
      li.className = "movement-item" + (isPending ? " clickable" : "");
      const timeLabel = m.created_at
        ? new Date(m.created_at).toLocaleTimeString("es-MX", { hour: "2-digit", minute: "2-digit" })
        : "";
      const tipoLabel = m.tipo === "adelanto" ? ` · Adelanto${m.cita_fecha ? ` (${m.cita_fecha})` : ""}` : "";
      li.innerHTML = `
        <div>
          <div class="movement-title">${m.concept}</div>
          <div class="movement-sub">${timeLabel} · ${m.cliente} · ${m.categoria}${tipoLabel}</div>
        </div>
        <div class="movement-right">
          <div class="movement-title mono">${formatMoney(m.amount)}</div>
          <span class="status-tag status-${m.estado}">${m.estado}</span>
        </div>
      `;
      if (isPending) {
        li.addEventListener("click", () => {
          renderActiveCobro(m);
        });
      }
      container.appendChild(li);
    });
  }

  function citaStatusBadge(cita) {
    if (cita.estado === "confirmada") return { cls: "status-pagado", label: "Confirmada" };
    if (cita.estado === "pendiente_adelanto") return { cls: "status-pendiente", label: "Reservada" };
    if (cita.estado === "agendada") return { cls: "status-pagado", label: "Agendada" };
    if (cita.estado === "completada") return { cls: "status-cancelado", label: "Completada" };
    return { cls: "status-cancelado", label: "Cancelada" };
  }

  async function updateCitaEstado(citaId, estado) {
    const resp = await fetch(`/api/citas/${citaId}/estado`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ estado }),
    });
    if (resp.ok) await refreshData();
  }

  let editingCitaId = null;

  if (els.editCitaDia && els.editCitaDia.options.length === 0) {
    for (let d = 1; d <= 31; d += 1) {
      const opt = document.createElement("option");
      opt.value = String(d);
      opt.textContent = String(d);
      els.editCitaDia.appendChild(opt);
    }
  }

  function closeEditCitaModal() {
    editingCitaId = null;
    if (els.editCitaBackdrop) els.editCitaBackdrop.classList.add("hidden");
    if (els.editCitaModal) els.editCitaModal.classList.add("hidden");
    if (els.editCitaErr) els.editCitaErr.classList.add("hidden");
  }

  function parseCitaToModalFields(fechaHora) {
    const meses = [
      "enero", "febrero", "marzo", "abril", "mayo", "junio",
      "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre",
    ];
    const now = new Date();
    let dia = now.getDate();
    let mes = meses[now.getMonth()];
    let hora = "12:00";

    const raw = String(fechaHora || "").toLowerCase();
    const dm = raw.match(/\b(\d{1,2})\s+de\s+(enero|febrero|marzo|abril|mayo|junio|julio|agosto|septiembre|octubre|noviembre|diciembre)\b/);
    if (dm) {
      dia = Math.min(31, Math.max(1, parseInt(dm[1], 10)));
      mes = dm[2];
    }
    const tm = raw.match(/\b(\d{1,2}):(\d{2})\s*(am|pm)\b/);
    if (tm) {
      let hh = parseInt(tm[1], 10);
      const mm = tm[2];
      const ap = tm[3];
      if (ap === "pm" && hh < 12) hh += 12;
      if (ap === "am" && hh === 12) hh = 0;
      hora = `${String(hh).padStart(2, "0")}:${mm}`;
    }
    return { dia: String(dia), mes, hora };
  }

  function openEditCitaModal(cita) {
    if (!els.editCitaModal || !els.editCitaBackdrop) return;
    editingCitaId = cita.id;
    if (els.editCitaSub) {
      els.editCitaSub.textContent = `${cita.cliente} · ${cita.servicio}`;
    }
    const parsed = parseCitaToModalFields(cita.fecha_hora);
    if (els.editCitaDia) els.editCitaDia.value = parsed.dia;
    if (els.editCitaMes) els.editCitaMes.value = parsed.mes;
    if (els.editCitaHora) els.editCitaHora.value = parsed.hora;
    if (els.editCitaErr) {
      els.editCitaErr.textContent = "";
      els.editCitaErr.classList.add("hidden");
    }
    if (els.editCitaSave) els.editCitaSave.disabled = false;
    els.editCitaBackdrop.classList.remove("hidden");
    els.editCitaModal.classList.remove("hidden");
  }

  [els.editCitaClose, els.editCitaCancel, els.editCitaBackdrop].forEach((el) => {
    if (el) el.addEventListener("click", closeEditCitaModal);
  });

  if (els.editCitaForm) {
    els.editCitaForm.addEventListener("submit", async (ev) => {
      ev.preventDefault();
      if (!editingCitaId) return;
      const dia = els.editCitaDia ? els.editCitaDia.value : "";
      const mes = els.editCitaMes ? els.editCitaMes.value : "";
      const hora = els.editCitaHora ? els.editCitaHora.value : "";
      if (!dia || !mes || !hora) return;

      if (els.editCitaSave) els.editCitaSave.disabled = true;
      if (els.editCitaErr) els.editCitaErr.classList.add("hidden");

      const year = new Date().getFullYear();
      const fechaTexto = `${dia} de ${mes} ${year} ${hora}`;
      const res = await updateCitaFecha(editingCitaId, fechaTexto);
      if (!res.ok) {
        if (els.editCitaErr) {
          els.editCitaErr.textContent = res.error;
          els.editCitaErr.classList.remove("hidden");
        }
        if (els.editCitaSave) els.editCitaSave.disabled = false;
        return;
      }
      closeEditCitaModal();
    });
  }

  async function updateCitaFecha(citaId, fechaHora) {
    const resp = await fetch(`/api/citas/${citaId}/fecha`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ fecha_hora: fechaHora }),
    });
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok) {
      const detail = data && data.detail;
      const msg =
        detail && typeof detail === "object"
          ? detail.message || detail.error_type
          : typeof detail === "string"
            ? detail
            : "No se pudo cambiar la fecha de la cita.";
      return { ok: false, error: msg };
    }
    await refreshData();
    return { ok: true, cita: data };
  }

  function normalizeName(val) {
    return String(val || "")
      .toLowerCase()
      .normalize("NFD")
      .replace(/[\u0300-\u036f]/g, "")
      .trim()
      .replace(/\s+/g, " ");
  }

  function computePaidCitasMap() {
    const movimientos = state.movimientos || [];
    const activeCitas = (state.citas || []).filter((c) => c.estado !== "cancelada");
    const usedPaidCobroIds = new Set();
    const paidByCitaId = new Map();

    activeCitas.forEach((c) => {
      if (c.cobro_id) usedPaidCobroIds.add(c.cobro_id);
    });

    activeCitas.forEach((cita) => {
      let paidAmount = 0;
      if (cita.adelanto_pagado && Number(cita.adelanto_monto) > 0) {
        paidAmount = Number(cita.adelanto_monto);
      } else {
        const linkedPaidCobro = cita.cobro_id
          ? movimientos.find((m) => m.id === cita.cobro_id && m.estado === "pagado")
          : null;
        if (linkedPaidCobro) {
          paidAmount = Number(linkedPaidCobro.amount);
          usedPaidCobroIds.add(linkedPaidCobro.id);
        } else if (
          cita.estado === "agendada" ||
          cita.estado === "pendiente_adelanto" ||
          cita.estado === "confirmada"
        ) {
          const targetClient = normalizeName(cita.cliente);
          const citaTs = Date.parse(cita.created_at || "") || 0;
          let bestCobro = null;
          let bestDiff = Infinity;
          movimientos.forEach((m) => {
            if (
              m.estado !== "pagado" ||
              m.tipo !== "adelanto" ||
              m.cita_id ||
              usedPaidCobroIds.has(m.id) ||
              normalizeName(m.cliente) !== targetClient
            ) {
              return;
            }
            const mTs = Date.parse(m.created_at || "") || 0;
            const diff = Math.abs(mTs - citaTs);
            if (diff <= 2 * 60 * 60 * 1000 && diff < bestDiff) {
              bestDiff = diff;
              bestCobro = m;
            }
          });
          if (bestCobro) {
            paidAmount = Number(bestCobro.amount);
            usedPaidCobroIds.add(bestCobro.id);
          }
        }
      }
      if (paidAmount > 0) {
        paidByCitaId.set(cita.id, paidAmount);
      }
    });

    return paidByCitaId;
  }

  function effectiveCitaEstado(cita, paidByCitaId) {
    const paidAmount = paidByCitaId.get(cita.id) || 0;
    if (paidAmount > 0 && (cita.estado === "agendada" || cita.estado === "pendiente_adelanto")) {
      return "confirmada";
    }
    return cita.estado;
  }

  function renderCitasList() {
    const container = els.viewCitasList;
    if (!container) return;
    container.innerHTML = "";

    const paidByCitaId = computePaidCitasMap();
    const items = (state.citas || []).filter((c) => {
      if (c.estado === "cancelada") return false;
      const effEstado = effectiveCitaEstado(c, paidByCitaId);
      if (state.citaFilter === "todas") return true;
      if (state.citaFilter === "agendada") {
        return effEstado === "agendada" || effEstado === "pendiente_adelanto";
      }
      return effEstado === state.citaFilter;
    });

    if (items.length === 0) {
      container.appendChild(
        createEmptyStateItem("Sin citas ni reservas registradas todavía.", "Agendar en CobraVoz →")
      );
      return;
    }

    items.forEach((cita) => {
      const effEstado = effectiveCitaEstado(cita, paidByCitaId);
      const li = document.createElement("li");
      li.className = `movement-item cita-card cita-state-${effEstado}`;
      const badge = citaStatusBadge({ ...cita, estado: effEstado });

      const left = document.createElement("div");
      left.innerHTML = `
        <div class="movement-title">${cita.cliente}</div>
        <div class="movement-sub"><span class="cita-time">${cita.fecha_hora}</span></div>
        <div class="movement-sub">${cita.servicio} · ${cita.categoria}</div>
      `;

      const paidAmount = paidByCitaId.get(cita.id) || 0;
      const paidHtml =
        paidAmount > 0
          ? `<div class="movement-title mono cita-paid-amount">Pagó ${formatMoney(paidAmount)}</div>`
          : "";

      const right = document.createElement("div");
      right.className = "movement-right";
      right.innerHTML = `${paidHtml}<span class="status-tag ${badge.cls}">${badge.label}</span>`;

      const actions = document.createElement("div");
      actions.className = "cita-actions";

      if (effEstado !== "completada" && effEstado !== "cancelada") {
        if (effEstado !== "confirmada") {
          const confirmBtn = document.createElement("button");
          confirmBtn.type = "button";
          confirmBtn.className = "mini-btn mini-btn-brand";
          confirmBtn.textContent = "Confirmar";
          confirmBtn.addEventListener("click", () => updateCitaEstado(cita.id, "confirmada"));
          actions.appendChild(confirmBtn);
        }

        const editBtn = document.createElement("button");
        editBtn.type = "button";
        editBtn.className = "mini-btn";
        editBtn.textContent = "Editar";
        editBtn.addEventListener("click", () => openEditCitaModal(cita));
        actions.appendChild(editBtn);

        const doneBtn = document.createElement("button");
        doneBtn.type = "button";
        doneBtn.className = "mini-btn";
        doneBtn.textContent = "Completar";
        doneBtn.addEventListener("click", () => updateCitaEstado(cita.id, "completada"));
        actions.appendChild(doneBtn);

        const cancelBtn = document.createElement("button");
        cancelBtn.type = "button";
        cancelBtn.className = "mini-btn mini-btn-danger";
        cancelBtn.textContent = "Cancelar";
        cancelBtn.addEventListener("click", () => updateCitaEstado(cita.id, "cancelada"));
        actions.appendChild(cancelBtn);
      }

      right.appendChild(actions);
      li.appendChild(left);
      li.appendChild(right);
      container.appendChild(li);
    });
  }

  function updateNavBadges(r) {
    const setBadge = (el, count) => {
      if (!el) return;
      el.textContent = String(count);
      el.classList.toggle("hidden", count <= 0);
    };
    setBadge(els.badgeCitas, r.conteo_citas || 0);
    setBadge(els.mbadgeCitas, r.conteo_citas || 0);
    setBadge(els.badgePendientes, r.conteo_pendientes || 0);
    setBadge(els.mbadgePendientes, r.conteo_pendientes || 0);
  }

  function renderAllPanels() {
    const r = state.resumen;
    if (!r) return;

    if (els.ingresosTitle) {
      const titles = {
        dia: "Ingresos de hoy",
        semana: "Ingresos (7 días)",
        mes: "Ingresos del mes",
      };
      els.ingresosTitle.textContent = titles[state.ingresosPeriodo] || "Ingresos de hoy";
    }
    els.ingresosDate.textContent = r.fecha;
    els.kpiPagado.textContent = formatMoney(r.total_pagado);
    els.kpiPendiente.textContent = formatMoney(r.total_pendiente);
    els.kpiAdelantos.textContent = String(r.conteo_adelantos);

    updateNavBadges(r);
    renderCategoryBarsInto(els.viewCategoryBars, r.por_categoria);

    document.querySelectorAll("#conceptos-filters .filter-pill").forEach((pill) => {
      const cat = pill.getAttribute("data-cat") || null;
      pill.classList.toggle("active", cat === state.selectedCategory);
    });

    const paidMovimientos = state.movimientos.filter((m) => m.estado === "pagado");
    const filteredConceptos = state.selectedCategory
      ? paidMovimientos.filter((m) => m.categoria === state.selectedCategory)
      : paidMovimientos;

    renderMovementsInto(
      els.viewMovementsList,
      filteredConceptos,
      `Sin cobros pagados hoy${state.selectedCategory ? ` en ${state.selectedCategory}` : ""}.`
    );

    const pendientesItems =
      state.pendientesTab === "adelantos"
        ? state.movimientos.filter((m) => m.tipo === "adelanto" && m.estado !== "cancelado")
        : state.movimientos.filter((m) => m.estado === "pendiente");
    const pendEmpty =
      state.pendientesTab === "adelantos"
        ? "Sin adelantos registrados hoy."
        : "No hay cobros pendientes.";
    renderMovementsInto(els.viewPendientesList, pendientesItems, pendEmpty);

    if (els.salonPulse) {
      const activeCitas = state.citas.filter(
        (c) => c.estado !== "completada" && c.estado !== "cancelada"
      ).length;
      const agendaText =
        activeCitas === 0
          ? "Agenda libre"
          : activeCitas === 1
            ? "1 cita activa"
            : `${activeCitas} citas activas`;
      els.salonPulse.textContent = `Alexandra Pink · ${agendaText} · Cobro QR listo`;
    }

    renderCitasList();
  }

  async function refreshData() {
    const periodo = encodeURIComponent(state.ingresosPeriodo || "dia");
    const [resumenResp, listResp, citasResp] = await Promise.all([
      fetch(`/api/resumen-dia?periodo=${periodo}`),
      fetch("/api/cobros"),
      fetch("/api/citas"),
    ]);
    if (resumenResp.ok) state.resumen = await resumenResp.json();
    if (listResp.ok) state.movimientos = await listResp.json();
    if (citasResp.ok) state.citas = await citasResp.json();
    renderAllPanels();
  }

  let liveRole = null;
  let liveBuffer = "";

  function updateSendButtonState() {
    const isCaption = els.textForm && els.textForm.classList.contains("is-live-caption");
    els.textSubmitBtn.disabled = isCaption || els.chargeInput.value.trim().length === 0;
  }

  function setInputCaption(text, isAiOrStatus) {
    if (!els.chargeInput || !els.textForm) return;
    els.chargeInput.value = text;
    els.textForm.classList.toggle("is-live-caption", Boolean(isAiOrStatus));
    els.chargeInput.scrollLeft = els.chargeInput.scrollWidth;
    updateSendButtonState();
  }

  function clearLiveCaptionIfActive() {
    if (!els.chargeInput || !els.textForm) return;
    if (els.textForm.classList.contains("is-live-caption") || liveRole === "ai" || liveRole === "status") {
      els.chargeInput.value = "";
      els.textForm.classList.remove("is-live-caption");
      liveRole = null;
      liveBuffer = "";
      updateSendButtonState();
    }
  }

  function appendLiveTranscript(role, chunk) {
    const raw = chunk || "";
    if (!raw.trim()) return;
    if (liveRole !== role) {
      liveRole = role;
      liveBuffer = raw.trimStart();
    } else {
      const trimmedStart = raw.trimStart();
      if (trimmedStart.startsWith(liveBuffer)) {
        liveBuffer = trimmedStart;
      } else if (!liveBuffer.endsWith(raw)) {
        liveBuffer += raw;
      }
    }
    const display = liveRole === "ai" ? `CobraVoz: ${liveBuffer.trim()}` : liveBuffer.trim();
    setInputCaption(display, role === "ai");
  }

  async function submitOrchestratorText(text) {
    hideError();
    els.textSubmitBtn.disabled = true;
    try {
      const resp = await fetch("/api/orquestar", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text }),
      });
      const data = await resp.json();
      if (!resp.ok) {
        const detail = data.detail;
        const msg =
          typeof detail === "object"
            ? `${detail.error_type}: ${detail.message}`
            : String(detail || "Error al procesar la solicitud");
        showError("Error en CobraVoz", msg);
        return;
      }

      if (data.cobro) {
        renderActiveCobro(data.cobro);
      } else if (data.cita) {
        renderCitaScheduled(data.cita);
      }
      await refreshData();
      els.chargeInput.value = "";
    } catch (err) {
      showError("Error de red", String(err.message || err));
    } finally {
      updateSendButtonState();
    }
  }

  let eventsPollTimer = null;
  let eventsWsFailures = 0;

  function startEventsPolling() {
    if (eventsPollTimer) return;
    eventsPollTimer = setInterval(async () => {
      try {
        await refreshData();
        if (state.currentCobro && state.currentCobro.estado === "pendiente") {
          const res = await fetch(`/api/cobros/${encodeURIComponent(state.currentCobro.id)}`);
          if (res.ok) {
            const latest = await res.json();
            if (latest.estado === "pagado") {
              renderPaidCobro(latest);
              await refreshData();
              if (window.CobraVoiceClient && typeof window.CobraVoiceClient.announce === "function") {
                window.CobraVoiceClient.announce(
                  `Pago QR recibido de ${latest.cliente} por $${Number(latest.amount).toFixed(2)} pesos por ${latest.concept}.`
                );
              }
            }
          }
        }
      } catch (_) {}
    }, 3000);
  }

  function connectEventsWs() {
    const proto = location.protocol === "https:" ? "wss:" : "ws:";
    const ws = new WebSocket(`${proto}//${location.host}/ws/events`);
    state.eventsWs = ws;

    ws.onopen = () => {
      eventsWsFailures = 0;
      if (eventsPollTimer) {
        clearInterval(eventsPollTimer);
        eventsPollTimer = null;
      }
    };

    ws.onmessage = async (event) => {
      try {
        const msg = JSON.parse(event.data);
        if (msg.type === "resumen_updated") {
          state.resumen = msg.payload;
          renderAllPanels();
        } else if (msg.type === "cobro_created") {
          renderActiveCobro(msg.payload);
          await refreshData();
        } else if (msg.type === "cobro_paid") {
          if (state.currentCobro && state.currentCobro.id === msg.payload.id) {
            renderPaidCobro(msg.payload);
          }
          await refreshData();
        } else if (msg.type === "cita_created") {
          if (!msg.payload.codi_qr_id) {
            renderCitaScheduled(msg.payload);
          }
          await refreshData();
        } else if (msg.type === "cobro_updated" || msg.type === "cita_updated") {
          await refreshData();
        } else if (msg.type === "pey_error") {
          showError(msg.payload.error_type || "Error en cobro", msg.payload.message);
        }
      } catch (_) {}
    };

    ws.onclose = () => {
      eventsWsFailures += 1;
      startEventsPolling();
      if (eventsWsFailures < 3) {
        setTimeout(connectEventsWs, 2500);
      }
    };
  }

  window.addEventListener("cobravoz:tool_result", async (event) => {
    const detail = event && event.detail ? event.detail : {};
    if (detail.type === "cobro_created" && detail.payload) {
      renderActiveCobro(detail.payload);
      await refreshData();
    } else if (detail.type === "cita_created" && detail.payload) {
      renderCitaScheduled(detail.payload);
      await refreshData();
    } else if (detail.type === "cita_updated") {
      await refreshData();
    }
  });

  // Navigation & Filters
  els.sidebarToggle.addEventListener("click", () => {
    els.sidebar.classList.toggle("expanded");
  });

  [els.sidebarBrand, els.goHomeBtn].forEach((btn) => {
    btn.addEventListener("click", () => {
      switchView("cobravoz");
      showHarnessState("ready");
    });
  });

  document.querySelectorAll("[data-view]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const view = btn.getAttribute("data-view");
      switchView(view);
      if (view === "cobravoz") {
        showHarnessState("ready");
      }
    });
  });

  document.querySelectorAll("#ingresos-filters .filter-pill").forEach((pill) => {
    pill.addEventListener("click", async () => {
      const nextPeriodo = pill.getAttribute("data-periodo") || "dia";
      if (nextPeriodo === state.ingresosPeriodo) return;
      state.ingresosPeriodo = nextPeriodo;
      document
        .querySelectorAll("#ingresos-filters .filter-pill")
        .forEach((p) => p.classList.toggle("active", p === pill));
      await refreshData();
    });
  });

  document.querySelectorAll("#conceptos-filters .filter-pill").forEach((pill) => {
    pill.addEventListener("click", () => {
      state.selectedCategory = pill.getAttribute("data-cat") || null;
      renderAllPanels();
    });
  });

  document.querySelectorAll("#citas-filters .filter-pill").forEach((pill) => {
    pill.addEventListener("click", () => {
      state.citaFilter = pill.getAttribute("data-cita-filter") || "todas";
      document
        .querySelectorAll("#citas-filters .filter-pill")
        .forEach((p) => p.classList.toggle("active", p === pill));
      renderCitasList();
    });
  });

  document.querySelectorAll("#pendientes-filters .filter-pill").forEach((pill) => {
    pill.addEventListener("click", () => {
      state.pendientesTab = pill.getAttribute("data-pend-tab") || "por_cobrar";
      document
        .querySelectorAll("#pendientes-filters .filter-pill")
        .forEach((p) => p.classList.toggle("active", p === pill));
      renderAllPanels();
    });
  });

  // Orchestrator & Harness States
  els.chargeInput.addEventListener("focus", () => {
    if (liveRole === "ai" || liveRole === "status" || els.textForm.classList.contains("is-live-caption")) {
      clearLiveCaptionIfActive();
    }
  });
  els.chargeInput.addEventListener("input", () => {
    els.textForm.classList.remove("is-live-caption");
    liveRole = null;
    liveBuffer = "";
    updateSendButtonState();
  });
  els.errorClose.addEventListener("click", hideError);

  els.textForm.addEventListener("submit", (e) => {
    e.preventDefault();
    if (els.textForm.classList.contains("is-live-caption")) return;
    const text = els.chargeInput.value.trim();
    if (text) submitOrchestratorText(text);
  });

  els.cancelChargeBtn.addEventListener("click", async () => {
    if (!state.currentCobro) return;
    await fetch(`/api/cobros/${state.currentCobro.id}/cancelar`, { method: "POST" });
    state.currentCobro = null;
    showHarnessState("ready");
    await refreshData();
  });

  els.newFromActiveBtn.addEventListener("click", () => showHarnessState("ready"));
  els.nextChargeBtn.addEventListener("click", () => {
    state.currentCobro = null;
    showHarnessState("ready");
  });
  els.doneCitaBtn.addEventListener("click", () => showHarnessState("ready"));
  els.goCitasBtn.addEventListener("click", () => {
    showHarnessState("ready");
    switchView("citas");
  });

  function syncVoiceUi(sessionActive, paused) {
    const conversing = sessionActive && !paused;

    if (els.voiceOrb) {
      els.voiceOrb.classList.remove("connecting");
      els.voiceOrb.classList.toggle("conversing", conversing);
      els.voiceOrb.classList.toggle("paused", sessionActive && paused);
      if (!conversing) {
        els.voiceOrb.style.setProperty("--wave-amp", "0");
      }
    }
    if (els.orbMicIcon && els.orbWaves) {
      els.orbMicIcon.classList.toggle("hidden", conversing);
      els.orbWaves.classList.toggle("hidden", !conversing);
    }
    if (els.voicePillBtn) {
      els.voicePillBtn.classList.remove("is-connecting");
      els.voicePillBtn.classList.toggle("is-cta", !conversing);
      els.voicePillBtn.classList.toggle("is-active", conversing);
    }
    if (els.voicePillMicIcon && els.voicePillPauseIcon && els.voicePillPlayIcon) {
      els.voicePillMicIcon.classList.toggle("hidden", sessionActive);
      els.voicePillPauseIcon.classList.toggle("hidden", !conversing);
      els.voicePillPlayIcon.classList.toggle("hidden", !(sessionActive && paused));
    }
    if (els.voicePillText) {
      if (!sessionActive) {
        els.voicePillText.textContent = "Iniciar conversación";
      } else if (paused) {
        els.voicePillText.textContent = "Continuar conversación";
      } else {
        els.voicePillText.textContent = "Pausar conversación";
      }
    }
  }

  // CobraVoz Live Pill Control (only this button starts/pauses/resumes voice)
  if (els.voicePillBtn) {
    els.voicePillBtn.addEventListener("click", async () => {
      if (window.CobraVoiceClient.isActive()) {
        const nextPaused = !window.CobraVoiceClient.isPaused();
        window.CobraVoiceClient.setPaused(nextPaused);
        syncVoiceUi(true, nextPaused);
        if (nextPaused) {
          clearLiveCaptionIfActive();
        }
        return;
      }

      hideError();
      els.voicePillBtn.disabled = true;
      els.voicePillBtn.classList.add("is-connecting");
      if (els.voicePillText) {
        els.voicePillText.textContent = "Contactando a CobraVoz…";
      }
      if (els.voiceOrb) {
        els.voiceOrb.classList.remove("conversing", "paused");
        els.voiceOrb.classList.add("connecting");
        els.voiceOrb.style.setProperty("--wave-amp", "0.28");
      }
      if (els.orbMicIcon && els.orbWaves) {
        els.orbMicIcon.classList.add("hidden");
        els.orbWaves.classList.remove("hidden");
      }
      liveRole = "status";
      liveBuffer = "";
      setInputCaption("Contactando a CobraVoz…", true);

      await window.CobraVoiceClient.start({
        onReady: () => {
          els.voicePillBtn.disabled = false;
          syncVoiceUi(true, false);
          if (liveRole === "status") {
            setInputCaption("CobraVoz listo…", true);
          }
        },
        onAudioLevel: (level) => {
          if (els.voiceOrb) {
            els.voiceOrb.style.setProperty("--wave-amp", level.toFixed(3));
          }
        },
        onTranscriptUser: (text) => {
          appendLiveTranscript("user", text);
        },
        onTranscriptAi: (text) => {
          appendLiveTranscript("ai", text);
        },
        onTurnComplete: () => {
          liveRole = null;
        },
        onError: (msg) => {
          els.voicePillBtn.disabled = false;
          clearLiveCaptionIfActive();
          showError("Voz (CobraVoz)", msg);
        },
        onStopped: () => {
          els.voicePillBtn.disabled = false;
          syncVoiceUi(false, false);
          clearLiveCaptionIfActive();
        },
      });
    });
  }

  let deferredInstallPrompt = null;

  function setInstallAvailable(available) {
    if (els.installAppBtn) {
      els.installAppBtn.classList.toggle("hidden", !available);
    }
    if (els.headerLeft) {
      els.headerLeft.classList.toggle("show-install", available);
    }
  }

  function syncPlaceholder() {
    if (!els.chargeInput) return;
    const isMobile = window.matchMedia("(max-width: 639px)").matches;
    els.chargeInput.placeholder = isMobile
      ? "Cobra o agenda una cita..."
      : "Cobra o agenda una cita (ej. cita a Laura sábado 11am o cobra $350)...";
  }

  function setupPwa() {
    if ("serviceWorker" in navigator) {
      navigator.serviceWorker.register("/sw.js").catch(() => {});
    }
    const isInstalled =
      window.matchMedia("(display-mode: standalone)").matches ||
      window.navigator.standalone === true;
    if (isInstalled) {
      setInstallAvailable(false);
      return;
    }
    window.addEventListener("beforeinstallprompt", (event) => {
      event.preventDefault();
      deferredInstallPrompt = event;
      setInstallAvailable(true);
    });
    window.addEventListener("appinstalled", () => {
      deferredInstallPrompt = null;
      setInstallAvailable(false);
    });
    if (els.installAppBtn) {
      els.installAppBtn.addEventListener("click", async () => {
        if (!deferredInstallPrompt) return;
        deferredInstallPrompt.prompt();
        await deferredInstallPrompt.userChoice.catch(() => null);
        deferredInstallPrompt = null;
        setInstallAvailable(false);
      });
    }
  }

  let appEntered = false;

  function showLoginFeedback(message) {
    if (!els.loginFeedback) return;
    els.loginFeedback.textContent = message;
    els.loginFeedback.classList.remove("hidden");
  }

  function setLoginDrawerOpen(open) {
    if (!els.loginDrawer || !els.loginDrawerBackdrop) return;
    els.loginDrawer.classList.toggle("hidden", !open);
    els.loginDrawerBackdrop.classList.toggle("hidden", !open);
    if (els.loginMenuBtn) {
      els.loginMenuBtn.setAttribute("aria-expanded", String(open));
    }
    if (open && els.loginEmail) {
      setTimeout(() => els.loginEmail.focus(), 40);
    }
  }

  function enterApp(_mode) {
    if (appEntered) return;
    appEntered = true;

    setLoginDrawerOpen(false);
    if (els.loginGate) {
      els.loginGate.classList.add("hidden");
    }

    if (els.splash) {
      els.splash.classList.remove("hidden", "fade-out", "active");
      void els.splash.offsetWidth;
      els.splash.classList.add("active");
      setTimeout(() => {
        if (!els.splash) return;
        els.splash.classList.add("fade-out");
        setTimeout(() => {
          if (!els.splash) return;
          els.splash.classList.add("hidden");
          els.splash.classList.remove("active", "fade-out");
        }, 260);
      }, 3000);
    }

    refreshData();
    connectEventsWs();
    if (window.CobraVoiceClient && typeof window.CobraVoiceClient.prefetchToken === "function") {
      window.CobraVoiceClient.prefetchToken();
    }
  }

  function setupLoginGate() {
    if (!els.loginGate) {
      enterApp("direct");
      return;
    }

    try {
      const remembered = localStorage.getItem("cobravoz_remember_email");
      if (remembered && els.loginEmail) {
        els.loginEmail.value = remembered;
        if (els.loginRemember) els.loginRemember.checked = true;
      }
    } catch (_) {}

    if (els.loginTogglePw && els.loginPassword) {
      els.loginTogglePw.addEventListener("click", () => {
        const show = els.loginPassword.type === "password";
        els.loginPassword.type = show ? "text" : "password";
        if (els.loginEyeOpen && els.loginEyeClosed) {
          els.loginEyeOpen.classList.toggle("hidden", !show);
          els.loginEyeClosed.classList.toggle("hidden", show);
        }
      });
    }

    if (els.loginForm) {
      els.loginForm.addEventListener("submit", (e) => {
        e.preventDefault();
        const email = els.loginEmail ? els.loginEmail.value.trim() : "";
        const password = els.loginPassword ? els.loginPassword.value.trim() : "";
        if (!email || !password) {
          showLoginFeedback("Ingresa tu correo electrónico y contraseña, o usa el botón Demo.");
          return;
        }
        try {
          if (els.loginRemember && els.loginRemember.checked) {
            localStorage.setItem("cobravoz_remember_email", email);
          } else {
            localStorage.removeItem("cobravoz_remember_email");
          }
        } catch (_) {}
        enterApp("login");
      });
    }

    if (els.demoAccessBtn) {
      els.demoAccessBtn.addEventListener("click", () => {
        enterApp("demo");
      });
    }

    if (els.loginMenuBtn) {
      els.loginMenuBtn.addEventListener("click", () => {
        setLoginDrawerOpen(true);
      });
    }
    if (els.loginDrawerClose) {
      els.loginDrawerClose.addEventListener("click", () => {
        setLoginDrawerOpen(false);
      });
    }
    if (els.loginDrawerBackdrop) {
      els.loginDrawerBackdrop.addEventListener("click", () => {
        setLoginDrawerOpen(false);
      });
    }
    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && els.loginDrawer && !els.loginDrawer.classList.contains("hidden")) {
        setLoginDrawerOpen(false);
      }
    });

    [els.loginForgotBtn, els.loginRegisterBtn]
      .filter(Boolean)
      .forEach((btn) => {
        btn.addEventListener("click", () => {
          showLoginFeedback(
            "Para esta demo puedes ingresar directo con el botón Demo o con tu correo y contraseña."
          );
        });
      });
  }

  async function init() {
    syncPlaceholder();
    window.matchMedia("(max-width: 639px)").addEventListener("change", syncPlaceholder);
    setupPwa();
    setupLoginGate();
  }

  init();
})();
