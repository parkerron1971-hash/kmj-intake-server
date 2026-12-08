(() => {
"use strict";
const {BELIEF_META, BELIEF_GROUPS, VALUE_IMG, HOUSES, ORDER, LOC, UI, STORIES, VALUES, BELIEFS, COMMIT, LIFE, GATHER, FUNDS, PRAYER_CATS, WALL, STRATEGIES, STRATEGY_TITLES, WELLS, LAND} = window.RIVERS;
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => Array.from(r.querySelectorAll(s));
const REDUCED = matchMedia("(prefers-reduced-motion: reduce)").matches;
const esc = s => String(s).replace(/[&<>"]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
const icon = (id, style = "") => `<svg class="i"${style ? ` style="${style}"` : ""}><use href="#i-${id}"/></svg>`;
const logoInner = (city, full = false) => `<svg class="lgwm-svg" viewBox="${full ? "250 296 530 520" : "250 296 530 316"}" aria-hidden="true"><use href="#rvp-upper" fill="currentColor"/><use href="#rvp-river" fill="url(#lgRiverFill)"${full ? "" : ' mask="url(#lgFade)"'}/></svg><span class="wm-city" aria-hidden="true" style="top:${full ? 47.9 : 78.8}%">${esc(city)}</span>`;
const wordmark = (city, attrs = "", full = false) => `<span class="wm${full ? " wm-full" : ""}"${attrs}>${logoInner(city, full)}</span>`;
const hvars = k => `--c:${HOUSES[k].color};--cink:${HOUSES[k].ink}`;
const store = {
  get(k){ try { return localStorage.getItem(k); } catch { return null; } },
  set(k, v){ try { localStorage.setItem(k, v); } catch {} },
  sget(k){ try { return sessionStorage.getItem(k); } catch { return null; } },
  sset(k, v){ try { sessionStorage.setItem(k, v); } catch {} }
};
const ADDRESS = "1550 E. Laketon Ave, Muskegon, MI 49442";
const FB = "https://www.facebook.com/riversmuskegon/";

/* ======================= time ======================= */
function wallNow(tz){
  const p = {};
  new Intl.DateTimeFormat("en-US",{timeZone:tz,year:"numeric",month:"2-digit",day:"2-digit",hour:"2-digit",minute:"2-digit",second:"2-digit",hourCycle:"h23"}).formatToParts(new Date()).forEach(x => p[x.type] = x.value);
  return new Date(Date.UTC(+p.year, +p.month - 1, +p.day, +p.hour % 24, +p.minute, +p.second));
}
const tzShift = tz => wallNow(tz).getTime() - Date.now();           // wall-clock minus real, in ms
const toInstant = (wall, tz) => new Date(wall.getTime() - tzShift(tz)); // a wall time in tz → real instant
const localTime = (tz, locale = "en-US") => { try { return new Intl.DateTimeFormat(locale,{timeZone:tz,hour:"numeric",minute:"2-digit"}).format(new Date()); } catch { return ""; } };
const fmtIn = (d, tz, opts, locale = "en-US") => { try { return new Intl.DateTimeFormat(locale, {timeZone:tz, ...opts}).format(d); } catch { return ""; } };
const fmtDay = new Intl.DateTimeFormat("en-US",{timeZone:"UTC",weekday:"short",month:"short",day:"numeric"});
const fmtHM = d => { let h = d.getUTCHours(); const m = d.getUTCMinutes(), ap = h >= 12 ? "PM" : "AM"; h = h % 12 || 12; return `${h}:${String(m).padStart(2,"0")} ${ap}`; };
const viewerTZ = (() => { try { return Intl.DateTimeFormat().resolvedOptions().timeZone || "your time zone"; } catch { return "your time zone"; } })();
const youTime = d => d.toLocaleTimeString([], {hour:"numeric", minute:"2-digit"});
function nextOccur(ev, now){
  for (let d = 0; d < 70; d++){
    const start = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate() + d, ev.h, ev.m));
    if (start.getUTCDay() !== ev.dow) continue;
    if (ev.nth && !ev.nth.includes(Math.ceil(start.getUTCDate() / 7))) continue;
    const end = new Date(start.getTime() + ev.dur * 60000);
    if (end > now) return {start, end, live: start <= now};
  }
  return null;
}
function until(ms){
  const min = Math.max(1, Math.round(ms / 60000)), d = Math.floor(min / 1440), h = Math.floor((min % 1440) / 60), m = min % 60;
  if (d >= 1) return `in ${d} day${d > 1 ? "s" : ""}${h ? `, ${h} hr${h > 1 ? "s" : ""}` : ""}`;
  if (h >= 1) return `in ${h} hr${h > 1 ? "s" : ""}${m ? ` ${m} min` : ""}`;
  return `in ${m} min`;
}
const gcal = (title, wallStart, wallEnd, tz, details) => {
  const f = d => d.toISOString().slice(0, 19).replace(/[-:]/g, "");
  return `https://calendar.google.com/calendar/render?action=TEMPLATE&text=${encodeURIComponent(title)}&dates=${f(wallStart)}/${f(wallEnd)}&ctz=${encodeURIComponent(tz)}&location=${encodeURIComponent(ADDRESS)}&details=${encodeURIComponent(details || "Rivers of Living Water Muskegon")}`;
};

/* services per house (Muskegon real; others example) */
function houseNext(k){
  const h = HOUSES[k], now = wallNow(h.tz);
  let best = null;
  for (const s of h.services){ const o = nextOccur(s, now); if (o && (!best || o.start < best.start)) best = {...o, s}; }
  if (!best) return null;
  return {...best, instant: toInstant(best.start, h.tz), ms: best.start - now};
}

/* ======================= prayer watch ======================= */
const WATCH = ORDER.map(k => ({k, s: HOUSES[k].watch[0], e: HOUSES[k].watch[1]})).sort((a, b) => a.s - b.s);
const inBlock = (h, s, e) => s < e ? h >= s && h < e : h >= s || h < e;
function watchNow(){
  const d = new Date(), h = d.getUTCHours() + d.getUTCMinutes() / 60 + d.getUTCSeconds() / 3600;
  const i = Math.max(0, WATCH.findIndex(w => inBlock(h, w.s, w.e)));
  const cur = WATCH[i], next = WATCH[(i + 1) % WATCH.length];
  const left = ((cur.e - h) + 24) % 24;
  return {cur, next, leftMs: left * 3600000, h};
}
const utcHour = h => { const d = new Date(); return new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate(), h)); };
const blockIn = (w, tz) => `${fmtIn(utcHour(w.s), tz, {hour:"numeric"})} – ${fmtIn(utcHour(w.e), tz, {hour:"numeric"})}`;
const blockYou = w => `${utcHour(w.s).toLocaleTimeString([], {hour:"numeric"})} – ${utcHour(w.e).toLocaleTimeString([], {hour:"numeric"})}`;

/* ======================= routes ======================= */
const HOUSE_ROUTES = ORDER.slice(1);
const ROUTES = ["muskegon","muskegon-visit","muskegon-prayer","muskegon-events","muskegon-about","muskegon-give","global","global-watch","global-stories","global-wells", ...HOUSE_ROUTES];
const siteOf = r => r.startsWith("muskegon") ? "muskegon" : r.startsWith("global") ? "global" : "house";
// Each view is its own page on the site; P(route, id) is its address.
const PATHS = {"muskegon": "/", "muskegon-visit": "/visit", "muskegon-prayer": "/prayer", "muskegon-events": "/events", "muskegon-about": "/about",
  "muskegon-give": "/give", "global": "/global", "global-watch": "/prayer-watch", "global-stories": "/stories", "global-wells": "/wells"};
const P = (r, id) => (PATHS[r] || "/" + r) + (id ? "#" + id : "");
// The prayer watch is not confirmed by the church; while it is off, nothing on the site claims one.
const WATCH_ON = window.RIVERS_WATCH === true;
const TITLE = r => ({"muskegon":"Rivers Muskegon","muskegon-visit":"Plan a Visit · Rivers Muskegon","muskegon-prayer":"Prayer · Rivers Muskegon","muskegon-events":"Events · Rivers Muskegon","muskegon-about":"About · Rivers Muskegon","muskegon-give":"Give · Rivers Muskegon","global":"Rivers Global","global-watch":"Prayer Watch · Rivers Global","global-stories":"Stories · Rivers Global","global-wells":"Wells · Rivers Global"})[r] || `Rivers ${HOUSES[r].name}`;
const NAV = {
  muskegon: [["Visit","muskegon-visit"],["Prayer","muskegon-prayer"],["Events","muskegon-events"],["About","muskegon-about"],["Missions","muskegon","m-go"]],
  global: [["Houses","global","g-houses"], ...(WATCH_ON ? [["Prayer watch","global-watch"]] : []), ["Stories","global-stories"],["Wells","global-wells"]]
};
let route = null;
const PAGE_HTML = (document.getElementById("app") || {}).innerHTML || "";
let houseLang = {};
ORDER.forEach(k => houseLang[k] = store.get("rivers-lang-" + k) || "en");
let lite = store.get("rivers-lite") === "1";

function headerHTML(site, r){
  if (site === "house"){
    const T = UI[houseLang[r]] || UI.en, h = HOUSES[r];
    return `<header class="hdr"><div class="wrap hdr-in">
      <a class="wm" href="${P(r)}" data-go="${r}" aria-label="Rivers ${esc(h.name)}, home">${logoInner(h.name)}</a>
      <nav class="hdr-nav" aria-label="Main"><a href="${P(r)}" data-scroll="l-story">${esc(T.story)}</a><a href="${P(r)}" data-scroll="l-life">${esc(T.life)}</a><a href="${P(r)}" data-scroll="l-net">${esc(T.network)}</a></nav>
      <div class="hdr-cta"><a class="hdr-give" href="${P("global")}" data-go="global">Rivers Global</a><a class="btn btn-ember btn-sm" href="${P("global")}" data-go="global" data-scroll="g-partner" data-fund="${r === "tharparkar" ? "wells" : "teams"}">${esc(T.support)}</a><button class="menu-btn" type="button" data-menu aria-label="Open menu">${icon("menu")}</button></div>
    </div></header>`;
  }
  const city = site === "global" ? "Global" : "Muskegon";
  const links = NAV[site].map(([l, to, sc]) => `<a href="${P(to, sc)}" data-go="${to}"${sc ? ` data-scroll="${sc}"` : ""}${!sc && to === r ? ' aria-current="page"' : ""}>${l}</a>`).join("");
  const cta = site === "global"
    ? `<a class="hdr-give" href="${P("global")}" data-go="global" data-scroll="g-partner">Partner</a><a class="btn btn-ember btn-sm" href="${P("global")}" data-go="global" data-scroll="g-houses">Find a house</a>`
    : `<a class="hdr-give" href="${P("muskegon-give")}" data-go="muskegon-give"${r === "muskegon-give" ? ' aria-current="page"' : ""}>Give</a><a class="btn btn-ember btn-sm" href="${P("muskegon-visit")}" data-go="muskegon-visit">Plan a visit</a>`;
  return `<header class="hdr"><div class="wrap hdr-in">
    <a class="wm" href="${P(site)}" data-go="${site}" aria-label="Rivers ${city}, home">${logoInner(city)}</a>
    <nav class="hdr-nav" aria-label="Main">${links}</nav>
    <div class="hdr-cta">${cta}<button class="menu-btn" type="button" data-menu aria-label="Open menu">${icon("menu")}</button></div>
  </div></header>`;
}
const netList = () => `<li><a href="${P("global")}" data-go="global">Rivers Global</a></li>` + ORDER.map(k => `<li><a href="${P(k)}" data-go="${k}">Rivers ${esc(HOUSES[k].name)}</a></li>`).join("");
function footerHTML(site, r){
  if (site === "muskegon") return `<footer class="foot"><div class="wrap"><div class="foot-grid">
    <div><a class="wm wm-full" href="${P("muskegon")}" data-go="muskegon" aria-label="Rivers Muskegon, home">${logoInner("Muskegon", true)}</a><p class="foot-tag">A house of prayer for all people.</p></div>
    <div><h4>Visit</h4><ul><li>1550 E. Laketon Ave</li><li>Muskegon, MI 49442</li><li>Sundays 11:00 AM</li><li>Wednesdays 7:00 PM</li><li>231-747-7492</li></ul></div>
    <div><h4>Explore</h4><ul><li><a href="${P("muskegon-visit")}" data-go="muskegon-visit">Plan a visit</a></li><li><a href="${P("muskegon-prayer")}" data-go="muskegon-prayer">Prayer</a></li><li><a href="${P("muskegon-events")}" data-go="muskegon-events">Events</a></li><li><a href="${P("muskegon-about")}" data-go="muskegon-about">About</a></li><li><a href="${P("muskegon-give")}" data-go="muskegon-give">Give</a></li></ul></div>
    <div><h4>Rivers network</h4><ul>${netList()}</ul></div></div>
    <div class="foot-base"><span>© 2026 Rivers of Living Water Ministries International · Muskegon, Michigan</span><a href="${FB}" target="_blank" rel="noopener" style="display:inline-flex;gap:6px;align-items:center">${icon("fb","width:15px;height:15px")}facebook.com/riversmuskegon</a></div></div></footer>`;
  if (site === "global") return `<footer class="foot"><div class="wrap"><div class="foot-grid">
    <div><a class="wm wm-full" href="${P("global")}" data-go="global" aria-label="Rivers Global, home">${logoInner("Global", true)}</a><p class="foot-tag">One river. Many streams.</p></div>
    <div><h4>Office</h4><ul><li>1550 E. Laketon Ave</li><li>Muskegon, MI 49442</li><li>231-747-7492</li><li>rolwmuskegon@gmail.com</li></ul></div>
    <div><h4>Explore</h4><ul>${WATCH_ON ? `<li><a href="${P("global-watch")}" data-go="global-watch">Prayer watch</a></li>` : ""}<li><a href="${P("global-stories")}" data-go="global-stories">Stories</a></li><li><a href="${P("global-wells")}" data-go="global-wells">Tharparkar wells</a></li><li><a href="${P("global")}" data-go="global" data-scroll="g-partner">Partner</a></li></ul></div>
    <div><h4>Houses</h4><ul>${netList()}</ul></div></div>
    <div class="foot-base"><span>© 2026 Rivers of Living Water Ministries International</span><span>Muskegon · Nairobi · Maparasha · Malitisa · Lahore · Tharparkar</span></div></div></footer>`;
  const h = HOUSES[r];
  return `<footer class="foot"><div class="wrap"><div class="foot-grid">
    <div>${wordmark(h.name, "", true)}<p class="foot-tag">One river. Many streams.</p></div>
    <div><h4>Rivers ${esc(h.name)}</h4><ul><li>${esc(h.place)}</li><li><bdi>${coord(h)}</bdi></li></ul></div>
    <div><h4>Office</h4><ul><li>rolwmuskegon@gmail.com</li><li>231-747-7492</li></ul></div>
    <div><h4>Houses</h4><ul>${netList()}</ul></div></div>
    <div class="foot-base"><span>© 2026 Rivers of Living Water Ministries International</span><span>Rivers ${esc(h.name)} · ${esc(h.country)}</span></div></div></footer>`;
}
const coord = h => `${Math.abs(h.lat).toFixed(2)}°${h.lat >= 0 ? "N" : "S"} ${Math.abs(h.lon).toFixed(2)}°${h.lon >= 0 ? "E" : "W"}`;

/* ======================= house page ======================= */
function houseHTML(k){
  const h = HOUSES[k], d = LOC[k], lang = houseLang[k], T = UI[lang] || UI.en, C = d[lang] || d.en;
  const locale = lang === "sw" ? "sw-KE" : lang === "ur" ? "ur-PK" : "en-US";
  const nx = houseNext(k);
  const nextTxt = nx ? `${fmtIn(nx.instant, h.tz, {weekday:"long"}, locale)} · <bdi>${fmtIn(nx.instant, h.tz, {hour:"numeric", minute:"2-digit"}, locale)}</bdi>` : "";
  const w = WATCH.find(x => x.k === k), wn = watchNow(), holding = wn.cur.k === k;
  const rtl = lang === "ur";
  const sibs = ORDER.filter(x => x !== k).map(x => `<a class="sib" href="${P(x)}" data-go="${x}" style="${hvars(x)}"><i style="width:9px;height:9px;border-radius:50%;background:var(--c)"></i>Rivers ${esc(HOUSES[x].name)} <span>${esc(HOUSES[x].country)}</span></a>`).join("");
  const usedImg = new Set(STORIES.filter(s => s.house === k).map(s => s.img));
  const gal = d.gallery.filter(([src]) => !usedImg.has(src));
  const gallery = gal.map(([src, alt]) => lite
    ? `<figure><button class="gph" type="button" data-load="${src}" data-alt="${esc(alt)}">${icon("image")}${esc(T.tap)}</button></figure>`
    : `<figure><img src="${src}" alt="${esc(alt)}"></figure>`).join("");
  const own = STORIES.filter(s => s.house === k);
  return `
  <section class="l-hero" id="l-top">
    ${lite ? "" : `<img src="${d.hero}" alt="${esc(d.heroAlt)}">`}
    <div class="l-shade"></div><div class="l-tint"></div>
    <div class="wrap l-hero-in${rtl ? " ur" : ""}" lang="${lang}"${rtl ? ' dir="rtl"' : ""}>
      ${wordmark(h.name, ' aria-hidden="true"').replace('class="wm"', 'class="wm rise" style="--d:.05s"')}
      <p class="l-meta rise" style="--d:.15s"><span>${esc(h.place)}</span><bdi>${coord(h)}</bdi><span><b data-clock="${h.tz}" data-locale="${locale}">${localTime(h.tz, locale)}</b> <span class="tr">${esc(T.local)}</span></span></p>
      <h1 class="h-display rise" style="--d:.25s">${esc(C.title[0])} <span class="it">${esc(C.title[1])}</span></h1>
      <p class="lead rise" style="--d:.35s;color:var(--on-dark-2)">${esc(C.lead)}</p>
      <div class="cta-row rise" style="--d:.45s"><a class="btn btn-ember" href="${P(k)}" data-scroll="l-story">${esc(T.read)} ${icon("right")}</a><a class="btn btn-ghost" href="${P("global")}" data-go="global">${esc(T.part)}</a></div>
    </div>
  </section>
  <div class="hstatus"><div class="wrap hstatus-in${rtl ? " ur" : ""}" lang="${lang}"${rtl ? ' dir="rtl"' : ""}>
    <div class="hs"><span class="k">${icon("clock","width:14px;height:14px")}${esc(nx && nx.live ? T.live : T.next)}${h.servicesExample ? ` <span class="ex">${esc(T.example)}</span>` : ""}</span><b>${nx ? esc(nx.s.label) : ""}</b><span>${nextTxt}</span></div>
    ${WATCH_ON ? `<div class="hs"><span class="k">${icon("flame","width:14px;height:14px")}${esc(T.watch)}</span><b><bdi>${blockIn(w, h.tz)}</bdi></b><span>${holding ? esc(T.holding) : lang === "en" ? `Starts ${until(((w.s - wn.h + 24) % 24) * 3600000)}` : `${esc(T.starts)} <bdi>${fmtIn(utcHour(w.s), h.tz, {hour:"numeric"}, locale)}</bdi>`}</span></div>` : ""}
    <button class="saver" type="button" id="saverBtn" role="switch" aria-checked="${lite}">${icon("wifioff","width:16px;height:16px")}<span class="tr">${esc(T.saver)}</span><span class="switchbtn" aria-checked="${lite}"></span></button>
  </div></div>
  ${lite ? `<div class="saver-note"><div class="wrap">${esc(T.saverOn)}</div></div>` : ""}
  <section class="l-story" id="l-story"><div class="wrap l-story-grid${rtl ? " ur" : ""}" lang="${lang}"${rtl ? ' dir="rtl"' : ""}>
    <div class="stack" style="gap:16px"><p class="eyebrow">Rivers ${esc(h.name)}</p><h2 class="h2">${esc(C.h2[0])} <span class="it">${esc(C.h2[1])}</span></h2></div>
    <div class="l-body">${C.body.map(p => `<p>${esc(p)}</p>`).join("")}</div>
  </div></section>
  ${own.length === 1 && gal.length ? `<section class="h-stories h-mixsec" id="l-life"><div class="wrap"><p class="eyebrow" dir="auto" style="margin-bottom:18px">${esc(T.storiesFrom.replace("{h}", h.name))}</p><div class="h-mix n${gal.length}"><div data-w="stories" data-filter="${k}" data-limit="1"></div>${gallery}</div></div></section>` : `
  ${own.length ? `<section class="h-stories"><div class="wrap"><p class="eyebrow" dir="auto" style="margin-bottom:18px">${esc(T.storiesFrom.replace("{h}", h.name))}</p><div data-w="stories" data-filter="${k}" data-limit="3"></div></div></section>` : ""}
  <section id="l-life" style="padding-bottom:clamp(64px,8vw,110px)"><div class="wrap">
    <div class="l-gallery n${gal.length}">${gallery}</div>
  </div></section>`}
  <section class="l-net dark" id="l-net"><div class="wrap stack" style="gap:26px">
    <div class="sec-head${rtl ? " ur" : ""}" style="margin-bottom:0" lang="${lang}"${rtl ? ' dir="rtl"' : ""}><div class="stack" style="gap:14px"><p class="eyebrow">One river, many streams</p><h2 class="h2">${esc(T.partOf.replace("{h}", h.name))} <span class="it">${esc(T.family)}</span></h2></div>
    <p class="lead">${esc(T.mission)}</p></div>
    <div class="mapbox" data-w="map" data-here="${k}"><canvas></canvas><div class="mlabels"></div></div>
    <div class="sibs"><a class="sib" href="${P("global")}" data-go="global" style="border-color:var(--ember)">Rivers Global <span>${esc(T.hub)}</span></a>${sibs}</div>
  </div></section>`;
}

/* ======================= render ======================= */
const anims = new Map();
const scrollFx = new Set();
let tickers = [];
const io = new IntersectionObserver(entries => entries.forEach(en => { const a = anims.get(en.target); if (a) en.isIntersecting ? a.start() : a.stop(); }), {rootMargin: "80px"});
function watch(el, a){ anims.set(el, a); io.observe(el); }
function clearAnims(){ anims.forEach((a, el) => { a.stop(); io.unobserve(el); }); anims.clear(); tickers = []; }
document.addEventListener("visibilitychange", () => { if (document.hidden) anims.forEach(a => a.stop()); });

