const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");

let LOCALE = localStorage.getItem("bibleome_locale") || "en";
let MSG = {};
let TRANSLATIONS = [];
let BOOKS = [];
let STATE = { translation: "web", book: 1, chapter: 1, verse: 1 };

async function loadLocale(loc) {
  LOCALE = loc;
  localStorage.setItem("bibleome_locale", loc);
  const res = await fetch(`/static/locales/${loc}.json`);
  MSG = res.ok ? await res.json() : await (await fetch("/static/locales/en.json")).json();
  document.documentElement.lang = loc;
  document.documentElement.dir = MSG.dir || "ltr";
  $("t-title").textContent = MSG.app_title;
  $("t-tagline").textContent = MSG.tagline;
  $("t-ui").textContent = MSG.ui_lang;
  $("t-tr").textContent = MSG.translation;
  $("t-book").textContent = MSG.book;
  $("t-ch").textContent = MSG.chapter;
  $("t-search").textContent = MSG.search_btn;
  $("search-input").placeholder = MSG.search_placeholder;
}

async function loadTranslations() {
  const res = await fetch("/api/translations");
  const data = await res.json();
  TRANSLATIONS = data.translations || [];
  $("sel-tr").innerHTML = TRANSLATIONS.map(
    (t) => `<option value="${esc(t.code)}">${esc(t.name)} (${esc(t.lang)})</option>`
  ).join("");
  if (TRANSLATIONS.length && !TRANSLATIONS.some((t) => t.code === STATE.translation)) {
    STATE.translation = TRANSLATIONS[0].code;
  }
  $("sel-tr").value = STATE.translation;
}

async function loadBooks() {
  const res = await fetch(`/api/books?lang=${encodeURIComponent(LOCALE)}&translation=${encodeURIComponent(STATE.translation)}`);
  const data = await res.json();
  BOOKS = (data.books || []).filter((b) => b.available_chapters > 0);
  if (!BOOKS.length) BOOKS = data.books || [];
  $("sel-book").innerHTML = BOOKS.map(
    (b) => `<option value="${b.book_no}">${esc(b.name)}</option>`
  ).join("");
  if (BOOKS.length && !BOOKS.some((b) => b.book_no === STATE.book)) {
    STATE.book = BOOKS[0].book_no;
  }
  $("sel-book").value = String(STATE.book);
}

async function loadChapter(bookNo, chapter) {
  const url = `/api/chapter/${bookNo}/${chapter}?translation=${encodeURIComponent(STATE.translation)}&lang=${encodeURIComponent(LOCALE)}`;
  let res = await fetch(url);
  if (!res.ok) {
    // Fallback to first available chapter of this book
    const b = BOOKS.find((x) => x.book_no === bookNo);
    for (const c of [1, 8, 23, 53]) {
      const r2 = await fetch(`/api/chapter/${bookNo}/${c}?translation=${encodeURIComponent(STATE.translation)}&lang=${encodeURIComponent(LOCALE)}`);
      if (r2.ok) { res = r2; chapter = c; break; }
    }
  }
  if (!res.ok) {
    $("verses-list").innerHTML = `<div class="note">${esc(MSG.no_results)}</div>`;
    return;
  }
  const data = await res.json();
  STATE.book = data.book.book_no;
  STATE.chapter = data.chapter;
  $("sel-ch").innerHTML = (data.available_chapters || [data.chapter]).map(
    (c) => `<option value="${c}">${c}</option>`
  ).join("");
  $("sel-ch").value = String(data.chapter);
  $("chapter-heading").textContent = `${data.book.name} ${data.chapter}`;
  $("verses-list").dir = data.translation.direction || "ltr";
  $("chapter-notes").innerHTML = !data.degraded.word_alignments_available
    ? `<div class="note">${esc(MSG.no_alignments)}</div>`
    : "";
  $("verses-list").innerHTML = data.verses.map(
    (v) => `<div class="verse-row" data-v="${v.verse}"><span class="vnum">${v.verse}</span><span>${esc(v.text)}</span></div>`
  ).join("");
  document.querySelectorAll(".verse-row").forEach((el) => {
    el.onclick = () => loadVerse(STATE.book, STATE.chapter, Number(el.dataset.v));
  });
  $("inspector-body").innerHTML = `<div class="note">${esc(MSG.click_verse)}</div>`;
}

