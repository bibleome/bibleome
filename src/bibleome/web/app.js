/* Bibleome Open-Source Interactive Multilingual SPA (v0.2.0) */
(function () {
  "use strict";

  const $ = (s, root) => (root || document).querySelector(s);
  const esc = (t) =>
    String(t == null ? "" : t).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

  const SUPPORTED_LANGS = [
    { code: "en", label: "English", native: "English" },
    { code: "zh-HK", label: "繁體中文", native: "繁體中文（香港）" },
    { code: "ja", label: "日本語", native: "日本語" },
    { code: "ar", label: "العربية", native: "العربية (RTL)" },
  ];

  const STATE = {
    lang: "en",
    msg: {},
    books: [],
    translations: [],
    health: null,
    lens: "read",
    mode: "seg", // 'seg' | 'ch'
    cur: { b: 45, c: 8, tr: "", v: null },
    chapterData: null,
    panelStack: [],
    topicFilter: { testament: "", q: "" },
  };

  function T(key, vars) {
    let out = STATE.msg[key] || key;
    if (vars) {
      for (const k of Object.keys(vars)) {
        out = out.split("{" + k + "}").join(String(vars[k]));
      }
    }
    return out;
  }

  function lossColor(pct) {
    if (pct == null) return "transparent";
    const clamped = Math.max(0, Math.min(100, Number(pct)));
    const h = (1 - clamped / 100) * 130;
    return `hsl(${h.toFixed(0)}, 70%, ${(42 + (clamped / 100) * 12).toFixed(0)}%)`;
  }

  async function api(path) {
    const sep = path.includes("?") ? "&" : "?";
    const r = await fetch("/api" + path + sep + "lang=" + encodeURIComponent(STATE.lang));
    if (!r.ok) {
      const e = await r.json().catch(() => ({ detail: r.statusText }));
      throw new Error(e.detail || "HTTP " + r.status);
    }
    return r.json();
  }

  function detectInitialLang() {
    const q = new URLSearchParams(location.search).get("lang");
    if (q && SUPPORTED_LANGS.some((x) => x.code === q)) return q;
    const saved = localStorage.getItem("bib_lang");
    if (saved && SUPPORTED_LANGS.some((x) => x.code === saved)) return saved;
    const nav = (navigator.language || "en").toLowerCase();
    if (nav.startsWith("zh")) return "zh-HK";
    if (nav.startsWith("ja")) return "ja";
    if (nav.startsWith("ar")) return "ar";
    return "en";
  }

  async function loadLocale(lang) {
    STATE.lang = lang;
    localStorage.setItem("bib_lang", lang);
    try {
      const r = await fetch(`/static/locales/${encodeURIComponent(lang)}.json`);
      STATE.msg = r.ok ? await r.json() : {};
    } catch (_) {
      STATE.msg = {};
    }
    const dir = STATE.msg.direction === "rtl" ? "rtl" : "ltr";
    document.documentElement.lang = lang;
    document.documentElement.dir = dir;
    $("#omni").placeholder = T("search_placeholder");
    $("#lensRead").textContent = T("lens_read");
    $("#lensTopics").textContent = T("lens_topics");
    $("#settingsBtn").title = T("settings");
  }

  function applyTheme(theme) {
    localStorage.setItem("bib_theme", theme);
    const dark = theme === "dark" || (theme === "auto" && matchMedia("(prefers-color-scheme: dark)").matches);
    document.documentElement.classList.toggle("light", !dark);
  }

  function defaultTranslationForLang(lang) {
    const list = STATE.translations;
    if (!list.length) return "";
    const base = lang.split("-")[0].toLowerCase();
    const match = list.find((t) => !t.is_original && (t.lang || "").toLowerCase().startsWith(base));
    if (match) return match.code;
    const nonOrig = list.find((t) => !t.is_original);
    return (nonOrig || list[0]).code;
  }

  function bookOf(no) {
    return STATE.books.find((b) => b.book_no === Number(no));
  }

  function pickInitialChapter() {
    const rom = bookOf(45);
    if (rom && (rom.chapters_list || []).includes(8)) return { b: 45, c: 8 };
    const first = STATE.books.find((b) => (b.chapters_list || []).length > 0);
    if (first) return { b: first.book_no, c: first.chapters_list[0] };
    return { b: 1, c: 1 };
  }

  /* ── Floating Panel Stack (#pstack) ── */
  function panelPush(title, html) {
    STATE.panelStack.push({ title, html });
    renderPanel();
  }

  function renderPanel() {
    const top = STATE.panelStack[STATE.panelStack.length - 1];
    if (!top) return;
    $("#ptitle").textContent = top.title;
    $("#pbody").innerHTML = top.html;
    $("#pbody").scrollTop = 0;
    $("#pback").style.display = STATE.panelStack.length > 1 ? "flex" : "none";
    $("#pstack").classList.add("up");
  }

  function panelBack() {
    STATE.panelStack.pop();
    if (STATE.panelStack.length) renderPanel();
    else panelClose();
  }

  function panelClose() {
    STATE.panelStack.length = 0;
    const p = $("#pstack");
    p.classList.remove("up");
    p.dataset.tall = "0";
    p.style.top = "";
    p.style.height = "";
    $("#psize").textContent = "⌃";
  }

  function panelToggleSize() {
    const p = $("#pstack");
    const tall = p.dataset.tall !== "1";
    p.dataset.tall = tall ? "1" : "0";
    if (tall) {
      p.style.top = "62px";
      p.style.height = "auto";
      $("#psize").textContent = "⌄";
    } else {
      p.style.top = "";
      p.style.height = "";
      $("#psize").textContent = "⌃";
    }
  }

  /* ── Router ── */
  function setLensActive(lens) {
    STATE.lens = lens;
    $("#lensRead").classList.toggle("on", lens === "read");
    $("#lensTopics").classList.toggle("on", lens === "topics");
  }

  function updateCrumb() {
    const bk = bookOf(STATE.cur.b);
    $("#lensCrumb").textContent = bk ? `${bk.name} ${STATE.cur.c}` : "";
  }

  function navigateHash(hash) {
    if (location.hash === hash) handleHash();
    else location.hash = hash;
  }

  async function handleHash() {
    const raw = (location.hash || "").replace(/^#\/?/, "");
    if (raw.startsWith("topics")) {
      setLensActive("topics");
      await renderTopicsView();
      return;
    }
    if (raw.startsWith("search?")) {
      setLensActive("read");
      const q = new URLSearchParams(raw.slice(7)).get("q") || "";
      if (q) {
        $("#omni").value = q;
        await renderSearchView(q);
        return;
      }
    }
    setLensActive("read");
    const m = raw.match(/^read\/(\d+)\/(\d+)(?:\?(.*))?$/);
    if (m) {
      STATE.cur.b = Number(m[1]);
      STATE.cur.c = Number(m[2]);
      const qs = new URLSearchParams(m[3] || "");
      if (qs.get("tr")) STATE.cur.tr = qs.get("tr");
      STATE.cur.v = qs.get("v") ? Number(qs.get("v")) : null;
    } else {
      const def = pickInitialChapter();
      STATE.cur.b = def.b;
      STATE.cur.c = def.c;
    }
    if (!STATE.cur.tr) STATE.cur.tr = defaultTranslationForLang(STATE.lang);
    await renderReaderShell();
  }

  /* ── Reader View ── */
  async function renderReaderShell() {
    const canvas = $("#canvas");
    if (!$("#rvMain", canvas)) {
      canvas.innerHTML = `
        <div class="picker">
          <div class="picker-row">
            <select id="selTr" aria-label="Translation"></select>
            <select id="selBook" aria-label="Book"></select>
            <select id="selCh" aria-label="Chapter"></select>
            <select id="selV" aria-label="Verse"><option value="">${esc(T("verse_jump"))}</option></select>
            <button class="navbtn" id="btnPrev" type="button" aria-label="Previous chapter">‹</button>
            <button class="navbtn" id="btnNext" type="button" aria-label="Next chapter">›</button>
          </div>
        </div>
        <div class="rvlayout">
          <aside class="pane left">
            <input class="bksearch" id="bkFilter" type="search" placeholder="${esc(T("filter_books"))}">
            <div class="bklist" id="bkList"></div>
            <div class="chs" id="chList"></div>
          </aside>
          <section class="pane" id="rvMain"><div class="loading">${esc(T("loading"))}</div></section>
        </div>
      `;
      $("#selTr").onchange = (e) => {
        STATE.cur.tr = e.target.value;
        loadChapter();
      };
      $("#selBook").onchange = (e) => {
        const bno = Number(e.target.value);
        const bk = bookOf(bno);
        const ch = bk && bk.chapters_list && bk.chapters_list.length ? bk.chapters_list[0] : 1;
        navigateHash(`#/read/${bno}/${ch}`);
      };
      $("#selCh").onchange = (e) => navigateHash(`#/read/${STATE.cur.b}/${Number(e.target.value)}`);
      $("#selV").onchange = (e) => {
        if (e.target.value) jumpToVerse(Number(e.target.value));
      };
      $("#btnPrev").onclick = () => stepChapter(-1);
      $("#btnNext").onclick = () => stepChapter(1);
      $("#bkFilter").oninput = (e) => renderSidebar(e.target.value);
    }
    populatePickers();
    renderSidebar($("#bkFilter") ? $("#bkFilter").value : "");
    await loadChapter();
  }

  function populatePickers() {
    const trSel = $("#selTr");
    if (trSel) {
      trSel.innerHTML = STATE.translations
        .map((t) => `<option value="${esc(t.code)}" ${t.code === STATE.cur.tr ? "selected" : ""}>${esc(t.name)}</option>`)
        .join("");
    }
    const bkSel = $("#selBook");
    if (bkSel) {
      const ot = STATE.books.filter((b) => b.testament === "OT");
      const nt = STATE.books.filter((b) => b.testament === "NT");
      const opt = (b) => {
        const mark = b.available_chapters > 0 ? "" : " ·";
        return `<option value="${b.book_no}" ${b.book_no === STATE.cur.b ? "selected" : ""}>${esc(b.name)}${mark}</option>`;
      };
      bkSel.innerHTML =
        `<optgroup label="${esc(T("ot"))}">${ot.map(opt).join("")}</optgroup>` +
        `<optgroup label="${esc(T("nt"))}">${nt.map(opt).join("")}</optgroup>`;
    }
    const bk = bookOf(STATE.cur.b);
    const chs = bk && bk.chapters_list && bk.chapters_list.length ? bk.chapters_list : [STATE.cur.c];
    const chSel = $("#selCh");
    if (chSel) {
      chSel.innerHTML = chs
        .map((n) => `<option value="${n}" ${n === STATE.cur.c ? "selected" : ""}>${esc(T("chapter_n", { n }))}</option>`)
        .join("");
    }
  }

  function renderSidebar(filterText) {
    const listEl = $("#bkList");
    const chEl = $("#chList");
    if (!listEl || !chEl) return;
    const f = (filterText || "").trim().toLowerCase();
    const filtered = STATE.books.filter(
      (b) =>
        !f ||
        (b.name || "").toLowerCase().includes(f) ||
        (b.name_en || "").toLowerCase().includes(f) ||
        (b.name_zh || "").toLowerCase().includes(f) ||
        (b.osis || "").toLowerCase().includes(f)
    );
    listEl.innerHTML = filtered
      .map((b) => {
        const cls = `bkitem ${b.book_no === STATE.cur.b ? "on" : ""} ${b.available_chapters === 0 ? "dim" : ""}`;
        const cnt = b.available_chapters > 0 ? `<span class="bkcnt">${b.available_chapters}</span>` : "";
        return `<div class="${cls}" data-bno="${b.book_no}"><span>${esc(b.name)}</span>${cnt}</div>`;
      })
      .join("");
    listEl.querySelectorAll(".bkitem").forEach((el) => {
      el.onclick = () => {
        const bno = Number(el.dataset.bno);
        const bk = bookOf(bno);
        const ch = bk && bk.chapters_list && bk.chapters_list.length ? bk.chapters_list[0] : 1;
        navigateHash(`#/read/${bno}/${ch}`);
      };
    });

    const curBk = bookOf(STATE.cur.b);
    const chs = curBk && curBk.chapters_list && curBk.chapters_list.length ? curBk.chapters_list : [STATE.cur.c];
    chEl.innerHTML = chs
      .map((n) => `<div class="ch ${n === STATE.cur.c ? "on" : ""}" data-ch="${n}">${n}</div>`)
      .join("");
    chEl.querySelectorAll(".ch").forEach((el) => {
      el.onclick = () => navigateHash(`#/read/${STATE.cur.b}/${Number(el.dataset.ch)}`);
    });
  }

  function stepChapter(delta) {
    const all = [];
    for (const b of STATE.books) {
      for (const c of b.chapters_list || []) all.push({ b: b.book_no, c });
    }
    const idx = all.findIndex((x) => x.b === STATE.cur.b && x.c === STATE.cur.c);
    if (idx === -1) return;
    const next = all[idx + delta];
    if (next) navigateHash(`#/read/${next.b}/${next.c}`);
  }

  async function loadChapter() {
    const main = $("#rvMain");
    if (!main) return;
    main.innerHTML = `<div class="loading">${esc(T("loading"))}</div>`;
    updateCrumb();
    try {
      const trParam = STATE.cur.tr ? `?translation=${encodeURIComponent(STATE.cur.tr)}` : "";
      STATE.chapterData = await api(`/chapter/${STATE.cur.b}/${STATE.cur.c}${trParam}`);
      STATE.cur.tr = STATE.chapterData.translation.code;
      populatePickers();
      renderChapterBody();
      const selV = $("#selV");
      if (selV) {
        selV.innerHTML =
          `<option value="">${esc(T("verse_jump"))}</option>` +
          STATE.chapterData.verses.map((v) => `<option value="${v.verse}">${v.verse}</option>`).join("");
      }
      if (STATE.cur.v) {
        jumpToVerse(STATE.cur.v);
        STATE.cur.v = null;
      }
    } catch (e) {
      main.innerHTML = `<div class="empty">${esc(T("no_chapter_data"))}<br><span class="mono">${esc(e.message)}</span></div>`;
    }
  }

  function signalLabel(sig) {
    const map = {
      ot_quote: T("sig_ot_quote", { n: sig.count }),
      xrefs: T("sig_xrefs", { n: sig.count }),
      loss: T("sig_loss", { n: sig.count }),
      xt_var: T("sig_xt_var", { n: sig.count }),
      repeats: T("sig_repeats", { n: sig.count }),
      oia: T("sig_oia"),
    };
    return map[sig.key] || sig.key;
  }

  function verseRowHtml(v, textDir) {
    const m = v.metrics || null;
    const lp = m && m.loss_pct != null ? m.loss_pct : null;
    const bar =
      lp != null
        ? `<span class="therm" style="background:${lossColor(lp)}" title="${esc(T("verse_loss_note", { n: lp }))}" data-v="${v.verse}"></span>`
        : `<span class="therm" style="background:transparent"></span>`;
    return `
      <div class="vs" id="v${v.verse}" data-v="${v.verse}">
        ${bar}
        <span class="vn" data-v="${v.verse}">${v.verse}</span>
        <span class="vt" dir="${textDir}" data-v="${v.verse}">${esc(v.text)}</span>
      </div>`;
  }

  function renderChapterBody() {
    const d = STATE.chapterData;
    const main = $("#rvMain");
    if (!d || !main) return;
    const textDir = d.translation.direction === "rtl" ? "rtl" : "ltr";
    const hasMetrics = d.degraded && d.degraded.metrics_available;
    const showHint = localStorage.getItem("bib_hint_dismissed") !== "1";

    let html = `
      <h1 class="bt">
        <span>${esc(d.book.name)} ${d.chapter}</span>
        <span class="trtag">${esc(d.translation.name)}</span>
      </h1>
      <div class="viewbar">
        <span class="chview" id="toggleModeBtn">${esc(STATE.mode === "seg" ? T("seg_view") : T("ch_view"))}</span>
        <span class="chview" id="legendBtn">${esc(T("legend_btn"))}</span>
      </div>
    `;

    if (hasMetrics) {
      html += `
        <div class="lgd">
          <b>${esc(T("legend_loss_title"))}</b>
          <span class="lgdbar"></span>
          <span>${esc(T("legend_loss_desc"))}</span>
          <span class="lgdmore" id="legendMoreBtn">${esc(T("legend_more"))}</span>
        </div>`;
    }

    if (showHint && STATE.mode === "seg" && d.passages.length > 0) {
      html += `
        <div class="hint" id="sigHint">
          <button class="x" id="dismissHintBtn" type="button" aria-label="Dismiss">×</button>
          💡 ${T("hint_body")}
        </div>`;
    }

    if (STATE.mode === "ch" || !d.passages.length) {
      html += d.verses.map((v) => verseRowHtml(v, textDir)).join("");
    } else {
      html += d.passages
        .map((p) => {
          const vs = d.verses.filter((v) => v.verse >= p.v_start && v.verse <= p.v_end);
          const sigChips = (p.signals || [])
            .map(
              (s) =>
                `<button class="sig ${esc(s.level)}" type="button" data-pid="${p.passage_id}" data-skey="${esc(s.key)}">${s.icon} ${esc(signalLabel(s))}</button>`
            )
            .join("");
          return `
            <article class="seg" data-pid="${p.passage_id}">
              <div class="seghead">
                <span class="segref">${d.chapter}:${p.v_start}-${p.v_end}</span>
                ${sigChips}
              </div>
              ${vs.map((v) => verseRowHtml(v, textDir)).join("")}
              <div class="oiabar">
                <button class="btn pri oia-open" type="button" data-pid="${p.passage_id}">${esc(T("oia_btn"))}</button>
                <span class="note" style="margin:0">${esc(T("oia_sub"))}</span>
              </div>
            </article>`;
        })
        .join("");
    }

    main.innerHTML = html;

    $("#toggleModeBtn").onclick = () => {
      STATE.mode = STATE.mode === "seg" ? "ch" : "seg";
      renderChapterBody();
    };
    $("#legendBtn").onclick = openLegendPanel;
    const lm = $("#legendMoreBtn");
    if (lm) lm.onclick = openLegendPanel;
    const dh = $("#dismissHintBtn");
    if (dh) {
      dh.onclick = () => {
        localStorage.setItem("bib_hint_dismissed", "1");
        const el = $("#sigHint");
        if (el) el.remove();
      };
    }

    main.querySelectorAll(".vs [data-v]").forEach((el) => {
      el.onclick = () => openVerseModal(d.book.book_no, d.chapter, Number(el.dataset.v));
    });
    main.querySelectorAll(".sig").forEach((el) => {
      el.onclick = () => openSignalPanel(Number(el.dataset.pid), el.dataset.skey);
    });
    main.querySelectorAll(".oia-open").forEach((el) => {
      el.onclick = () => openOiaPanel(Number(el.dataset.pid));
    });
  }

  function jumpToVerse(v) {
    const el = $("#v" + v);
    if (!el) return;
    el.scrollIntoView({ behavior: "smooth", block: "center" });
    document.querySelectorAll(".vs.hl").forEach((x) => x.classList.remove("hl"));
    el.classList.add("hl");
  }

  /* ── Signal Drill-Down Panels ── */
  async function openSignalPanel(pid, key) {
    if (key === "oia") {
      await openOiaPanel(pid);
      return;
    }
    const titleMap = {
      ot_quote: T("panel_ot_quotes"),
      xrefs: T("panel_xrefs"),
      loss: T("panel_loss"),
      xt_var: T("panel_xt_var"),
      repeats: T("panel_repeats"),
    };
    panelPush(titleMap[key] || "Signals", `<div class="loading">${esc(T("loading"))}</div>`);
    try {
      const trParam = STATE.cur.tr ? `?translation=${encodeURIComponent(STATE.cur.tr)}` : "";
      const g = await api(`/passage/${pid}/signals${trParam}`);
      let h = `<div class="mono" style="margin-bottom:8px">${esc(g.ref)}</div>`;

      if (key === "ot_quote" || key === "xrefs") {
        const list = key === "ot_quote" ? g.ot_quotes : g.xrefs;
        h += list.length
          ? list
              .map(
                (x) => `
                <div class="item">
                  <span class="chip ok">v.${x.from_v}</span>
                  <span class="ref" data-open-verse="${x.to_book}:${x.to_ch}:${x.to_v}">${esc(x.to_ref)}</span>
                  <span class="mono"> · ${x.votes} votes</span>
                  ${x.target_text ? `<div class="vtext">${esc(x.target_text)}</div>` : ""}
                </div>`
              )
              .join("")
          : `<div class="empty">—</div>`;
      } else if (key === "loss") {
        h += (g.loss_verses || [])
          .map(
            (v) => `
            <div class="item">
              <span class="ref" data-open-verse="${g.book.book_no}:${g.chapter}:${v.verse}">${esc(g.book.name)} ${g.chapter}:${v.verse}</span>
              <span class="chip ${v.loss_pct >= 75 ? "cand" : "ok"}" style="border-inline-start:4px solid ${lossColor(v.loss_pct)}">${v.loss_pct}%</span>
              <div class="vtext">${esc(v.text)}</div>
            </div>`
          )
          .join("");
      } else if (key === "xt_var") {
        h += (g.xt_var_verses || []).length
          ? g.xt_var_verses
              .map(
                (v) => `
                <div class="item">
                  <span class="ref" data-open-verse="${g.book.book_no}:${g.chapter}:${v.verse}">${esc(g.book.name)} ${g.chapter}:${v.verse}</span>
                  <span class="chip cand">${v.xt_var_pct}%</span>
                  <div class="vtext">${esc(v.text)}</div>
                </div>`
              )
              .join("")
          : `<div class="empty">—</div>`;
      } else if (key === "repeats") {
        h += (g.repeats || []).length
          ? g.repeats
              .map(
                (r) => `
                <div class="item">
                  <span class="gk">${esc(r.original)}</span>
                  <span class="mono"> ${esc(r.translit)}</span>
                  <button class="chip ok" type="button" data-strong="${esc(r.strong_no)}">${esc(r.strong_no)} ×${r.count}</button>
                  <div class="vtext">${esc(r.definition)}</div>
                  <div class="mono">vv. ${(r.verses || []).join(", ")}</div>
                </div>`
              )
              .join("")
          : `<div class="empty">—</div>`;
      }
      STATE.panelStack[STATE.panelStack.length - 1].html = h;
      renderPanel();
      bindPanelLinks();
    } catch (e) {
      STATE.panelStack[STATE.panelStack.length - 1].html = `<div class="empty">${esc(e.message)}</div>`;
      renderPanel();
    }
  }

  async function openOiaPanel(pid) {
    panelPush(T("oia_btn"), `<div class="loading">${esc(T("loading"))}</div>`);
    try {
      const trParam = STATE.cur.tr ? `?translation=${encodeURIComponent(STATE.cur.tr)}` : "";
      const g = await api(`/group/${pid}${trParam}`);
      let h = `<h3>${esc(g.title || g.ref)}</h3><div class="mono" style="margin-bottom:10px">${esc(g.ref)}</div>`;

      if (g.oia && g.oia.content) {
        const c = g.oia.content;
        const fmtRefs = (refs) =>
          (refs || [])
            .map((r) => `<button class="chip ok" type="button" data-open-verse="${r.b}:${r.c}:${r.v}">${r.c}:${r.v}</button>`)
            .join("");

        h += `<div class="aigen"><b>${esc((c.meta && c.meta.title) || g.ref)}</b>
          ${c.meta && c.meta.principle ? `<div class="vtext">${esc(c.meta.principle)}</div>` : ""}
          <div class="mono" style="margin-top:4px">model: ${esc(g.oia.model)} · schema: ${esc(g.oia.schema_ver)}</div></div>`;

        if (c.insight && c.insight.body) {
          h += `<h3>${esc(T("oia_insight"))}</h3>` +
            `<div class="item"><div>${esc(c.insight.body)}</div>${fmtRefs(c.insight.support || c.insight.refs)}</div>`;
        }
        if ((c.hashtags || []).length) {
          h += `<h3>${esc(T("oia_hashtags"))}</h3><div class="item">` +
            c.hashtags
              .map((ht) => `<span class="chip ok" title="${esc(ht.why || ht.category || "")}">#${esc(ht.label || ht.slug)}</span>`)
              .join(" ") +
            `</div>`;
        }
        if ((c.observations || []).length) {
          h += `<h3>${esc(T("oia_obs"))}</h3>` +
            c.observations.map((o) => `<div class="item"><div>${esc(o.point || o.text || "")}</div>${fmtRefs(o.support || o.refs)}</div>`).join("");
        }
        if ((c.theses || []).length) {
          h += `<h3>${esc(T("oia_theses"))}</h3>` +
            c.theses.map((t) => `<div class="item"><div>${esc(t.claim || t.text || "")}</div>${fmtRefs(t.support || t.refs)}</div>`).join("");
        }
        if ((c.tensions || []).length) {
          h += `<h3>${esc(T("oia_tensions"))}</h3>` +
            c.tensions
              .map(
                (t) =>
                  `<div class="item"><b>${esc(t.issue || t.question || t.topic || "")}</b>` +
                  (t.positions || t.views || [])
                    .map(
                      (vw) =>
                        `<div class="vtext">· <b>${esc(vw.tradition || vw.label || "")}</b>: ${esc(vw.reading || vw.summary || vw.view || "")} ${fmtRefs(vw.support || vw.refs)}</div>`
                    )
                    .join("") +
                  `</div>`
              )
              .join("");
        }
        if ((c.glossary || []).length) {
          h += `<h3>${esc(T("oia_glossary"))}</h3>` +
            c.glossary
              .map(
                (gl) =>
                  `<div class="item"><span class="gk">${esc(gl.orig || gl.term || gl.original || "")}</span> ` +
                  (gl.strong ? `<button class="chip ok" type="button" data-strong="${esc(gl.strong)}">${esc(gl.strong)}</button>` : "") +
                  `<div class="vtext">${esc(gl.gloss || gl.zh || gl.meaning || gl.note || "")}</div></div>`
              )
              .join("");
        }
        if ((c.applications || []).length) {
          h += `<h3>${esc(T("oia_apps"))}</h3>` +
            c.applications.map((a) => `<div class="item"><div>${esc(a.question || a.prompt || a.text || "")}</div>${fmtRefs(a.support || a.refs)}</div>`).join("");
        }
      } else {
        h += `<div class="scripture"><div class="note">${esc(T("oia_empty"))}</div><div class="mono">${esc(T("oia_import_tip"))}</div></div>`;
        if ((g.repeats || []).length) {
          h += `<h3>🔁 ${esc(T("panel_repeats"))}</h3>` +
            g.repeats
              .map(
                (r) =>
                  `<div class="item"><span class="gk">${esc(r.original)}</span> <span class="mono">${esc(r.translit)}</span> ` +
                  `<button class="chip ok" type="button" data-strong="${esc(r.strong_no)}">${esc(r.strong_no)} ×${r.count}</button>` +
                  `<div class="vtext">${esc(r.definition)}</div></div>`
              )
              .join("");
        }
        if ((g.cross_refs || []).length) {
          h += `<h3>📚 ${esc(T("panel_xrefs"))}</h3>` +
            g.cross_refs
              .slice(0, 15)
              .map(
                (x) =>
                  `<button class="chip ok" type="button" data-open-verse="${x.to_book}:${x.to_ch}:${x.to_v}">v.${x.from_v} → ${esc(x.to_book_name)} ${x.to_ch}:${x.to_v}</button>`
              )
              .join("");
        }
      }

      STATE.panelStack[STATE.panelStack.length - 1].html = h;
      renderPanel();
      bindPanelLinks();
    } catch (e) {
      STATE.panelStack[STATE.panelStack.length - 1].html = `<div class="empty">${esc(e.message)}</div>`;
      renderPanel();
    }
  }

  function openLegendPanel() {
    const h = `
      <h3>${esc(T("legend_loss_title"))}</h3>
      <div class="lgd" style="margin-bottom:12px">
        <span class="lgdbar"></span>
        <span>${esc(T("legend_loss_desc"))}</span>
      </div>
      <h3>${esc(T("panel_legend"))}</h3>
      <div class="item"><span class="sig confirmed">🔗 ${esc(T("panel_ot_quotes"))}</span><div class="note">New Testament passages with scholarly Old Testament cross-references.</div></div>
      <div class="item"><span class="sig confirmed">📚 ${esc(T("panel_xrefs"))}</span><div class="note">Treasury of Scripture Knowledge (TSK, CC-BY 4.0) cross-references.</div></div>
      <div class="item"><span class="sig confirmed">🌡️ ${esc(T("panel_loss"))}</span><div class="note">Verses at or above the 75th percentile of semantic shift from the original Hebrew/Greek.</div></div>
      <div class="item"><span class="sig confirmed">🔀 ${esc(T("panel_xt_var"))}</span><div class="note">Verses where translations diverge significantly in rendering.</div></div>
      <div class="item"><span class="sig confirmed">🔁 ${esc(T("panel_repeats"))}</span><div class="note">Original Strong's lemmas repeated within the passage (key structural clues).</div></div>
      <div class="item"><span class="sig candidate">📋 ${esc(T("sig_oia"))}</span><div class="note">External OIA JSON v1 study notes imported via the vendor-neutral API.</div></div>
    `;
    panelPush(T("panel_legend"), h);
  }

  /* ── Strong's Original Word Explorer Panel ── */
  async function openLexiconPanel(strongNo) {
    panelPush(`${T("panel_lexicon")}: ${strongNo}`, `<div class="loading">${esc(T("loading"))}</div>`);
    try {
      const trParam = STATE.cur.tr ? `?translation=${encodeURIComponent(STATE.cur.tr)}` : "";
      const d = await api(`/lexicon/${encodeURIComponent(strongNo)}${trParam}`);
      const maxDist = Math.max(1, ...(d.book_distribution || []).map((x) => x.count));
      const distHtml = (d.book_distribution || [])
        .map(
          (x) => `
          <div class="distbar">
            <span class="bn">${esc(x.book_name)}</span>
            <div class="track"><div class="fill" style="width:${Math.round((x.count / maxDist) * 100)}%"></div></div>
            <span class="mono">${x.count}</span>
          </div>`
        )
        .join("");
      const occsHtml = (d.occurrences || [])
        .map(
          (o) => `
          <div class="item">
            <span class="ref" data-open-verse="${o.book_no}:${o.chapter}:${o.verse}">${esc(o.book_name)} ${o.chapter}:${o.verse}</span>
            <div class="vtext">${esc(o.text)}</div>
          </div>`
        )
        .join("");

      const h = `
        <div class="scripture">
          <div style="display:flex;align-items:baseline;gap:10px;flex-wrap:wrap">
            <span class="gk" style="font-size:22px">${esc(d.original)}</span>
            <b>${esc(d.translit)}</b>
            <span class="chip ok">${esc(d.strong_no)}</span>
            <span class="mono">${esc(T("occ_count", { n: d.occurrence_count }))}</span>
          </div>
          <div class="vtext" style="margin-top:6px">${esc(d.definition)}</div>
        </div>
        ${distHtml ? `<h3>${esc(T("book_dist"))}</h3>${distHtml}` : ""}
        <h3>${esc(T("occurrences"))}</h3>
        ${occsHtml || `<div class="empty">—</div>`}
      `;
      STATE.panelStack[STATE.panelStack.length - 1].html = h;
      renderPanel();
      bindPanelLinks();
    } catch (e) {
      STATE.panelStack[STATE.panelStack.length - 1].html = `<div class="empty">${esc(e.message)}</div>`;
      renderPanel();
    }
  }

  function bindPanelLinks() {
    $("#pbody")
      .querySelectorAll("[data-open-verse]")
      .forEach((el) => {
        el.onclick = () => {
          const [b, c, v] = el.dataset.openVerse.split(":").map(Number);
          openVerseModal(b, c, v);
        };
      });
    $("#pbody")
      .querySelectorAll("[data-strong]")
      .forEach((el) => {
        el.onclick = () => openLexiconPanel(el.dataset.strong);
      });
  }

  /* ── Verse Deep-Dive Modal (#vmask) ── */
  async function openVerseModal(b, c, v) {
    const mask = $("#vmask");
    const box = $("#vmodal");
    box.innerHTML = `<button class="close" id="vclose" type="button">✕</button><div class="loading">${esc(T("loading"))}</div>`;
    mask.classList.add("on");
    $("#vclose").onclick = () => mask.classList.remove("on");

    try {
      const trParam = STATE.cur.tr ? `?translation=${encodeURIComponent(STATE.cur.tr)}` : "";
      const d = await api(`/verse/${b}/${c}/${v}${trParam}`);
      const transHtml = (d.translations || [])
        .map(
          (t) => `
          <div class="xtrow">
            <div class="mono">${esc(t.name || t.translation)}</div>
            <div class="${t.is_original ? "gk" : "vtext"}" dir="${t.direction === "rtl" ? "rtl" : "ltr"}">${esc(t.text)}</div>
          </div>`
        )
        .join("");

      const m = d.metrics;
      const lossHtml =
        m && m.loss_pct != null
          ? `<h3>🌡️ ${esc(T("verse_loss"))}</h3>
             <div class="note">
               <span style="display:inline-block;width:10px;height:10px;border-radius:3px;background:${lossColor(m.loss_pct)};margin-inline-end:6px"></span>
               ${esc(T("verse_loss_note", { n: m.loss_pct }))}
               ${m.loss_pct >= 75 ? ` · <b style="color:var(--warn)">${esc(T("verse_worth_orig"))}</b>` : ""}
             </div>`
          : "";

      const wordsHtml = (d.words || []).length
        ? `<h3>${esc(T("verse_words"))}</h3>
           <div style="overflow-x:auto"><table>
             <thead><tr><th>${esc(T("col_orig"))}</th><th>${esc(T("col_translit"))}</th><th>${esc(T("col_strong"))}</th><th>${esc(T("col_morph"))}</th><th>${esc(T("col_def"))}</th></tr></thead>
             <tbody>${d.words
               .map(
                 (w) => `
                 <tr>
                   <td class="gk">${esc(w.surface)}</td>
                   <td>${esc(w.translit || "")}</td>
                   <td>${w.strong_no ? `<button class="chip ok" type="button" data-strong="${esc(w.strong_no)}">${esc(w.strong_no)}</button>` : ""}</td>
                   <td class="mono">${esc(w.morph || "")}</td>
                   <td>${esc((w.lex_definition || "").slice(0, 75))}</td>
                 </tr>`
               )
               .join("")}</tbody>
           </table></div>`
        : "";

      const xrefsHtml = (d.cross_refs || []).length
        ? `<h3>📚 ${esc(T("verse_xrefs"))}</h3><div>${d.cross_refs
            .map(
              (x) =>
                `<button class="chip ok" type="button" data-open-verse="${x.to_book}:${x.to_ch}:${x.to_v}">${esc(x.to_book_name)} ${x.to_ch}:${x.to_v}</button>`
            )
            .join("")}</div>`
        : "";

      box.innerHTML = `
        <button class="close" id="vclose" type="button" aria-label="Close">✕</button>
        <h2 style="font-size:20px;margin-bottom:8px">${esc(d.ref)}</h2>
        <h3>${esc(T("verse_parallel"))}</h3>
        <div class="scripture">${transHtml}</div>
        ${lossHtml}
        ${wordsHtml}
        ${xrefsHtml}
      `;
      $("#vclose").onclick = () => mask.classList.remove("on");
      box.querySelectorAll("[data-strong]").forEach((el) => {
        el.onclick = () => {
          mask.classList.remove("on");
          openLexiconPanel(el.dataset.strong);
        };
      });
      box.querySelectorAll("[data-open-verse]").forEach((el) => {
        el.onclick = () => {
          const [nb, nc, nv] = el.dataset.openVerse.split(":").map(Number);
          openVerseModal(nb, nc, nv);
        };
      });
    } catch (e) {
      box.innerHTML = `<button class="close" id="vclose" type="button">✕</button><div class="empty">${esc(e.message)}</div>`;
      $("#vclose").onclick = () => mask.classList.remove("on");
    }
  }

  /* ── Topics / Original Terms Explorer Lens ── */
  async function renderTopicsView() {
    const canvas = $("#canvas");
    canvas.innerHTML = `
      <section class="pane">
        <div class="topic-tools">
          <input id="topicQ" type="search" value="${esc(STATE.topicFilter.q)}" placeholder="${esc(T("topics_placeholder"))}">
          <button class="lens ${STATE.topicFilter.testament === "" ? "on" : ""}" data-t="" type="button">${esc(T("topics_all"))}</button>
          <button class="lens ${STATE.topicFilter.testament === "OT" ? "on" : ""}" data-t="OT" type="button">${esc(T("ot"))}</button>
          <button class="lens ${STATE.topicFilter.testament === "NT" ? "on" : ""}" data-t="NT" type="button">${esc(T("nt"))}</button>
        </div>
        <div id="topicGrid" class="topic-grid"><div class="loading">${esc(T("loading"))}</div></div>
      </section>
    `;
    let timer = null;
    $("#topicQ").oninput = (e) => {
      STATE.topicFilter.q = e.target.value;
      clearTimeout(timer);
      timer = setTimeout(loadTopicsList, 180);
    };
    canvas.querySelectorAll(".topic-tools .lens").forEach((btn) => {
      btn.onclick = () => {
        STATE.topicFilter.testament = btn.dataset.t;
        renderTopicsView();
      };
    });
    await loadTopicsList();
  }

  async function loadTopicsList() {
    const grid = $("#topicGrid");
    if (!grid) return;
    const qs = new URLSearchParams({ limit: "48" });
    if (STATE.topicFilter.testament) qs.set("testament", STATE.topicFilter.testament);
    if (STATE.topicFilter.q.trim()) qs.set("q", STATE.topicFilter.q.trim());
    try {
      const d = await api(`/lexicon?${qs.toString()}`);
      if (!d.items || !d.items.length) {
        grid.innerHTML = `<div class="empty" style="grid-column:1/-1">${esc(T("topics_empty"))}</div>`;
        return;
      }
      grid.innerHTML = d.items
        .map(
          (it) => `
          <div class="tcard" data-strong="${esc(it.strong_no)}">
            <div class="tcard-top">
              <span class="gk" style="font-size:18px">${esc(it.original || it.strong_no)}</span>
              <span class="chip ok">${esc(it.strong_no)} · ×${it.occurrence_count}</span>
            </div>
            <div class="mono" style="margin-bottom:4px">${esc(it.translit || "")}</div>
            <div class="tcard-def">${esc(it.definition || "")}</div>
          </div>`
        )
        .join("");
      grid.querySelectorAll(".tcard").forEach((el) => {
        el.onclick = () => openLexiconPanel(el.dataset.strong);
      });
    } catch (e) {
      grid.innerHTML = `<div class="empty" style="grid-column:1/-1">${esc(e.message)}</div>`;
    }
  }

  /* ── Omnibox Search ── */
  function matchBookChapter(text) {
    const m = text.trim().match(/^(.+?)\s+(\d+)(?::(\d+))?$/);
    if (!m) return null;
    const bkRaw = m[1].trim().toLowerCase();
    const ch = Number(m[2]);
    const v = m[3] ? Number(m[3]) : null;
    const bk = STATE.books.find(
      (b) =>
        (b.name || "").toLowerCase() === bkRaw ||
        (b.name_en || "").toLowerCase() === bkRaw ||
        (b.name_zh || "").toLowerCase() === bkRaw ||
        (b.osis || "").toLowerCase() === bkRaw ||
        (b.name || "").toLowerCase().startsWith(bkRaw) ||
        (b.name_en || "").toLowerCase().startsWith(bkRaw)
    );
    return bk ? { b: bk.book_no, c: ch, v, name: bk.name } : null;
  }

  let omniTimer = null;
  function initOmnibox() {
    const inp = $("#omni");
    const box = $("#omnisug");

    inp.oninput = () => {
      clearTimeout(omniTimer);
      const q = inp.value.trim();
      if (!q) {
        box.classList.remove("open");
        box.innerHTML = "";
        return;
      }
      omniTimer = setTimeout(() => updateOmniSuggestions(q), 180);
    };

    inp.onkeydown = (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        box.classList.remove("open");
        const q = inp.value.trim();
        if (!q) return;
        const ref = matchBookChapter(q);
        if (ref) {
          navigateHash(`#/read/${ref.b}/${ref.c}${ref.v ? "?v=" + ref.v : ""}`);
          return;
        }
        if (/^[HG]\d+$/i.test(q)) {
          openLexiconPanel(q.toUpperCase());
          return;
        }
        navigateHash(`#/search?q=${encodeURIComponent(q)}`);
      } else if (e.key === "Escape") {
        box.classList.remove("open");
      }
    };

    document.addEventListener("click", (e) => {
      if (!e.target.closest(".ombox")) box.classList.remove("open");
    });
  }

  async function updateOmniSuggestions(q) {
    const box = $("#omnisug");
    const items = [];
    const ref = matchBookChapter(q);
    if (ref) {
      items.push(
        `<div class="sug" data-go="#/read/${ref.b}/${ref.c}${ref.v ? "?v=" + ref.v : ""}">
          <span class="k">Ref</span><span class="txt">${esc(ref.name)} ${ref.c}${ref.v ? ":" + ref.v : ""}</span>
        </div>`
      );
    }
    try {
      const d = await api(`/search?q=${encodeURIComponent(q)}&limit=6`);
      for (const l of (d.lexicon_hits || []).slice(0, 3)) {
        if (!l) continue;
        items.push(
          `<div class="sug" data-strong="${esc(l.strong_no)}">
            <span class="k kori">${esc(l.strong_no)}</span>
            <span class="txt"><span class="gk">${esc(l.original)}</span> ${esc(l.translit)} — ${esc((l.definition || "").slice(0, 60))}</span>
          </div>`
        );
      }
      const modeCls = d.mode_used === "semantic" ? "ksem" : "";
      const modeTag = d.mode_used === "semantic" ? T("search_mode_semantic") : T("search_mode_lexical");
      for (const r of (d.results || []).slice(0, 5)) {
        items.push(
          `<div class="sug" data-open-verse="${r.book_no}:${r.chapter}:${r.verse}">
            <span class="k ${modeCls}">${esc(modeTag)}</span>
            <span class="txt"><b>${esc(r.book_name)} ${r.chapter}:${r.verse}</b> ${esc((r.text || "").slice(0, 72))}</span>
          </div>`
        );
      }
    } catch (_) {}

    if (!items.length) {
      box.classList.remove("open");
      return;
    }
    box.innerHTML = items.join("");
    box.classList.add("open");
    box.querySelectorAll(".sug").forEach((el) => {
      el.onclick = () => {
        box.classList.remove("open");
        if (el.dataset.go) navigateHash(el.dataset.go);
        else if (el.dataset.strong) openLexiconPanel(el.dataset.strong);
        else if (el.dataset.openVerse) {
          const [b, c, v] = el.dataset.openVerse.split(":").map(Number);
          openVerseModal(b, c, v);
        }
      };
    });
  }

  async function renderSearchView(q) {
    const canvas = $("#canvas");
    canvas.innerHTML = `<section class="pane"><div class="loading">${esc(T("loading"))}</div></section>`;
    try {
      const d = await api(`/search?q=${encodeURIComponent(q)}&limit=40`);
      const modeBadge =
        d.mode_used === "semantic"
          ? `<span class="chip ai">${esc(T("search_mode_semantic"))}</span>`
          : `<span class="chip ok">${esc(T("search_mode_lexical"))}</span>`;
      const lexHtml = (d.lexicon_hits || []).length
        ? `<h3>${esc(T("panel_lexicon"))}</h3>` +
          d.lexicon_hits
            .map(
              (l) =>
                `<div class="item"><button class="chip ok" type="button" data-strong="${esc(l.strong_no)}">${esc(l.strong_no)}</button> ` +
                `<span class="gk">${esc(l.original)}</span> <span class="mono">${esc(l.translit)}</span>` +
                `<div class="vtext">${esc(l.definition)}</div></div>`
            )
            .join("")
        : "";
      const resHtml = (d.results || []).length
        ? d.results
            .map(
              (r) =>
                `<div class="item">
                  <span class="ref" data-open-verse="${r.book_no}:${r.chapter}:${r.verse}">${esc(r.book_name)} ${r.chapter}:${r.verse}</span>
                  <span class="mono"> [${esc(r.translation)}]${r.score != null ? " · " + Number(r.score).toFixed(3) : ""}</span>
                  <div class="vtext">${esc(r.text)}</div>
                </div>`
            )
            .join("")
        : "";

      canvas.innerHTML = `
        <section class="pane">
          <h3>${esc(T("search_results"))}: "${esc(q)}" ${modeBadge}</h3>
          ${lexHtml}
          ${resHtml || (!lexHtml ? `<div class="empty">${esc(T("search_no_hits"))}</div>` : "")}
        </section>`;
      canvas.querySelectorAll("[data-strong]").forEach((el) => {
        el.onclick = () => openLexiconPanel(el.dataset.strong);
      });
      canvas.querySelectorAll("[data-open-verse]").forEach((el) => {
        el.onclick = () => {
          const [b, c, v] = el.dataset.openVerse.split(":").map(Number);
          openVerseModal(b, c, v);
        };
      });
    } catch (e) {
      canvas.innerHTML = `<section class="pane"><div class="empty">${esc(e.message)}</div></section>`;
    }
  }

  /* ── Settings Floating Panel ── */
  function openSettingsPanel() {
    const curTheme = localStorage.getItem("bib_theme") || "auto";
    const h = STATE.health;
    const langOpts = SUPPORTED_LANGS.map(
      (l) => `
      <div class="opt ${STATE.lang === l.code ? "on" : ""}" data-set-lang="${l.code}">
        <div><div class="lb">${esc(l.native)}</div><div class="ds">${esc(l.code)}</div></div>
      </div>`
    ).join("");
    const themeOpts = [
      { k: "auto", lb: T("theme_auto") },
      { k: "light", lb: T("theme_light") },
      { k: "dark", lb: T("theme_dark") },
    ]
      .map(
        (t) => `
      <div class="opt ${curTheme === t.k ? "on" : ""}" data-set-theme="${t.k}">
        <div class="lb">${esc(t.lb)}</div>
      </div>`
      )
      .join("");

    const diagHtml = h
      ? `<div class="scripture mono">
           version: ${esc(h.version)} · db: ${esc(h.db_backend)}<br>
           translations: ${h.counts.translations} · verses: ${h.counts.verses} · words: ${h.counts.words}<br>
           passages: ${h.counts.passages} · oia: ${h.counts.oia} · vectors: ${h.capabilities.semantic_vectors ? "enabled" : "off (lexical fallback)"}
         </div>`
      : "";

    panelPush(
      T("settings"),
      `<h3>${esc(T("settings_lang"))}</h3>
       <div class="opts">${langOpts}</div>
       <h3>${esc(T("settings_theme"))}</h3>
       <div class="opts">${themeOpts}</div>
       <h3>${esc(T("settings_diag"))}</h3>
       ${diagHtml}
       <div class="note">${esc(T("settings_pack_tip"))}</div>
       <div class="codebox">bibleome import-pack ./my-translation-pack</div>`
    );

    $("#pbody")
      .querySelectorAll("[data-set-lang]")
      .forEach((el) => {
        el.onclick = async () => {
          const newLang = el.dataset.setLang;
          await loadLocale(newLang);
          const bkRes = await api("/books");
          STATE.books = bkRes.books || [];
          STATE.cur.tr = defaultTranslationForLang(newLang);
          panelClose();
          await handleHash();
        };
      });

    $("#pbody")
      .querySelectorAll("[data-set-theme]")
      .forEach((el) => {
        el.onclick = () => {
          applyTheme(el.dataset.setTheme);
          panelClose();
          openSettingsPanel();
        };
      });
  }

  /* ── Boot ── */
  async function boot() {
    const initialLang = detectInitialLang();
    await loadLocale(initialLang);

    const [healthRes, trRes, bkRes] = await Promise.all([api("/health"), api("/translations"), api("/books")]);
    STATE.health = healthRes;
    STATE.translations = trRes.translations || [];
    STATE.books = bkRes.books || [];
    STATE.cur.tr = defaultTranslationForLang(STATE.lang);

    $("#lensRead").onclick = () => navigateHash(`#/read/${STATE.cur.b}/${STATE.cur.c}`);
    $("#lensTopics").onclick = () => navigateHash("#/topics");
    $("#settingsBtn").onclick = openSettingsPanel;
    $("#pback").onclick = (e) => {
      e.stopPropagation();
      panelBack();
    };
    $("#pclose").onclick = (e) => {
      e.stopPropagation();
      panelClose();
    };
    $("#psize").onclick = (e) => {
      e.stopPropagation();
      panelToggleSize();
    };
    $("#phead").onclick = () => {
      if (window.innerWidth <= 1024) panelToggleSize();
    };
    $("#vmask").onclick = (e) => {
      if (e.target === $("#vmask")) $("#vmask").classList.remove("on");
    };

    initOmnibox();
    window.addEventListener("hashchange", handleHash);
    await handleHash();
  }

  boot().catch((err) => {
    const c = $("#canvas");
    if (c) c.innerHTML = `<section class="pane"><div class="empty">${esc(err.message)}</div></section>`;
  });
})();