function render(r){
  stopPad();
  route = r;
  const site = siteOf(r), app = $("#app");
  clearAnims();
  const k = site === "house" ? r : site === "muskegon" ? "muskegon" : null;
  app.style.setProperty("--house", k ? HOUSES[k].color : "#F4AE3D");
  app.style.setProperty("--house-ink", k ? HOUSES[k].ink : "#9C5A00");
  app.style.setProperty("--city", site === "global" ? "#A9D3FA" : k ? HOUSES[k].color : "#F4AE3D");
  app.classList.toggle("lite", site === "house" && lite);
  app.dataset.site = site;
  const body = site === "house" ? houseHTML(r) : PAGE_HTML;
  app.innerHTML = headerHTML(site, r) + body + footerHTML(site, r);
  document.body.classList.remove("entered"); void document.body.offsetWidth;
  if (!$("#intro").hidden) {} else document.body.classList.add("entered");
  initWidgets(app);
  $$("[data-currents]", app).forEach(cv => watch(cv, makeCurrents(cv)));
  // ribbon
  const dotK = k || "muskegon";
  $("#switchLabel").textContent = site === "global" ? "Rivers Global" : HOUSES[k].name;
  $("#swDot").style.setProperty("--dot", site === "global" ? "#1B5FD0" : HOUSES[dotK].color);
  $$("#switchMenu .sw-item").forEach(a => a.dataset.go === (site === "global" ? "global" : k) ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current"));
  $("#rbHub").hidden = site === "global";
  const langs = $("#langs");
  if (site === "house" && HOUSES[r].lang){
    const other = HOUSES[r].lang;
    langs.hidden = false;
    langs.innerHTML = [["en","EN"],[other, UI[other].langName]].map(([code, label]) => `<button type="button" lang="${code}" data-lang="${code}" aria-pressed="${houseLang[r] === code}">${esc(label)}</button>`).join("");
  } else langs.hidden = true;
  document.title = TITLE(r);
  requestAnimationFrame(onScroll);
}

/* ======================= widgets ======================= */
const W = {};
function initWidgets(root){
  $$("[data-w]", root).forEach(el => { const f = W[el.dataset.w]; if (f) f(el); });
}
function tick(fn){ fn(); tickers.push(fn); }

W.times = el => tick(() => {
  const now = wallNow("America/Detroit");
  const occ = GATHER.map(ev => ({ev, o: nextOccur(ev, now)})).filter(x => x.o).sort((a, b) => a.o.start - b.o.start);
  el.innerHTML = GATHER.map(ev => {
    const x = occ.find(o => o.ev === ev), [hm, ap] = fmtHM(new Date(Date.UTC(2000,0,1,ev.h,ev.m))).split(" ");
    return `<div class="time${x === occ[0] ? " is-next" : ""}"><span class="when">${esc(ev.when)}</span><span class="clock">${hm}<small>${ap}</small></span><span class="what">${esc(ev.name)}</span><span class="nextd">${x ? (x.o.live ? "Happening now" : `Next: ${fmtDay.format(x.o.start)}`) : ""}</span></div>`;
  }).join("");
});
W.next = el => tick(() => {
  const now = wallNow("America/Detroit");
  const f = GATHER.map(ev => ({ev, o: nextOccur(ev, now)})).filter(x => x.o).sort((a, b) => a.o.start - b.o.start)[0];
  if (!f) return;
  el.innerHTML = `<span class="next-dot"></span><span class="next-k">${f.o.live ? "Happening now" : "Next gathering"}</span><span class="next-name">${esc(f.ev.name)}</span><span class="next-when">${fmtDay.format(f.o.start)} · ${fmtHM(f.o.start)} · ${f.o.live ? "come on in" : until(f.o.start - now)}</span>`;
});
const muskLive = () => { const n = houseNext("muskegon"); return n && n.live ? n : null; };
W.live = el => tick(() => {
  const live = muskLive();
  el.classList.toggle("is-live", !!live);
  el.innerHTML = live ? `<span class="live-dot"></span>Watch live now ${icon("out")}` : `Watch past messages ${icon("out")}`;
});
W.livecard = el => tick(() => {
  const n = houseNext("muskegon");
  el.innerHTML = n && n.live
    ? `<span class="k"><span class="live-dot"></span>Live now</span><b>${esc(n.s.label)} is streaming.</b><p>Join from wherever you are. The stream runs on the Rivers Muskegon Facebook page.</p><a class="btn btn-ember" href="${FB}" target="_blank" rel="noopener">Watch live ${icon("out")}</a>`
    : `<span class="k">${icon("radio","width:15px;height:15px")}Next live stream</span><b>${esc(n.s.label)}</b><p>${fmtDay.format(n.start)} · ${fmtHM(n.start)} · ${until(n.ms)}. Services stream on the Rivers Muskegon Facebook page, and this button turns on when we go live.</p><a class="btn btn-ghost" href="${FB}" target="_blank" rel="noopener">Open the Facebook page ${icon("out")}</a>`;
});
W.watchline = el => tick(() => {
  const {cur} = watchNow(), h = HOUSES[cur.k];
  el.style.setProperty("--c", h.color);
  el.innerHTML = `<span class="wdot"></span><span>Right now <b>Rivers ${esc(h.name)}</b> is holding the prayer watch · ${localTime(h.tz)} there</span>${el.tagName === "A" ? `<span class="wmore">See the watch ${icon("right","width:14px;height:14px")}</span>` : ""}`;
});

/* the 24-hour dial, drawn in the viewer's own time */
W.dial = el => {
  const sm = el.dataset.size === "sm";
  el.classList.toggle("sm", sm);
  tick(() => {
    const {cur, next, leftMs} = watchNow();
    const off = -new Date().getTimezoneOffset() / 60;
    const loc = h => (h + off + 48) % 24;
    const ang = h => h / 24 * 360 - 90;
    const P = (r, a) => [200 + r * Math.cos(a * Math.PI / 180), 200 + r * Math.sin(a * Math.PI / 180)];
    const arc = (r, a0, a1) => { const [x0, y0] = P(r, a0), [x1, y1] = P(r, a1); return `M${x0.toFixed(1)} ${y0.toFixed(1)}A${r} ${r} 0 ${a1 - a0 > 180 ? 1 : 0} 1 ${x1.toFixed(1)} ${y1.toFixed(1)}`; };
    let segs = "";
    for (const w of WATCH){
      const s = loc(w.s); let e = loc(w.e); if (e <= s) e += 24;
      const on = w === cur;
      segs += `<path class="seg" d="${arc(150, ang(s) + .9, ang(e) - .9)}" fill="none" stroke="${HOUSES[w.k].color}" stroke-width="${on ? 34 : 22}" stroke-linecap="butt" opacity="${on ? 1 : .62}"/>`;
    }
    let ticks = "";
    for (let hh = 0; hh < 24; hh++){ const [x0, y0] = P(172, ang(hh)), [x1, y1] = P(hh % 6 ? 177 : 182, ang(hh)); ticks += `<line x1="${x0.toFixed(1)}" y1="${y0.toFixed(1)}" x2="${x1.toFixed(1)}" y2="${y1.toFixed(1)}" stroke="rgba(169,211,250,${hh % 6 ? .25 : .6})" stroke-width="1.5"/>`; }
    const lab = [[0,"12 AM"],[6,"6 AM"],[12,"12 PM"],[18,"6 PM"]].map(([hh, t]) => { const [x, y] = P(198, ang(hh)); return `<text class="tick" x="${x.toFixed(1)}" y="${(y + 4).toFixed(1)}" text-anchor="middle">${t}</text>`; }).join("");
    const nowL = loc(new Date().getUTCHours() + new Date().getUTCMinutes() / 60);
    const [nx, ny] = P(150, ang(nowL)), [ix, iy] = P(112, ang(nowL)), [ox, oy] = P(186, ang(nowL));
    const H = HOUSES[cur.k], N = HOUSES[next.k];
    el.innerHTML = `<div class="dial" style="--c:${H.color}">
      <svg viewBox="-24 -24 448 448" role="img" aria-label="24-hour prayer watch. Rivers ${esc(H.name)} is praying now.">
        <circle cx="200" cy="200" r="150" fill="none" stroke="rgba(169,211,250,.08)" stroke-width="36"/>
        ${segs}${ticks}${lab}
        <line x1="${ix.toFixed(1)}" y1="${iy.toFixed(1)}" x2="${ox.toFixed(1)}" y2="${oy.toFixed(1)}" stroke="#FFFFFF" stroke-width="2" stroke-linecap="round"/>
        <circle cx="${nx.toFixed(1)}" cy="${ny.toFixed(1)}" r="9" fill="#FFFFFF" stroke="${H.color}" stroke-width="4"/>
      </svg>
      <div class="dial-center"><span class="k">Holding the watch</span><b>Rivers ${esc(H.name)}</b><span class="t">${localTime(H.tz)} in ${esc(H.name)}<br>until ${fmtIn(utcHour(cur.e), H.tz, {hour:"numeric"})} their time</span></div>
    </div>
    <p class="dial-next">Next: <b style="color:${N.color}">Rivers ${esc(N.name)}</b> takes the watch ${until(leftMs)}</p>
    ${sm ? "" : `<div class="dial-keys">${WATCH.map(w => `<span style="--c:${HOUSES[w.k].color}"><i></i>${esc(HOUSES[w.k].name)}</span>`).join("")}</div>`}
    <p class="dial-you">Dial shows your time · ${esc(viewerTZ.replace(/_/g, " "))}</p>`;
  });
};
W.watchtable = el => tick(() => {
  const {cur, h} = watchNow(), i0 = WATCH.indexOf(cur);
  const rows = WATCH.map((_, j) => WATCH[(i0 + j) % WATCH.length]);
  el.innerHTML = `<div class="tablewrap"><table class="wtable"><thead><tr><th>House</th><th>Their hours</th><th>Your time</th><th>Status</th></tr></thead><tbody>${rows.map((w, j) => {
    const H = HOUSES[w.k], st = j === 0 ? "Holding now" : j === 1 ? `Next · ${until(((w.s - h + 24) % 24) * 3600000)}` : until(((w.s - h + 24) % 24) * 3600000);
    return `<tr class="${j === 0 ? "now" : ""}"><td><a class="h" href="${P(w.k)}" data-go="${w.k}" style="--c:${H.color}"><i></i>Rivers ${esc(H.name)}</a></td><td class="mono">${blockIn(w, H.tz)} · ${esc(H.place)}</td><td class="mono">${blockYou(w)}</td><td class="st">${st}</td></tr>`;
  }).join("")}</tbody></table></div>`;
});
W.joinwatch = form => {
  const opts = ORDER.map(k => `<option value="${k}">Rivers ${esc(HOUSES[k].name)}</option>`).join("");
  form.innerHTML = `<div class="two"><div class="field"><label for="jw-name">Your name</label><input id="jw-name" name="name" autocomplete="name" maxlength="120" required></div><div class="field"><label for="jw-email">Email</label><input id="jw-email" name="email" type="email" autocomplete="email" maxlength="200" required></div></div>
    <div class="two"><div class="field"><label for="jw-house">Your house</label><select id="jw-house" name="house">${opts}</select></div><div class="field"><label for="jw-hour">Your hour</label><select id="jw-hour" name="hour"></select></div></div>
    <div class="hp" aria-hidden="true"><label for="jw-website">Leave this empty</label><input id="jw-website" name="website" tabindex="-1" autocomplete="off"></div>
    <button class="btn btn-river" type="submit">Take this hour ${icon("right")}</button>
    <p class="form-note" data-note role="status" aria-live="polite"></p><div data-result hidden></div>`;
  const fill = () => {
    const k = form.elements.namedItem("house").value, w = WATCH.find(x => x.k === k), H = HOUSES[k];
    let s = w.s, out = "";
    for (let j = 0; j < 4; j++){ const hh = (s + j) % 24; out += `<option value="${hh}">${fmtIn(utcHour(hh), H.tz, {hour:"numeric"})} ${esc(H.name)} time · ${utcHour(hh).toLocaleTimeString([], {hour:"numeric"})} yours</option>`; }
    form.elements.namedItem("hour").innerHTML = out;
  };
  form.elements.namedItem("house").addEventListener("change", fill); fill();
  // Taking an hour is a connect card to the church, like Plan a visit.
  const st = {sending: false, pending: "", id: ""};
  form.addEventListener("submit", async e => {
    e.preventDefault();
    if (st.sending) return;
    if (form.elements.namedItem("website").value) return;  // the hidden field only bots fill in
    const nameEl = form.elements.namedItem("name"), emailEl = form.elements.namedItem("email");
    const name = nameEl.value.trim(), email = emailEl.value.trim();
    if (!name) return nameEl.focus();
    if (!validEmail(email)) return emailEl.focus();
    const k = form.elements.namedItem("house").value, sel = form.elements.namedItem("hour");
    const hour = `Rivers ${HOUSES[k].name} · ${sel.options[sel.selectedIndex].text}`;
    const note = $("[data-note]", form), button = $("[type=submit]", form), out = $("[data-result]", form);
    const payload = {name, email, form: "connect_card",
      fields: {first_name: name.split(/\s+/)[0], interests: ["Prayer watch"], notes: `Took an hour on the wall: ${hour}.`},
      message: ["Prayer watch: took an hour on the wall", `House and hour: ${hour}`].join("\n")};
    const fp = JSON.stringify(payload);
    if (fp !== st.pending){ st.pending = fp; st.id = newSubmissionId(); }
    payload.submission_id = st.id;
    st.sending = true; button.disabled = true; note.className = "form-note"; note.textContent = "Sending…";
    const res = await sendChurchForm(payload);
    st.sending = false; button.disabled = false;
    if (!res.ok){ note.className = "form-note err"; note.textContent = res.say; return; }
    note.textContent = ""; st.pending = ""; st.id = "";
    out.hidden = false;
    out.innerHTML = `<div class="result"><span class="ok">${icon("check")}</span><h3>You're on the wall, ${esc(name.split(/\s+/)[0])}.</h3><p>${esc(hour)}. The church has your name and your hour.</p></div>`;
    nameEl.value = ""; emailEl.value = "";
  });
};
W.map = el => watch(el, makeMap(el, {here: el.dataset.here || null, rich: !!el.dataset.rich}));
W.sunday = el => tick(() => {
  const list = ORDER.map(k => ({k, n: houseNext(k)})).filter(x => x.n).sort((a, b) => a.n.instant - b.n.instant);
  el.innerHTML = list.map(({k, n}) => {
    const H = HOUSES[k];
    return `<a class="srow${n.live ? " live" : ""}" href="${P(k)}" data-go="${k}" style="--c:${H.color}"><span class="dot"></span><b>Rivers ${esc(H.name)}</b><span class="when">${esc(n.s.label)} · ${fmtIn(n.instant, H.tz, {weekday:"short", hour:"numeric", minute:"2-digit"})} there · ${youTime(n.instant)} yours</span><span class="pill${n.live ? " live" : ""}">${n.live ? "Live now" : until(n.instant - Date.now())}</span></a>`;
  }).join("");
  if (!el.nextElementSibling || !el.nextElementSibling.classList.contains("sunday-note")) el.insertAdjacentHTML("afterend", `<p class="sunday-note">Muskegon times are real. Other houses show example times until they share theirs.</p>`);
});
W.legend = el => { el.innerHTML = ORDER.map(k => `<a href="${P(k)}" data-go="${k}" style="--c:${HOUSES[k].color}"><i></i>Rivers ${esc(HOUSES[k].name)} <small>${esc(HOUSES[k].colorName)}</small></a>`).join(""); };
W.tiles = el => { el.innerHTML = ORDER.slice(1).map(k => { const h = HOUSES[k]; return `<a class="htile" href="${P(k)}" data-go="${k}" style="${hvars(k)}"><span class="ph"><img src="${h.img}" alt=""></span><span class="tb"><b>${esc(h.name)}</b><span>${esc(h.country)} · <span data-clock="${h.tz}">${localTime(h.tz)}</span></span></span></a>`; }).join(""); };
W.hcards = el => { el.innerHTML = ORDER.map(k => { const h = HOUSES[k], home = k === "muskegon"; return `<a class="hcard${home ? " home" : ""}" href="${P(k)}" data-go="${k}" style="${hvars(k)}"><span class="ph"><img src="${h.img}" alt="">${wordmark(h.name)}</span><span class="tb"><span class="hmeta"><span>${esc(h.place)}</span><span class="t"><span data-clock="${h.tz}">${localTime(h.tz)}</span> local</span></span><p>${esc(h.line)}</p><span class="go">Visit Rivers ${esc(h.name)} ${icon("right","width:16px;height:16px")}</span></span></a>`; }).join(""); };

/* stories */
const storyCard = s => { const H = HOUSES[s.house]; return `<a class="scard" href="${P(route)}" data-story="${s.id}" style="${hvars(s.house)}"><span class="ph"><img src="${s.img}" alt=""></span><span class="sb"><span class="hpill">Rivers ${esc(H.name)}</span><h3>${esc(s.title)}</h3><p>${esc(s.text)}</p>${s.date ? `<span class="sdate">${esc(s.date)}</span>` : ""}<span class="more">Read story ${icon("right","width:15px;height:15px")}</span></span></a>`; };
W.stories = el => {
  const f = el.dataset.filter, lim = +el.dataset.limit || 99, chips = el.dataset.chips;
  const pick = key => STORIES.filter(s => key === "all" ? true : key === "missions" ? s.house !== "muskegon" : s.house === key).slice(0, lim);
  const draw = key => { $(".story-grid", el).innerHTML = pick(key).map(storyCard).join(""); };
  el.innerHTML = (chips ? `<div class="filters" role="group" aria-label="Filter by house"><button class="fchip" type="button" data-f="all" aria-pressed="true">All houses</button>${ORDER.map(k => `<button class="fchip" type="button" data-f="${k}" aria-pressed="false" style="--c:${HOUSES[k].color}"><i></i>${esc(HOUSES[k].name)}</button>`).join("")}</div>` : "") + `<div class="story-grid"></div>`;
  draw(f);
  if (chips) el.addEventListener("click", e => { const b = e.target.closest(".fchip"); if (!b) return; $$(".fchip", el).forEach(x => x.setAttribute("aria-pressed", String(x === b))); draw(b.dataset.f); });
};
let readerReturn = null;
function openStory(id){
  const s = STORIES.find(x => x.id === id); if (!s) return;
  const H = HOUSES[s.house], rd = $("#reader");
  readerReturn = document.activeElement;
  $("#readerImg").src = s.img; $("#readerImg").alt = s.title;
  const hp = $("#readerHouse"); hp.textContent = `Rivers ${H.name}`; hp.style.cssText = hvars(s.house);
  $("#readerTitle").textContent = s.title;
  $("#readerDate").textContent = s.date || ""; $("#readerDate").hidden = !s.date;
  $("#readerText").textContent = s.text;
  const go = $("#readerGo"); go.href = "#" + s.house; go.dataset.go = s.house; go.innerHTML = `Visit Rivers ${esc(H.name)} ${icon("right")}`; go.style.background = H.ink;
  rd.hidden = false; document.body.classList.add("locked");
  $("[data-close-reader]", rd).focus();
}
function closeStory(){ const rd = $("#reader"); if (rd.hidden) return; rd.hidden = true; document.body.classList.remove("locked"); if (readerReturn && readerReturn.focus) readerReturn.focus(); }
$("#reader").addEventListener("click", e => { if (e.target.id === "reader" || e.target.closest("[data-close-reader]")) closeStory(); else if (e.target.closest("#readerGo")) closeStory(); });

/* giving */
W.give = form => {
  const INFO = {
    tithe:{ic:"heart", d:"Sustains the house on Laketon Avenue: worship, teaching, youth and fellowship."},
    missions:{ic:"globe", d:"Sends teams and support to the Rivers houses in Kenya and Pakistan."},
    wells:{ic:"drop", d:"Digs wells and provides water pumps for desert families in Tharparkar.", goal:64},
    outreach:{ic:"users", d:"Free food, street services and prayer for our Muskegon neighbors."},
    need:{ic:"heart", d:"Goes where it is needed most across every Rivers house."},
    teams:{ic:"globe", d:"Sends and trains mission teams across the network."}
  };
  const FREQ = [["once","One time",""],["weekly","Weekly","every week"],["biweekly","Every 2 weeks","every two weeks"],["monthly","Monthly","every month"]];
  const funds = FUNDS[form.dataset.funds], uid = form.dataset.funds + (form.dataset.pick || "");
  const house = form.dataset.funds === "global" ? "Rivers Global" : "Rivers Muskegon";
  const st = {fund: funds[Math.max(0, funds.findIndex(f => f[0] === form.dataset.pick))][0], amt: 50, freq: "once", fee: false, memo: ""};
  form.classList.add("gv");
  const money = n => "$" + (Math.round(n * 100) / 100).toLocaleString("en-US", {minimumFractionDigits: n % 1 ? 2 : 0, maximumFractionDigits: 2});
  const total = () => st.amt > 0 ? st.amt * (st.fee ? 1.03 : 1) : 0;
  const nextSunday = () => { const n = wallNow("America/Detroit"); const d = new Date(Date.UTC(n.getUTCFullYear(), n.getUTCMonth(), n.getUTCDate() + ((7 - n.getUTCDay()) % 7 || 7))); return fmtDay.format(d); };
  const fname = k => funds.find(f => f[0] === k)[1];
  function draw(){
    form.innerHTML = `
      <div class="rg-head"><b>Give to ${house}</b><span>${icon("lock", "width:13px;height:13px")}Secure checkout</span></div>
      <fieldset><legend>Where should it go?</legend>
        <div class="rg-funds">${funds.map(([k, n]) => `<button type="button" class="rg-fund" data-fund="${k}" aria-pressed="${st.fund === k}"><span class="gf-ic">${icon(INFO[k].ic)}</span><span class="gf-n">${esc(n)}</span><span class="gf-ck">${icon("check")}</span></button>`).join("")}</div>
        <p class="rg-fdesc" aria-live="polite"></p>
      </fieldset>
      <fieldset><legend>Amount</legend>
        <label class="gvw-amt" for="rg-amt-${uid}"><span>$</span><input id="rg-amt-${uid}" inputmode="decimal" autocomplete="off" value="${st.amt || ""}" aria-label="Gift amount in dollars"></label>
        <div class="rg-chips">${[25,50,100,250,500].map(a => `<button type="button" class="rg-chip" data-amt="${a}" aria-pressed="${st.amt === a}">$${a}</button>`).join("")}</div>
      </fieldset>
      <fieldset><legend>How often</legend>
        <div class="rg-seg" role="group">${FREQ.map(([k, n]) => `<button type="button" data-freq="${k}" aria-pressed="${st.freq === k}">${n}</button>`).join("")}</div>
        <p class="rg-start"${st.freq === "once" ? " hidden" : ""}>${icon("calendar", "width:14px;height:14px")}Starts ${nextSunday()}. Change or stop it anytime.</p>
      </fieldset>
      <label class="rg-fee"><input type="checkbox" id="rg-fee-${uid}"${st.fee ? " checked" : ""}><span class="rg-sw"></span><span>Add 3% so ${form.dataset.funds === "global" ? "the mission" : "the church"} receives the full gift</span></label>
      <div class="field rg-memo"><label for="rg-memo-${uid}">Dedicate this gift <span>(optional)</span></label><input id="rg-memo-${uid}" placeholder="In honor of..." value="${esc(st.memo)}"></div>
      <div class="rg-sum"><span class="rg-sum-l"></span></div>
      <button class="btn btn-ember rg-go" type="submit"></button>
      `;
    sync();
  }
  function sync(){
    const t = total(), fq = FREQ.find(f => f[0] === st.freq);
    $(".rg-fdesc", form).innerHTML = `${esc(INFO[st.fund].d)}${INFO[st.fund].goal ? `<span class="rg-goal"><i style="width:${INFO[st.fund].goal}%"></i></span><small>Next well ${INFO[st.fund].goal}% funded <em>Example</em></small>` : ""}`;
    $(".rg-sum-l", form).innerHTML = t > 0 ? `<b>${money(t)}</b> ${fq[2] || "one time"} to <b>${esc(fname(st.fund))}</b>${st.memo ? ` · <i>${esc(st.memo)}</i>` : ""}` : "Enter an amount to continue";
    const go = $(".rg-go", form); go.disabled = !(t > 0);
    go.innerHTML = t > 0 ? `Give ${money(t)}${st.freq === "once" ? "" : " " + fq[1].toLowerCase()} ${icon("right")}` : "Give";
    $$(".rg-chip", form).forEach(c => c.setAttribute("aria-pressed", String(+c.dataset.amt === st.amt)));
  }
  form.addEventListener("click", e => {
    const f = e.target.closest("[data-fund]"), c = e.target.closest("[data-amt]"), q = e.target.closest("[data-freq]");
    if (f){ st.fund = f.dataset.fund; $$(".rg-fund", form).forEach(x => x.setAttribute("aria-pressed", String(x === f))); sync(); }
    if (c){ st.amt = +c.dataset.amt; $(".gvw-amt input", form).value = st.amt; sync(); }
    if (q){ st.freq = q.dataset.freq; $$("[data-freq]", form).forEach(x => x.setAttribute("aria-pressed", String(x === q))); $(".rg-start", form).hidden = st.freq === "once"; sync(); }
    if (e.target.closest("[data-change]")) draw();
  });
  form.addEventListener("input", e => {
    if (e.target.matches(".gvw-amt input")){ const v = e.target.value.replace(/[^0-9.]/g, ""); if (v !== e.target.value) e.target.value = v; st.amt = parseFloat(v) || 0; sync(); }
    if (e.target.id === `rg-memo-${uid}`){ st.memo = e.target.value.slice(0, 80); sync(); }
  });
  form.addEventListener("change", e => { if (e.target.id === `rg-fee-${uid}`){ st.fee = e.target.checked; sync(); } });
  form.addEventListener("submit", e => {
    e.preventDefault();
    const t = total(); if (!(t > 0)){ $(".gvw-amt input", form).focus(); return; }
    const fq = FREQ.find(f => f[0] === st.freq);
    form.innerHTML = `<div class="rg-done">
      <span class="rg-ok">${icon("check")}</span>
      <p class="eyebrow">Almost there</p>
      <h3>${money(t)} ${fq[2] || "one time"}<br><span>to ${esc(fname(st.fund))}</span></h3>
      ${st.memo ? `<p class="rg-ded">Dedicated: ${esc(st.memo)}</p>` : ""}
      <ol class="rg-next"><li>You finish on the church's secure giving page with a card, bank account or Apple Pay.</li><li>A receipt is emailed to you right away${st.freq === "once" ? "" : `, and your gift repeats ${fq[2]} starting ${nextSunday()}`}.</li><li>Your gift goes to ${esc(fname(st.fund))}.</li></ol>
      
      <button type="button" class="btn btn-line btn-sm" data-change>Change my gift</button>
      <p class="rg-verse">“God loveth a cheerful giver.” <span>2 Corinthians 9:7</span></p>
    </div>`;
  });
  form.selectFund = key => { if (funds.some(f => f[0] === key)){ st.fund = key; draw(); } };
  draw();
};

W.values = el => {
  el.innerHTML = `<p class="eyebrow">Five core values</p><div class="vtabs" role="tablist" aria-label="Core values">${VALUES.map(([n], i) => `<button class="vtab" type="button" role="tab" id="vt-${i}" aria-controls="vpanel" aria-selected="${i === 0}">${n}</button>`).join("")}</div><div class="vpanel" role="tabpanel" id="vpanel" aria-live="polite"></div>`;
  const tabs = $$(".vtab", el), panel = $(".vpanel", el);
  const set = i => { tabs.forEach((b, j) => b.setAttribute("aria-selected", String(i === j))); panel.setAttribute("aria-labelledby", "vt-" + i); panel.innerHTML = `<h3>${VALUES[i][0]}</h3><p>${esc(VALUES[i][1])}</p>`; };
  el.addEventListener("click", e => { const b = e.target.closest(".vtab"); if (b) set(tabs.indexOf(b)); });
  el.addEventListener("keydown", e => { const i = tabs.indexOf(document.activeElement); if (i < 0) return; const j = e.key === "ArrowRight" ? (i + 1) % tabs.length : e.key === "ArrowLeft" ? (i - 1 + tabs.length) % tabs.length : -1; if (j >= 0){ e.preventDefault(); tabs[j].focus(); set(j); } });
  set(0);
};
W.beliefs = el => { el.innerHTML = BELIEFS.map(([t, r], i) => `<li><span class="n">${String(i + 1).padStart(2,"0")}</span><p>We believe ${/^God\b/.test(t) ? t : t.charAt(0).toLowerCase() + t.slice(1)}</p><span class="ref">${esc(r)}</span></li>`).join(""); };
W.band = el => { const drop = `<svg viewBox="0 0 24 24"><path d="M12 22a7 7 0 0 0 7-7c0-2-1-3.9-3-5.5s-3.5-4-4-6.5c-.5 2.5-2 4.9-4 6.5C6 11.1 5 13 5 15a7 7 0 0 0 7 7z"/></svg>`; const once = `<span>We are committed to ${drop}</span>` + COMMIT.map(c => `<span>${esc(c)} ${drop}</span>`).join(""); el.innerHTML = once + once; };
W.strip = el => { const s = LIFE.map(([f, c]) => `<figure><img src="https://kmj-intake-server-production.up.railway.app/public/site-assets/rivers-muskegon/${f}.webp" alt="${esc(c)} at Rivers Muskegon"><figcaption>${esc(c)}</figcaption></figure>`).join(""); el.innerHTML = s + s.replace(/alt="[^"]*"/g, 'alt="" aria-hidden="true"'); };

/* visit planner */
/* church forms: the ONE way this site sends a form, to the church's own door (as Love City's forms.js) */
const FORM_DOOR = (window.RIVERS_API || "") + "/sites/" + (window.RIVERS_BUSINESS || "") + "/contact-submit";
const FORM_SAY = {
  failed: "That didn’t send. Check your connection and try again. Everything you wrote is still here.",
  notDelivered: "We couldn’t deliver that just now. Everything you wrote is still here, so please try again in a few minutes.",
  busy: "Too many tries in a minute. Wait a moment and send again. Everything you wrote is still here.",
  tooLong: "That’s too long to send in one go. Please shorten it a little and send again."
};
const newSubmissionId = () => (window.crypto && typeof window.crypto.randomUUID === "function")
  ? window.crypto.randomUUID() : Date.now().toString(36) + "-" + Math.random().toString(36).slice(2);
// Only {ok: true} means the church has it. notification_sent:false still succeeds (it is saved).
async function sendChurchForm(payload){
  if ((payload.message || "").length > 5000) return {ok: false, say: FORM_SAY.tooLong};
  let r;
  try { r = await fetch(FORM_DOOR, {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(payload)}); }
  catch { return {ok: false, say: FORM_SAY.failed}; }
  let body = {};
  try { body = await r.json(); } catch {}
  if (r.ok && body && body.ok === true) return {ok: true};
  if (r.status === 400) return {ok: false, say: (body && body.error) || FORM_SAY.tooLong};
  if (r.status === 429) return {ok: false, say: FORM_SAY.busy};
  return {ok: false, say: r.ok ? FORM_SAY.notDelivered : FORM_SAY.failed};
}
const validEmail = s => /^\S+@\S+\.\S+$/.test(s);

/* plan a visit: a connect card */
W.planner = form => {
  const now = wallNow("America/Detroit"), opts = [];
  const worship = GATHER.filter(g => g.cat === "Worship");
  for (let d = 0; d < 35 && opts.length < 6; d++){
    const day = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate() + d));
    for (const g of worship){
      if (day.getUTCDay() !== g.dow) continue;
      const start = new Date(Date.UTC(day.getUTCFullYear(), day.getUTCMonth(), day.getUTCDate(), g.h, g.m));
      if (start > now) opts.push({g, start, end: new Date(start.getTime() + g.dur * 60000)});
    }
  }
  const st = {i: 0, adults: 1, kids: false, sending: false, pending: "", id: ""};
  form.innerHTML = `
    <fieldset><legend>Which service?</legend><div class="chips" data-g="svc">${opts.map((o, i) => `<button type="button" class="chip fund" data-i="${i}" aria-pressed="${i === 0}">${fmtDay.format(o.start)}<small>${o.g.name} · ${fmtHM(o.start)}</small></button>`).join("")}</div></fieldset>
    <div class="frow"><div class="field"><span class="flabel">How many adults?</span><div class="qty"><button type="button" data-q="-1" aria-label="One fewer">−</button><output id="pl-adults">1</output><button type="button" data-q="1" aria-label="One more">+</button></div></div>
      <div class="field"><span class="flabel">Bringing kids?</span><div class="chips" data-g="kids"><button type="button" class="chip" data-v="no" aria-pressed="true">No</button><button type="button" class="chip" data-v="yes" aria-pressed="false">Yes</button></div></div></div>
    <div class="field" data-ages hidden><label for="pl-ages">Kids' ages</label><input id="pl-ages" name="ages" maxlength="60" placeholder="4 and 9"></div>
    <div class="two"><div class="field"><label for="pl-name">Your name</label><input id="pl-name" name="name" autocomplete="name" maxlength="120" required></div><div class="field"><label for="pl-email">Email</label><input id="pl-email" name="email" type="email" autocomplete="email" maxlength="200" required></div></div>
    <div class="field"><label for="pl-phone">Phone <span class="opt-note">(optional)</span></label><input id="pl-phone" name="phone" type="tel" autocomplete="tel" maxlength="40"></div>
    <div class="hp" aria-hidden="true"><label for="pl-website">Leave this empty</label><input id="pl-website" name="website" tabindex="-1" autocomplete="off"></div>
    <button class="btn btn-river" type="submit">Let the church know ${icon("right")}</button>
    <p class="form-note" data-note role="status" aria-live="polite"></p>
    <div data-result hidden></div>`;
  const note = $("[data-note]", form), button = $("[type=submit]", form);
  form.addEventListener("click", e => {
    const c = e.target.closest(".chip"), q = e.target.closest("[data-q]");
    if (c){ $$(".chip", c.parentElement).forEach(b => b.setAttribute("aria-pressed", String(b === c))); if (c.dataset.i) st.i = +c.dataset.i; if (c.parentElement.dataset.g === "kids"){ st.kids = c.dataset.v === "yes"; $("[data-ages]", form).hidden = !st.kids; } }
    if (q){ st.adults = Math.min(12, Math.max(1, st.adults + +q.dataset.q)); $("#pl-adults", form).textContent = st.adults; }
  });
  form.addEventListener("submit", async e => {
    e.preventDefault();
    if (st.sending) return;
    if (form.elements.namedItem("website").value) return;  // the hidden field only bots fill in
    const nameEl = form.elements.namedItem("name"), emailEl = form.elements.namedItem("email");
    const name = nameEl.value.trim(), email = emailEl.value.trim(), phone = form.elements.namedItem("phone").value.trim();
    if (!name) return nameEl.focus();
    if (!validEmail(email)) return emailEl.focus();
    const o = opts[st.i], first = name.split(/\s+/)[0], ages = (form.elements.namedItem("ages").value || "").trim();
    const visit = `${fmtDay.format(o.start)} · ${o.g.name} · ${fmtHM(o.start)}`;
    const kids = st.kids ? "yes" + (ages ? ` (ages ${ages})` : "") : "no";
    const fields = {first_name: first, visits: visit, interests: ["Plan a visit"], notes: `Adults: ${st.adults}. Bringing kids: ${kids}.`};
    const payload = {name, email, phone, form: "connect_card", fields,
      message: ["Plan a visit", `Which service: ${visit}`, `Adults: ${st.adults}`, `Bringing kids: ${kids}`].join("\n")};
    const fp = JSON.stringify(payload);
    if (fp !== st.pending){ st.pending = fp; st.id = newSubmissionId(); }
    payload.submission_id = st.id;
    st.sending = true; button.disabled = true; note.className = "form-note"; note.textContent = "Sending…";
    const res = await sendChurchForm(payload);
    st.sending = false; button.disabled = false;
    if (!res.ok){ note.className = "form-note err"; note.textContent = res.say; return; }
    note.textContent = ""; st.pending = ""; st.id = "";
    const out = $("[data-result]", form); out.hidden = false;
    out.innerHTML = `<div class="result"><span class="ok">${icon("check")}</span><h3>Thank you, ${esc(first)}.</h3><p>The church knows you're coming to ${esc(o.g.name)} on ${fmtDay.format(o.start)} at ${fmtHM(o.start)}. We can't wait to meet you.</p><a class="btn btn-line btn-sm" href="${gcal(o.g.name + " at Rivers Muskegon", o.start, o.end, "America/Detroit", "Rivers of Living Water, 1550 E. Laketon Ave, Muskegon, MI 49442")}" target="_blank" rel="noopener">${icon("calendar","width:16px;height:16px")}Add to Google Calendar</a></div>`;
    form.reset(); st.adults = 1; st.kids = false; $("#pl-adults", form).textContent = "1"; $("[data-ages]", form).hidden = true;
    out.scrollIntoView({block: "nearest", behavior: REDUCED ? "auto" : "smooth"});
  });
};