async function loadVerse(bookNo, chapter, verse) {
  STATE.verse = verse;
  document.querySelectorAll(".verse-row").forEach((el) => {
    el.classList.toggle("active", Number(el.dataset.v) === verse);
  });
  const res = await fetch(
    `/api/verse/${bookNo}/${chapter}/${verse}?translation=${encodeURIComponent(STATE.translation)}&lang=${encodeURIComponent(LOCALE)}`
  );
  if (!res.ok) return;
  const d = await res.json();
  const wordsHtml = (d.words || []).map(
    (w) => `<div class="word-card">
      <div class="word-orig" dir="${w.source === "wlc" ? "rtl" : "ltr"}">${esc(w.surface)}</div>
      <div class="word-meta">${esc(w.strong_no)} · ${esc(w.translit)}</div>
      <div class="word-meta">${esc((w.glosses && w.glosses[0]) || (w.lex_definition || "").slice(0, 48))}</div>
    </div>`
  ).join("");
  const paraHtml = (d.translations || []).map(
    (t) => `<div style="margin:6px 0" dir="${esc(t.direction || "ltr")}"><b>${esc(t.name || t.translation)}:</b> ${esc(t.text)}</div>`
  ).join("");
  const xrefHtml = (d.cross_refs || []).slice(0, 12).map(
    (x) => `<span class="xref-pill">${esc(x.to_book_name)} ${x.to_ch}:${x.to_v}</span>`
  ).join("");
  $("inspector-body").innerHTML = `
    <h2>${esc(d.ref)}</h2>
    <h2>${esc(MSG.original_words)}</h2>
    <div class="word-grid">${wordsHtml || `<div class="note">—</div>`}</div>
    <h2>${esc(MSG.parallel_texts)}</h2>
    <div>${paraHtml}</div>
    <h2>${esc(MSG.cross_refs)}</h2>
    <div>${xrefHtml || `<div class="note">—</div>`}</div>
  `;
}

async function doSearch(ev) {
  ev.preventDefault();
  const q = $("search-input").value.trim();
  if (!q) return;
  const res = await fetch(`/api/search?q=${encodeURIComponent(q)}&lang=${encodeURIComponent(LOCALE)}`);
  const d = await res.json();
  const modeLabel = d.mode_used === "semantic" ? MSG.mode_semantic : MSG.mode_lexical;
  if (d.lexicon) {
    $("inspector-body").innerHTML = `
      <h2>${esc(d.lexicon.strong_no)} · ${esc(d.lexicon.original)}</h2>
      <div class="note">${esc(d.lexicon.translit)}</div>
      <p>${esc(d.lexicon.definition)}</p>
    `;
    return;
  }
  const items = (d.results || []).map(
    (r) => `<div class="verse-row" data-b="${r.book_no}" data-c="${r.chapter}" data-v="${r.verse}" data-tr="${esc(r.translation)}">
      <span class="vnum">${esc(r.book_name)} ${r.chapter}:${r.verse}</span>
      <span>${esc(r.text)}</span>
    </div>`
  ).join("");
  $("inspector-body").innerHTML = `
    <h2>${esc(MSG.search_results)} (${esc(modeLabel)})</h2>
    ${items || `<div class="note">${esc(MSG.no_results)}</div>`}
  `;
  $("inspector-body").querySelectorAll(".verse-row").forEach((el) => {
    el.onclick = async () => {
      STATE.translation = el.dataset.tr;
      $("sel-tr").value = STATE.translation;
      await loadChapter(Number(el.dataset.b), Number(el.dataset.c));
      await loadVerse(Number(el.dataset.b), Number(el.dataset.c), Number(el.dataset.v));
    };
  });
}

$("sel-locale").onchange = async (e) => {
  await loadLocale(e.target.value);
  await loadBooks();
  await loadChapter(STATE.book, STATE.chapter);
};
$("sel-tr").onchange = async (e) => {
  STATE.translation = e.target.value;
  await loadBooks();
  await loadChapter(STATE.book, STATE.chapter);
};
$("sel-book").onchange = async (e) => {
  await loadChapter(Number(e.target.value), 1);
};
$("sel-ch").onchange = async (e) => {
  await loadChapter(STATE.book, Number(e.target.value));
};
$("search-form").onsubmit = doSearch;

(async () => {
  $("sel-locale").value = LOCALE;
  await loadLocale(LOCALE);
  await loadTranslations();
  await loadBooks();
  await loadChapter(STATE.book, STATE.chapter);
})();
