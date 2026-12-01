/* Labirinto: interações do app (modo 2/10 min, salvar, compartilhar, busca, mapa, instalação, offline) */
{
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const BASE = document.documentElement.dataset.base || "";
const esc = s => String(s).replace(/[&<>"]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
const CHAVE = "labirinto-salvos";
const ICO = {
  disc: '<svg class="sel" viewBox="0 0 16 16" aria-hidden="true"><circle cx="8" cy="8" r="5.5" fill="none" stroke="var(--red)" stroke-width="2.2"/></svg>',
  nao: '<svg class="sel" viewBox="0 0 16 16" aria-hidden="true"><path d="M3 3l10 10M13 3L3 13" stroke="var(--blue)" stroke-width="2.2" stroke-linecap="round"/></svg>',
  sim: '<svg class="sel" viewBox="0 0 16 16" aria-hidden="true"><path d="M8 2.2l6.2 11H1.8z" fill="var(--ink)"/></svg>',
  chev: '<svg class="chev" viewBox="0 0 16 16" aria-hidden="true"><path d="M6 3l5 5-5 5" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>'
};

/* tamanho do texto nas matérias (Aa): normal, maior, bem maior */
const raiz = document.documentElement;
try { const f = localStorage.getItem("labirinto-fonte"); if (f && f !== "0") raiz.dataset.fonte = f; } catch (e) {}

/* matérias lidas: ficam marcadas, e as áreas lidas por inteiro ficam cinza, como stories já vistos */
const CHAVE_LIDAS = "labirinto-lidas";
let lidas = [];
try { lidas = JSON.parse(localStorage.getItem(CHAVE_LIDAS) || "[]"); } catch (e) { lidas = []; }
{
  const atual = document.body.dataset.materia;
  if (atual && !lidas.includes(atual)) {
    lidas = [...lidas, atual].slice(-3000);
    try { localStorage.setItem(CHAVE_LIDAS, JSON.stringify(lidas)); } catch (e) {}
  }
}

/* toast */
const toast = msg => { let t = $("#toast"); if (!t) return; t.textContent = msg; t.classList.add("on"); clearTimeout(toast.h); toast.h = setTimeout(() => t.classList.remove("on"), 2000); };

/* salvos */
let salvos = [];
try { salvos = JSON.parse(localStorage.getItem(CHAVE) || "[]"); } catch (e) { salvos = []; }
const gravar = () => { try { localStorage.setItem(CHAVE, JSON.stringify(salvos)); } catch (e) {} };
const marcar = () => $$("[data-salvar]").forEach(b => { const on = salvos.includes(b.dataset.salvar); b.setAttribute("aria-pressed", on); const s = $("span", b); if (s) s.textContent = on ? "Salvo" : "Salvar"; });
document.addEventListener("click", e => {
  const b = e.target.closest("[data-salvar]"); if (!b) return;
  e.preventDefault(); const id = b.dataset.salvar;
  salvos = salvos.includes(id) ? salvos.filter(x => x !== id) : [...salvos, id];
  gravar(); marcar(); toast(salvos.includes(id) ? "Salvo para ler depois" : "Removido dos salvos");
  if (navigator.vibrate) try { navigator.vibrate(8); } catch (e) {}
  if ($("#lista-salvos")) renderSalvos();
});

/* compartilhar */
document.addEventListener("click", async e => {
  const b = e.target.closest("[data-compartilhar]"); if (!b) return;
  e.preventDefault();
  const url = new URL(b.dataset.url || location.href, location.href).href, title = b.dataset.titulo || document.title;
  if (navigator.share) { try { await navigator.share({ title, text: title, url }); return; } catch (err) { if (err && err.name === "AbortError") return; } }
  try { await navigator.clipboard.writeText(url); toast("Link copiado"); } catch (err) { location.href = "https://wa.me/?text=" + encodeURIComponent(title + " " + url); }
});

/* voltar */
document.addEventListener("click", e => {
  const b = e.target.closest("[data-voltar]"); if (!b) return;
  try { if (document.referrer && new URL(document.referrer).origin === location.origin && history.length > 1) { e.preventDefault(); history.back(); } } catch (err) {}
});

/* modo 2 / 10 minutos */
const modo = m => {
  document.body.classList.toggle("m10", m === 10);
  $$(".seg button").forEach(b => b.setAttribute("aria-pressed", +b.dataset.modo === m));
  try { history.replaceState(null, "", m === 10 ? "#completa" : location.pathname + location.search); } catch (e) {}
};
if ($(".seg")) {
  modo(location.hash === "#completa" ? 10 : 2);
  $$(".seg button, [data-ir-modo]").forEach(b => b.addEventListener("click", () => { modo(+(b.dataset.modo || b.dataset.irModo)); window.scrollTo({ top: 0 }); }));
  $$(".story").forEach(s => s.addEventListener("click", () => {
    const m = document.body.classList.contains("m10") ? 10 : 2, el = document.getElementById(`s${m}-${s.dataset.area}`);
    if (el) el.scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
  }));
}

/* mapa da edição (audiograma: linhas = áreas, colunas = desenho do estudo) */
const dadosMapa = $("#dados-mapa");
if (dadosMapa) {
  const D = JSON.parse(dadosMapa.textContent), svg = $("#aud"), fig = $("#fig"), tip = $("#tip");
  const draw = () => {
    const W = svg.clientWidth, H = svg.clientHeight; if (W < 200 || H < 100) return;
    const l = W < 360 ? 100 : 128, r = 8, t = 24, b = 6, cw = (W - l - r) / D.tiers.length, rh = (H - t - b) / D.areas.length;
    const cx = k => l + (k + .5) * cw, cy = i => t + (i + .5) * rh;
    let o = `<rect x="${l}" y="${t}" width="${W - l - r}" height="${H - t - b}" fill="none" stroke="var(--grid)" stroke-width="1.5"/>`;
    D.tiers.forEach((tr, k) => { o += `<line x1="${cx(k)}" x2="${cx(k)}" y1="${t}" y2="${H - b}" stroke="var(--grid)"/><text x="${cx(k)}" y="${t - 8}" text-anchor="middle">${tr[1]}</text>`; });
    D.areas.forEach((a, i) => { o += `<line x1="${l}" x2="${W - r}" y1="${cy(i)}" y2="${cy(i)}" stroke="var(--grid)" stroke-dasharray="${i % 2 ? "3 4" : "0"}"/><text x="${l - 8}" y="${cy(i) + 4}" text-anchor="end">${esc(a.s)}</text>`; });
    const cel = {}; D.itens.forEach(it => { const k = it.sec + "|" + it.tier; (cel[k] = cel[k] || []).push(it); });
    const gap = Math.min(20, cw / 2.5);
    Object.values(cel).forEach(g => g.forEach((it, j) => {
      const x = cx(it.tier) + (j - (g.length - 1) / 2) * gap, y = cy(D.areas.findIndex(a => a.id === it.sec));
      const m = it.muda === "nao" ? `<path d="M${x - 6} ${y - 6}L${x + 6} ${y + 6}M${x + 6} ${y - 6}L${x - 6} ${y + 6}" stroke="var(--blue)" stroke-width="2.8" stroke-linecap="round"/>`
        : it.muda === "sim" ? `<path d="M${x} ${y - 8}L${x + 8} ${y + 6}H${x - 8}Z" fill="var(--ink)"/>`
        : `<circle cx="${x}" cy="${y}" r="7" fill="var(--bg)" stroke="var(--red)" stroke-width="2.8"/>`;
      o += `<a href="${BASE}materias/${it.id}.html" data-o="${esc(it.o)}" data-x="${x}" data-y="${y}"><title>${esc(it.o)}</title><circle cx="${x}" cy="${y}" r="13" fill="transparent"/>${m}</a>`;
    }));
    svg.innerHTML = o;
  };
  const ro = new ResizeObserver(draw); ro.observe(svg);
  const mostra = e => { const a = e.target.closest("a[data-o]"); if (!a) { tip.style.opacity = 0; return; } tip.textContent = a.dataset.o; tip.style.opacity = 1; const x = +a.dataset.x, y = +a.dataset.y, tw = tip.offsetWidth; tip.style.left = Math.min(Math.max(x - tw / 2, 0), fig.clientWidth - tw) + "px"; tip.style.top = (y > fig.clientHeight / 2 ? y - tip.offsetHeight - 14 : y + 16) + "px"; };
  svg.addEventListener("mouseover", mostra); svg.addEventListener("focusin", mostra);
  svg.addEventListener("mouseleave", () => tip.style.opacity = 0); svg.addEventListener("focusout", () => tip.style.opacity = 0);
}

/* agenda: filtros Brasil, exterior e cursos */
$$("[data-f-ag]").forEach(b => b.addEventListener("click", () => {
  const f = b.dataset.fAg;
  $$("[data-f-ag]").forEach(x => x.setAttribute("aria-pressed", x === b));
  $$(".agenda li[data-filtro]").forEach(li => li.hidden = !!f && !li.dataset.filtro.split(" ").includes(f));
  $$(".mes").forEach(m => m.hidden = !$$("li[data-filtro]", m).some(li => !li.hidden));
}));

/* busca e salvos (índice busca.json) */
let indice = null;
const carregar = async () => { if (indice) return indice; const r = await fetch(BASE + "busca.json"); indice = await r.json(); return indice; };
const linha = it => `<li><a class="row${lidas.includes(it.id) ? " lida" : ""}" data-id="${esc(it.id)}" href="${BASE}materias/${it.id}.html">${ICO[it.muda]}<span class="txt">${esc(it.o)}<small>${esc(it.area)} · ${esc(it.j)} · nº ${it.ed}</small></span>${ICO.chev}</a></li>`;
const norm = s => s.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();
const buscaEl = $("#q");
if (buscaEl) {
  let fArea = "", fSel = "";
  const render = async () => {
    const I = await carregar(), q = norm(buscaEl.value.trim());
    const res = I.itens.filter(i => (!fArea || i.sec === fArea) && (!fSel || i.muda === fSel) && (!q || norm(i.busca).includes(q)));
    $("#contagem").textContent = `${res.length} ${res.length === 1 ? "matéria" : "matérias"}`;
    $("#resultados").innerHTML = res.length ? `<ul class="rows">${res.slice(0, 120).map(linha).join("")}</ul>` : `<div class="empty">Nada encontrado. Tente outro termo ou limpe os filtros.</div>`;
  };
  buscaEl.addEventListener("input", render);
  $$("[data-f-area]").forEach(b => b.addEventListener("click", () => { fArea = b.dataset.fArea; $$("[data-f-area]").forEach(x => x.setAttribute("aria-pressed", x === b)); render(); }));
  $$("[data-f-sel]").forEach(b => b.addEventListener("click", () => { fSel = b.dataset.fSel; $$("[data-f-sel]").forEach(x => x.setAttribute("aria-pressed", x === b)); render(); }));
  const p = new URLSearchParams(location.search).get("q"); if (p) buscaEl.value = p;
  render().catch(() => { $("#resultados").innerHTML = `<div class="empty">Não foi possível carregar o índice agora.</div>`; });
}
const renderSalvos = async () => {
  const el = $("#lista-salvos"); if (!el) return;
  try { const I = await carregar(), its = I.itens.filter(i => salvos.includes(i.id));
    el.innerHTML = its.length ? `<ul class="rows">${its.map(linha).join("")}</ul>` : `<div class="empty">Nada salvo ainda. Toque no marcador de qualquer matéria para guardá-la aqui, inclusive para ler sem internet.</div>`;
  } catch (e) { el.innerHTML = `<div class="empty">Não foi possível carregar seus salvos agora.</div>`; }
};
renderSalvos();
marcar();

/* marcar o que já foi lido */
const marcarLidas = () => {
  const L = new Set(lidas);
  $$("[data-id]").forEach(el => el.classList.toggle("lida", L.has(el.dataset.id)));
  $$(".story[data-ids]").forEach(st => st.classList.toggle("vista", st.dataset.ids.split(" ").every(id => L.has(id))));
  const p = $("#progresso");
  if (p) {
    const ids = [...new Set($$(".v2 [data-id]").map(el => el.dataset.id))], n = ids.filter(id => L.has(id)).length;
    p.hidden = !n;
    if (n) p.innerHTML = n === ids.length ? `<span>Você leu todos os ${n} estudos desta edição. Até segunda!</span>`
      : `<span>Você leu ${n} de ${ids.length} estudos desta edição</span><i><b style="width:${Math.round(n / ids.length * 100)}%"></b></i>`;
  }
};
marcarLidas();
window.addEventListener("pageshow", ev => {
  if (!ev.persisted) return;
  try { lidas = JSON.parse(localStorage.getItem(CHAVE_LIDAS) || "[]"); } catch (e) {}
  marcarLidas();
});
$$("[data-tamanho]").forEach(b => b.addEventListener("click", () => {
  const f = (+(raiz.dataset.fonte || 0) + 1) % 3;
  if (f) raiz.dataset.fonte = f; else delete raiz.dataset.fonte;
  try { localStorage.setItem("labirinto-fonte", String(f)); } catch (e) {}
  toast(["Texto no tamanho normal", "Texto maior", "Texto bem maior"][f]);
}));

/* faixa no topo: salvar na tela de início (e a página ilustrada instalar.html) */
let pedido = null;
const ua = navigator.userAgent;
const ehAndroid = /android/i.test(ua);
const ehApp = /Instagram|FBAN|FBAV|WhatsApp|Line\//i.test(ua);
const instalado = matchMedia("(display-mode: standalone)").matches || navigator.standalone === true;
let fechado = false; try { fechado = localStorage.getItem("labirinto-instalar") === "nao"; } catch (e) {}
const escolherSO = so => {
  $$("[data-so]").forEach(b => b.setAttribute("aria-pressed", b.dataset.so === so));
  $$("[data-painel]").forEach(p => p.hidden = p.dataset.painel !== so);
};
$$("[data-so]").forEach(b => b.addEventListener("click", () => escolherSO(b.dataset.so)));
escolherSO(ehAndroid ? "android" : "ios");
const faixa = $("#faixa");
const celular = matchMedia("(pointer: coarse)").matches || innerWidth < 1000;
if (faixa && !instalado && !fechado && celular) {
  const como = $("#fx-como");
  if (como) como.textContent = ehApp ? (ehAndroid ? "Primeiro toque em ⋮ › Abrir no Chrome" : "Primeiro toque em ⋯ › Abrir no Safari")
    : ehAndroid ? "Toque em ⋮ › Adicionar à tela inicial" : "Toque em ⋯ › Compartilhar › Adicionar à Tela de Início";
  faixa.hidden = false;
}
$("#fx-fechar")?.addEventListener("click", () => {
  if (faixa) faixa.hidden = true;
  try { localStorage.setItem("labirinto-instalar", "nao"); } catch (e) {}
  toast("Tudo bem. O passo a passo fica no menu Mais.");
});
window.addEventListener("beforeinstallprompt", e => {
  e.preventDefault(); pedido = e;
  $$("[data-instalar]").forEach(b => b.hidden = false);
  $$("[data-como-instalar]").forEach(a => a.classList.add("sec"));
});
document.addEventListener("click", async e => {
  const b = e.target.closest("[data-instalar]"); if (!b || !pedido) return;
  pedido.prompt(); const r = await pedido.userChoice; pedido = null;
  if (r.outcome === "accepted") { if (faixa) faixa.hidden = true; $$(".appcard").forEach(c => c.hidden = true); toast("Pronto! O Labirinto está na sua tela de início."); }
});
window.addEventListener("appinstalled", () => { if (faixa) faixa.hidden = true; $$(".appcard").forEach(c => c.hidden = true); });
if (instalado) $$(".appcard").forEach(c => c.hidden = true);
if (instalado && $("#inst-pronto")) $("#inst-pronto").hidden = false;

/* siglas: toque para ver o que significam */
let balao = null, aberto = null;
const fecharBalao = () => { if (balao) balao.remove(); balao = null; if (aberto) aberto.setAttribute("aria-expanded", "false"); aberto = null; };
const abrirBalao = el => {
  fecharBalao(); aberto = el; el.setAttribute("aria-expanded", "true");
  balao = document.createElement("div"); balao.className = "balao"; balao.setAttribute("role", "tooltip");
  balao.innerHTML = `<b>${esc(el.textContent)}: ${esc(el.dataset.nome)}</b>${esc(el.dataset.def)}`;
  document.body.appendChild(balao);
  const r = el.getBoundingClientRect(), w = balao.offsetWidth, h = balao.offsetHeight;
  const x = Math.min(Math.max(r.left + r.width / 2 - w / 2, 12), innerWidth - w - 12);
  const cima = r.bottom + h + 10 > innerHeight - 80;
  balao.style.left = (x + scrollX) + "px";
  balao.style.top = ((cima ? r.top - h - 8 : r.bottom + 8) + scrollY) + "px";
};
document.addEventListener("click", e => {
  const el = e.target.closest("abbr.sg");
  if (el) { e.preventDefault(); if (aberto === el) fecharBalao(); else abrirBalao(el); return; }
  if (!e.target.closest(".balao")) fecharBalao();
});
document.addEventListener("keydown", e => {
  const el = e.target.closest && e.target.closest("abbr.sg");
  if (el && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); abrirBalao(el); }
  if (e.key === "Escape") fecharBalao();
});
addEventListener("scroll", () => { if (balao) fecharBalao(); }, { passive: true });

/* offline */
if ("serviceWorker" in navigator && (location.protocol === "https:" || location.hostname === "localhost")) {
  window.addEventListener("load", () => { navigator.serviceWorker.register(BASE + "sw.js").catch(() => {}); });
}
}