/* prayer request, four steps: a private prayer request to the church */
W.prayer = form => {
  const blank = {step: 1, cat: null, text: "", name: "", vis: "team", notify: false, email: "", sending: false, pending: "", id: "", say: ""};
  const st = {...blank};
  const VIS = [["pastors","lock","Pastors only","Apostle Rod & Prophetess Selena"],["team","flame","Our prayer team","The intercessors, with your first name"]];
  const draw = () => {
    const bar = `<div class="steps-bar" aria-hidden="true">${[1,2,3,4].map(i => `<i class="${i <= st.step ? "on" : ""}"></i>`).join("")}</div>`;
    let body = "";
    if (st.step === 1) body = `<div class="pstep"><h3>What can we pray about?</h3><p class="sub">Step 1 of 4 · choose one</p><div class="chips">${PRAYER_CATS.map(c => `<button type="button" class="chip" data-cat="${esc(c)}" aria-pressed="${st.cat === c}">${esc(c)}</button>`).join("")}</div></div>`;
    if (st.step === 2) body = `<div class="pstep"><h3>Tell us more</h3><p class="sub">Step 2 of 4</p><div class="field"><label for="pr-text">Your request <span class="opt-note">(optional)</span></label><textarea id="pr-text" rows="5" maxlength="3800" placeholder="Share as much or as little as you like.">${esc(st.text)}</textarea></div><div class="field"><label for="pr-name">Your name</label><input id="pr-name" value="${esc(st.name)}" autocomplete="name" maxlength="120" required></div></div>`;
    if (st.step === 3) body = `<div class="pstep"><h3>Who should see it?</h3><p class="sub">Step 3 of 4</p><div class="opt">${VIS.map(([v, ic, t, s]) => `<button type="button" class="optcard" data-vis="${v}" aria-pressed="${st.vis === v}">${icon(ic)}<span><b>${t}</b><span>${s}</span></span></button>`).join("")}</div></div>`;
    if (st.step === 4) body = `<div class="pstep"><h3>How can we reach you?</h3><p class="sub">Step 4 of 4 · your email stays with the church</p><div class="field"><label for="pr-email">Email</label><input id="pr-email" type="email" value="${esc(st.email)}" autocomplete="email" maxlength="200" required></div><label class="check"><input type="checkbox" id="pr-notify"${st.notify ? " checked" : ""}> I'd like someone from the church to follow up with me</label><div class="hp" aria-hidden="true"><label for="pr-website">Leave this empty</label><input id="pr-website" name="website" tabindex="-1" autocomplete="off"></div></div>`;
    if (st.step === 5){
      const who = st.vis === "pastors" ? "our pastors" : "our prayer team";
      form.innerHTML = `<div class="result"><span class="ok">${icon("check")}</span><h3>Thank you.</h3><p>Your request is with ${who}, and we are praying with you.${st.notify ? " Someone from the church will follow up with you." : ""}</p><p class="ps141">“Let my prayer be set forth before thee as incense.” <span>Psalm 141:2</span></p><button type="button" class="btn btn-line btn-sm" data-restart>Send another request</button></div>`;
      return;
    }
    const nav = `<div class="pnav">${st.step > 1 ? `<button type="button" class="btn btn-line btn-sm" data-back>Back</button>` : "<span></span>"}${st.step < 4 ? `<button type="button" class="btn btn-river btn-sm" data-next${st.step === 1 && !st.cat ? " disabled" : ""}>Next ${icon("right","width:16px;height:16px")}</button>` : `<button type="submit" class="btn btn-river btn-sm"${st.sending ? " disabled" : ""}>Send my request ${icon("right","width:16px;height:16px")}</button>`}</div>`;
    const sayLine = st.say ? `<p class="form-note err" role="status" aria-live="polite">${esc(st.say)}</p>` : "";
    form.innerHTML = bar + body + nav + sayLine;
  };
  const save = () => { const t = $("#pr-text", form), n = $("#pr-name", form), m = $("#pr-email", form), c = $("#pr-notify", form); if (t) st.text = t.value; if (n) st.name = n.value; if (m) st.email = m.value; if (c) st.notify = c.checked; };
  form.addEventListener("click", e => {
    const t = e.target;
    const cat = t.closest("[data-cat]"), vis = t.closest("[data-vis]");
    if (cat){ st.cat = cat.dataset.cat; draw(); $("[data-next]", form)?.focus(); }
    else if (vis){ st.vis = vis.dataset.vis; $$("[data-vis]", form).forEach(b => b.setAttribute("aria-pressed", String(b === vis))); }
    else if (t.closest("[data-next]")){ save(); if (st.step === 2 && !st.name.trim()){ $("#pr-name", form).focus(); return; } st.say = ""; st.step++; draw(); }
    else if (t.closest("[data-back]")){ save(); st.say = ""; st.step--; draw(); }
    else if (t.closest("[data-restart]")){ Object.assign(st, blank); draw(); }
  });
  form.addEventListener("submit", async e => {
    e.preventDefault(); save();
    if (st.step < 4){ if (st.step === 1 && !st.cat) return; if (st.step === 2 && !st.name.trim()) return $("#pr-name", form).focus(); st.step++; draw(); return; }
    if (st.sending) return;
    const hp = $("#pr-website", form); if (hp && hp.value) return;  // the hidden field only bots fill in
    if (!validEmail(st.email.trim())) return $("#pr-email", form).focus();
    const name = st.name.trim(), share = st.vis === "pastors" ? "Pastors only" : "Prayer team";
    const fields = {first_name: name.split(/\s+/)[0], request: st.text.trim() ? `${st.cat}: ${st.text.trim()}` : st.cat, share, follow_up: !!st.notify};
    const payload = {name, email: st.email.trim(), form: "prayer_request", fields,
      message: ["Prayer request", `About: ${st.cat}`, st.text.trim() ? `Request: ${st.text.trim()}` : "", `Who may see it: ${share}`, `Follow-up: ${st.notify ? "yes" : "no"}`].filter(Boolean).join("\n")};
    const fp = JSON.stringify(payload);
    if (fp !== st.pending){ st.pending = fp; st.id = newSubmissionId(); }
    payload.submission_id = st.id;
    st.sending = true; st.say = ""; draw();
    const res = await sendChurchForm(payload);
    st.sending = false;
    if (!res.ok){ st.say = res.say; draw(); return; }
    st.step = 5; draw();
  });
  draw();
};
/* v7: the prayer wall, with filters and "Stand in the gap" (one request, one verse, one prayer) */
const CAT_VERSE = {
  "Healing": ["“Heal me, O LORD, and I shall be healed; save me, and I shall be saved: for thou art my praise.”", "Jeremiah 17:14"],
  "Salvation for someone": ["“Believe on the Lord Jesus Christ, and thou shalt be saved, and thy house.”", "Acts 16:31"],
  "Provision": ["“But my God shall supply all your need according to his riches in glory by Christ Jesus.”", "Philippians 4:19"],
  "Family": ["“…as for me and my house, we will serve the LORD.”", "Joshua 24:15"],
  "Thanksgiving": ["“O give thanks unto the LORD, for he is good: for his mercy endureth for ever.”", "Psalm 107:1"],
  "Direction": ["“In all thy ways acknowledge him, and he shall direct thy paths.”", "Proverbs 3:6"],
  "Deliverance": ["“The righteous cry, and the LORD heareth, and delivereth them out of all their troubles.”", "Psalm 34:17"],
  "Something else": ["“Be careful for nothing; but in every thing by prayer and supplication with thanksgiving let your requests be made known unto God.”", "Philippians 4:6"]
};
W.wall = el => {
  let mine = []; try { mine = JSON.parse(store.get("rivers-prayed") || "[]"); } catch {}
  let filter = "All", gi = -1;
  const cats = ["All", ...new Set(WALL.map(w => w.cat))];
  const count = i => WALL[i].n + (mine.includes(i) ? 1 : 0);
  const save = () => store.set("rivers-prayed", JSON.stringify(mine));
  const card = (w, i) => {
    const p = mine.includes(i), v = CAT_VERSE[w.cat];
    return `<article class="wcard w2c${p ? " lit" : ""}" data-i="${i}"><span class="cat">${esc(w.cat)}</span><p class="wq">“${esc(w.text)}”</p>${v ? `<p class="wv">Pray it with ${esc(v[1])}</p>` : ""}<div class="wfoot"><span data-count>${count(i)} prayed</span><button type="button" class="prayed" data-i="${i}" aria-pressed="${p}">${icon(p ? "check" : "flame")}${p ? "You prayed" : "I prayed"}</button></div></article>`;
  };
  el.classList.add("w2");
  el.innerHTML = `<div class="wtools"><div class="wchips" role="group" aria-label="Show requests about">${cats.map(c => `<button type="button" class="wchip" data-f="${esc(c)}" aria-pressed="${c === "All"}">${esc(c)}</button>`).join("")}</div><button type="button" class="btn btn-river wgap-open">${icon("flame")}Pray for someone now</button></div><div class="wgrid">${WALL.map(card).join("")}</div>`;
  const ov = document.createElement("div");
  ov.className = "wgap"; ov.hidden = true; ov.setAttribute("role", "dialog"); ov.setAttribute("aria-modal", "true"); ov.setAttribute("aria-label", "Stand in the gap");
  el.appendChild(ov);
  const applyFilter = () => $$(".wcard", el).forEach(c => { c.hidden = filter !== "All" && WALL[+c.dataset.i].cat !== filter; });
  const setPrayed = (i, on) => {
    mine = on ? [...new Set([...mine, i])] : mine.filter(x => x !== i); save();
    const c = $(`.wcard[data-i="${i}"]`, el); if (c) c.outerHTML = card(WALL[i], i);
    applyFilter();
    const n = $(`.wcard[data-i="${i}"]`, el); if (n && on) n.classList.add("just");
  };
  const pick = () => {
    const pool = WALL.map((_, i) => i).filter(i => filter === "All" || WALL[i].cat === filter);
    const fresh = pool.filter(i => i !== gi && !mine.includes(i)), others = pool.filter(i => i !== gi);
    const src = fresh.length ? fresh : others.length ? others : pool;
    return src[Math.floor(Math.random() * src.length)];
  };
  const show = () => {
    const w = WALL[gi], v = CAT_VERSE[w.cat] || ["", ""];
    ov.innerHTML = `<div class="wgap-in"><button type="button" class="wgap-x" aria-label="Close">${icon("x")}</button><p class="wgap-k"><span class="live-dot"></span>Stand in the gap · ${esc(w.cat)}</p><p class="wgap-q">“${esc(w.text)}”</p><blockquote class="wgap-v">${esc(v[0])}<cite>${esc(v[1])}</cite></blockquote><p class="wgap-p">Pray for this person now, in your own words or with this verse. Take your time. ${count(gi)} people have prayed so far.</p><div class="wgap-nav"><button type="button" class="btn btn-ember wgap-amen">${icon("check")}Amen, I prayed</button><button type="button" class="btn btn-ghost wgap-next">Another request</button></div></div>`;
    $(".wgap-amen", ov).focus({preventScroll: true});
  };
  const open = () => { gi = pick(); ov.hidden = false; document.documentElement.classList.add("wgap-on"); show(); };
  const close = () => { ov.hidden = true; document.documentElement.classList.remove("wgap-on"); const b = $(".wgap-open", el); if (b) b.focus({preventScroll: true}); };
  el.addEventListener("click", e => {
    if (e.target.closest(".wgap-open")) return open();
    if (e.target.closest(".wgap-x") || e.target.closest(".wgap-back") || e.target === ov) return close();
    if (e.target.closest(".wgap-amen")){
      if (!mine.includes(gi)) setPrayed(gi, true);
      $(".wgap-in", ov).innerHTML = `<button type="button" class="wgap-x" aria-label="Close">${icon("x")}</button><p class="wgap-k">Thank you</p><p class="wgap-amen-t">Amen.</p><p class="wgap-p">You stood in the gap. ${count(gi)} people have prayed for this request.</p><div class="wgap-nav"><button type="button" class="btn btn-ember wgap-next">Pray for another</button><button type="button" class="btn btn-ghost wgap-back">Back to the wall</button></div>`;
      $(".wgap-next", ov).focus({preventScroll: true});
      return;
    }
    if (e.target.closest(".wgap-next")){ gi = pick(); return show(); }
    const chip = e.target.closest(".wchip");
    if (chip){ filter = chip.dataset.f; $$(".wchip", el).forEach(c => c.setAttribute("aria-pressed", String(c === chip))); applyFilter(); return; }
    const b = e.target.closest(".prayed");
    if (b) setPrayed(+b.dataset.i, b.getAttribute("aria-pressed") !== "true");
  });
  ov.addEventListener("keydown", e => { if (e.key === "Escape") close(); });
};

W.strategies = el => { el.innerHTML = STRATEGIES.map((s, i) => `<details class="strat"${i === 0 ? " open" : ""}><summary>${esc(s.t)}${icon("down")}</summary><p>${esc(s.x)}</p></details>`).join("") ; el.insertAdjacentHTML("afterend", `<p class="strat-more">Also taught in our prayer meetings: ${STRATEGY_TITLES.map(esc).join(" · ")}.</p>`); };

/* events agenda, six weeks from the real schedule */
W.agenda = el => {
  const now = wallNow("America/Detroit"), items = [];
  for (let d = 0; d < 42; d++){
    const day = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate() + d));
    for (const g of GATHER){
      if (day.getUTCDay() !== g.dow) continue;
      if (g.nth && !g.nth.includes(Math.ceil(day.getUTCDate() / 7))) continue;
      const start = new Date(Date.UTC(day.getUTCFullYear(), day.getUTCMonth(), day.getUTCDate(), g.h, g.m)), end = new Date(start.getTime() + g.dur * 60000);
      if (end > now) items.push({g, start, end});
    }
  }
  const weekStart = d => new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate() - d.getUTCDay()));
  const thisW = weekStart(now).getTime();
  const wk = d => { const w = weekStart(d).getTime(); return w === thisW ? "This week" : w === thisW + 7 * 864e5 ? "Next week" : "Week of " + new Intl.DateTimeFormat("en-US",{timeZone:"UTC",month:"short",day:"numeric"}).format(new Date(w)); };
  const cats = ["All", ...new Set(GATHER.map(g => g.cat))];
  const draw = f => {
    const list = items.filter(x => f === "All" || x.g.cat === f), groups = [];
    list.forEach(x => { const label = wk(x.start); let g = groups.find(y => y.label === label); if (!g) groups.push(g = {label, rows: []}); g.rows.push(x); });
    $(".agenda", el).innerHTML = groups.map(g => `<div class="agenda-week"><h3>${g.label}</h3>${g.rows.map(x => `<div class="arow${x.start - now < 7 * 864e5 ? " soon" : ""}"><div class="datebox"><b>${x.start.getUTCDate()}</b><span>${new Intl.DateTimeFormat("en-US",{timeZone:"UTC",month:"short"}).format(x.start)}</span></div><div><h4>${esc(x.g.name)}</h4><div class="meta"><span>${new Intl.DateTimeFormat("en-US",{timeZone:"UTC",weekday:"long"}).format(x.start)} · ${fmtHM(x.start)} – ${fmtHM(x.end)}</span><span>${esc(x.g.where)}</span><span class="catpill ${x.g.cat}">${x.g.cat}</span></div></div><a class="addcal" href="${gcal(x.g.name + " · Rivers Muskegon", x.start, x.end, "America/Detroit")}" target="_blank" rel="noopener">${icon("calendar")}Add to calendar</a></div>`).join("")}</div>`).join("");
  };
  el.innerHTML = `<div class="filters" role="group" aria-label="Filter events">${cats.map((c, i) => `<button class="fchip" type="button" data-f="${c}" aria-pressed="${i === 0}">${c}</button>`).join("")}</div><div class="agenda"></div>`;
  el.addEventListener("click", e => { const b = e.target.closest(".fchip"); if (!b) return; $$(".fchip", el).forEach(x => x.setAttribute("aria-pressed", String(x === b))); draw(b.dataset.f); });
  draw("All");
};

/* wells tracker */
W.wellprogress = el => {
  el.innerHTML = `<div class="progress"><div class="row2"><b>Next well</b><span><span class="ex" style="margin:0">Example</span></span></div><div class="pbar"><i></i></div><div class="row2"><span>64% funded</span><span>Goal set by the Tharparkar team</span></div></div>`;
  requestAnimationFrame(() => requestAnimationFrame(() => { $(".pbar i", el).style.width = "64%"; }));
};
W.wells = el => {
  el.innerHTML = `<div class="tmap"><canvas></canvas><span class="tag">Tharparkar desert · Sindh</span><span class="compass">N ↑</span>${WELLS.map((w, i) => `<button class="pin" type="button" style="left:${w.x * 100}%;top:${w.y * 100}%" data-pin="${i}" aria-pressed="${i === 0}" aria-label="Site ${i + 1}: ${esc(w.title)}">${i + 1}</button>`).join("")}</div><div class="tpanel" aria-live="polite"></div>`;
  const panel = $(".tpanel", el);
  let cur = 0;
  const show = i => {
    cur = (i + WELLS.length) % WELLS.length; const w = WELLS[cur];
    $$(".pin", el).forEach((p, j) => p.setAttribute("aria-pressed", String(j === cur)));
    panel.innerHTML = `<div class="photo"><img src="${w.img}" alt="${esc(w.title)}"></div><div><div class="tb"><span class="k">Site ${cur + 1} of ${WELLS.length}</span><b>${esc(w.title)}</b><p>${esc(w.text)}</p></div><div class="tnav"><button type="button" data-step="-1">${icon("right","width:15px;height:15px;transform:scaleX(-1)")}Previous</button><button type="button" data-step="1">Next${icon("right","width:15px;height:15px")}</button></div></div>`;
  };
  el.addEventListener("click", e => { const p = e.target.closest("[data-pin]"), s = e.target.closest("[data-step]"); if (p) show(+p.dataset.pin); if (s) show(cur + +s.dataset.step); });
  show(0);
  const cv = $("canvas", el);
  const draw = () => {
    const r = cv.getBoundingClientRect(); if (!r.width) return;
    const dpr = Math.min(devicePixelRatio || 1, 2), c = cv.getContext("2d");
    cv.width = r.width * dpr; cv.height = r.height * dpr; c.scale(dpr, dpr);
    const W_ = r.width, H_ = r.height;
    const g = c.createRadialGradient(W_ * .5, H_ * .5, 10, W_ * .5, H_ * .5, W_ * .7);
    g.addColorStop(0, "#1A2A44"); g.addColorStop(1, "#0A1830"); c.fillStyle = g; c.fillRect(0, 0, W_, H_);
    for (let i = 0; i < 38; i++){
      const y0 = (i / 38) * H_ * 1.1 - H_ * .05;
      c.strokeStyle = `rgba(224,123,79,${i % 5 === 0 ? .32 : .13})`; c.lineWidth = i % 5 === 0 ? 1.2 : .8;
      c.beginPath();
      for (let x = -10; x <= W_ + 10; x += 8){ const y = y0 + Math.sin(x * .006 + i * .7) * 16 + Math.sin(x * .017 + i * 1.3) * 6; x < 0 ? c.moveTo(x, y) : c.lineTo(x, y); }
      c.stroke();
    }
    c.setLineDash([4, 6]); c.strokeStyle = "rgba(242,162,126,.55)"; c.lineWidth = 1.4; c.beginPath();
    WELLS.forEach((w, i) => i ? c.lineTo(w.x * W_, w.y * H_) : c.moveTo(w.x * W_, w.y * H_)); c.stroke(); c.setLineDash([]);
  };
  draw();
  watch(el, {start(){}, stop(){}, resize: draw});
};

/* ======================= map (house-colored streams) ======================= */
const landDots = (() => { const raw = atob(LAND.bits), out = []; for (let r = 0; r < LAND.rows; r++) for (let c = 0; c < LAND.cols; c++){ const k = r * LAND.cols + c; if (raw.charCodeAt(k >> 3) & (1 << (k & 7))) out.push([-180 + (c + .5) * LAND.step, LAND.latTop - (r + .5) * LAND.step]); } return out; })();
const LABEL_OFF = {muskegon:[10,16,"r"], nairobi:[16,-20,"r"], maparasha:[16,2,"r"], malitisa:[16,24,"r"], lahore:[14,-12,"r"], tharparkar:[14,14,"r"]};
const rgb = hex => [1,3,5].map(i => parseInt(hex.slice(i, i + 2), 16)).join(",");
function makeMap(box, opts){
  const cv = $("canvas", box), ctx = cv.getContext("2d"), labels = $(".mlabels", box);
  let W_ = 0, H_ = 0, dpr = 1, s = 1, base = null, raf = 0, running = false;
  const t0 = performance.now(), flips = {}; let center = [-6, 20], need = [216, 64], born = null;
  const proj = (lon, lat) => [W_ / 2 + (lon - center[0]) * s, H_ / 2 - (lat - center[1]) * s];
  function resize(){
    const r = box.getBoundingClientRect(); if (!r.width || !r.height) return false;
    W_ = r.width; H_ = r.height; dpr = Math.min(devicePixelRatio || 1, 2);
    cv.width = Math.round(W_ * dpr); cv.height = Math.round(H_ * dpr);
    if (opts.rich && W_ < 600){ center = [-4, 14]; need = [186, 74]; } else if (opts.rich){ center = [-20, 16]; need = [216, 64]; } else { center = [-6, 20]; need = [216, 64]; }
    s = Math.min(W_ / need[0], H_ / need[1]);
    base = document.createElement("canvas"); base.width = cv.width; base.height = cv.height;
    const b = base.getContext("2d"); b.scale(dpr, dpr); b.fillStyle = "rgba(169,211,250,.28)";
    const rad = Math.max(.55, Math.min(1.7, LAND.step * s * .24));
    b.strokeStyle = "rgba(169,211,250,.06)"; b.lineWidth = 1;
    for (let lo = -180; lo <= 180; lo += 30){ const [x0, y0] = proj(lo, 80), [, y1] = proj(lo, -60); b.beginPath(); b.moveTo(x0, y0); b.lineTo(x0, y1); b.stroke(); }
    for (let la = -60; la <= 80; la += 20){ const [x0, y0] = proj(-180, la), [x1] = proj(180, la); b.beginPath(); b.moveTo(x0, y0); b.lineTo(x1, y0); b.stroke(); }
    const hs = ORDER.map(k => [HOUSES[k].lon, HOUSES[k].lat, rgb(HOUSES[k].color)]);
    for (const [lon, lat] of landDots){
      const [x, y] = proj(lon, lat); if (x < -3 || x > W_ + 3 || y < -3 || y > H_ + 3) continue;
      let bd = 1e9, bc = null; const cl = Math.cos(lat * Math.PI / 180);
      for (const [hl, ha, hc] of hs){ const dl = (lon - hl) * cl, da = lat - ha, d2 = dl * dl + da * da; if (d2 < bd){ bd = d2; bc = hc; } }
      b.fillStyle = bd < 30 ? `rgba(${bc},.62)` : bd < 110 ? `rgba(${bc},.36)` : "rgba(169,211,250,.28)";
      b.beginPath(); b.arc(x, y, rad, 0, 6.2832); b.fill();
    }
    placeLabels(); return true;
  }
  function placeLabels(){
    const rich = opts.rich && W_ >= 600, gap = rich ? 42 : W_ < 600 ? 19 : 25, placed = [];
    const items = ORDER.map(k => {
      const [x, y] = proj(HOUSES[k].lon, HOUSES[k].lat); let [dx, dy, side] = LABEL_OFF[k];
      const est = rich ? Math.max((HOUSES[k].name.length + 7) * 8.6, HOUSES[k].place.length * 7.4 + 76) + 30 : HOUSES[k].name.length * (W_ < 600 ? 7 : 8.2) + 30;
      if (side === "r" && x + dx + est > W_ - 4){ side = "l"; dx = -Math.abs(dx); }
      if (side === "l" && x + dx - est < 4){ side = "r"; dx = Math.abs(dx); }
      const x0 = side === "r" ? x + dx : x + dx - est;
      return {k, x, y, dx, dy, side, x0, x1: x0 + est};
    }).sort((a, b) => (a.y + a.dy) - (b.y + b.dy));
    for (const it of items){ for (const q of placed){ const ly = it.y + it.dy, qy = q.y + q.dy; if (it.x0 < q.x1 && q.x0 < it.x1 && ly - qy < gap) it.dy = qy + gap - it.y; } placed.push(it); flips[it.k] = [it.dx, it.dy]; }
    labels.innerHTML = items.map(it => { const H = HOUSES[it.k]; return `<a class="mlabel ${it.side}${rich ? " rich" : ""}${opts.here === it.k ? " here" : ""}" data-k="${it.k}" href="${P(it.k)}" data-go="${it.k}" style="left:${(it.x + it.dx).toFixed(1)}px;top:${(it.y + it.dy).toFixed(1)}px;--c:${H.color}">${rich ? `<b>Rivers ${esc(H.name)}</b><small>${esc(H.place)} · <span data-clock="${H.tz}">${localTime(H.tz)}</span></small>` : esc(H.name)}</a>`; }).join("");
  }
  const bez = (p0, c, p1, t) => [(1-t)*(1-t)*p0[0] + 2*(1-t)*t*c[0] + t*t*p1[0], (1-t)*(1-t)*p0[1] + 2*(1-t)*t*c[1] + t*t*p1[1]];
  function draw(now){
    const t = (now - t0) / 1000;
    const rv = box._reveal != null ? box._reveal : born == null ? 1 : Math.min(1, (now - born) / 2600);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0); ctx.clearRect(0, 0, W_, H_); ctx.drawImage(base, 0, 0, W_, H_);
    const o = proj(HOUSES.muskegon.lon, HOUSES.muskegon.lat), prog = {muskegon: 1};
    ctx.lineCap = "round";
    ORDER.slice(1).forEach((k, i) => {
      const a = Math.min(1, Math.max(0, (rv - i * .1) / .5)); prog[k] = a; if (a <= 0) return;
      const col = rgb(HOUSES[k].color), p = proj(HOUSES[k].lon, HOUSES[k].lat), [dx, dy] = flips[k] || LABEL_OFF[k];
      const d = Math.hypot(p[0] - o[0], p[1] - o[1]), c = [(o[0] + p[0]) / 2, (o[1] + p[1]) / 2 - d * (.3 + i * .025)];
      const path = () => { ctx.beginPath(); ctx.moveTo(o[0], o[1]); if (a >= 1) ctx.quadraticCurveTo(c[0], c[1], p[0], p[1]); else { const n = Math.max(2, Math.round(56 * a)); for (let q = 1; q <= n; q++){ const [x, y] = bez(o, c, p, a * q / n); ctx.lineTo(x, y); } } };
      ctx.strokeStyle = `rgba(${col},.10)`; ctx.lineWidth = 8; path(); ctx.stroke();
      const g = ctx.createLinearGradient(o[0], o[1], p[0], p[1]); g.addColorStop(0, "rgba(244,174,61,.6)"); g.addColorStop(1, `rgba(${col},.85)`);
      ctx.strokeStyle = g; ctx.lineWidth = opts.here === k ? 2.4 : 1.6; path(); ctx.stroke();
      if (a < 1){ const [hx, hy] = bez(o, c, p, a); ctx.fillStyle = `rgba(${col},.3)`; ctx.beginPath(); ctx.arc(hx, hy, 8, 0, 6.2832); ctx.fill(); ctx.fillStyle = "#FFFFFF"; ctx.beginPath(); ctx.arc(hx, hy, 2.6, 0, 6.2832); ctx.fill(); return; }
      for (let j = 0; j < 4; j++){ const [x, y] = bez(o, c, p, (t * .12 + j / 4 + i * .07) % 1); ctx.fillStyle = `rgba(${col},.22)`; ctx.beginPath(); ctx.arc(x, y, 4.5, 0, 6.2832); ctx.fill(); ctx.fillStyle = "#FFFFFF"; ctx.beginPath(); ctx.arc(x, y, 1.6, 0, 6.2832); ctx.fill(); }
      if (Math.abs(dy) > 10 || k === "maparasha"){ ctx.strokeStyle = "rgba(169,211,250,.4)"; ctx.lineWidth = 1; ctx.beginPath(); ctx.moveTo(p[0], p[1]); ctx.lineTo(p[0] + dx - Math.sign(dx) * 3, p[1] + dy); ctx.stroke(); }
    });
    ORDER.forEach((k, i) => {
      if (prog[k] < 1) return;
      const [x, y] = proj(HOUSES[k].lon, HOUSES[k].lat), hot = k === (opts.here || "muskegon"), col = rgb(HOUSES[k].color);
      for (let r = 0; r < 2; r++){ const ph = (t * .55 + r * .5 + i * .13) % 1; ctx.strokeStyle = `rgba(${col},${(1 - ph) * .7})`; ctx.lineWidth = 1.2; ctx.beginPath(); ctx.arc(x, y, 3 + ph * (hot ? 20 : 12), 0, 6.2832); ctx.stroke(); }
      ctx.fillStyle = HOUSES[k].color; ctx.beginPath(); ctx.arc(x, y, hot ? 4.4 : 3.2, 0, 6.2832); ctx.fill();
    });
    for (const el of labels.children){ const op = prog[el.dataset.k] >= 1 ? "1" : "0"; if (el.style.opacity !== op) el.style.opacity = op; }
  }
  function loop(now){ draw(now); if (running) raf = requestAnimationFrame(loop); }
  requestAnimationFrame(() => { if (!running && resize()) draw(performance.now() + 3000); });
  return {
    start(){ if (running) return; if (!W_ && !resize()) return; if (born == null && !REDUCED) born = performance.now(); if (REDUCED || lite && siteOf(route) === "house"){ draw(performance.now() + 4000); return; } running = true; raf = requestAnimationFrame(loop); },
    stop(){ running = false; cancelAnimationFrame(raf); },
    resize(){ if (resize() && !running) draw(performance.now()); }
  };
}

/* ======================= hero currents ======================= */
function makeCurrents(cv){
  const ctx = cv.getContext("2d"); let W_ = 0, H_ = 0, dpr = 1, raf = 0, running = false;
  const lines = Array.from({length: 26}, (_, i) => ({y: .12 + i / 26 * .9 + (Math.random() - .5) * .03, a1: 8 + Math.random() * 22, f1: .0025 + Math.random() * .004, s1: .15 + Math.random() * .35, p1: Math.random() * 6.28, a2: 3 + Math.random() * 8, f2: .008 + Math.random() * .01, s2: .3 + Math.random() * .5, alpha: .05 + Math.random() * .13}));
  const glints = Array.from({length: 10}, () => ({line: Math.floor(Math.random() * 26), x: Math.random(), v: .02 + Math.random() * .05}));
  const yAt = (l, x, t) => l.y * H_ + Math.sin(x * l.f1 + t * l.s1 + l.p1) * l.a1 + Math.sin(x * l.f2 - t * l.s2) * l.a2;
  const resize = () => { const r = cv.getBoundingClientRect(); W_ = r.width; H_ = r.height; dpr = Math.min(devicePixelRatio || 1, 1.5); cv.width = W_ * dpr; cv.height = H_ * dpr; };
  function draw(now){
    const t = now / 1000; ctx.setTransform(dpr, 0, 0, dpr, 0, 0); ctx.clearRect(0, 0, W_, H_); ctx.lineWidth = 1;
    for (const l of lines){ ctx.strokeStyle = `rgba(169,211,250,${l.alpha})`; ctx.beginPath(); for (let x = -10; x <= W_ + 10; x += 14){ const y = yAt(l, x, t); x < 0 ? ctx.moveTo(x, y) : ctx.lineTo(x, y); } ctx.stroke(); }
    for (const g of glints){ g.x += g.v / 60; if (g.x > 1.05){ g.x = -.05; g.line = Math.floor(Math.random() * lines.length); } const x = g.x * W_, y = yAt(lines[g.line], x, t); const grd = ctx.createRadialGradient(x, y, 0, x, y, 10); grd.addColorStop(0, "rgba(255,255,255,.8)"); grd.addColorStop(1, "rgba(169,211,250,0)"); ctx.fillStyle = grd; ctx.beginPath(); ctx.arc(x, y, 10, 0, 6.2832); ctx.fill(); }
  }
  function loop(now){ draw(now); if (running) raf = requestAnimationFrame(loop); }
  return { start(){ if (running) return; resize(); if (REDUCED){ draw(20000); return; } running = true; raf = requestAnimationFrame(loop); }, stop(){ running = false; cancelAnimationFrame(raf); }, resize(){ resize(); if (!running) draw(20000); } };
}
let resizeT; addEventListener("resize", () => { clearTimeout(resizeT); resizeT = setTimeout(() => anims.forEach(a => a.resize && a.resize()), 120); });

/* ======================= depth journey + header ======================= */
function onJourneyScroll(){
  const track = $("#track"); if (!track) return;
  const stages = $$(".stage", track), marks = $$(".g-marks li", track), mid = innerHeight * .5;
  let k = 0, f = 0;
  stages.forEach((st, i) => { const r = st.getBoundingClientRect(); if (r.top <= mid){ k = i; f = Math.min(1, Math.max(0, (mid - r.top) / r.height)); } });
  if (stages[0].getBoundingClientRect().top > mid){ k = 0; f = 0; }
  const fill = Math.min(1, (k + f) / 4) * 100;
  $("#gFill").style.height = fill.toFixed(1) + "%"; $("#dbFill").style.width = fill.toFixed(1) + "%";
  marks.forEach(li => li.classList.toggle("on", +li.dataset.k === k + 1));
  $("#dbLabel").textContent = stages[k].dataset.label;
  $("#gauge").classList.toggle("deep", k === 3); $("#depthbar").classList.toggle("deep", k === 3);
}
function onScroll(){ const h = $("#app .hdr"); if (h) h.classList.toggle("scrolled", scrollY > 40); onJourneyScroll(); onFlowScroll(); scrollFx.forEach(f => f()); parallax(); }
addEventListener("scroll", onScroll, {passive: true});


/* ======================= v5: the river scene (Ezekiel 47) ======================= */
// Water level (fraction of the pinned screen) keyed to scroll progress. It always moves:
// slowly while a chapter is read, and in long eased rises while the chapters hand over.
const RV_KNOTS = [[0, .12], [.18, .19], [.32, .245], [.43, .275], [.57, .44], [.68, .48], [.82, 1.55], [1, 1.55]];
const RV_FADE = .07;  // half-width of a hand-over, in scroll progress
const RV_VERSE = [
  ["“…the waters were to the ancles.”", "Ezekiel 47:3"],
  ["“…the waters were to the knees.”", "Ezekiel 47:4"],
  ["“…the waters were to the loins.”", "Ezekiel 47:4"],
  ["“…waters to swim in, a river that could not be passed over.”", "Ezekiel 47:5"]];
const smooth = (a, b, x) => { const t = Math.min(1, Math.max(0, (x - a) / (b - a))); return t * t * (3 - 2 * t); };
const hexRGB = h => [1, 3, 5].map(i => parseInt(h.slice(i, i + 2), 16));
const mixHex = (a, b, f) => { const A = hexRGB(a), B = hexRGB(b); return `rgb(${A.map((v, i) => Math.round(v + (B[i] - v) * f)).join(",")})`; };
let rvStage = -1;
function rvLevel(p){
  for (let n = 1; n < RV_KNOTS.length; n++){
    const [p1, l1] = RV_KNOTS[n], [p0, l0] = RV_KNOTS[n - 1];
    if (p <= p1){ const f = (p - p0) / (p1 - p0); return l0 + (l1 - l0) * (l1 - l0 > .1 ? smooth(0, 1, f) : f); }
  }
  return RV_KNOTS[RV_KNOTS.length - 1][1];
}

const RV_VS = "attribute vec2 p;varying vec2 v;void main(){v=p*.5+.5;gl_Position=vec4(p,0.,1.);}";
const RV_FS = `#ifdef GL_FRAGMENT_PRECISION_HIGH
precision highp float;
#else
precision mediump float;
#endif
varying vec2 v;
uniform vec2 res; uniform float t; uniform float lvl; uniform float front; uniform float dpr;
float wave(float x, float tt){ return 7.0*sin(x*0.0062+tt*0.9)+4.0*sin(x*0.0141-tt*1.3)+2.0*sin(x*0.031+tt*2.0)+1.1*sin(x*0.067-tt*2.7); }
float caustic(vec2 uv, float time){
  vec2 p = mod(uv*6.28318, 6.28318) - 250.0; vec2 i = p; float c = 1.0; float inten = 0.005;
  for (int n = 0; n < 4; n++){
    float tt = time*(1.0-(3.5/float(n+1)));
    i = p + vec2(cos(tt-i.x)+sin(tt+i.y), sin(tt-i.y)+cos(tt+i.x));
    c += 1.0/length(vec2(p.x/(sin(i.x+tt)/inten), p.y/(cos(i.y+tt)/inten)));
  }
  c /= 4.0; c = 1.17 - pow(c, 1.4); return pow(abs(c), 8.0);
}
void main(){
  vec2 px = v*res/dpr; float H = res.y/dpr; float base = lvl*H;
  float yf = base + wave(px.x, t);
  float yb = base + wave(px.x*0.83+340.0, t*0.8)*0.9 + 9.0;
  float d = yf - px.y;
  vec3 cS = vec3(0.42,0.71,0.97), cR = vec3(0.106,0.373,0.816), cD = vec3(0.039,0.157,0.337), cA = vec3(0.016,0.078,0.188);
  if (d < 0.0){
    if (front < 0.5 && px.y < yb){ float e = smoothstep(0.0, 3.0, yb - px.y); vec3 c = mix(vec3(0.78,0.9,1.0), cS, 0.35); gl_FragColor = vec4(c*0.55*e, 0.55*e); }
    else gl_FragColor = vec4(0.0);
    return;
  }
  vec3 col = mix(cS, cR, smoothstep(0.0, 80.0, d));
  col = mix(col, cD, smoothstep(60.0, 280.0, d));
  col = mix(col, cA, smoothstep(240.0, 600.0, d));
  float ca = caustic(vec2(px.x, px.y + t*6.0)/380.0, t*0.45 + 23.0);
  float near = exp(-d/240.0);
  float m = 1.0 - smoothstep(0.0, 2.2, d);
  if (front < 0.5){
    float rays = smoothstep(0.55, 1.0, sin((px.x + d*0.42)*0.011 + sin(t*0.15 + px.x*0.0017)*1.6)) * exp(-d/420.0) * 0.10;
    col += vec3(0.65,0.85,1.0)*(ca*near*0.28 + rays);
    col = mix(col, vec3(0.92,0.97,1.0), m*0.75);
    gl_FragColor = vec4(col, 1.0);
  } else {
    float a = 0.12 + 0.34*smoothstep(0.0, 340.0, d);
    vec3 c2 = col + vec3(0.7,0.88,1.0)*ca*near*0.55;
    a += ca*near*0.16;
    a = mix(a, 0.9, m); c2 = mix(c2, vec3(0.95,0.98,1.0), m);
    gl_FragColor = vec4(c2*a, a);
  }
}`;
function makeWaterGL(cv, front){
  let gl = null; try { gl = cv.getContext("webgl", {premultipliedAlpha: true, alpha: true, antialias: false}); } catch { gl = null; }
  if (!gl) return null;
  const mk = (type, src) => { const s = gl.createShader(type); gl.shaderSource(s, src); gl.compileShader(s); if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s)); return s; };
  let pr;
  try { pr = gl.createProgram(); gl.attachShader(pr, mk(gl.VERTEX_SHADER, RV_VS)); gl.attachShader(pr, mk(gl.FRAGMENT_SHADER, RV_FS)); gl.linkProgram(pr); if (!gl.getProgramParameter(pr, gl.LINK_STATUS)) throw new Error("link"); }
  catch (e) { console.warn("water", e); return null; }
  gl.useProgram(pr);
  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer()); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
  const ap = gl.getAttribLocation(pr, "p"); gl.enableVertexAttribArray(ap); gl.vertexAttribPointer(ap, 2, gl.FLOAT, false, 0, 0);
  const U = n => gl.getUniformLocation(pr, n), uR = U("res"), uT = U("t"), uL = U("lvl"), uF = U("front"), uD = U("dpr");
  gl.uniform1f(uF, front);
  let dpr = 1;
  return {
    resize(){ const r = cv.getBoundingClientRect(); dpr = Math.min(devicePixelRatio || 1, 1.25); cv.width = Math.max(1, Math.round(r.width * dpr)); cv.height = Math.max(1, Math.round(r.height * dpr)); gl.viewport(0, 0, cv.width, cv.height); },
    draw(t, lvl){ gl.uniform2f(uR, cv.width, cv.height); gl.uniform1f(uT, t); gl.uniform1f(uL, lvl); gl.uniform1f(uD, dpr); gl.clearColor(0, 0, 0, 0); gl.clear(gl.COLOR_BUFFER_BIT); gl.drawArrays(gl.TRIANGLES, 0, 3); }
  };
}
function rvWater(sec){
  const gls = [makeWaterGL($(".rv-back", sec), 0), makeWaterGL($(".rv-front", sec), 1)];
  if (gls.some(g => !g)){ sec.classList.add("nogl"); return null; }
  let raf = 0, running = false, sized = false; const t0 = performance.now();
  const frame = now => { gls.forEach(g => g.draw((now - t0) / 1000, sec._lvl || 0)); if (running) raf = requestAnimationFrame(frame); };
  return {
    start(){ if (running) return; if (!sized){ gls.forEach(g => g.resize()); sized = true; } running = true; raf = requestAnimationFrame(frame); },
    stop(){ running = false; cancelAnimationFrame(raf); },
    resize(){ gls.forEach(g => g.resize()); if (!running) gls.forEach(g => g.draw((performance.now() - t0) / 1000, sec._lvl || 0)); }
  };
}
W.flow = sec => {
  rvStage = -1;
  $$("[data-split]", sec).forEach(h => {
    const txt = h.textContent.trim(); h.setAttribute("aria-label", txt);
    h.innerHTML = txt.split(" ").map(w => `<span class="w" aria-hidden="true">${[...w].map(c => `<span class="ch">${esc(c)}</span>`).join("")}</span>`).join(" ");
  });
  sec._ch = $$(".rv-ch", sec).map(ch => ({ch, slots: $$("[data-e],[data-split]", ch).map(el => el.hasAttribute("data-split") ? {letters: $$(".ch", el)} : {el, par: el.hasAttribute("data-par")})}));
  sec._map = $(".rv-map", sec);
  if (REDUCED){ sec.classList.add("static"); if (sec._map) sec._map._reveal = 1; return; }
  const water = rvWater(sec); if (water) watch(sec, water);
  requestAnimationFrame(onFlowScroll);
};
W.housecards = el => {
  el.innerHTML = ORDER.slice(1).map(k => { const h = HOUSES[k]; return `<a class="rvh" href="${P(k)}" data-go="${k}" style="--c:${h.color}"><span class="ph"><img src="${h.img}" alt="" loading="lazy"><b>Rivers ${esc(h.name)}</b></span><span class="bd"><span class="pl">${esc(h.place)} · <span data-clock="${h.tz}">${localTime(h.tz)}</span></span><span class="ln">${esc(h.line)}</span><span class="go">Visit Rivers ${esc(h.name)} ${icon("right", "width:14px;height:14px")}</span></span></a>`; }).join("");
};
function onFlowScroll(){
  const sec = $("#flow"); if (!sec || !sec._ch || sec.classList.contains("static")) return;
  const pin = $(".rv-pin", sec), ph = pin.offsetHeight, hdr = parseFloat(getComputedStyle(pin).top) || 0;
  const r = sec.getBoundingClientRect(), span = Math.max(1, r.height - ph);
  const p = clamp01((hdr - r.top) / span);
  const arrive = r.top > hdr ? clamp01(1 - (r.top - hdr) / ph) : 1;
  const lvl = r.top > hdr ? RV_KNOTS[0][1] * smooth(0, 1, arrive) : rvLevel(p);
  sec._lvl = lvl;
  sec.style.setProperty("--wl", ((1 - lvl) * ph).toFixed(1) + "px");
  sec.style.setProperty("--prog", p.toFixed(4));
  const deep = smooth(.43, .57, p);
  sec.style.setProperty("--sky", mixHex("#EEF5FD", "#0A2856", deep));
  sec.classList.toggle("deep", deep > .5);
  let i = Math.min(3, Math.floor(p * 4)), t = 0;
  const b = Math.round(p * 4) / 4;
  if (b > 0 && b < 1 && Math.abs(p - b) < RV_FADE){ i = Math.round(b * 4) - 1; t = (p - (b - RV_FADE)) / (2 * RV_FADE); }
  const dw0 = i === 0 ? 0 : i / 4 + RV_FADE, dw1 = i === 3 ? 1 : (i + 1) / 4 - RV_FADE;
  const local = clamp01((p - dw0) / Math.max(.001, dw1 - dw0));
  sec._ch.forEach((c, j) => {
    const role = j === i ? (t > 0 ? "out" : "on") : (j === i + 1 && t > 0 ? "in" : "off");
    c.ch.style.visibility = role === "off" ? "hidden" : "visible";
    c.ch.inert = role === "off" || (role === "out" && t > .5) || (role === "in" && t < .5);
    if (role === "off") return;
    const S = c.slots.length, parBase = role === "in" ? 0 : role === "out" ? 1 : local;
    c.slots.forEach((s, k) => {
      const off = (k / Math.max(1, S - 1)) * .3;
      let y = 0, o = 1;
      if (role === "out"){ const u = smooth(off * .8, off * .8 + .42, t); y = -u * 48; o = 1 - u; }
      else if (role === "in"){ const a0 = .46 + off * .9, vv = smooth(a0, Math.min(1, a0 + .36), t); y = (1 - vv) * 96; o = vv; }
      if (s.letters){
        const L = s.letters.length;
        s.letters.forEach((el, q) => {
          if (role === "in"){ const a0 = .44 + off * .9 + q / L * .16, vv = smooth(a0, Math.min(1, a0 + .28), t); el.style.transform = `translateY(${((1 - vv) * 95).toFixed(1)}%)`; el.style.opacity = vv.toFixed(3); }
          else { const u = role === "out" ? smooth(q / L * .12, q / L * .12 + .4, t) : 0; el.style.transform = `translateY(${(-u * 60).toFixed(1)}px)`; el.style.opacity = (1 - u).toFixed(3); }
        });
      } else {
        const py = s.par ? (.5 - parBase) * 30 : 0;
        s.el.style.transform = `translate3d(0,${(y + py).toFixed(1)}px,0)`; s.el.style.opacity = o.toFixed(3);
      }
    });
  });
  const k = t > .5 ? i + 1 : i;
  if (sec._map) sec._map.style.opacity = (i === 3 ? 1 : i === 2 && t > 0 ? smooth(.35, .85, t) : 0).toFixed(3);
  if (sec._map) sec._map._reveal = i === 3 ? .3 + .7 * smooth(0, .6, local) : (i === 2 && t > 0 ? .3 * smooth(.55, 1, t) : 0);
  if (k !== rvStage){
    rvStage = k;
    sec.classList.toggle("at4", k === 3);
    $$(".rv-gauge li", sec).forEach(li => { li.classList.toggle("on", +li.dataset.k === k); li.classList.toggle("past", +li.dataset.k < k); });
    const fv = $(".rv-verse", sec);
    if (k < 3){ fv.classList.add("swap"); setTimeout(() => { $(".fv-t", fv).textContent = RV_VERSE[k][0]; $(".fv-r", fv).textContent = RV_VERSE[k][1]; fv.classList.remove("swap"); }, 170); }
  }
}


/* ======================= v6: Global hero line, clocks that turn the globe, Visit timeline, guided prayer ======================= */
W.ghnow2 = el => tick(() => {
  const {cur, next, leftMs} = watchNow(), H = HOUSES[cur.k], N_ = HOUSES[next.k];
  el.innerHTML = `<span class="live-dot" style="background:${H.color}"></span><span><b style="color:${H.color}">Rivers ${esc(H.name)}</b> is holding the prayer watch, ${localTime(H.tz)} there. <b>Rivers ${esc(N_.name)}</b> takes over ${until(leftMs)}.</span>`;
});
W.vtl = el => {
  const steps = $$(".vtl-step", el);
  const f = () => {
    if (!el.isConnected){ scrollFx.delete(f); return; }
    const r = el.getBoundingClientRect(), mark = innerHeight * .62;
    el.style.setProperty("--fill", Math.min(1, Math.max(0, (mark - r.top) / r.height)).toFixed(4));
    steps.forEach(s => s.classList.toggle("on", s.getBoundingClientRect().top < mark));
  };
  scrollFx.add(f); requestAnimationFrame(f);
};
const PRAY_STEPS = [
  ["Come in with thanks", "“Enter into his gates with thanksgiving, and into his courts with praise: be thankful unto him, and bless his name.”", "Psalm 100:4", "Before you ask for anything, thank God for one thing He has done this week."],
  ["Bring what you are carrying", "“Casting all your care upon him; for he careth for you.”", "1 Peter 5:7", "Name the weight you walked in with, and give it to Him one thing at a time."],
  ["Stand in the gap for someone", "“…pray one for another, that ye may be healed.”", "James 5:16", "Think of one person who needs prayer today, and pray for them by name."],
  ["Pray for the nations", "“Ask of me, and I shall give thee the heathen for thine inheritance, and the uttermost parts of the earth for thy possession.”", "Psalm 2:8", "Pray for the Rivers houses in Kenya and Pakistan, and for the city where you live."]];
W.prayguide = el => {
  let i = 0;
  const render = () => {
    const n = PRAY_STEPS.length;
    if (i >= n){
      el.innerHTML = `<div class="pg2-card pg2-in"><p class="pg2-k">The end of the minute</p><p class="pg2-amen">Amen.</p><p class="pg2-p">If you want someone to keep praying with you, leave a request. Our intercessors will carry it with you.</p><div class="pg2-nav"><button class="btn btn-ghost" type="button" data-pg="restart">Pray again</button><a class="btn btn-ember" href="${P("muskegon-prayer")}" data-scroll="pr-request">Leave a prayer request ${icon("right")}</a></div></div>`;
      return;
    }
    const s = PRAY_STEPS[i], dots = PRAY_STEPS.map((_, j) => `<i class="${j < i ? "past" : j === i ? "on" : ""}"></i>`).join("");
    el.innerHTML = `<div class="pg2-card pg2-in"><div class="pg2-dots" aria-hidden="true">${dots}</div><p class="pg2-k">${i + 1} of ${n} · ${esc(s[0])}</p><blockquote class="pg2-v">${esc(s[1])}<cite>${esc(s[2])}</cite></blockquote><p class="pg2-p">${esc(s[3])}</p><div class="pg2-nav">${i ? `<button class="btn btn-ghost" type="button" data-pg="back">Back</button>` : ""}<button class="btn btn-ember" type="button" data-pg="next">${i === n - 1 ? "Amen" : "Next"} ${icon("right")}</button></div></div>`;
  };
  el.addEventListener("click", e => {
    const b = e.target.closest("[data-pg]"); if (!b) return;
    const a = b.dataset.pg; i = a === "next" ? i + 1 : a === "back" ? Math.max(0, i - 1) : 0; render();
    const f = $("[data-pg='next'],[data-pg='restart']", el); if (f) f.focus({preventScroll: true});
  });
  render();
};

/* ======================= v7: the watch, live (Global hero + Prayer page) ======================= */
const hh12 = h => { const H = ((Math.floor(h) % 24) + 24) % 24; return `${H % 12 || 12} ${H < 12 ? "AM" : "PM"}`; };
const localOff = () => -new Date().getTimezoneOffset() / 60;

// "Right now, MUSKEGON is on the wall." The house changes when the watch is handed on.
W.onwall = el => tick(() => {
  if (!WATCH_ON) return;
  const {cur} = watchNow(), H = HOUSES[cur.k];
  if (el.dataset.k === cur.k) return;
  el.dataset.k = cur.k;
  el.style.setProperty("--c", H.color);
  el.style.setProperty("--len", String(H.name.length));
  el.innerHTML = `<span class="sr">Right now, Rivers ${esc(H.name)} is on the wall.</span><span class="ln gh3-l1" aria-hidden="true"><span class="in">Right now,</span></span><span class="ln gh3-l2" aria-hidden="true"><span class="in">${esc(H.name)}</span></span><span class="ln gh3-l3" aria-hidden="true"><span class="in">is on the wall.</span></span>`;
});
W.onwallsub = el => tick(() => {
  if (!WATCH_ON) return;
  const {cur, next, leftMs} = watchNow(), H = HOUSES[cur.k], N_ = HOUSES[next.k];
  el.innerHTML = `Six Rivers houses keep one 24-hour prayer watch, so someone in this family is always praying. It's <b>${localTime(H.tz)}</b> in ${esc(H.name)}; <b style="color:${N_.color}">Rivers ${esc(N_.name)}</b> takes the wall ${until(leftMs)}.`;
});
W.onwallcard = el => tick(() => {
  const {cur, next, leftMs} = watchNow(), H = HOUSES[cur.k], N_ = HOUSES[next.k], le = (cur.e + localOff() + 48) % 24;
  el.style.setProperty("--c", H.color);
  el.innerHTML = `<span class="ow-k"><span class="live-dot" style="background:${H.color}"></span>On the wall now</span><b class="ow-h">Rivers ${esc(H.name)}</b><span class="ow-t">${localTime(H.tz)} there · until ${hh12(le)} your time</span><span class="ow-n">Then <b style="color:${N_.color}">Rivers ${esc(N_.name)}</b> takes the wall, ${until(leftMs)}.</span>`;
});
W.watchstrip = el => tick(() => {
  const off = localOff(), {cur} = watchNow(), d = new Date(), nowL = (((d.getUTCHours() + d.getUTCMinutes() / 60 + off) % 24) + 24) % 24;
  let segs = "";
  WATCH.forEach(w => {
    const s = (((w.s + off) % 24) + 24) % 24, len = ((((w.e - w.s) % 24) + 24) % 24) || 24, H = HOUSES[w.k];
    const parts = s + len > 24 ? [[s, 24 - s], [0, s + len - 24]] : [[s, len]];
    parts.forEach(([a, l], pi) => {
      const label = pi === 0 || l >= 2.5;
      segs += `<div class="ws-seg${w === cur ? " on" : ""}" style="left:${(a / 24 * 100).toFixed(3)}%;width:${(l / 24 * 100).toFixed(3)}%;--c:${H.color}">${label ? `<b>${esc(H.name)}</b><span>${hh12(s)} – ${hh12(s + len)}</span>` : ""}</div>`;
    });
  });
  const ticks = [0, 3, 6, 9, 12, 15, 18, 21].map(h => `<span style="left:${(h / 24 * 100).toFixed(3)}%">${hh12(h)}</span>`).join("");
  el.innerHTML = `<div class="ws-bar">${segs}<i class="ws-now" style="left:${(nowL / 24 * 100).toFixed(3)}%"><em>Now</em></i></div><div class="ws-ticks">${ticks}</div><p class="ws-cap">The 24-hour watch in your time. Each house holds four hours. Example hours until each house confirms its own.</p>`;
});

// The world as a horizon: the houses on its curve, streams over it, a beam over the house on the wall.
W.horizon = box => {
  const cv = $("canvas", box), ctx = cv.getContext("2d"), lab = $(".hz-labels", box);
  const N = landDots.length, V = new Float32Array(N * 3), TINT = new Int8Array(N).fill(-1);
  const unit = (lon, lat) => [Math.cos(lat * RAD) * Math.cos(lon * RAD), Math.cos(lat * RAD) * Math.sin(lon * RAD), Math.sin(lat * RAD)];
  landDots.forEach(([lon, lat], i) => {
    const u = unit(lon, lat); V[i * 3] = u[0]; V[i * 3 + 1] = u[1]; V[i * 3 + 2] = u[2];
    const cl = Math.cos(lat * RAD); let bd = 1e9, bk = -1;
    ORDER.forEach((k, j) => { const dl = (lon - HOUSES[k].lon) * cl, da = lat - HOUSES[k].lat, d2 = dl * dl + da * da; if (d2 < bd){ bd = d2; bk = j; } });
    if (bd < 30) TINT[i] = bk;
  });
  const M = unit(HOUSES.muskegon.lon, HOUSES.muskegon.lat);
  const streams = ORDER.slice(1).map((k, i) => {
    const b = unit(HOUSES[k].lon, HOUSES[k].lat), om = Math.acos(Math.min(1, M[0] * b[0] + M[1] * b[1] + M[2] * b[2])), so = Math.sin(om), pts = [];
    for (let s = 0; s <= 64; s++){ const f = s / 64, sa = Math.sin((1 - f) * om) / so, sb = Math.sin(f * om) / so, lift = 1 + (.06 + i * .012) * Math.sin(Math.PI * f); pts.push([(sa * M[0] + sb * b[0]) * lift, (sa * M[1] + sb * b[1]) * lift, (sa * M[2] + sb * b[2]) * lift]); }
    return {k, pts};
  });
  const grat = [];
  for (let lo = -180; lo < 180; lo += 20){ const p = []; for (let la = -80; la <= 80; la += 4) p.push(unit(lo, la)); grat.push(p); }
  for (let la = -60; la <= 75; la += 15){ const p = []; for (let lo = -180; lo <= 180; lo += 4) p.push(unit(lo, la)); grat.push(p); }
  const HOUSE_U = {}; ORDER.forEach(k => HOUSE_U[k] = unit(HOUSES[k].lon, HOUSES[k].lat));
  // label side: [-1 left | 0 centred | 1 right, -1 above | 0 level | 1 below]
  const SIDE = {muskegon: [0, -1], nairobi: [-1, -1], maparasha: [1, 0], malitisa: [1, 1], lahore: [0, -1], tharparkar: [1, 1]};
  lab.innerHTML = ORDER.map(k => `<a class="hzl" href="${P(k)}" data-go="${k}" data-k="${k}" style="--c:${HOUSES[k].color}"><i></i><b>${esc(HOUSES[k].name)}</b><small></small></a>`).join("");
  const labs = {}, widths = {}, heights = {}; $$(".hzl", lab).forEach(a => labs[a.dataset.k] = a);
  let W_ = 0, H_ = 0, dpr = 1, R = 0, cx = 0, cy = 0, running = false, raf = 0, last = 0, lonOff = 0, drag = null;
  const LAT0 = 0, sp0 = Math.sin(LAT0), cp0 = Math.cos(LAT0), BASE = -6;
  let cl0 = 1, sl0 = 0;
  const proj = (x, y, z) => { const x1 = x * cl0 + y * sl0, y1 = -x * sl0 + y * cl0; return [cx + R * y1, cy - R * (cp0 * z - sp0 * x1), sp0 * z + cp0 * x1]; };
  const seen = p => p[2] > 0 || Math.hypot(p[0] - cx, p[1] - cy) > R;
  function updLabels(){
    const wk = watchNow().cur.k;
    ORDER.forEach(k => { const a = labs[k]; a.classList.toggle("hot", WATCH_ON && k === wk); $("small", a).textContent = (WATCH_ON && k === wk ? "On the wall · " : "") + localTime(HOUSES[k].tz); widths[k] = a.offsetWidth; heights[k] = a.offsetHeight; });
  }
  function size(){
    const r = box.getBoundingClientRect(); if (!r.width || !r.height) return false;
    W_ = r.width; H_ = r.height; dpr = Math.min(devicePixelRatio || 1, 1.75);
    cv.width = Math.round(W_ * dpr); cv.height = Math.round(H_ * dpr);
    const phone = W_ < 700, pad = phone ? 36 : Math.min(184, H_ * .24);
    R = phone ? W_ * .56 : Math.min(W_ * .5, H_ * .96);
    cx = W_ / 2; cy = H_ - pad;
    return true;
  }
  function draw(now){
    const t = now / 1000, l0 = (BASE + lonOff + Math.sin(t * .05) * 3) * RAD;
    cl0 = Math.cos(l0); sl0 = Math.sin(l0);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0); ctx.clearRect(0, 0, W_, H_);
    const S = sunVec(), sp = proj(S[0], S[1], S[2]), sx = sp[0] - cx, sy = sp[1] - cy, sn = Math.hypot(sx, sy) || 1;
    let g = ctx.createRadialGradient(cx, cy, R * .97, cx, cy, R * 1.16);
    g.addColorStop(0, "rgba(88,168,245,.45)"); g.addColorStop(.3, "rgba(88,168,245,.16)"); g.addColorStop(1, "rgba(88,168,245,0)");
    ctx.fillStyle = g; ctx.beginPath(); ctx.arc(cx, cy, R * 1.16, 0, 6.2832); ctx.fill();
    g = ctx.createLinearGradient(cx + sx / sn * R, cy + sy / sn * R, cx - sx / sn * R, cy - sy / sn * R);
    g.addColorStop(0, "#184A94"); g.addColorStop(.5, "#0A2552"); g.addColorStop(1, "#030C1E");
    ctx.fillStyle = g; ctx.beginPath(); ctx.arc(cx, cy, R, 0, 6.2832); ctx.fill();
    const rg = ctx.createLinearGradient(cx + sx / sn * R, cy + sy / sn * R, cx - sx / sn * R, cy - sy / sn * R);
    rg.addColorStop(0, "rgba(214,236,255,.95)"); rg.addColorStop(.5, "rgba(169,211,250,.22)"); rg.addColorStop(1, "rgba(169,211,250,.06)");
    ctx.strokeStyle = rg; ctx.lineWidth = 2.6; ctx.beginPath(); ctx.arc(cx, cy, R - 1.3, 0, 6.2832); ctx.stroke();
    ctx.strokeStyle = "rgba(169,211,250,.08)"; ctx.lineWidth = .8;
    for (const line of grat){ ctx.beginPath(); let pen = false; for (const u of line){ const p = proj(u[0], u[1], u[2]); if (p[2] <= 0 || p[1] > H_ + 4){ pen = false; continue; } pen ? ctx.lineTo(p[0], p[1]) : ctx.moveTo(p[0], p[1]); pen = true; } ctx.stroke(); }
    const sz = Math.max(1.3, R * .0044), B = {d0: [], d1: [], k0: [], k1: [], n0: [], n1: []}, tint = [];
    for (let i = 0; i < N; i++){
      const x = V[i * 3], y = V[i * 3 + 1], z = V[i * 3 + 2], x1 = x * cl0 + y * sl0, d = sp0 * z + cp0 * x1;
      if (d < .03) continue;
      const px = cx + R * (-x * sl0 + y * cl0), py = cy - R * (cp0 * z - sp0 * x1);
      if (py > H_ + 3 || px < -3 || px > W_ + 3) continue;
      const L = x * S[0] + y * S[1] + z * S[2], band = d < .28 ? 0 : 1;
      if (TINT[i] >= 0){ (tint[TINT[i]] || (tint[TINT[i]] = [])).push(px, py, L > -.09 ? 1 : 0, band); continue; }
      B[(L > .09 ? "d" : L > -.09 ? "k" : "n") + band].push(px, py);
    }
    const fill = (arr, col, k, a) => { ctx.globalAlpha = a; ctx.fillStyle = col; const q = sz * k; for (let j = 0; j < arr.length; j += 2) ctx.fillRect(arr[j] - q / 2, arr[j + 1] - q / 2, q, q); };
    fill(B.n0, "rgb(96,132,190)", 1, .2); fill(B.n1, "rgb(96,132,190)", 1, .42);
    fill(B.d0, "rgb(222,236,255)", 1.05, .45); fill(B.d1, "rgb(222,236,255)", 1.1, .95);
    fill(B.k0, "rgb(244,174,61)", 1.2, .55); fill(B.k1, "rgb(244,174,61)", 1.35, 1);
    tint.forEach((arr, j) => { if (!arr) return; ctx.fillStyle = HOUSES[ORDER[j]].color; const q = sz * 1.3; for (let m = 0; m < arr.length; m += 4){ ctx.globalAlpha = (arr[m + 2] ? .98 : .62) * (arr[m + 3] ? 1 : .5); ctx.fillRect(arr[m] - q / 2, arr[m + 1] - q / 2, q, q); } });
    ctx.globalAlpha = 1; ctx.lineCap = "round";
    streams.forEach((s, i) => {
      const col = rgb(HOUSES[s.k].color), P = s.pts.map(p => proj(p[0], p[1], p[2]));
      for (const [lw, a] of [[8, .1], [1.8, .9]]){ ctx.strokeStyle = `rgba(${col},${a})`; ctx.lineWidth = lw; ctx.beginPath(); let pen = false; for (const p of P){ if (!seen(p)){ pen = false; continue; } pen ? ctx.lineTo(p[0], p[1]) : ctx.moveTo(p[0], p[1]); pen = true; } ctx.stroke(); }
      for (let j = 0; j < 3; j++){ const p = P[Math.floor(((t * .1 + j / 3 + i * .11) % 1) * 64)]; if (!seen(p)) continue; ctx.fillStyle = `rgba(${col},.3)`; ctx.beginPath(); ctx.arc(p[0], p[1], 6, 0, 6.2832); ctx.fill(); ctx.fillStyle = "#FFFFFF"; ctx.beginPath(); ctx.arc(p[0], p[1], 2.2, 0, 6.2832); ctx.fill(); }
    });
    const wk = watchNow().cur.k, beamMax = Math.min(250, R * .34);
    ORDER.forEach((k, i) => {
      const u = HOUSE_U[k], [x, y, d] = proj(u[0], u[1], u[2]), a = labs[k], h = HOUSES[k];
      if (d <= .02 || y > H_ - 4 || x < 4 || x > W_ - 4){ a.classList.add("hide"); return; }
      a.classList.remove("hide"); a.classList.toggle("focus", k === box._focus);
      const col = rgb(h.color), hot = WATCH_ON && k === wk, beam = Math.max(24, Math.min(beamMax, y - (heights[k] || 30) - 20));
      if (hot){
        let bg = ctx.createLinearGradient(x, y, x, y - beam); bg.addColorStop(0, `rgba(${col},.9)`); bg.addColorStop(1, `rgba(${col},0)`);
        ctx.fillStyle = bg; ctx.fillRect(x - 1.5, y - beam, 3, beam);
        bg = ctx.createLinearGradient(x, y, x, y - beam * .75); bg.addColorStop(0, `rgba(${col},.28)`); bg.addColorStop(1, `rgba(${col},0)`);
        ctx.fillStyle = bg; ctx.beginPath(); ctx.moveTo(x - 3, y); ctx.lineTo(x - 18, y - beam * .75); ctx.lineTo(x + 18, y - beam * .75); ctx.lineTo(x + 3, y); ctx.closePath(); ctx.fill();
      }
      for (let r = 0; r < 2; r++){ const ph = (t * .5 + r * .5 + i * .13) % 1, rr = 4 + ph * (hot ? 30 : 16); ctx.strokeStyle = `rgba(${col},${(1 - ph) * .8})`; ctx.lineWidth = hot ? 2 : 1.3; ctx.beginPath(); ctx.ellipse(x, y, rr, rr * Math.max(.38, d), 0, 0, 6.2832); ctx.stroke(); }
      ctx.fillStyle = h.color; ctx.beginPath(); ctx.arc(x, y, hot ? 5.5 : 4, 0, 6.2832); ctx.fill();
      const lw = widths[k] || 120, lh = heights[k] || 30;
      let lx, ly;
      if (hot){ lx = x - lw / 2; ly = Math.max(8, y - beam - lh - 6); }
      else { const [sxd, syd] = SIDE[k] || [0, -1]; lx = sxd < 0 ? x - lw - 14 : sxd > 0 ? x + 14 : x - lw / 2; ly = syd < 0 ? y - lh - 12 : syd > 0 ? y + 8 : y - lh / 2; }
      lx = Math.max(6, Math.min(W_ - lw - 6, lx)); ly = Math.max(8, ly);
      a.style.transform = `translate(${lx.toFixed(1)}px,${ly.toFixed(1)}px)`;
    });
  }
  function frame(now){
    const dt = Math.min(.05, (now - (last || now)) / 1000); last = now;
    if (!drag){ const f = box._focus && HOUSES[box._focus] ? ((((HOUSES[box._focus].lon - BASE) % 360) + 540) % 360) - 180 : 0; lonOff += (f - lonOff) * (1 - Math.exp(-dt * (box._focus ? 3 : 1.1))); }
    draw(now);
    if (running) raf = requestAnimationFrame(frame);
  }
  cv.addEventListener("pointerdown", e => { drag = {x: e.clientX}; try { cv.setPointerCapture(e.pointerId); } catch {} });
  cv.addEventListener("pointermove", e => { if (!drag) return; lonOff -= (e.clientX - drag.x) * 180 / (Math.PI * R); lonOff = Math.max(-120, Math.min(120, lonOff)); drag.x = e.clientX; if (!running) draw(performance.now()); });
  const end = () => { drag = null; };
  cv.addEventListener("pointerup", end); cv.addEventListener("pointercancel", end);
  tick(updLabels);
  requestAnimationFrame(() => { if (size()){ updLabels(); draw(performance.now()); } });
  watch(box, {
    start(){ if (running) return; if (!W_) size(); updLabels(); if (REDUCED){ draw(performance.now()); return; } running = true; last = 0; raf = requestAnimationFrame(frame); },
    stop(){ running = false; cancelAnimationFrame(raf); },
    resize(){ if (size()){ updLabels(); if (!running) draw(performance.now()); } }
  });
};

/* ======================= navigation ======================= */
function scrollToId(id){ const el = document.getElementById(id); if (el) el.scrollIntoView({behavior: REDUCED ? "auto" : "smooth", block: "start"}); }
function go(r, {scroll, after} = {}){
  closeMenus();
  if (!ROUTES.includes(r)) r = "muskegon";
  if (r === route){ if (scroll) scrollToId(scroll); else scrollTo({top: 0, behavior: REDUCED ? "auto" : "smooth"}); if (after) after(); return; }
  // Another page of the site: go there (the water wipe covers the hop between sites).
  const there = () => location.assign(P(r, scroll));
  if (REDUCED) return there();
  if (siteOf(r) !== siteOf(route) || siteOf(r) === "house") return wipe(r, there);
  $("#app").classList.add("fade"); setTimeout(there, 160);
}
document.addEventListener("click", e => {
  const story = e.target.closest("[data-story]");
  if (story){ e.preventDefault(); openStory(story.dataset.story); return; }
  const a = e.target.closest("[data-go],[data-scroll]");
  if (!a || a.target === "_blank") return;
  e.preventDefault();
  const r = a.dataset.go, id = a.dataset.scroll, fund = a.dataset.fund;
  const after = fund ? () => { const f = $(`#${id} [data-w="give"]`); if (f && f.selectFund) f.selectFund(fund); } : null;
  if (r) go(r, {scroll: id, after});
  else { closeMenus(); if (id) scrollToId(id); if (after) after(); }
});
document.addEventListener("click", e => {
  const lg = e.target.closest("[data-lang]");
  if (lg && siteOf(route) === "house"){ houseLang[route] = lg.dataset.lang; store.set("rivers-lang-" + route, lg.dataset.lang); const y = scrollY; render(route); scrollTo(0, y); return; }
  if (e.target.closest("#saverBtn")){ lite = !lite; store.set("rivers-lite", lite ? "1" : "0"); const y = scrollY; render(route); scrollTo(0, y); return; }
  const ld = e.target.closest("[data-load]");
  if (ld){ const img = new Image(); img.src = ld.dataset.load; img.alt = ld.dataset.alt; ld.replaceWith(img); }
});

/* switcher + mobile menu */
const swBtn = $("#switchBtn"), swMenu = $("#switchMenu");
swMenu.innerHTML = `<a class="sw-item sw-hub" href="${P("global")}" data-go="global"><span class="sw-name">Rivers Global</span><span class="sw-meta">The hub for every house</span><span class="sw-time">HUB</span></a><div class="sw-label">Houses</div>` +
  ORDER.map(k => `<a class="sw-item" href="${P(k)}" data-go="${k}" style="--c:${HOUSES[k].color}"><span class="sw-name"><i></i>Rivers ${esc(HOUSES[k].name)}</span><span class="sw-meta">${esc(HOUSES[k].place)}</span><span class="sw-time" data-clock="${HOUSES[k].tz}">${localTime(HOUSES[k].tz)}</span></a>`).join("");
swBtn.addEventListener("click", e => { e.stopPropagation(); const open = swMenu.hidden; swMenu.hidden = !open; swBtn.setAttribute("aria-expanded", String(open)); });
document.addEventListener("click", e => { if (!swMenu.hidden && !e.target.closest(".switch")) closeSwitch(); });
function closeSwitch(){ swMenu.hidden = true; swBtn.setAttribute("aria-expanded", "false"); }
function openMenu(){
  const site = siteOf(route), mm = $("#mmenu");
  const T = site === "house" ? (UI[houseLang[route]] || UI.en) : null;
  const city = site === "global" ? "Global" : site === "house" ? HOUSES[route].name : "Muskegon";
  const links = site === "house" ? [[T.story, route, "l-story"],[T.life, route, "l-life"],[T.network, route, "l-net"]]
    : site === "global" ? [["Home","global"],["Houses","global","g-houses"], ...(WATCH_ON ? [["Prayer watch","global-watch"]] : []), ["Stories","global-stories"],["Wells","global-wells"],["Partner","global","g-partner"]]
    : [["Home","muskegon"],["Plan a visit","muskegon-visit"],["Prayer","muskegon-prayer"],["Events","muskegon-events"],["About","muskegon-about"],["Give","muskegon-give"],["Missions","muskegon","m-go"]];
  mm.innerHTML = `<div class="mm-top">${wordmark(city)}<button class="mm-close" type="button" data-close aria-label="Close menu">${icon("x")}</button></div>
    <nav class="mm-links" aria-label="Menu">${links.map(([l, to, sc]) => `<a href="${P(to, sc)}" data-go="${to}"${sc ? ` data-scroll="${sc}"` : ""}>${esc(l)} ${icon("right")}</a>`).join("")}${site !== "global" ? `<a href="${P("global")}" data-go="global">Rivers Global ${icon("globe")}</a>` : ""}</nav>
    <div class="mm-foot">${site === "muskegon" ? `<span>${icon("clock","width:15px;height:15px;vertical-align:-2px")} Sundays 11 AM · Wednesdays 7 PM</span><span>${icon("pin","width:15px;height:15px;vertical-align:-2px")} 1550 E. Laketon Ave, Muskegon</span>` : `<span>Rivers of Living Water Ministries International</span>`}</div>`;
  mm.style.setProperty("--city", site === "global" ? "#A9D3FA" : HOUSES[site === "house" ? route : "muskegon"].color);
  mm.hidden = false; document.body.classList.add("locked"); $("[data-close]", mm).focus();
}
function closeMenus(){ const mm = $("#mmenu"); if (!mm.hidden){ mm.hidden = true; document.body.classList.remove("locked"); } closeSwitch(); }
document.addEventListener("click", e => { if (e.target.closest("[data-menu]")) openMenu(); else if (e.target.closest("#mmenu [data-close]")) closeMenus(); });
document.addEventListener("keydown", e => { if (e.key === "Escape"){ closeMenus(); closeNotes(); closeStory(); } });

/* copy */
document.addEventListener("click", e => {
  const b = e.target.closest("[data-copy]"); if (!b) return;
  const done = () => { b.classList.add("done"); b.innerHTML = icon("check"); setTimeout(() => { b.classList.remove("done"); b.innerHTML = icon("copy"); }, 1600); };
  const fallback = () => { const v = b.parentElement.querySelector(".val"); const r = document.createRange(); r.selectNodeContents(v); const s = getSelection(); s.removeAllRanges(); s.addRange(r); };
  try { navigator.clipboard.writeText(b.dataset.copy).then(done, fallback); } catch { fallback(); }
});

/* live refresh */
setInterval(() => { $$("[data-clock]").forEach(el => el.textContent = localTime(el.dataset.clock, el.dataset.locale || "en-US")); tickers.forEach(f => { try { f(); } catch {} }); }, 30000);

/* ======================= water (wipe + intro) ======================= */
const waveY = (x, level, t, amp) => level + Math.sin(x * .011 + t * 3.1) * amp + Math.sin(x * .027 - t * 4.3) * amp * .45;
function fillBelow(ctx, W_, level, t, amp, color){ ctx.fillStyle = color; ctx.beginPath(); ctx.moveTo(0, waveY(0, level, t, amp)); for (let x = 0; x <= W_ + 12; x += 12) ctx.lineTo(x, waveY(x, level, t, amp)); ctx.lineTo(W_, 1e5); ctx.lineTo(0, 1e5); ctx.closePath(); ctx.fill(); }
function strokeWave(ctx, W_, level, t, amp, color, w){ ctx.strokeStyle = color; ctx.lineWidth = w; ctx.beginPath(); for (let x = 0; x <= W_ + 12; x += 12){ const y = waveY(x, level, t, amp); x ? ctx.lineTo(x, y) : ctx.moveTo(x, y); } ctx.stroke(); }
const ease = t => t < .5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2;
const easeIn = t => t * t * t;
const clamp01 = v => Math.max(0, Math.min(1, v));
const lerp = (a, b, t) => a + (b - a) * t;
let wiping = false;
function wipe(r, swap){
  if (wiping) return swap();
  wiping = true;
  const box = $("#wipe"), cv = $("#wipeCanvas"), ctx = cv.getContext("2d"), mark = $("#wipeMark");
  box.hidden = false;
  const W_ = innerWidth, H_ = innerHeight, dpr = Math.min(devicePixelRatio || 1, 1.5);
  cv.width = W_ * dpr; cv.height = H_ * dpr;
  const s = siteOf(r), city = s === "global" ? "Global" : HOUSES[s === "house" ? r : "muskegon"].name;
  mark.innerHTML = wordmark(city, "", true); mark.style.setProperty("--city", s === "global" ? "#A9D3FA" : HOUSES[s === "house" ? r : "muskegon"].color);
  const RISE = 560, HOLD = 380, DRAIN = 700, amp = Math.min(26, H_ * .03), t0 = performance.now();
  let swapped = false;
  const frame = now => {
    const e = now - t0, t = e / 1000; ctx.setTransform(dpr, 0, 0, dpr, 0, 0); ctx.clearRect(0, 0, W_, H_);
    let level;
    if (e < RISE) level = H_ + amp * 2 - ease(e / RISE) * (H_ + amp * 4);
    else if (e < RISE + HOLD){ level = -amp * 2; if (!swapped){ swapped = true; swap(); mark.classList.add("on"); } }
    else { mark.classList.remove("on"); level = -amp * 2 + ease(clamp01((e - RISE - HOLD) / DRAIN)) * (H_ + amp * 4); }
    fillBelow(ctx, W_, level + 10, t, amp, "#0A2856"); fillBelow(ctx, W_, level + 22, t + .6, amp, "#041430"); strokeWave(ctx, W_, level + 10, t, amp, "rgba(169,211,250,.8)", 1.5);
    if (e < RISE + HOLD + DRAIN) requestAnimationFrame(frame); else { box.hidden = true; wiping = false; }
  };
  requestAnimationFrame(frame);
}

/* Intro: a drop, ripples that become the globe, streams to every house, then a dive into the site you opened */
const GLOBE = (() => {
  const rad = Math.PI / 180;
  const dots = landDots.filter((_, i) => i % 2 === 0).map(([lon, lat]) => [Math.cos(lat * rad), Math.sin(lat * rad), lon * rad]);
  const vec = (lon, lat) => [Math.cos(lat * rad) * Math.cos(lon * rad), Math.cos(lat * rad) * Math.sin(lon * rad), Math.sin(lat * rad)];
  const arcs = ORDER.slice(1).map(k => {
    const A = vec(HOUSES.muskegon.lon, HOUSES.muskegon.lat), B = vec(HOUSES[k].lon, HOUSES[k].lat);
    const om = Math.acos(Math.max(-1, Math.min(1, A[0] * B[0] + A[1] * B[1] + A[2] * B[2]))), so = Math.sin(om), pts = [];
    for (let i = 0; i <= 48; i++){ const t = i / 48, a = Math.sin((1 - t) * om) / so, b = Math.sin(t * om) / so; const v = [a * A[0] + b * B[0], a * A[1] + b * B[1], a * A[2] + b * B[2]]; const lat = Math.asin(v[2]), lon = Math.atan2(v[1], v[0]); pts.push([Math.cos(lat), Math.sin(lat), lon, 1 + .2 * Math.sin(Math.PI * t)]); }
    return {k, pts};
  });
  return {rad, dots, arcs};
})();
function runIntro(r){
  const intro = $("#intro"), il = $("#il"), cv = $("#introCanvas"), ctx = cv.getContext("2d");
  const site = siteOf(r), key = site === "house" ? r : site === "muskegon" ? "muskegon" : null;
  $("#introCity").textContent = key ? HOUSES[key].name.toUpperCase() : "GLOBAL";
  $("#introCity").style.color = key ? HOUSES[key].color : "#A9D3FA";
  const HELLO = {muskegon:["Welcome","en"], nairobi:["Karibu","sw"], maparasha:["Karibu","sw"], malitisa:["Karibu","sw"], lahore:["خوش آمدید","ur"], tharparkar:["خوش آمدید","ur"]};
  const pl = $("#introPlace");
  if (key){
    const [hi, lang] = HELLO[key];
    pl.innerHTML = `<span class="il-hello" lang="${lang}"${lang === "ur" ? ' dir="rtl"' : ""} style="color:${HOUSES[key].color}">${hi}</span><i></i><span>${esc(HOUSES[key].place)}</span>`;
  } else pl.innerHTML = `<span class="il-hello" style="color:#F4AE3D">Welcome</span><i></i><span class="il-hello" lang="sw" style="color:#8F7CF6">Karibu</span><i></i><span class="il-hello" lang="ur" dir="rtl" style="color:#EF6BA0">خوش آمدید</span><i></i><span>Six houses · three continents</span>`;
  $("#introHouses").innerHTML = ORDER.map(k => `<span style="color:${HOUSES[k].color}${k === key ? ";opacity:1;font-weight:600" : ""}">${HOUSES[k].name.toUpperCase()}</span>`).join("");
  intro.hidden = false; intro.style.background = ""; il.classList.remove("out"); intro.classList.remove("play"); $("#skip").style.opacity = "1";
  document.body.classList.add("locked"); document.body.classList.remove("entered");
  let W_, H_, dpr;
  const size = () => { W_ = innerWidth; H_ = innerHeight; dpr = Math.min(devicePixelRatio || 1, 1.5); cv.width = W_ * dpr; cv.height = H_ * dpr; };
  size(); addEventListener("resize", size);
  const DROP = 650, STREAM0 = 1650, DIVE0 = 2900, DIVE1 = 4100, LOCK = 3150, EXIT = 5750, DRAIN = 950;
  const dest = key ? HOUSES[key] : {lon: -6, lat: 22};
  const clipL = $("#lgClipLr"), clipR = $("#lgClipRr"), rvF = $("#rvFront"), rvF2 = $("#rvFront2"), seam = $("#lgSeam");
  const front = (lvl, t, off) => { let d = `M240 290H800V${(lvl + off).toFixed(1)}`; for (let x = 800; x >= 240; x -= 16) d += `L${x} ${(lvl + off + Math.sin(x * .045 + t * 6.5) * 5 + Math.sin(x * .11 - t * 4) * 2.5).toFixed(1)}`; return d + "Z"; };
  const setLogo = (pa, pb, pr, t) => {
    clipL.setAttribute("height", String(212 * pa));
    clipR.setAttribute("y", String(506 - 212 * pb)); clipR.setAttribute("height", String(212 * pb + 1));
    const lvl = 496 + pr * 330;
    rvF.setAttribute("d", front(lvl, t, 0)); rvF2.setAttribute("d", front(lvl, t, 7));
    seam.classList.toggle("on", pr >= 1);
  };
  setLogo(0, 0, 0, 0);
  let t0 = performance.now(), done = false, exiting = false, played = false;
  let skipped = false;
  intro.onclick = () => { skipped = true; const e = performance.now() - t0; if (e < EXIT){ t0 = performance.now() - EXIT; if (!played){ played = true; intro.classList.add("play"); } } };
  const {rad, dots, arcs} = GLOBE;
  function frame(now){
    const e = now - t0, t = e / 1000, cx = W_ / 2, cy = H_ / 2;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0); ctx.clearRect(0, 0, W_, H_);
    const amp = Math.min(30, H_ * .035);
    const level = e < EXIT ? -amp * 3 : -amp * 3 + ease(clamp01((e - EXIT) / DRAIN)) * (H_ + amp * 6);
    const bg = ctx.createLinearGradient(0, 0, 0, H_); bg.addColorStop(0, "#041430"); bg.addColorStop(.7, "#06204A"); bg.addColorStop(1, "#0A2856");
    fillBelow(ctx, W_, level, t, amp, bg);
    if (e >= EXIT){ fillBelow(ctx, W_, level + 14, t + .5, amp, "rgba(10,40,86,.9)"); strokeWave(ctx, W_, level, t, amp, "rgba(169,211,250,.85)", 1.6); }
    ctx.save(); ctx.beginPath(); ctx.rect(0, Math.max(0, level + amp), W_, H_); ctx.clip();
    const R0 = Math.min(W_, H_) * (W_ < 600 ? .36 : .3);
    // drop
    if (e < DROP + 60){
      const p = clamp01(e / DROP), y = -30 + (cy + 30) * p * p;
      const g = ctx.createRadialGradient(cx, y, 0, cx, y, 26); g.addColorStop(0, "rgba(169,211,250,.55)"); g.addColorStop(1, "rgba(169,211,250,0)");
      ctx.fillStyle = g; ctx.beginPath(); ctx.arc(cx, y, 26, 0, 6.2832); ctx.fill();
      ctx.fillStyle = "#EEF4FF"; ctx.beginPath(); ctx.moveTo(cx, y - 16); ctx.bezierCurveTo(cx + 3, y - 8, cx + 7, y - 3, cx + 7, y + 2); ctx.arc(cx, y + 2, 7, 0, Math.PI); ctx.bezierCurveTo(cx - 7, y - 3, cx - 3, y - 8, cx, y - 16); ctx.fill();
    }
    // ripples; the first one opens into the globe's edge
    for (let k = 1; k < 4; k++){ const p = (e - DROP - k * 200) / 1800; if (p <= 0 || p >= 1) continue; const rr = p * Math.max(W_, H_) * .6; ctx.strokeStyle = `rgba(169,211,250,${(1 - p) * .55})`; ctx.lineWidth = 1.3; ctx.beginPath(); ctx.ellipse(cx, cy, rr, rr * .3, 0, 0, 6.2832); ctx.stroke(); }
    const open = ease(clamp01((e - DROP) / 850));
    // dive: rotate toward the destination and zoom in
    const dv = clamp01((e - DIVE0) / (DIVE1 - DIVE0)), dz = easeIn(dv);
    const spin = ease(clamp01((e - 900) / 2000));
    const lon0 = lerp(lerp(-95, -6, spin), dest.lon, ease(dv)), lat0 = lerp(lerp(30, 22, spin), dest.lat, ease(dv));
    const R = R0 * open * (key ? lerp(1, 7, dz) : lerp(1, 1.25, ease(dv)));
    const fadeOut = key ? 1 - clamp01((dv - .55) / .45) : 1 - .55 * ease(dv);
    if (open > 0){
      const l0 = lon0 * rad, sp0 = Math.sin(lat0 * rad), cp0 = Math.cos(lat0 * rad);
      const flat = lerp(.3, 1, open);
      // disc + limb
      const disc = ctx.createRadialGradient(cx - R * .3, cy - R * .35, R * .1, cx, cy, R);
      disc.addColorStop(0, `rgba(27,95,208,${.35 * fadeOut})`); disc.addColorStop(1, `rgba(4,20,48,${.2 * fadeOut})`);
      ctx.fillStyle = disc; ctx.beginPath(); ctx.ellipse(cx, cy, R, R * flat, 0, 0, 6.2832); ctx.fill();
      ctx.strokeStyle = `rgba(169,211,250,${.55 * fadeOut})`; ctx.lineWidth = 1.4; ctx.beginPath(); ctx.ellipse(cx, cy, R, R * flat, 0, 0, 6.2832); ctx.stroke();
      // land dots
      const da = clamp01((e - 1050) / 900) * fadeOut;
      if (da > 0){
        const sz = Math.max(1.1, Math.min(2.4, R * .007));
        ctx.fillStyle = `rgba(169,211,250,${.75 * da})`;
        for (let i = 0; i < dots.length; i++){
          const d = dots[i], dl = d[2] - l0, cd = Math.cos(dl);
          const z = sp0 * d[1] + cp0 * d[0] * cd; if (z < .04) continue;
          const x = cx + R * d[0] * Math.sin(dl), y = cy - R * flat * (cp0 * d[1] - sp0 * d[0] * cd);
          if (x < -4 || x > W_ + 4 || y < -4 || y > H_ + 4) continue;
          ctx.fillRect(x - sz / 2, y - sz / 2, sz, sz);
        }
      }
      // streams from Muskegon to each house, in each house's color
      const P = q => { const dl = q[2] - l0, cd = Math.cos(dl), x = q[0] * Math.sin(dl), y = cp0 * q[1] - sp0 * q[0] * cd, z = sp0 * q[1] + cp0 * q[0] * cd, a = q[3] || 1; return [cx + R * a * x, cy - R * flat * a * y, z > 0 || a * a * (x * x + y * y) > 1]; };
      arcs.forEach((arc, i) => {
        const p = ease(clamp01((e - STREAM0 - i * 110) / 850)) * fadeOut; if (p <= 0) return;
        const n = Math.floor(p * 48), col = rgb(HOUSES[arc.k].color), mine = key && key !== "muskegon" ? arc.k === key : true;
        ctx.strokeStyle = `rgba(${col},${(mine ? .95 : .28) * fadeOut})`; ctx.lineWidth = key && key !== "muskegon" && mine ? 3.2 : 1.8; ctx.beginPath(); let pen = false;
        for (let j = 0; j <= n; j++){ const [x, y, vis] = P(arc.pts[j]); if (!vis){ pen = false; continue; } pen ? ctx.lineTo(x, y) : ctx.moveTo(x, y); pen = true; }
        ctx.stroke();
        if (p >= .98){ const j = Math.floor(((t * 22) + i * 9) % 48), [x, y, vis] = P(arc.pts[j]); if (vis){ ctx.fillStyle = "#FFFFFF"; ctx.beginPath(); ctx.arc(x, y, 2, 0, 6.2832); ctx.fill(); } }
      });
      // house nodes
      ORDER.forEach((k, i) => {
        const h = HOUSES[k], [x, y, vis] = P([Math.cos(h.lat * rad), Math.sin(h.lat * rad), h.lon * rad]); if (!vis) return;
        const a = clamp01((e - 1400 - i * 90) / 400) * fadeOut; if (a <= 0) return;
        const ph = (t * .8 + i * .2) % 1; ctx.strokeStyle = `rgba(${rgb(h.color)},${(1 - ph) * .8 * a})`; ctx.lineWidth = 1.4; ctx.beginPath(); ctx.arc(x, y, 3 + ph * 14, 0, 6.2832); ctx.stroke();
        ctx.fillStyle = h.color; ctx.globalAlpha = a; ctx.beginPath(); ctx.arc(x, y, k === key ? 5 : 3.4, 0, 6.2832); ctx.fill(); ctx.globalAlpha = 1;
      });
    }
    // arrival ripple at the destination
    if (key && e > DIVE1 - 300 && e < DIVE1 + 1600){ const p = (e - DIVE1 + 300) / 1900; const col = rgb(dest.color); for (let k = 0; k < 3; k++){ const q = p - k * .12; if (q <= 0 || q >= 1) continue; const rr = q * Math.max(W_, H_) * .5; ctx.strokeStyle = `rgba(${col},${(1 - q) * .6})`; ctx.lineWidth = 1.5; ctx.beginPath(); ctx.ellipse(cx, cy, rr, rr * .32, 0, 0, 6.2832); ctx.stroke(); } }
    ctx.restore();
    if (e >= LOCK && !played){ played = true; intro.classList.add("play"); }
    setLogo(ease(clamp01((e - LOCK - 150) / 420)), ease(clamp01((e - LOCK - 500) / 560)), clamp01((e - LOCK - 950) / 1300), t);
    if (e >= EXIT && !exiting){ exiting = true; intro.style.background = "transparent"; il.classList.add("out"); $("#skip").style.opacity = "0"; document.body.classList.add("entered"); }
    if (e < EXIT + DRAIN) requestAnimationFrame(frame);
    else if (!done){ done = true; intro.hidden = true; intro.classList.remove("play"); document.body.classList.remove("locked"); removeEventListener("resize", size); }
  }
  Promise.race([document.fonts ? document.fonts.ready : Promise.resolve(), new Promise(res => setTimeout(res, 900))]).then(() => requestAnimationFrame(now => { t0 = skipped ? now - EXIT : now; requestAnimationFrame(frame); }));
}
$("#skip").addEventListener("click", e => { e.stopPropagation(); if ($("#intro").onclick) $("#intro").onclick(); });

function closeNotes(){}

/* ======================= v3: living water + living globe ======================= */
const RAD = Math.PI / 180;
const wvec = (lon, lat) => [Math.cos(lat * RAD) * Math.cos(lon * RAD), Math.cos(lat * RAD) * Math.sin(lon * RAD), Math.sin(lat * RAD)];
function sunVec(){
  const d = new Date(), doy = (d - Date.UTC(d.getUTCFullYear(), 0, 0)) / 864e5;
  const decl = -23.44 * Math.cos(2 * Math.PI / 365 * (doy + 10));
  return wvec((12 - (d.getUTCHours() + d.getUTCMinutes() / 60)) * 15, decl);
}
const isDay = k => { const s = sunVec(), v = wvec(HOUSES[k].lon, HOUSES[k].lat); return s[0] * v[0] + s[1] * v[1] + s[2] * v[2] > -0.05; };

/* Muskegon hero: the photo is water. Move or tap and it ripples; drops fall on their own. */
W.ripplehero = sec => {
  const SC = ["https://kmj-intake-server-production.up.railway.app/public/site-assets/rivers-muskegon/fellowship-1.webp?v=9b1c284d8c", "https://kmj-intake-server-production.up.railway.app/public/site-assets/rivers-muskegon/worship.webp?v=4f94e585d3", "https://kmj-intake-server-production.up.railway.app/public/site-assets/rivers-muskegon/building-2.webp?v=851a8fbe2e", "https://kmj-intake-server-production.up.railway.app/public/site-assets/rivers-muskegon/family.webp?v=4a3837ac41"];
  const SLIDE = 7500, FADE = 1700;
  const cv = $(".mh-gl", sec), fb = $$(".mh-fallback img", sec), btns = $$(".scene", sec), hint = $(".mh-hint", sec);
  sec.style.setProperty("--dur", SLIDE / 1000 + "s");
  let cur = 0, nxt = 1, t0 = performance.now(), running = false, raf = 0, lastInteract = 0, lastDrop = 0;
  const base = performance.now(), rip = new Float32Array(36).fill(-100);
  let ri = 0, gl = null;
  const loc = {}, tex = [], dims = [];
  const setBtns = () => btns.forEach((b, i) => { b.classList.remove("on"); b.classList.toggle("done", i < cur); void b.offsetWidth; if (i === cur && !REDUCED) b.classList.add("on"); else if (i === cur) b.classList.add("done"); });
  function show(i){ cur = i; nxt = (i + 1) % SC.length; t0 = performance.now(); fb.forEach((im, j) => im.classList.toggle("on", j === cur)); setBtns(); }
  const hideHint = () => { if (hint) hint.classList.add("gone"); };
  if (!REDUCED){ try { gl = cv.getContext("webgl", {antialias: false, premultipliedAlpha: false}); } catch { gl = null; } }
  if (gl){
    const vs = "attribute vec2 p;varying vec2 v;void main(){v=p*.5+.5;gl_Position=vec4(p,0.,1.);}";
    const fs = `#ifdef GL_FRAGMENT_PRECISION_HIGH
precision highp float;
#else
precision mediump float;
#endif
varying vec2 v;
uniform sampler2D A;uniform sampler2D B;uniform float mixAB;uniform float t;uniform vec2 res;uniform vec2 sa;uniform vec2 sb;uniform float za;uniform float zb;uniform vec3 rip[12];
vec2 cover(vec2 uv,vec2 s,float z){float sr=res.x/res.y;float ir=s.x/s.y;vec2 k=sr>ir?vec2(1.,ir/sr):vec2(sr/ir,1.);vec2 q=(uv-.5)*k/z+.5;return vec2(q.x,1.-q.y);}
void main(){
  vec2 px=v*res;float m=min(res.x,res.y);vec2 d=vec2(0.);float sh=0.;
  for(int i=0;i<12;i++){vec3 r=rip[i];float age=t-r.z;if(age<0.||age>4.5)continue;vec2 dv=px-r.xy;float L=length(dv);float w=L/m-age*.3;float env=exp(-w*w*220.)*exp(-age*1.05);float s=sin(w*72.)*env;d+=(dv/max(L,1.))*s*.0085;sh+=s;}
  d.x+=sin(v.y*13.+t*.8)*.0011;d.y+=cos(v.x*10.+t*.6)*.0009;
  vec3 ca=texture2D(A,cover(v+d,sa,za)).rgb;vec3 cb=texture2D(B,cover(v+d,sb,zb)).rgb;vec3 c=mix(ca,cb,mixAB);
  float l=dot(c,vec3(.299,.587,.114));c=mix(c,vec3(l)*vec3(.8,.92,1.1),.08);c+=sh*.09;
  gl_FragColor=vec4(c,1.);
}`;
    try {
      const mk = (type, src) => { const s = gl.createShader(type); gl.shaderSource(s, src); gl.compileShader(s); if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s)); return s; };
      const pr = gl.createProgram(); gl.attachShader(pr, mk(gl.VERTEX_SHADER, vs)); gl.attachShader(pr, mk(gl.FRAGMENT_SHADER, fs)); gl.linkProgram(pr);
      if (!gl.getProgramParameter(pr, gl.LINK_STATUS)) throw new Error("link");
      gl.useProgram(pr);
      gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer()); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1,-1, 1,-1, -1,1, 1,1]), gl.STATIC_DRAW);
      const pl = gl.getAttribLocation(pr, "p"); gl.enableVertexAttribArray(pl); gl.vertexAttribPointer(pl, 2, gl.FLOAT, false, 0, 0);
      ["A","B","mixAB","t","res","sa","sb","za","zb","rip"].forEach(n => loc[n] = gl.getUniformLocation(pr, n));
      gl.uniform1i(loc.A, 0); gl.uniform1i(loc.B, 1);
      SC.forEach((src, i) => {
        const im = new Image();
        im.onload = () => {
          if (!gl) return;
          const tx = gl.createTexture(); gl.bindTexture(gl.TEXTURE_2D, tx);
          try { gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGB, gl.RGB, gl.UNSIGNED_BYTE, im); } catch { gl = null; cv.classList.remove("on"); if (hint) hint.hidden = true; return; }
          gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
          gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
          tex[i] = tx; dims[i] = [im.naturalWidth, im.naturalHeight];
          if (i === 0) cv.classList.add("on");
        };
        im.src = src;
      });
    } catch { gl = null; }
  }
  if (!gl && hint) hint.hidden = true;
  const size = () => { const r = sec.getBoundingClientRect(), dpr = Math.min(devicePixelRatio || 1, 1.5); cv.width = Math.max(1, Math.round(r.width * dpr)); cv.height = Math.max(1, Math.round(r.height * dpr)); if (gl) gl.viewport(0, 0, cv.width, cv.height); };
  function drop(x, y){ rip[ri * 3] = x * cv.width; rip[ri * 3 + 1] = (1 - y) * cv.height; rip[ri * 3 + 2] = (performance.now() - base) / 1000; ri = (ri + 1) % 12; }
  let lp = null, lt = 0;
  sec.addEventListener("pointermove", e => {
    if (!gl || e.pointerType !== "mouse") return;
    const r = sec.getBoundingClientRect(), now = performance.now(), x = (e.clientX - r.left) / r.width, y = (e.clientY - r.top) / r.height;
    if (now - lt < 70) return;
    if (!lp || Math.hypot((x - lp[0]) * r.width, (y - lp[1]) * r.height) > 46 || now - lt > 420){ drop(x, y); lp = [x, y]; lt = now; lastInteract = now; hideHint(); }
  });
  sec.addEventListener("pointerdown", e => {
    if (!gl || e.target.closest("a,button")) return;
    const r = sec.getBoundingClientRect(); drop((e.clientX - r.left) / r.width, (e.clientY - r.top) / r.height); lastInteract = performance.now(); hideHint();
  });
  btns.forEach((b, i) => b.addEventListener("click", () => { show(i); if (gl) drop(.62, .55); }));
  function frame(now){
    const e = now - t0;
    if (!REDUCED && e >= SLIDE) show(nxt);
    if (gl && tex[cur]){
      const f = clamp01((now - t0 - (SLIDE - FADE)) / FADE), b = tex[nxt] ? nxt : cur;
      if (now - lastInteract > 3500 && now - lastDrop > 2600){ lastDrop = now; drop(.3 + Math.random() * .65, .4 + Math.random() * .45); }
      gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, tex[cur]);
      gl.activeTexture(gl.TEXTURE1); gl.bindTexture(gl.TEXTURE_2D, tex[b]);
      gl.uniform1f(loc.mixAB, b === cur ? 0 : f); gl.uniform1f(loc.t, (now - base) / 1000); gl.uniform2f(loc.res, cv.width, cv.height);
      gl.uniform2f(loc.sa, dims[cur][0], dims[cur][1]); gl.uniform2f(loc.sb, dims[b][0], dims[b][1]);
      gl.uniform1f(loc.za, 1.04 + .08 * clamp01((now - t0) / SLIDE)); gl.uniform1f(loc.zb, 1.04 + .08 * clamp01((now - t0 - (SLIDE - FADE)) / SLIDE));
      gl.uniform3fv(loc.rip, rip);
      gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
    }
    if (running) raf = requestAnimationFrame(frame);
  }
  setBtns();
  watch(sec, {
    start(){ if (running || REDUCED) return; size(); running = true; raf = requestAnimationFrame(frame); },
    stop(){ running = false; cancelAnimationFrame(raf); },
    resize: size
  });
};

/* Global hero: a globe you can turn, lit by the real sun, ringed by the 24-hour prayer watch */
const GL_OFF = {muskegon:[12,-12], nairobi:[12,-34], maparasha:[12,-10], malitisa:[12,14], lahore:[12,-30], tharparkar:[12,-4]};
W.globe = box => {
  const cv = $("canvas", box), ctx = cv.getContext("2d"), ringEl = $(".gg-ring", box), lab = $(".gg-labels", box);
  const N = landDots.length, D = new Float32Array(N * 3), V = new Float32Array(N * 3);
  const TINT = new Int8Array(N).fill(-1);
  landDots.forEach(([lon, lat], i) => { const cl = Math.cos(lat * RAD); let bd = 1e9, bk = -1; ORDER.forEach((k, j) => { const dl = (lon - HOUSES[k].lon) * cl, da = lat - HOUSES[k].lat, d2 = dl * dl + da * da; if (d2 < bd){ bd = d2; bk = j; } }); if (bd < 36) TINT[i] = bk; });
  landDots.forEach(([lon, lat], i) => { const cp = Math.cos(lat * RAD), sp = Math.sin(lat * RAD); D[i*3] = cp; D[i*3+1] = sp; D[i*3+2] = lon * RAD; V[i*3] = cp * Math.cos(lon * RAD); V[i*3+1] = cp * Math.sin(lon * RAD); V[i*3+2] = sp; });
  let Wd = 0, dpr = 1, R = 0, cx = 0, cy = 0, running = false, raf = 0, last = 0, vel = 0, drag = null, idleUntil = 0;
  let lon0 = HOUSES[watchNow().cur.k].lon + 30;
  const lat0 = 18, AUTO = -4;
  lab.innerHTML = ORDER.map(k => `<a class="glabel" href="${P(k)}" data-go="${k}" data-k="${k}" style="--c:${HOUSES[k].color}"><span>${esc(HOUSES[k].name)}</span><small></small>${icon("sun")}</a>`).join("");
  const labs = {}; $$(".glabel", lab).forEach(a => labs[a.dataset.k] = a);
  const widths = {};
  function updLabels(){
    const wk = watchNow().cur.k;
    ORDER.forEach(k => { const a = labs[k], day = isDay(k); a.classList.toggle("day", day); a.classList.toggle("watch", k === wk); $("small", a).textContent = localTime(HOUSES[k].tz); $("use", a).setAttribute("href", day ? "#i-sun" : "#i-moon"); widths[k] = a.offsetWidth; });
  }
  function drawRing(){
    const {cur} = watchNow(), off = -new Date().getTimezoneOffset() / 60, lc = h => (h + off + 48) % 24, ang = h => h / 24 * 360 - 90;
    const P2 = (r, a) => [200 + r * Math.cos(a * RAD), 200 + r * Math.sin(a * RAD)];
    const arc = (r, a0, a1) => { const [x0, y0] = P2(r, a0), [x1, y1] = P2(r, a1); return `M${x0.toFixed(1)} ${y0.toFixed(1)}A${r} ${r} 0 ${a1 - a0 > 180 ? 1 : 0} 1 ${x1.toFixed(1)} ${y1.toFixed(1)}`; };
    let segs = "";
    for (const w of WATCH){ const s = lc(w.s); let e = lc(w.e); if (e <= s) e += 24; const on = w === cur; segs += `<path d="${arc(176, ang(s) + .8, ang(e) - .8)}" fill="none" stroke="${HOUSES[w.k].color}" stroke-width="${on ? 9 : 4}" opacity="${on ? 1 : .6}"/>`; }
    let ticks = ""; for (let hh = 0; hh < 24; hh++){ const [x0, y0] = P2(184, ang(hh)), [x1, y1] = P2(hh % 6 ? 187 : 191, ang(hh)); ticks += `<line x1="${x0.toFixed(1)}" y1="${y0.toFixed(1)}" x2="${x1.toFixed(1)}" y2="${y1.toFixed(1)}" stroke="rgba(169,211,250,${hh % 6 ? .25 : .55})"/>`; }
    const labels = [[0,"12 AM"],[6,"6 AM"],[12,"12 PM"],[18,"6 PM"]].map(([hh, tx]) => { const [x, y] = P2(203, ang(hh)); return `<text class="tick" x="${x.toFixed(1)}" y="${(y + 3.5).toFixed(1)}" text-anchor="middle">${tx}</text>`; }).join("");
    const nowL = lc(new Date().getUTCHours() + new Date().getUTCMinutes() / 60), [nx, ny] = P2(176, ang(nowL));
    ringEl.innerHTML = `<svg viewBox="0 0 400 400" aria-hidden="true">${segs}${ticks}${labels}<circle cx="${nx.toFixed(1)}" cy="${ny.toFixed(1)}" r="6.5" fill="#FFFFFF" stroke="${HOUSES[cur.k].color}" stroke-width="3"/></svg>`;
  }
  function size(){ const r = box.getBoundingClientRect(); if (!r.width) return false; Wd = r.width; dpr = Math.min(devicePixelRatio || 1, 2); cv.width = Math.round(Wd * dpr); cv.height = Math.round(Wd * dpr); R = Wd * (box.classList.contains("gh2-globe") ? .39 : .3); cx = cy = Wd / 2; return true; }
  function draw(now){
    const t = now / 1000;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0); ctx.clearRect(0, 0, Wd, Wd);
    const l0 = lon0 * RAD, sp0 = Math.sin(lat0 * RAD), cp0 = Math.cos(lat0 * RAD), S = sunVec();
    const sl = Math.atan2(S[1], S[0]), sla = Math.asin(S[2]), sdl = sl - l0;
    const sx = Math.cos(sla) * Math.sin(sdl), sy = -(cp0 * Math.sin(sla) - sp0 * Math.cos(sla) * Math.cos(sdl)), sn = Math.hypot(sx, sy) || 1;
    let g = ctx.createRadialGradient(cx, cy, R * .94, cx, cy, R * 1.16); g.addColorStop(0, "rgba(88,168,245,.38)"); g.addColorStop(1, "rgba(88,168,245,0)");
    ctx.fillStyle = g; ctx.beginPath(); ctx.arc(cx, cy, R * 1.16, 0, 6.2832); ctx.fill();
    g = ctx.createLinearGradient(cx + sx / sn * R, cy + sy / sn * R, cx - sx / sn * R, cy - sy / sn * R);
    g.addColorStop(0, "#16438A"); g.addColorStop(.5, "#0A2552"); g.addColorStop(1, "#030C1E");
    ctx.fillStyle = g; ctx.beginPath(); ctx.arc(cx, cy, R, 0, 6.2832); ctx.fill();
    ctx.strokeStyle = "rgba(169,211,250,.35)"; ctx.lineWidth = 1; ctx.stroke();
    { const rg = ctx.createLinearGradient(cx + sx / sn * R, cy + sy / sn * R, cx - sx / sn * R, cy - sy / sn * R); rg.addColorStop(0, "rgba(206,232,255,.95)"); rg.addColorStop(.45, "rgba(169,211,250,.16)"); rg.addColorStop(1, "rgba(169,211,250,0)"); ctx.strokeStyle = rg; ctx.lineWidth = 2.4; ctx.beginPath(); ctx.arc(cx, cy, R - 1.2, 0, 6.2832); ctx.stroke(); }
    const step = Wd < 520 ? 2 : 1, sz = Math.max(1.2, R * .0078), day = [], dusk = [], night = [], tinted = [];
    for (let i = 0; i < N; i += step){
      const c = D[i*3], s = D[i*3+1], dl = D[i*3+2] - l0, cd = Math.cos(dl), z = sp0 * s + cp0 * c * cd;
      if (z < .02) continue;
      const x = cx + R * c * Math.sin(dl), y = cy - R * (cp0 * s - sp0 * c * cd), L = V[i*3] * S[0] + V[i*3+1] * S[1] + V[i*3+2] * S[2];
      if (TINT[i] >= 0){ (tinted[TINT[i]] || (tinted[TINT[i]] = [])).push(x, y, L > -.09 ? 1 : 0); continue; }
      (L > .09 ? day : L > -.09 ? dusk : night).push(x, y);
    }
    const fill = (arr, col, k) => { ctx.fillStyle = col; const q = sz * k; for (let j = 0; j < arr.length; j += 2) ctx.fillRect(arr[j] - q / 2, arr[j + 1] - q / 2, q, q); };
    fill(night, "rgba(96,132,190,.4)", 1); fill(day, "rgba(222,236,255,.95)", 1.1); fill(dusk, "rgba(244,174,61,1)", 1.35);
    tinted.forEach((arr, j) => { if (!arr) return; const col = rgb(HOUSES[ORDER[j]].color), q = sz * 1.3; for (let m = 0; m < arr.length; m += 3){ ctx.fillStyle = `rgba(${col},${arr[m + 2] ? .98 : .62})`; ctx.fillRect(arr[m] - q / 2, arr[m + 1] - q / 2, q, q); } });
    const P = q => { const dl = q[2] - l0, cd = Math.cos(dl), x = q[0] * Math.sin(dl), y = cp0 * q[1] - sp0 * q[0] * cd, z = sp0 * q[1] + cp0 * q[0] * cd, a = q[3] || 1; return [cx + R * a * x, cy - R * a * y, z > 0 || a * a * (x * x + y * y) > 1]; };
    ctx.strokeStyle = "rgba(169,211,250,.09)"; ctx.lineWidth = .8;
    for (let lo = -180; lo < 180; lo += 30){ ctx.beginPath(); let pen = false; for (let la = -80; la <= 80; la += 5){ const [x, y, vis] = P([Math.cos(la * RAD), Math.sin(la * RAD), lo * RAD]); if (!vis){ pen = false; continue; } pen ? ctx.lineTo(x, y) : ctx.moveTo(x, y); pen = true; } ctx.stroke(); }
    for (let la = -60; la <= 60; la += 30){ ctx.beginPath(); let pen = false; for (let lo = -180; lo <= 180; lo += 5){ const [x, y, vis] = P([Math.cos(la * RAD), Math.sin(la * RAD), lo * RAD]); if (!vis){ pen = false; continue; } pen ? ctx.lineTo(x, y) : ctx.moveTo(x, y); pen = true; } ctx.stroke(); }
    GLOBE.arcs.forEach((arc, i) => {
      ctx.strokeStyle = HOUSES[arc.k].color; ctx.globalAlpha = .9; ctx.lineWidth = 1.7; ctx.beginPath(); let pen = false;
      for (const q of arc.pts){ const [x, y, vis] = P(q); if (!vis){ pen = false; continue; } pen ? ctx.lineTo(x, y) : ctx.moveTo(x, y); pen = true; }
      ctx.stroke(); ctx.globalAlpha = .18; ctx.lineWidth = 7; ctx.stroke(); ctx.globalAlpha = 1;
      for (let j = 0; j < 3; j++){ const [x, y, vis] = P(arc.pts[Math.floor(((t * .16 + j / 3 + i * .09) % 1) * 48)]); if (!vis) continue; ctx.fillStyle = "#FFFFFF"; ctx.beginPath(); ctx.arc(x, y, 2, 0, 6.2832); ctx.fill(); }
    });
    const wk = watchNow().cur.k;
    ORDER.forEach((k, i) => {
      const h = HOUSES[k], [x, y, vis] = P([Math.cos(h.lat * RAD), Math.sin(h.lat * RAD), h.lon * RAD]), a = labs[k];
      if (!vis){ a.classList.add("hide"); return; }
      a.classList.remove("hide"); a.classList.toggle("focus", k === box._focus);
      const hot = k === wk, ph = (t * .7 + i * .2) % 1;
      ctx.strokeStyle = h.color; ctx.globalAlpha = (1 - ph) * .9; ctx.lineWidth = hot ? 2.2 : 1.3; ctx.beginPath(); ctx.arc(x, y, 3 + ph * (hot ? 28 : 14), 0, 6.2832); ctx.stroke(); ctx.globalAlpha = 1;
      ctx.fillStyle = h.color; ctx.beginPath(); ctx.arc(x, y, hot ? 5.5 : 3.8, 0, 6.2832); ctx.fill();
      const [dx, dy] = GL_OFF[k], w = widths[k] || 120;
      let lx = x + dx; if (lx + w > Wd - 4) lx = x - dx - w;
      a.style.transform = `translate(${lx.toFixed(1)}px,${(y + dy).toFixed(1)}px)`;
    });
  }
  function frame(now){
    const dt = Math.min(.05, (now - (last || now)) / 1000); last = now;
    if (!drag && box._focus && HOUSES[box._focus]){ const d = ((HOUSES[box._focus].lon - lon0 + 540) % 360) - 180; lon0 += d * (1 - Math.exp(-dt * 3.2)); vel = 0; idleUntil = now + 2500; }
    else if (!drag){ lon0 += ((now > idleUntil ? AUTO : 0) + vel) * dt; vel *= Math.pow(.04, dt); }
    draw(now);
    if (running) raf = requestAnimationFrame(frame);
  }
  cv.addEventListener("pointerdown", e => { drag = {x: e.clientX, t: performance.now()}; vel = 0; try { cv.setPointerCapture(e.pointerId); } catch {} });
  cv.addEventListener("pointermove", e => {
    if (!drag) return;
    const now = performance.now(), dx = e.clientX - drag.x, k = 180 / (Math.PI * R);
    lon0 -= dx * k; vel = -dx * k / Math.max(.016, (now - drag.t) / 1000); drag.x = e.clientX; drag.t = now;
    if (!running) draw(now);
  });
  const end = () => { if (!drag) return; drag = null; idleUntil = performance.now() + 3500; vel = Math.max(-140, Math.min(140, vel)); };
  cv.addEventListener("pointerup", end); cv.addEventListener("pointercancel", end);
  tick(updLabels); tick(drawRing);
  requestAnimationFrame(() => { if (size()){ updLabels(); draw(performance.now()); } });
  watch(box, {
    start(){ if (running) return; if (!Wd) size(); updLabels(); if (REDUCED){ draw(performance.now()); return; } running = true; last = 0; raf = requestAnimationFrame(frame); },
    stop(){ running = false; cancelAnimationFrame(raf); },
    resize(){ if (size()){ updLabels(); if (!running) draw(performance.now()); } }
  });
};
W.ghnow = el => tick(() => {
  const {cur, next, leftMs} = watchNow(), H = HOUSES[cur.k], N_ = HOUSES[next.k];
  const days = ORDER.filter(isDay).map(k => HOUSES[k].name), nights = ORDER.filter(k => !isDay(k)).map(k => HOUSES[k].name);
  const list = a => a.length > 1 ? a.slice(0, -1).join(", ") + " and " + a[a.length - 1] : a[0];
  el.innerHTML = `<span class="k"><span class="live-dot" style="background:${H.color}"></span>Right now on the river</span>
    <p><b style="color:${H.color}">Rivers ${esc(H.name)}</b> is holding the prayer watch at ${localTime(H.tz)} their time. <b>Rivers ${esc(N_.name)}</b> takes over ${until(leftMs)}.</p>
    <p>${days.length ? `The sun is up over ${list(days)}. ` : ""}${nights.length ? `It's night in ${list(nights)}.` : ""}</p>
    <div class="legendline"><span style="--c:#F4AE3D"><i></i>Golden line: sunrise and sunset</span><span style="--c:#A9D3FA"><i></i>Outer ring: the 24-hour watch, in your time</span></div>`;
});
W.clocks = el => tick(() => {
  const wk = watchNow().cur.k;
  el.innerHTML = ORDER.map(k => {
    const H = HOUSES[k], day = isDay(k), n = houseNext(k), live = n && n.live;
    const st = WATCH_ON && k === wk ? "Holding the watch" : live ? "Live now" : day ? "Daylight" : "Night";
    return `<a class="gclock${day ? " day" : ""}${WATCH_ON && k === wk ? " watch" : ""}${live ? " live" : ""}" href="${P(k)}" data-go="${k}" style="--c:${H.color}"><span class="nm"><i></i>Rivers ${esc(H.name)}</span><span class="tm">${localTime(H.tz)}${icon(day ? "sun" : "moon")}</span><span class="st">${st}</span></a>`;
  }).join("");
});
const clocksV1 = W.clocks;
W.clocks = el => {
  clocksV1(el);
  const globe = () => { const h = el.closest(".ghero"); return h ? $(".gglobe, .hz", h) : null; };
  el.addEventListener("mouseover", e => { const g = globe(), a = e.target.closest(".gclock"); if (g) g._focus = a ? a.dataset.go : null; });
  el.addEventListener("mouseleave", () => { const g = globe(); if (g) g._focus = null; });
  el.addEventListener("focusin", e => { const g = globe(), a = e.target.closest(".gclock"); if (g && a) g._focus = a.dataset.go; });
  el.addEventListener("focusout", () => { const g = globe(); if (g) g._focus = null; });
};
W.hello = el => {
  const items = [["Welcome", "hl-en", "English · Muskegon", "#F4AE3D"], ["Karibu", "hl-sw", "Kiswahili · Nairobi · Maparasha · Malitisa", "#8F7CF6"], ["خوش آمدید", "hl-ur", "Urdu · Lahore · Tharparkar", "#EF6BA0"]];
  const once = items.map(([w, c, cap, col]) => `<span class="hello-item" style="--c:${col}"><i></i><b class="${c}"${c === "hl-ur" ? ' lang="ur" dir="rtl"' : c === "hl-sw" ? ' lang="sw"' : ""}>${w}</b><small>${cap}</small></span>`).join("");
  el.innerHTML = once + once + once + once;
};
const hcardsV2 = W.hcards;
W.hcards = el => tick(() => {
  hcardsV2(el);
  const wk = watchNow().cur.k;
  $$(".hcard", el).forEach(c => {
    const k = c.dataset.go, t = $(".hmeta .t", c);
    if (t) t.insertAdjacentHTML("afterbegin", `<span class="dnight">${icon(isDay(k) ? "sun" : "moon")}</span> `);
    if (WATCH_ON && k === wk) $(".ph", c).insertAdjacentHTML("beforeend", `<span class="wbadge">${icon("flame", "width:12px;height:12px")}Praying now</span>`);
  });
});
function parallax(){
  if (REDUCED) return;
  const vh = innerHeight;
  $$("#app [data-par]").forEach(el => { const r = el.getBoundingClientRect(); if (r.bottom < -300 || r.top > vh + 300) return; const c = r.top + r.height / 2 - vh / 2; el.style.transform = `translate3d(0,${(c * +el.dataset.par).toFixed(1)}px,0)`; });
}



/* About: five values as photo panels, fourteen beliefs in three pillars */
W.vpanels = el => {
  const cap = s => s.replace(/^[A-Z]+/, w => w.charAt(0) + w.slice(1).toLowerCase());
  el.innerHTML = VALUES.map(([n, t], i) => `<button class="vp${i === 0 ? " open" : ""}" type="button" aria-expanded="${i === 0}" data-i="${i}"><img src="${VALUE_IMG[n]}" alt=""><span class="vp-shade"></span><span class="vp-name">${esc(n)}</span><span class="vp-body"><b>${esc(n)}</b><span>${esc(cap(t))}</span></span></button>`).join("");
  const open = b => $$(".vp", el).forEach(x => { const on = x === b; x.classList.toggle("open", on); x.setAttribute("aria-expanded", String(on)); });
  el.addEventListener("click", e => { const b = e.target.closest(".vp"); if (b) open(b); });
  if (matchMedia("(hover: hover) and (min-width: 901px)").matches) el.addEventListener("mouseover", e => { const b = e.target.closest(".vp"); if (b && !b.classList.contains("open")) open(b); });
};
W.beliefs2 = el => {
  const card = i => { const m = BELIEF_META[i], [st] = BELIEFS[i], txt = /^God\b/.test(st) ? st : st.charAt(0).toLowerCase() + st.slice(1);
    return `<div class="bcard"><button type="button" class="bc-top" aria-expanded="false" aria-controls="bv-${i}"><span class="bc-t">${esc(m.t)}</span><span class="bc-plus" aria-hidden="true"></span></button><p class="bc-s">We believe ${esc(txt)}</p><div class="bc-verse" id="bv-${i}" hidden><p>“${esc(m.v)}”</p><span>${esc(m.r)}</span></div><span class="bc-ref">${esc(BELIEFS[i][1])}</span></div>`; };
  el.innerHTML = BELIEF_GROUPS.map(g => `<div class="bp"><div class="bp-head"><h3>${esc(g.k)}</h3><p>${esc(g.s)}</p></div><div class="bp-list">${g.items.map(card).join("")}</div></div>`).join("");
  el.addEventListener("click", e => {
    const top = e.target.closest(".bc-top") || (e.target.closest(".bcard") && !e.target.closest(".bc-verse") ? $(".bc-top", e.target.closest(".bcard")) : null);
    if (!top) return;
    const card_ = top.closest(".bcard"), on = top.getAttribute("aria-expanded") !== "true";
    top.setAttribute("aria-expanded", String(on)); card_.classList.toggle("open", on); $(".bc-verse", card_).hidden = !on;
  });
};


/* Prayer room: rising light, a breathing orb, prayers that rise */
function makeMotes(cv, density){
  const ctx = cv.getContext("2d"); let W_ = 0, H_ = 0, dpr = 1, raf = 0, running = false, last = 0, P = [];
  const spawn = init => ({x: Math.random() * W_, y: init ? Math.random() * H_ : H_ + 12, r: .6 + Math.random() * 1.8, v: 6 + Math.random() * 18, sw: Math.random() * 6.28, a: .25 + Math.random() * .55, warm: Math.random() < .8});
  function size(){ const r = cv.getBoundingClientRect(); W_ = r.width; H_ = r.height; dpr = Math.min(devicePixelRatio || 1, 1.5); cv.width = Math.max(1, W_ * dpr); cv.height = Math.max(1, H_ * dpr); const n = Math.max(12, Math.round(W_ * H_ / 15000 * density)); P = Array.from({length: n}, () => spawn(true)); }
  function draw(dt, t){
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0); ctx.clearRect(0, 0, W_, H_); ctx.globalCompositeOperation = "lighter";
    for (const q of P){
      q.y -= q.v * dt; q.x += Math.sin(t * .6 + q.sw) * 6 * dt; if (q.y < -12) Object.assign(q, spawn(false));
      const al = q.a * (.6 + .4 * Math.sin(t * 2 + q.sw * 3)) * Math.min(1, (H_ - q.y) / 120) * Math.min(1, q.y / 90 + .15);
      const c = q.warm ? "244,196,120" : "169,211,250", g = ctx.createRadialGradient(q.x, q.y, 0, q.x, q.y, q.r * 5);
      g.addColorStop(0, `rgba(${c},${Math.max(0, al)})`); g.addColorStop(1, `rgba(${c},0)`); ctx.fillStyle = g; ctx.beginPath(); ctx.arc(q.x, q.y, q.r * 5, 0, 6.2832); ctx.fill();
    }
    ctx.globalCompositeOperation = "source-over";
  }
  function frame(now){ const dt = Math.min(.05, (now - (last || now)) / 1000); last = now; draw(dt, now / 1000); if (running) raf = requestAnimationFrame(frame); }
  return { start(){ if (running) return; size(); if (REDUCED){ draw(0, 0); return; } running = true; last = 0; raf = requestAnimationFrame(frame); }, stop(){ running = false; cancelAnimationFrame(raf); }, resize(){ size(); if (!running) draw(0, 0); } };
}
W.motes = cv => watch(cv, makeMotes(cv, +(cv.dataset.density || 1)));

let burstCv = null, burstP = [], burstRaf = 0;
function burstFrom(el, n){
  if (REDUCED || !el) return;
  if (!burstCv){ burstCv = document.createElement("canvas"); burstCv.className = "burst"; burstCv.setAttribute("aria-hidden", "true"); document.body.appendChild(burstCv); }
  const r = el.getBoundingClientRect(), dpr = Math.min(devicePixelRatio || 1, 1.5);
  burstCv.width = Math.round(innerWidth * dpr); burstCv.height = Math.round(innerHeight * dpr);
  for (let i = 0; i < n; i++) burstP.push({x: r.left + r.width * (.15 + Math.random() * .7), y: r.top + r.height * (.25 + Math.random() * .6), vx: (Math.random() - .5) * 34, vy: -(50 + Math.random() * 110), r: 1 + Math.random() * 2.6, life: 0, max: 1.4 + Math.random() * 1.4, sw: Math.random() * 6.28});
  if (burstRaf) return;
  let last = 0;
  const f = now => {
    const dt = Math.min(.05, (now - (last || now)) / 1000), c = burstCv.getContext("2d"); last = now;
    c.setTransform(dpr, 0, 0, dpr, 0, 0); c.clearRect(0, 0, innerWidth, innerHeight); c.globalCompositeOperation = "lighter";
    burstP = burstP.filter(q => (q.life += dt) < q.max);
    for (const q of burstP){ q.x += (q.vx + Math.sin(now / 300 + q.sw) * 16) * dt; q.y += q.vy * dt; const a = 1 - q.life / q.max, g = c.createRadialGradient(q.x, q.y, 0, q.x, q.y, q.r * 6); g.addColorStop(0, `rgba(255,214,140,${a})`); g.addColorStop(1, "rgba(255,214,140,0)"); c.fillStyle = g; c.beginPath(); c.arc(q.x, q.y, q.r * 6, 0, 6.2832); c.fill(); }
    if (burstP.length) burstRaf = requestAnimationFrame(f); else { burstRaf = 0; c.clearRect(0, 0, innerWidth, innerHeight); }
  };
  burstRaf = requestAnimationFrame(f);
}

let pad = null;
function stopPad(){
  if (!pad) return;
  const c = pad; pad = null;
  try { c.master.gain.cancelScheduledValues(c.ctx.currentTime); c.master.gain.setTargetAtTime(0, c.ctx.currentTime, .5); } catch {}
  setTimeout(() => { try { c.ctx.close(); } catch {} }, 2500);
  $$(".sndbtn").forEach(b => b.setAttribute("aria-pressed", "false"));
}
function startPad(){
  const AC = window.AudioContext || window.webkitAudioContext; if (!AC) return false;
  const ctx = new AC(), master = ctx.createGain(), filt = ctx.createBiquadFilter();
  master.gain.value = 0; filt.type = "lowpass"; filt.frequency.value = 900; filt.Q.value = .3;
  filt.connect(master); master.connect(ctx.destination);
  const lfo = ctx.createOscillator(), lfoG = ctx.createGain(); lfo.frequency.value = .05; lfoG.gain.value = 320; lfo.connect(lfoG); lfoG.connect(filt.frequency); lfo.start();
  [146.83, 220, 293.66, 369.99, 440].forEach((fq, i) => ["sine", "triangle"].forEach((type, k) => { const o = ctx.createOscillator(), g = ctx.createGain(); o.type = type; o.frequency.value = fq; o.detune.value = k ? -5 : 4; g.gain.value = (k ? .05 : .09) / (1 + i * .35); o.connect(g); g.connect(filt); o.start(); }));
  master.gain.setTargetAtTime(.22, ctx.currentTime, 1.6);
  pad = {ctx, master};
  return true;
}
W.breath = el => {
  const PROMPTS = ["Breathe in. Be still.", "Breathe out. Let the day go.", "Breathe in. He is here.", "Breathe out. Give Him what you are carrying.", "Breathe in. Know that He is God.", "Breathe out. Amen."];
  el.innerHTML = `<div class="porb" aria-hidden="true"><span class="orb-halo"></span><span class="orb-core"></span><svg class="orb-ring" viewBox="0 0 120 120"><circle cx="60" cy="60" r="57" pathLength="1"/></svg><span class="orb-word">Breathe in</span></div>
    <p class="orb-prompt" aria-live="polite">Be still, and know that I am God.</p>
    <div class="orb-ctrl"><button class="btn btn-ghost btn-sm" type="button" data-still>${icon("play", "width:15px;height:15px")}Take a minute of stillness</button><button class="sndbtn" type="button" aria-pressed="false">${icon("sound", "width:16px;height:16px")}<span>Soft worship pad</span></button></div>`;
  const orb = $(".porb", el), word = $(".orb-word", el), prompt = $(".orb-prompt", el), still = $("[data-still]", el), snd = $(".sndbtn", el);
  let phase = 0, session = null, timer = 0;
  const setPhase = () => { word.textContent = phase % 2 ? "Breathe out" : "Breathe in"; };
  const restart = () => { $$(".orb-core, .orb-halo", orb).forEach(x => { x.style.animation = "none"; void x.offsetWidth; x.style.animation = ""; }); };
  function end(done){
    session = null; orb.classList.remove("session");
    if (done){ word.textContent = "Amen"; prompt.textContent = "Stay as long as you like. When you're ready, leave a prayer below."; }
    still.innerHTML = `${icon("play", "width:15px;height:15px")}${done ? "Begin again" : "Take a minute of stillness"}`;
  }
  function step(){
    if (!el.isConnected){ clearInterval(timer); return; }
    phase++; setPhase();
    if (session){ session.n++; if (session.n % 2 === 0 && session.n / 2 < PROMPTS.length) prompt.textContent = PROMPTS[session.n / 2]; if (session.n >= 12) end(true); }
  }
  function begin(){ clearInterval(timer); session = {n: 0}; phase = 0; setPhase(); restart(); orb.classList.remove("session"); void orb.offsetWidth; orb.classList.add("session"); prompt.textContent = PROMPTS[0]; still.innerHTML = `${icon("stop", "width:14px;height:14px")}End`; timer = setInterval(step, 5000); }
  still.addEventListener("click", () => { if (session){ end(false); prompt.textContent = "Be still, and know that I am God."; } else begin(); });
  snd.addEventListener("click", () => { if (pad){ stopPad(); } else if (startPad()) snd.setAttribute("aria-pressed", "true"); });
  if (!REDUCED){ restart(); timer = setInterval(step, 5000); }
};


/* Prayer gatherings as arched doorways, each with its verse and its next date */
W.gatherings = el => tick(() => {
  const now = wallNow("America/Detroit");
  const men = GATHER.find(g => g.name.startsWith("Men")), worship = GATHER.filter(g => g.cat === "Worship");
  const nMen = nextOccur(men, now);
  const nAlt = worship.map(g => ({g, o: nextOccur(g, now)})).filter(x => x.o).sort((a, b) => a.o.start - b.o.start)[0];
  const when = o => `${fmtDay.format(o.start)}<small>${fmtHM(o.start)}</small>`;
  const cal = (title, o) => `<a class="ar-cal" href="${gcal(title + " · Rivers Muskegon", o.start, o.end, "America/Detroit")}" target="_blank" rel="noopener">${icon("calendar", "width:15px;height:15px")}Add to calendar</a>`;
  const A = [
    {ic:"drop", sched:"Intercessory prayer", name:"Wailing Women", verse:"Call for the mourning women, that they may come.", ref:"Jeremiah 9:17",
     text:"Women of God coming together to intercede according to the will of God.",
     foot:`<span class="ar-k">Next gathering</span><span class="ar-when">Times are shared at church</span><span class="copyable ar-copy"><span class="val">231-747-7492</span><button class="copy" type="button" data-copy="231-747-7492" aria-label="Copy phone number">${icon("copy")}</button></span>`},
    {ic:"clock", sched:"Every 2nd Saturday · 12:00 PM", name:"Men's Hour of Power", verse:"What, could ye not watch with me one hour?", ref:"Matthew 26:40",
     text:"The men of the house gathering for an hour of prayer.",
     foot: nMen ? `<span class="ar-k">${nMen.live ? "Happening now" : "Next gathering"}</span><span class="ar-when">${when(nMen)}</span>${cal("Men's Hour of Power", nMen)}` : ""},
    {ic:"flame", sched:"Sundays 11 AM · Wednesdays 7 PM", name:"At the altar", verse:"Pray one for another, that ye may be healed.", ref:"James 5:16",
     text:"Every service ends with time at the altar. Come forward, and someone will pray with you.",
     foot: nAlt ? `<span class="ar-k">${nAlt.o.live ? "Happening now" : "Next service"}</span><span class="ar-when">${when(nAlt.o)}</span>${cal(nAlt.g.name, nAlt.o)}` : ""}
  ];
  el.innerHTML = `<svg class="prog-wave" viewBox="0 0 1200 24" preserveAspectRatio="none" aria-hidden="true"><path d="M0 12C100 3 200 21 300 12S500 3 600 12 800 21 900 12 1100 3 1200 12"/></svg>` +
    A.map(x => `<article class="prow"><div class="pr-id"><span class="ar-ic">${icon(x.ic)}</span><div><h3 class="ar-name">${esc(x.name)}</h3><span class="ar-sched">${esc(x.sched).split(" · ").map(t => `<span class="nw">${t}</span>`).join(" · ")}</span></div></div><div class="pr-word"><blockquote class="ar-verse">“${esc(x.verse)}”<cite>${esc(x.ref)}</cite></blockquote><p class="ar-text">${esc(x.text)}</p></div><div class="pr-next">${x.foot}</div></article>`).join("");
});

addEventListener("hashchange", () => { const id = decodeURIComponent(location.hash.slice(1)); if (id) scrollToId(id); });

/* ======================= boot ======================= */
// This page's view, set by the page itself. The intro plays once per visit, on the first page opened.
const start = ROUTES.includes(window.RIVERS_PAGE) ? window.RIVERS_PAGE : "muskegon";
const playIntro = !REDUCED && store.sget("rivers-intro-seen") !== "1";
if (playIntro){ $("#intro").hidden = false; store.sset("rivers-intro-seen", "1"); }
render(start);
if (playIntro) runIntro(start);
else document.body.classList.add("entered");
if (location.hash.length > 1) setTimeout(() => scrollToId(decodeURIComponent(location.hash.slice(1))), 140);
})();
