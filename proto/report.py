"""從本地資料庫產生查看頁面：out/本地紀錄.html（直接用瀏覽器開，不需網路）。

用法：python report.py
"""
import json, os, sqlite3
from store import DB, OUT

PAGE = r'''<!doctype html>
<html lang="__UILANG__">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>聖遺物本地紀錄</title>
<style>
:root {
  --bg: #f6f5f2; --panel: #ffffff; --line: #e3e0d8; --text: #23221f; --muted: #77736a;
  --accent: #b07a1e; --accent-soft: #f3e6cc; --ok: #2f7d4f; --warn: #b4531c; --pend: #8b8778;
}
@media (prefers-color-scheme: dark) {
  :root:not([data-theme="light"]) {
    --bg: #14161b; --panel: #1c1f26; --line: #2f333d; --text: #eceae4; --muted: #9a968c;
    --accent: #e8b04f; --accent-soft: #3a2f1a; --ok: #6cc08e; --warn: #f0905a; --pend: #8f8b83;
  }
}
* { box-sizing: border-box; }
body { margin: 0; background: var(--bg); color: var(--text);
  font: 14px/1.55 "Microsoft JhengHei", "PingFang TC", system-ui, sans-serif; }
a { color: var(--accent); }
.topbar { display: flex; align-items: center; gap: 16px; padding: 6px 24px; border-bottom: 1px solid var(--line);
  background: var(--panel); font-size: 13px; color: var(--muted); }
.topbar .brand { font-weight: 600; color: var(--text); }
.topbar .links { margin-left: auto; display: flex; gap: 16px; }
.topbar a { color: var(--text); text-decoration: none; padding: 2px 0; border-bottom: 1px solid transparent; }
.topbar a:hover { border-bottom-color: var(--accent); }
.topbar a.upd { color: var(--accent); font-weight: 600; cursor: pointer; }
@media (max-width: 640px) { .topbar { padding-left: 16px; padding-right: 16px; } }
header { padding: 20px 24px 8px; display: flex; flex-wrap: wrap; gap: 12px 24px; align-items: end; }
h1 { font-size: 20px; margin: 0; }
.sub { color: var(--muted); font-size: 13px; }
select, .filters input[type=date] { font: inherit; padding: 4px 8px; border: 1px solid var(--line); border-radius: 6px; background: var(--panel); color: var(--text); }
nav { display: flex; gap: 4px; padding: 0 24px; border-bottom: 1px solid var(--line); overflow-x: auto; }
nav button { font: inherit; border: 0; background: none; color: var(--muted); padding: 10px 14px; cursor: pointer;
  border-bottom: 2px solid transparent; white-space: nowrap; }
nav button.on { color: var(--text); border-bottom-color: var(--accent); font-weight: 600; }
main { padding: 20px 24px 48px; }
.filters { display: flex; flex-wrap: wrap; gap: 8px 14px; align-items: end; padding: 0 24px 12px; }
.filters label { display: flex; flex-direction: column; gap: 2px; font-size: 12px; color: var(--muted); }
@media (max-width: 640px) { .filters { padding-left: 16px; padding-right: 16px; } }
section { display: none; } section.on { display: block; }
.cards { display: grid; grid-template-columns: repeat(auto-fill, minmax(150px, 1fr)); gap: 12px; margin-bottom: 24px; }
.card { background: var(--panel); border: 1px solid var(--line); border-radius: 10px; padding: 12px 14px; }
.card .n { font-size: 26px; font-weight: 700; font-variant-numeric: tabular-nums; }
.card .l { color: var(--muted); font-size: 13px; }
h2 { font-size: 16px; margin: 28px 0 10px; }
h2 .sub { font-weight: 400; margin-left: 8px; }
.grid2 { display: grid; grid-template-columns: repeat(auto-fit, minmax(320px, 1fr)); gap: 20px; }
.tw { overflow-x: auto; background: var(--panel); border: 1px solid var(--line); border-radius: 10px; }
table { border-collapse: collapse; width: 100%; font-variant-numeric: tabular-nums; }
th, td { padding: 7px 10px; border-bottom: 1px solid var(--line); text-align: left; vertical-align: top; white-space: nowrap; }
th { color: var(--muted); font-weight: 600; font-size: 12px; position: sticky; top: 0; background: var(--panel); }
tr:last-child td { border-bottom: 0; }
td.num, th.num { text-align: right; }
.sub-list { display: flex; flex-wrap: wrap; gap: 4px 10px; white-space: normal; min-width: 260px; }
.s { white-space: nowrap; }
.s .c { display: inline-block; min-width: 16px; height: 16px; line-height: 16px; border-radius: 8px; text-align: center;
  background: var(--accent-soft); color: var(--accent); font-size: 11px; font-weight: 700; margin-right: 3px; }
.s.pend { color: var(--pend); }
.s.hit { color: var(--accent); font-weight: 600; }
.tag { display: inline-block; padding: 0 7px; border-radius: 9px; font-size: 12px; border: 1px solid var(--line); color: var(--muted); }
.tag.ok { color: var(--ok); border-color: currentColor; }
.tag.warn { color: var(--warn); border-color: currentColor; }
button.tag.why { background: none; font: inherit; font-size: 12px; cursor: pointer; }
button.tag.why:hover { border-color: currentColor; }
.arrow { color: var(--muted); padding: 0 4px; }
details summary { cursor: pointer; color: var(--muted); }
.steps td { font-size: 13px; }
.empty { color: var(--muted); padding: 16px; }
.note { color: var(--muted); font-size: 13px; margin: 6px 0 0; }
.setchip { display: inline-flex; align-items: center; gap: 6px; font: inherit; font-size: 13px; border: 1px solid var(--line); background: var(--panel); color: var(--text); padding: 2px 10px 2px 3px; border-radius: 18px; cursor: pointer; }
.setchip.on { background: var(--accent-soft); border-color: var(--accent); color: var(--accent); font-weight: 600; }
#wh .filters { padding: 0 0 6px; }
#wh .ctl { margin-bottom: 6px; }
.wsub { display: none; margin-top: 6px; } .wsub.on { display: block; }
.slottabs { display: flex; gap: 2px; margin: 14px 0 12px; border-bottom: 1px solid var(--line); overflow-x: auto; }
.slottab { font: inherit; border: 0; background: none; color: var(--muted); padding: 8px 16px; cursor: pointer; border-bottom: 2px solid transparent; white-space: nowrap; }
.slottab.on { color: var(--text); border-bottom-color: var(--accent); font-weight: 600; }
tr.gone td { opacity: .55; }
.ctl { display: flex; flex-wrap: wrap; align-items: center; gap: 6px 8px; margin-bottom: 10px; }
.ctl .lbl { color: var(--muted); font-size: 13px; margin-right: 4px; }
.chip, .seg { font: inherit; font-size: 13px; border: 1px solid var(--line); background: var(--panel); color: var(--text); padding: 3px 10px; border-radius: 14px; cursor: pointer; }
.chip.on, .seg.on { background: var(--accent-soft); border-color: var(--accent); color: var(--accent); font-weight: 600; }
.chip.clear { color: var(--muted); }
.segs { display: inline-flex; gap: 4px; margin-right: 12px; flex-wrap: wrap; }
th.sortable { cursor: pointer; user-select: none; } th.sortable:hover, th.sortable.on { color: var(--text); }
tr.art { cursor: pointer; } tr.art:hover td { background: var(--accent-soft); }
tr.grp td { background: var(--bg); padding-top: 12px; }
.nm { display: flex; align-items: center; gap: 8px; }
.ico { display: inline-block; border-radius: 6px; flex: none; background-color: var(--accent-soft); background-size: contain; background-repeat: no-repeat; background-position: center; }
.ico.ph { display: inline-block; }
.warn { color: var(--warn); }
dialog { border: 1px solid var(--line); border-radius: 12px; background: var(--panel); color: var(--text); padding: 20px 24px; width: min(860px, 94vw); max-height: 88vh; overflow: auto; }
dialog::backdrop { background: rgba(0,0,0,.45); }
/* 第一次設定（新安裝時跳出） */
#setup { width: min(580px, 94vw); padding: 22px 26px; }
.setup h2 { font-size: 19px; margin: 0 0 6px; }
.setup .lead { margin: 0 0 14px; line-height: 1.6; }
.setup .opt { display: flex; gap: 12px; align-items: flex-start; padding: 11px 14px; margin: 8px 0; border: 1px solid var(--line); border-radius: 10px; cursor: pointer; }
.setup .opt:has(input:checked) { border-color: var(--accent); background: var(--accent-soft); }
.setup .opt input { margin-top: 3px; width: 16px; height: 16px; accent-color: var(--accent); flex: none; }
.setup .opt .sub { display: block; margin-top: 3px; line-height: 1.55; }
.setup .opt.nested { margin-left: 28px; }
.setup .opt.off { opacity: .45; cursor: default; }
.setup .btns { justify-content: flex-end; margin-bottom: 0; }
/* 工具連不上（更新重新啟動、或已結束）時的提示 */
.offline { position: sticky; top: 0; z-index: 20; margin: 8px 0; padding: 10px 14px; border-radius: 8px; border: 1px solid var(--warn); background: var(--panel); color: var(--text); }
/* 報錯 */
.repbtn { font: inherit; font-size: 12px; border: 1px solid var(--line); background: var(--panel); color: var(--muted); padding: 1px 8px; border-radius: 8px; cursor: pointer; white-space: nowrap; }
.repbtn:hover { color: var(--warn); border-color: var(--warn); }
tr.reported td { opacity: .55; }
.repform textarea { width: 100%; min-height: 80px; font: inherit; padding: 8px; border: 1px solid var(--line); border-radius: 8px; background: var(--bg); color: var(--text); }
.shots { display: grid; grid-template-columns: repeat(auto-fill, minmax(180px, 1fr)); gap: 8px; margin: 8px 0; }
.shots label { position: relative; display: block; border: 2px solid var(--line); border-radius: 8px; overflow: hidden; cursor: pointer; }
.shots label.on { border-color: var(--accent); }
.shots img { display: block; width: 100%; height: auto; }
.shots input { position: absolute; top: 6px; left: 6px; }
.shotbtn:hover { color: var(--accent); border-color: var(--accent); }
.shotbig { margin: 8px 0 14px; } .shotbig img { display: block; width: 100%; height: auto; border: 1px solid var(--line); border-radius: 8px; }
.shotbig figcaption { margin-top: 4px; }
.shotthumb { position: relative; display: block; border: 1px solid var(--line); border-radius: 8px; overflow: hidden; }
.shotthumb img { display: block; width: 100%; height: auto; }
.shots .cap, .shotthumb .cap { position: absolute; bottom: 0; left: 0; right: 0; background: rgba(0,0,0,.6); color: #fff; font-size: 11px; padding: 2px 6px; }
dialog .x { position: sticky; top: 0; float: right; border: 0; background: none; color: var(--muted); font-size: 18px; cursor: pointer; }
.mh { display: flex; gap: 14px; align-items: center; margin-bottom: 8px; }
h3 { font-size: 15px; margin: 20px 0 8px; }
table.mini { width: auto; } table.mini td, table.mini th { padding: 4px 10px; }
.ev { margin-top: 12px; padding-top: 10px; border-top: 1px solid var(--line); display: flex; flex-wrap: wrap; gap: 6px; align-items: center; }
.evb { margin: 6px 0 0; }
.ba { display: grid; grid-template-columns: repeat(auto-fit, minmax(240px, 1fr)); gap: 12px; margin-top: 6px; }
/* 運作（本地 OCR） */
.lamp { display: inline-block; width: 10px; height: 10px; border-radius: 50%; background: var(--pend); flex: none; }
.lamp.ok { background: var(--ok); } .lamp.warn { background: var(--warn); } .lamp.paused { background: var(--accent); } .lamp.busy { background: #3a6ea5; }
.runchip { display: inline-flex; align-items: center; gap: 8px; font: inherit; font-size: 13px; border: 1px solid var(--line); background: var(--panel); color: var(--text); padding: 4px 12px; border-radius: 16px; cursor: pointer; margin-left: auto; }
.runhead { display: flex; align-items: center; gap: 10px; margin-bottom: 14px; }
.runhead .big { font-size: 20px; font-weight: 700; }
.btns { display: flex; flex-wrap: wrap; gap: 8px; margin: 14px 0; }
.btn { font: inherit; font-size: 13px; border: 1px solid var(--line); background: var(--panel); color: var(--text); padding: 6px 14px; border-radius: 8px; cursor: pointer; }
.btn.primary { background: var(--accent); border-color: var(--accent); color: #fff; font-weight: 600; }
.btn.on { background: var(--accent-soft); border-color: var(--accent); color: var(--accent); font-weight: 600; }
.btn:disabled { opacity: .5; cursor: default; }
.kv { display: grid; grid-template-columns: minmax(7em, max-content) 1fr; gap: 4px 12px; background: var(--panel); border: 1px solid var(--line); border-radius: 10px; padding: 12px 14px; }
.kv .k { color: var(--muted); }
.logbox { background: var(--panel); border: 1px solid var(--line); border-radius: 10px; padding: 10px 12px; height: 420px; overflow: auto;
  font: 12px/1.5 Consolas, "Microsoft JhengHei", monospace; white-space: pre; }
.logtools { display: flex; gap: 12px; align-items: center; margin: 20px 0 8px; }
.logtools h2 { margin: 0; }
/* 上傳 */
.upbox { background: var(--panel); border: 1px solid var(--line); border-radius: 10px; padding: 12px 14px; margin-top: 20px; }
.upbox h2 { margin: 0 0 8px; }
.upbox p { margin: 6px 0; }
.recov { border: 2px solid var(--accent); background: var(--accent-soft); border-radius: 10px; padding: 12px 14px; margin: 10px 0; }
.recov code { font-size: 20px; font-weight: 700; letter-spacing: 1px; user-select: all; }
.uptable { width: 100%; border-collapse: collapse; margin: 8px 0; font-size: 14px; }
.uptable td, .uptable th { padding: 6px 8px; border-top: 1px solid var(--line); text-align: left; vertical-align: top; }
.uplogin { display: flex; gap: 6px; align-items: center; }
.uplogin[hidden] { display: none; }
.uplogin input { font: inherit; font-size: 13px; padding: 1px 8px; border: 1px solid var(--line); border-radius: 6px; background: var(--bg); color: var(--text); width: 7.5em; text-transform: uppercase; }
.tbbtn { font: inherit; font-size: 12px; padding: 1px 10px; border: 1px solid var(--line); border-radius: 6px; background: var(--panel); color: var(--text); cursor: pointer; }
.topbar .links { align-items: center; }
.tbsel { font: inherit; font-size: 12px; padding: 0 4px; }
.credits { display: grid; grid-template-columns: 6em 1fr; gap: 6px 14px; margin: 12px 0; }
.credits dt { color: var(--muted); }
.credits dd { margin: 0; }
@media (max-width: 640px) { header, nav, main { padding-left: 16px; padding-right: 16px; } .kv { grid-template-columns: 1fr; } .uptable { font-size: 13px; } }
</style>
</head>
<body>
<div class="topbar"><span class="brand">聖遺物數據實驗室</span><span>統計工具</span>
  <span id="tbver"></span>
  <span class="links"><a id="tbupd" class="upd" hidden target="_blank" rel="noopener"></a>
    <span id="uplogin" class="uplogin" hidden title="只在你自己正在登入 sywdatalab.com 時輸入網站上顯示的短碼。別人給你的短碼不要輸入，會讓對方登入你的帳號。">網站登入
      <input id="upcode" placeholder="短碼" maxlength="8" autocomplete="off"><button class="tbbtn" id="bUpLogin">確認</button></span>
    <a href="#" id="tbcredits">工作人員</a>
    <select id="uilang" class="tbsel" title="Language"><option value="zh-Hans">简体中文</option><option value="zh-Hant">繁體中文</option><option value="en">English</option></select><!-- i18n:keep -->
    <a href="https://sywdatalab.com/privacy/__PRIVACY__" target="_blank" rel="noopener">隱私政策 ↗</a></span></div>
<header>
  <div><h1>聖遺物本地紀錄</h1><div class="sub" id="meta"></div></div>
  <button class="runchip" id="runchip" hidden><span class="lamp" id="runlamp"></span><span id="runtxt">本地讀字</span></button>
</header>
<div id="offline" class="offline" hidden></div>
<nav id="tabs"></nav>
<main>
  <section id="wh">
  <div class="filters" id="filters">
    <label>帳號<select id="uid"></select></label>
    <label>起始日期<input type="date" id="f_from"></label>
    <label>結束日期<input type="date" id="f_to"></label>
    <label>統計<select id="f_counted"><option value="">全部</option><option value="yes">可計入</option><option value="no">不計入</option></select></label>
    <label>工具狀態<select id="f_status"><option value="">全部</option><option value="ok">正常</option><option value="suspicious">可疑</option><option value="inferred">推算</option><option value="incomplete">不完整</option></select></label>
    <label>工具版本<select id="f_tool"><option value="">全部</option></select></label>
    <label>語言<select id="f_lang"><option value="">全部</option></select></label>
    <label class="sub" style="flex-direction:row;align-items:center;gap:4px"><input type="checkbox" id="showrep"> 顯示已報錯</label>
    <button class="repbtn" id="f_clear" hidden>清除篩選</button>
    <span class="sub" id="f_count"></span>
  </div>
  <div class="ctl" id="f_sets"></div>
  <div class="ctl" id="f_slots"></div>
  <div class="slottabs" id="wtabs"></div>
  <div class="wsub" id="overview"></div>
  <div class="wsub" id="artifacts"></div>
  <div class="wsub" id="acquire"></div>
  <div class="wsub" id="consume"></div>
  <div class="wsub" id="enhance"></div>
  <div class="wsub" id="reshape"></div>
  </section>
  <section id="run"></section>
</main>
<dialog id="modal"><button class="x" onclick="this.parentNode.close()" aria-label="關閉">✕</button><div id="modal-body"></div></dialog>
<dialog id="setup"><div class="setup">
  <h2>歡迎使用聖遺物統計工具</h2>
  <p class="lead">工具已在背景運作（右下角系統匣的圖示），開著原神時會自動記錄聖遺物的取得、強化與重塑。先決定下面幾項，之後都可以在「運作」分頁更改。</p>
  <label class="opt"><input type="checkbox" id="su_reg" checked><span><b>註冊這台裝置</b>
    <span class="sub">不需要帳號密碼，約需數秒。註冊後才能上傳紀錄、登入網站查看自己的資料；沒有註冊時，工具不會送出任何資料。</span></span></label>
  <label class="opt nested"><input type="checkbox" id="su_auto" checked><span><b>自動上傳紀錄</b>
    <span class="sub">所有 UID 自動開啟上傳，包括註冊前的紀錄，以及之後才讀到的新 UID；不想上傳的 UID 可以再關閉。不勾的話，要在「運作」逐一開啟。</span></span></label>
  <label class="opt nested"><input type="checkbox" id="su_uid" checked><span><b>上傳 UID</b>
    <span class="sub">營運者可用來確認帳號存在、擋假資料；不勾時改送一個只有這台電腦算得出的代號。<b>UID 不會出現在任何公開的頁面或數據裡。</b></span></span></label>
  <label class="opt"><input type="checkbox" id="su_boot" checked><span><b>開機時自動啟動</b>
    <span class="sub">登入 Windows 後在背景啟動工具（不會打開主畫面），玩原神前不用先手動開工具，也不會漏記。</span></span></label>
  <label class="opt"><input type="checkbox" id="su_shots"><span><b>保留截圖</b>
    <span class="sub">每張拿去辨識的遊戲畫面另存一份在這台電腦，回報讀錯時可以附圖；會佔用硬碟空間（保留 14 天、最多 2 GB）。</span></span></label>
  <p class="sub">收集哪些資料、存在哪裡、怎麼要求刪除，請看頁面最上方的「隱私政策」。</p>
  <p class="warn" id="su_err" hidden></p>
  <div class="btns"><button class="btn primary" id="su_ok">完成</button></div>
</div></dialog>
<script>
let DATA = __DATA__;
const UILANG = document.documentElement.lang;
// 工具程式（Python）傳來的文字一律是繁中，畫面上用 SV() 換成介面語言（2026-12-09）
const SVMAP = __SVMAP__;
const SV = s => { if (s == null) return s; s = String(s); if (SVMAP.exact[s] != null) return SVMAP.exact[s];
  for (const [re, to] of SVMAP.re) { const m = s.match(new RegExp('^' + re + '$')); if (m) return to.replace(/\$(\d)/g, (_, i) => SV(m[+i])); }
  return s; };
// 套裝與單件名稱：遊戲讀到的是遊戲語言，畫面依介面語言顯示（有對照表時）
const NM = (a, k) => { const n = DATA.names && DATA.names[a.set_id] && DATA.names[a.set_id][UILANG]; return n ? (k === 'set' ? n.name : n.pieces[a.slot]) : null; };
const setName = a => a && (NM(a, 'set') || a.set_name);
const pieceName = a => a && (NM(a, 'piece') || a.piece_name);
const STAT = {hp:'生命值', atk:'攻擊力', def:'防禦力', hpp:'生命值%', atkp:'攻擊力%', defp:'防禦力%', em:'元素精通',
  er:'元素充能效率', cr:'暴擊率', cd:'暴擊傷害', heal:'治療加成', phys:'物理傷害', pyro:'火傷', hydro:'水傷', electro:'雷傷',
  cryo:'冰傷', anemo:'風傷', geo:'岩傷', dendro:'草傷'};
const PCT = new Set(['hpp','atkp','defp','er','cr','cd']);
const SLOT = {flower:'生之花', plume:'死之羽', sands:'時之沙', goblet:'空之杯', circlet:'理之冠'};
const SLOTS = ['flower','plume','sands','goblet','circlet'];
const KEPT = {original: '維持原狀', result: '採用結果'};
const keptTxt = p => KEPT[p.kept] || '<span class="sub">未知</span>';
const KIND = {acquire:'取得', synth_consume:'合成台消耗', enhance_fodder:'強化素材', bag_view:'查看', other:'查看', enhance:'強化', reshape:'重塑'};
const SRC = {domain:'秘境', synth:'合成台', elixir:'祝聖之霜', stygian:'幽境危戰', other:'其他（活動等）', unknown:'—'};
const TABS = [['wh','倉庫'],['run','運作']];
// 倉庫的子分頁（2026-12-26）：取得、消耗、強化、重塑與總覽都放在倉庫裡，共用上方的篩選（帳號、期間、套裝、部位…）
const WTABS = [['overview','總覽'],['artifacts','聖遺物'],['acquire','取得'],['consume','消耗'],['enhance','強化'],['reshape','重塑']];
const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const fmtv = (st, v) => v == null ? '?' : (PCT.has(st) ? v.toFixed(1) + '%' : Math.round(v).toLocaleString());
const sub = (x, opt = {}) => {
  const cls = ['s']; if (x.pending) cls.push('pend'); if (opt.hit) cls.push('hit');
  const c = x.count ? `<span class="c">${x.count}</span>` : '';
  return `<span class="${cls.join(' ')}">${c}${STAT[x.stat] || '？'} ${fmtv(x.stat, x.value)}${x.pending ? '（待激活）' : ''}</span>`;
};
const subs = (list, prev) => `<div class="sub-list">${(list||[]).map((x, i) => sub(x, {hit: prev && prev[i] && x.value > prev[i].value + 1e-9})).join('')}</div>`;
const status = r => r.status === 'ok' ? '<span class="tag ok">正常</span>' : r.status === 'suspicious' ? '<span class="tag warn">可疑</span>' :
  `<span class="tag">${r.status === 'inferred' ? '推算' : esc(r.status)}</span>`;
// 計入統計（2026-12-05）：0.5.5 起全部紀錄都會上傳，由伺服器依採納規則決定是否計入。以前的「僅本地」不準（那些紀錄其實也上傳了），
// 改成依伺服器規則中工具自己判斷得出的部分（是不是事件、讀取是否正常、uploadable）顯示「可計入／不計入」，不計入的可以點開看原因。
// 取得紀錄不看 uploadable（0.5.5 起改看漏記比例），消耗也不看（2026-12-05）。上傳期間、清單、漏記比例要伺服器判斷，這裡看不到。
const whyNot = r => {
  if (r.kind === 'bag_view' || r.kind === 'other')
    return ['這是「查看」紀錄（在背包、詳情頁看到的聖遺物），只用來追蹤倉庫裡有哪些聖遺物，不是取得、強化、重塑或消耗事件。'];
  const w = [], warn = (r.payload && r.payload.warnings) || [];
  if (r.status === 'suspicious')
    w.push(r.kind === 'enhance' ? '讀取可疑：強化前後的副詞條對不上（例如某條數值變少，或增加的次數和升級次數不符）。'
      : '讀取可疑' + (warn.length ? '：' + warn.map(esc).join('；') : '。'));
  else if (r.status === 'inferred') w.push('工具推算的紀錄（沒有直接讀到畫面）。');
  else if (r.status !== 'ok') w.push('讀取不完整。');
  // 取得、消耗不看 uploadable（消耗：2026-12-05 起伺服器不看，以前的紀錄工具一律寫 0）
  if (!w.length && !r.uploadable && !['acquire', 'synth_consume', 'enhance_fodder'].includes(r.kind)) w.push('工具判斷這筆不完整。');
  return w;
};
const counted = r => !whyNot(r).length;
const upl = r => counted(r) ? '<span class="tag ok">可計入</span>'
  : `<button class="tag why" onclick="showWhy(${r.id})" title="點開看原因">不計入 ⓘ</button>`;
function showWhy(id) {
  const r = DATA.records.find(x => x.id === id);
  if (!r) return;
  const a = artById[r.artifact_id];
  document.getElementById('modal-body').innerHTML = `<h2 style="margin-top:0">紀錄 #${id} 為什麼不計入</h2>
    <p class="sub">${esc(KIND[r.kind] || r.kind)}・${esc(r.at_hour)}${a ? '・' + esc(pieceName(a) || '（未讀到名稱）') + '（' + (SLOT[a.slot] || '?') + '）' : ''}</p>
    <ul>${whyNot(r).map(x => `<li>${x}</li>`).join('')}</ul>
    <p class="note">這筆紀錄照樣會上傳（全部紀錄都會上傳），伺服器依同樣的規則不把它計入統計。
    「可計入」也只代表工具這邊沒問題：開啟上傳之後、連續上傳天數、掉落的漏記比例等條件由伺服器判斷，規則見「運作」分頁的上傳說明。</p>`;
  const dlg = document.getElementById('modal');
  dlg.showModal();
  dlg.scrollTop = 0;
}
const table = (head, rows) => rows.length ? `<div class="tw"><table><thead><tr>${head.map(h => `<th class="${h[1]||''}">${h[0]}</th>`).join('')}</tr></thead><tbody>${rows.join('')}</tbody></table></div>` : '<div class="empty">沒有紀錄</div>';

let uid = '全部';
let showRep = false;   // 被報錯的紀錄預設隱藏、不計入統計（計畫書 6.2.1）
// 篩選（2026-12-08，與後台相同的條件，帳號除外）：種類、統計（可計入／不計入≈後台的採納）、工具狀態、工具版本、語言。
// 工具版本與語言 0.5.14 起才記在每筆紀錄上，之前的顯示「未記錄」
// 時間範圍（2026-12-10）：起始、結束日期（含當天，本機時間），任一邊可以留空
// 2026-12-26：種類改成倉庫的子分頁；另外加上套裝、部位（WH.sets、WH.slot），所有子分頁共用
const FILTER = {counted: '', status: '', tool: '', lang: '', from: '', to: ''};
const NONE = '(none)';
const artSet = r => String((artById[r.artifact_id] || {}).set_id || 0);
const passes = (r, noSet) => (noSet || !WH.sets.size || WH.sets.has(artSet(r)))
  && (!WH.slot || r.slot === WH.slot)
  && (!FILTER.counted || (FILTER.counted === 'yes') === !whyNot(r).length)
  && (!FILTER.status || r.status === FILTER.status)
  && (!FILTER.tool || (r.tool || NONE) === FILTER.tool)
  && (!FILTER.lang || (r.lang || NONE) === FILTER.lang)
  && (!FILTER.from || r.at_hour.slice(0, 10) >= FILTER.from)
  && (!FILTER.to || r.at_hour.slice(0, 10) <= FILTER.to);
const recs = noSet => DATA.records.filter(r => (uid === '全部' || r.uid === uid) && (showRep || !r.report) && passes(r, noSet));
const filtering = () => Object.values(FILTER).some(v => v) || WH.sets.size || WH.slot || uid !== '全部' || showRep;
// 依時間排序，新的在前（payload.at 到秒；舊紀錄只有 at_hour，同一分鐘內依寫入順序）。排序選項 2026-12-09 拿掉
const recTime = r => (r.payload && r.payload.at) || r.at_hour.replace(' ', 'T');
const byTime = list => list.slice().sort((a, b) => {
  const d = recTime(a) < recTime(b) ? -1 : recTime(a) > recTime(b) ? 1 : a.id - b.id;
  return -d;
});
let SHOTIDX = {};      // 有對應截圖的紀錄：{id: 張數}（工具開著、有保留截圖時才有）
const shotBtn = r => SHOTIDX[r.id] ? `<button class="repbtn shotbtn" data-shot="${r.id}" title="查看讀出這筆紀錄的截圖">截圖</button> ` : '';
const repCell = r => shotBtn(r) + (r.report
  ? `<span class="tag warn" title="${esc(r.report.desc)}">已報錯${r.report.sent ? '・已送出' : ''}</span> <button class="repbtn" data-wd="${r.id}">撤回</button>`
  : `<button class="repbtn" data-rep="${r.id}">報錯</button>`);
const arts = () => DATA.artifacts.filter(a => uid === '全部' || a.uid === uid);
let artById = Object.fromEntries(DATA.artifacts.map(a => [a.id, a]));
const name = a => a ? `${esc(pieceName(a) || '（未讀到名稱）')}<div class="sub">${SLOT[a.slot] || ''}${setName(a) ? '・' + esc(setName(a)) : ''}</div>` : '';

function overview() {
  const R = recs(), A = R.filter(r => r.kind === 'acquire'), E = R.filter(r => r.kind === 'enhance'), S = R.filter(r => r.kind === 'reshape');
  const init3 = A.filter(r => (r.payload.subs || []).some(x => x.pending)).length;
  const cards = [[A.length, '五星取得'], [init3 ? `${(100 * init3 / A.length).toFixed(1)}%` : '0%', `初始 3 詞條（${init3}/${A.length}）`],
    [E.length, '強化事件'], [E.reduce((n, r) => n + (r.payload.steps || []).length, 0), '逐門檻結果'], [S.length, '重塑'],
    [R.filter(r => r.kind === 'synth_consume' || r.kind === 'enhance_fodder').length, '被消耗（去向）'],
    [R.filter(r => r.status === 'suspicious').length, '可疑紀錄']];
  // 獲得列表的件數與點開比例：掉落摘要不分套裝、部位，選了套裝或部位時不顯示
  const D = WH.sets.size || WH.slot ? null : (DATA.drops || []).filter(d => (uid === '全部' || d.uid === uid)
    && (!FILTER.from || d.at.slice(0, 10) >= FILTER.from) && (!FILTER.to || d.at.slice(0, 10) <= FILTER.to));
  if (D && D.length) {
    const n = D.reduce((x, d) => x + d.n, 0), seen = D.reduce((x, d) => x + Math.min(d.seen, d.n), 0);
    cards.splice(1, 0, [n ? `${(100 * seen / n).toFixed(1)}%` : '—', `獲得列表點開（${seen}/${n} 件，${D.length} 批）`]);
  }
  let h = `<div class="cards">${cards.map(c => `<div class="card"><div class="n">${c[0]}</div><div class="l">${c[1]}</div></div>`).join('')}</div>`;

  // 取得：來源 × 部位
  const bySrc = {};
  A.forEach(r => { const k = r.note || 'unknown'; bySrc[k] = bySrc[k] || {}; bySrc[k][r.slot] = (bySrc[k][r.slot] || 0) + 1; });
  h += `<h2>取得來源與部位<span class="sub">五星，含合成台產出</span></h2>` + table(
    [['來源'], ...SLOTS.map(s => [SLOT[s], 'num']), ['合計', 'num']],
    Object.entries(bySrc).map(([k, v]) => `<tr><td>${SRC[k] || k}</td>${SLOTS.map(s => `<td class="num">${v[s] || 0}</td>`).join('')}<td class="num">${Object.values(v).reduce((a, b) => a + b, 0)}</td></tr>`));

  // 套裝 × 部位（2026-12-26）：選了一個套裝時就是這個套裝各部位的件數
  const bySet = {};
  A.forEach(r => { const k = artSet(r); bySet[k] = bySet[k] || {}; bySet[k][r.slot] = (bySet[k][r.slot] || 0) + 1; });
  const tot = v => Object.values(v).reduce((a, b) => a + b, 0);
  h += `<h2>套裝與部位<span class="sub">五星取得</span></h2>` + table(
    [['套裝'], ...SLOTS.map(s => [SLOT[s], 'num']), ['合計', 'num']],
    Object.entries(bySet).sort((x, y) => tot(y[1]) - tot(x[1])).map(([k, v]) => { const a0 = DATA.artifacts.find(a => String(a.set_id || 0) === k);
      return `<tr><td><div class="nm">${icon(+k || 0, 24)}${esc(setName(a0) || '未知套裝')}</div></td>${SLOTS.map(s => `<td class="num">${v[s] || ''}</td>`).join('')}<td class="num">${tot(v)}</td></tr>`; }));

  // 主詞條（沙杯冠）
  const mains = {};
  A.filter(r => ['sands','goblet','circlet'].includes(r.slot)).forEach(r => { const m = r.main_id || '?'; mains[m] = mains[m] || {}; mains[m][r.slot] = (mains[m][r.slot] || 0) + 1; });
  const mRows = Object.entries(mains).sort((a, b) => Object.values(b[1]).reduce((x, y) => x + y) - Object.values(a[1]).reduce((x, y) => x + y))
    .map(([m, v]) => `<tr><td>${STAT[m] || m}</td>${['sands','goblet','circlet'].map(s => `<td class="num">${v[s] || ''}</td>`).join('')}</tr>`);

  // 初始副詞條出現次數
  const subCnt = {}; let nArt = 0;
  A.forEach(r => { nArt++; (r.payload.subs || []).forEach(x => subCnt[x.stat] = (subCnt[x.stat] || 0) + 1); });
  const sRows = Object.entries(subCnt).sort((a, b) => b[1] - a[1]).map(([s, n]) => `<tr><td>${STAT[s]}</td><td class="num">${n}</td><td class="num">${(100 * n / nArt).toFixed(1)}%</td></tr>`);
  h += `<div class="grid2"><div><h2>主詞條<span class="sub">時之沙／空之杯／理之冠</span></h2>${table([['主詞條'], ['時之沙','num'], ['空之杯','num'], ['理之冠','num']], mRows)}</div>
    <div><h2>初始副詞條<span class="sub">含待激活；比例＝出現在幾成的胚子上</span></h2>${table([['副詞條'], ['次數','num'], ['比例','num']], sRows)}</div></div>`;

  // 強化：詞條命中率（按每件聖遺物自己的詞條算，取代原本整體的命中次數，2026-12-16）
  h += hitRate(E);
  h += `<p class="note">樣本很少，數字只用來檢查資料是否合理，不代表機率。取得紀錄看過的都可上傳；沒點開的件數計入每 7 天結算的漏記比例。</p>`;
  document.getElementById('overview').innerHTML = h;
}

// ── 倉庫（仿遊戲內：先選套裝，再依部位分頁） ─────────────────
// 平均單次成長值（第七～第十檔的平均），詞條分數＝數值 ÷ 平均單次成長值
const AVG = {hp: 253.94, atk: 16.53, def: 19.68, em: 19.82, hpp: 4.955, atkp: 4.955, defp: 6.195, er: 5.505, cr: 3.305, cd: 6.605};
const SCORE_STATS = ['cr', 'cd', 'atkp', 'hpp', 'defp', 'em', 'er', 'atk', 'hp', 'def'];
const RANK = {acquire: 0, bag_view: 1, other: 1, enhance: 2, reshape: 3, enhance_fodder: 4, synth_consume: 4};
const EXIST = {present: '存在', consumed: '已消耗', archived: '已封存', unknown: '不明'};
const WH = {sets: new Set(), slot: '', pick: new Set(), view: 'history', sort: 'level', dir: -1, showGone: false};
const VIEWS = [['history', '經歷'], ['acquire', '取得'], ['enhance', '強化'], ['reshape', '重塑'], ['collect', '收集情況']];
const COLS = [['name', '聖遺物'], ['main', '主詞條'], ['init', '初始'], ['level', '等級'], ['subs', '目前副詞條', 'nosort'], ['score', '詞條分數'], ['detail', '詳細數據']];

// 圖示只在 CSS 定義一次（每個套裝／部位一個 class），各列引用 class，避免重複嵌入圖片資料
// 資料更新（/api/data）時重建：一開始沒有紀錄、之後才記到的套裝原本沒有圖示（2026-12-09）
const ICON_CSS = document.head.appendChild(document.createElement('style'));
let iconKeys = '';
function setIcons() {
  const keys = Object.keys(DATA.icons || {}).sort().join();
  if (keys === iconKeys) return;
  iconKeys = keys;
  ICON_CSS.textContent = Object.entries(DATA.icons || {}).map(([k, v]) => `.i${k}{background-image:url(${v})}`).join(' ');
}
setIcons();
const icon = (key, size = 28) => `<span class="ico${DATA.icons[key] ? ' i' + key : ''}" style="width:${size}px;height:${size}px"></span>`;
const pieceIcon = (a, size) => icon(DATA.icons[`${a.set_id}_${a.slot}`] ? `${a.set_id}_${a.slot}` : a.set_id, size);

function byArtifact() {
  const m = {};
  recs().forEach(r => (m[r.artifact_id] = m[r.artifact_id] || []).push(r));
  Object.values(m).forEach(l => l.sort((a, b) => a.at_hour < b.at_hour ? -1 : a.at_hour > b.at_hour ? 1 : (RANK[a.kind] - RANK[b.kind]) || (a.video_t - b.video_t)));
  return m;
}
const score = a => [...WH.pick].reduce((s, st) => s + (a.subs || []).filter(x => x.stat === st && !x.pending).reduce((t, x) => t + x.value / AVG[st], 0), 0);

function detailCell(a, rs) {
  const v = WH.view;
  if (v === 'history') return rs.map(r => KIND[r.kind] || r.kind).join(' → ');
  if (v === 'acquire') { const r = rs.find(r => r.kind === 'acquire'); return r ? `${SRC[r.note] || '取得'}・${esc(r.at_hour)}` : '<span class="sub">沒拍到取得</span>'; }
  if (v === 'enhance') { const e = rs.filter(r => r.kind === 'enhance'); return e.length ? e.map(r => `+${r.level_from}→+${r.level_to}（${(r.payload.steps || []).length} 門檻）`).join('、') : '<span class="sub">—</span>'; }
  if (v === 'reshape') { const e = rs.filter(r => r.kind === 'reshape'); return e.length ? e.map(r => `${(r.payload.pair || []).map(s => STAT[s]).join('＋')}・保底 ${r.payload.guarantee}・命中 ${r.payload.pair_hits}・${keptTxt(r.payload)}`).join('<br>') : '<span class="sub">—</span>'; }
  const ok = rs.filter(r => r.status === 'ok').length, inf = rs.filter(r => r.status === 'inferred').length, sus = rs.filter(r => r.status === 'suspicious').length;
  return `${rs.length} 筆：正常 ${ok}${inf ? `・推算 ${inf}` : ''}${sus ? `・<span class="warn">可疑 ${sus}</span>` : ''}・可計入 ${rs.filter(counted).length}
    <div class="sub">${EXIST[a.exist] || ''}・最後確認 ${esc(a.last_seen)}・UID ${esc(a.uid)}・${[...new Set(rs.map(r => r.source))].map(esc).join('、')}</div>`;
}

function sortKey(a, rs) {
  switch (WH.sort) {
    case 'name': return pieceName(a) || '';
    case 'main': return STAT[a.main_id] || '~';
    case 'init': return a.init_subs || 0;
    case 'level': return a.level ?? -1;
    case 'score': return score(a);
    case 'detail': return rs.length;
  }
  return 0;
}

function artifacts() {
  const m = byArtifact();
  // 套裝、部位在上方共用的篩選（recs() 已經套用）
  const list = arts().filter(a => m[a.id] && (WH.showGone || a.exist === 'present'));
  WH.listN = list.length;
  const cmp = (x, y) => { const a = sortKey(x, m[x.id]), b = sortKey(y, m[y.id]); return (a < b ? -1 : a > b ? 1 : 0) * WH.dir || (score(y) - score(x)) || ((y.level ?? 0) - (x.level ?? 0)); };
  const row = a => `<tr class="art${a.exist !== 'present' ? ' gone' : ''}" data-id="${a.id}"><td><div class="nm">${pieceIcon(a, 36)}<div>${esc(pieceName(a) || '（未讀到名稱）')}${a.elixir ? ' <span class="tag">祝聖</span>' : ''}${a.locked ? ' <span class="tag ok">上鎖</span>' : ''}${a.exist !== 'present' ? ` <span class="tag">${EXIST[a.exist]}</span>` : ''}<div class="sub">${esc(setName(a) || '未知套裝')}</div></div></div></td>
    <td>${STAT[a.main_id] || '<span class="sub">?</span>'}</td><td class="num">${a.init_subs || '?'}</td><td class="num">+${a.level ?? '?'}</td>
    <td>${subs(a.subs)}</td><td class="num">${WH.pick.size ? score(a).toFixed(1) : '<span class="sub">—</span>'}</td><td>${detailCell(a, m[a.id])}</td></tr>`;
  const head = `<tr>${COLS.map(([k, l, ns]) => ns ? `<th>${l}</th>` : `<th class="sortable${WH.sort === k ? ' on' : ''}${['init','level','score'].includes(k) ? ' num' : ''}" data-k="${k}">${l}${WH.sort === k ? (WH.dir > 0 ? ' ▲' : ' ▼') : ''}</th>`).join('')}</tr>`;

  const chips = SCORE_STATS.map(s => `<button class="chip${WH.pick.has(s) ? ' on' : ''}" data-s="${s}">${STAT[s]}</button>`).join('');
  const views = VIEWS.map(([k, l]) => `<button class="seg${WH.view === k ? ' on' : ''}" data-v="${k}">${l}</button>`).join('');
  document.getElementById('artifacts').innerHTML = `
    <div class="ctl"><span class="lbl">詞條分數</span>${chips}${WH.pick.size ? '<button class="chip clear" data-s="">清除</button>' : ''}</div>
    <div class="ctl"><span class="lbl">詳細數據</span><span class="segs">${views}</span>
      <label class="sub"><input type="checkbox" id="gone" ${WH.showGone ? 'checked' : ''}> 顯示已消耗與已封存</label></div>
    <p class="note">分數＝所選詞條的數值 ÷ 該詞條平均單次成長值，加總（待激活的不算）。點表頭排序，點任一件看詳細資料。共 ${list.length} 件。</p>
    ${list.length ? `<div class="tw"><table><thead>${head}</thead><tbody>${list.sort(cmp).map(row).join('')}</tbody></table></div>` : '<div class="empty">沒有符合篩選的聖遺物</div>'}`;
  const root = document.getElementById('artifacts');
  root.querySelectorAll('.chip[data-s]').forEach(b => b.onclick = () => { const s = b.dataset.s; if (!s) WH.pick.clear(); else WH.pick.has(s) ? WH.pick.delete(s) : WH.pick.add(s);
    if (WH.pick.size) { WH.sort = 'score'; WH.dir = -1; } else if (WH.sort === 'score') WH.sort = 'level'; artifacts(); });
  root.querySelectorAll('.seg').forEach(b => b.onclick = () => { WH.view = b.dataset.v; artifacts(); });
  root.querySelector('#gone').onchange = e => { WH.showGone = e.target.checked; artifacts(); };
  root.querySelectorAll('th.sortable').forEach(th => th.onclick = () => { const k = th.dataset.k; WH.dir = WH.sort === k ? -WH.dir : (['name','main'].includes(k) ? 1 : -1); WH.sort = k; artifacts(); });
  root.querySelectorAll('tr.art').forEach(tr => tr.onclick = () => openArt(+tr.dataset.id));
}

// ── 單件詳細 ───────────────────────────────────────────
function openArt(id) {
  const a = artById[id], rs = byArtifact()[id] || [], locks = (DATA.locks || {})[id] || [];
  const growth = (a.subs || []).map(x => `<tr><td>${sub(x)}</td><td class="num">${x.count ?? '?'}</td><td class="num">${(x.k || []).join('／') || '?'}</td>
    <td class="num">${x.pending ? '—' : (x.value / AVG[x.stat]).toFixed(2)}</td></tr>`).join('');
  const block = r => {
    const p = r.payload, head = `<div class="ev"><b>${KIND[r.kind] || r.kind}</b> ${r.kind === 'acquire' ? (SRC[r.note] || '') : ''}
      <span class="sub">${esc(r.at_hour)}・${esc(r.source)} ${r.video_t.toFixed(1)}s・${r.level_from === r.level_to ? '+' + r.level_to : `+${r.level_from} → +${r.level_to}`}</span> ${status(r)} ${upl(r)} ${repCell(r)}</div>`;
    if (r.kind === 'enhance') {
      const steps = (p.steps || []).map(s => `<tr><td>+${s.level}</td><td>${subs(s.subs.filter(x => x.stat))}</td></tr>`).join('');
      return head + `<div class="evb"><div class="ba"><div><div class="sub">強化前</div>${subs(p.before)}</div><div><div class="sub">強化後</div>${subs(p.after, p.before)}</div></div>
        ${steps ? `<div class="sub" style="margin-top:8px">逐門檻</div><table class="mini">${steps}</table>` : ''}</div>`;
    }
    if (r.kind === 'reshape') return head + `<div class="evb">選 ${(p.pair || []).map(s => STAT[s]).join('＋')}・保底 ${p.guarantee}・選中命中 ${p.pair_hits}・啟聖之塵 ${p.dust ?? '?'}・選擇 ${keptTxt(p)}
      <div class="ba"><div><div class="sub">重塑前</div>${subs(p.before)}</div><div><div class="sub">重塑結果</div>${subs(p.after)}</div></div></div>`;
    return head + `<div class="evb">${subs(p.subs)}</div>`;
  };
  document.getElementById('modal-body').innerHTML = `
    <div class="mh">${pieceIcon(a, 72)}<div><h2 style="margin:0">${esc(pieceName(a) || '（未讀到名稱）')}</h2>
      <div class="sub">${esc(setName(a) || '未知套裝')}・${SLOT[a.slot] || '?'}・${STAT[a.main_id] || '主詞條未讀到'}・+${a.level ?? '?'}・初始 ${a.init_subs || '?'} 詞${a.elixir ? '・祝聖之霜' : ''}</div>
      <div class="sub">${EXIST[a.exist] || ''}${a.locked != null ? (a.locked ? '・上鎖' : '・未鎖') : ''}・UID ${esc(a.uid)}・首次 ${esc(a.first_seen)}・最後確認 ${esc(a.last_seen)}</div></div></div>
    <h3>目前副詞條</h3><table class="mini"><thead><tr><th>副詞條</th><th class="num">命中</th><th class="num">可能檔位數</th><th class="num">成長值</th></tr></thead><tbody>${growth}</tbody></table>
    <p class="note">成長值＝數值 ÷ 平均單次成長值（約等於「相當於幾次平均成長」）。可能檔位數＝數值能拆成幾個檔位相加（含初始那一次）。</p>
    <h3>紀錄（${rs.length} 筆）</h3>${rs.map(block).join('')}
    ${locks.length ? `<h3>鎖頭（${locks.length} 次）</h3><table class="mini">${locks.map(l => `<tr><td>${esc(l.at.replace('T', ' '))}</td><td>${l.locked ? '上鎖' : '解鎖'}</td></tr>`).join('')}</table>` : ''}
    <h3>分析</h3><p class="note">成長值分布、與同部位／同主詞條的比較等，資料累積後放在這裡。</p>`;
  const dlg = document.getElementById('modal');
  dlg.showModal();
  dlg.scrollTop = 0;
}

// 詳情卡紀錄：取得（含查看）與消耗（合成台、強化素材）分開兩個分頁（2026-12-05）
function cardRows(kinds) {
  return byTime(recs().filter(r => kinds.includes(r.kind))).map(r => {
    const a = artById[r.artifact_id];
    return `<tr><td>${esc(r.at_hour)}<div class="sub">${esc(r.source)} ${r.video_t.toFixed(1)}s</div></td><td>${KIND[r.kind]}${r.kind === 'acquire' ? `<div class="sub">${SRC[r.note] || ''}</div>` : ''}</td>
      <td>${name(a)}</td><td>${STAT[a && a.main_id] || esc(r.payload.main)}</td><td>+${r.level_to}</td><td>${subs(r.payload.subs)}</td><td>${status(r)}</td><td>${upl(r)}</td><td>${repCell(r)}</td></tr>`;
  });
}
const CARD_HEAD = [['時間'], ['類型'], ['聖遺物'], ['主詞條'], ['等級'], ['副詞條'], ['狀態'], ['統計'], ['']];

function acquire() {
  document.getElementById('acquire').innerHTML = `<p class="note">詳情卡紀錄：取得、查看。灰字＝待激活的第 4 條。</p>` +
    table(CARD_HEAD, cardRows(['acquire', 'bag_view', 'other']));
}

function consume() {
  document.getElementById('consume').innerHTML = `<p class="note">被消耗的聖遺物：放進合成台、當強化素材時讀到的詳情卡。灰字＝待激活的第 4 條。</p>` +
    table(CARD_HEAD, cardRows(['synth_consume', 'enhance_fodder']));
}

/* 詞條命中率（2026-12-16）：按每件聖遺物自己的詞條算，不是整體統計。
   每次升級（每 4 級一次，3 詞條解鎖第 4 條那次不算）都在這件的 4 條副詞條中選 1 條，所以這件有的每一條都得到 1 次「機會」。
   命中率＝命中次數 ÷ 機會；理論上每條都是 25%。直接比各詞條的命中次數會有偏差：有雙爆的聖遺物比較常被拿去強化，雙爆自然命中最多。
   命中次數讀圓圈數字（count）的增加；數字讀不到、變少，或合計和等級算出的升級次數對不上的紀錄不算。 */
function rollHits(r) {
  const p = r.payload, b = p.before || [], a = p.after || [];
  if (b.length !== 4 || a.length !== 4 || b.some((x, i) => !x.stat || a[i].stat !== x.stat)) return null;
  if ([...a, ...b].some(x => typeof x.count !== 'number')) return null;
  const d = a.map((x, i) => x.count - b[i].count);
  if (d.some(n => n < 0)) return null;
  const rolls = Math.floor(r.level_to / 4) - Math.floor(r.level_from / 4) - (b.some(x => x.pending) ? 1 : 0);
  if (rolls <= 0 || d.reduce((x, y) => x + y, 0) !== rolls) return null;
  return {rolls, hits: Object.fromEntries(b.map((x, i) => [x.stat, d[i]]))};
}

function hitRate(E) {
  const st = {};
  let used = 0;
  for (const r of E) {
    const h = rollHits(r);
    if (!h) continue;
    used++;
    for (const [k, n] of Object.entries(h.hits)) { st[k] = st[k] || {hit: 0, chance: 0}; st[k].hit += n; st[k].chance += h.rolls; }
  }
  const rows = Object.entries(st).sort((x, y) => y[1].chance - x[1].chance).map(([k, v]) => {
    const rate = v.hit / v.chance, diff = rate - 0.25;
    return `<tr><td>${STAT[k] || k}</td><td class="num">${v.hit}</td><td class="num">${v.chance}</td><td class="num">${(100 * rate).toFixed(1)}%</td>
      <td class="num">${diff >= 0 ? '+' : ''}${(100 * diff).toFixed(1)}%</td></tr>`;
  });
  return `<h2>詞條命中率<span class="sub">按每件聖遺物自己的詞條計算，理論上每條都是 25%</span></h2>
    <p class="note">每次升級（每 4 級一次，3 詞條解鎖第 4 條那次不算）會在這件的 4 條副詞條中選 1 條，這件有的每一條都算 1 次機會。命中率＝命中次數 ÷ 機會。
    不直接比命中次數，是因為有雙爆的聖遺物比較常被拿去強化，雙爆的命中次數自然最多。採用 ${used} / ${E.length} 筆強化（命中次數讀不到或對不上的不算）。</p>` +
    table([['詞條'], ['命中','num'], ['機會','num'], ['命中率','num'], ['與 25% 差','num']], rows);
}

function enhance() {
  const rows = byTime(recs().filter(r => r.kind === 'enhance')).map(r => {
    const a = artById[r.artifact_id], p = r.payload;
    const steps = (p.steps || []).map(s => `<tr class="steps"><td>+${s.level}</td><td>${subs(s.subs.filter(x => x.stat))}</td></tr>`).join('');
    return `<tr><td>${esc(r.at_hour)}<div class="sub">${esc(r.source)} ${r.video_t.toFixed(1)}s</div></td><td>${name(a)}</td><td>${p.init_subs || '?'} 詞</td>
      <td>+${r.level_from}<span class="arrow">→</span>+${r.level_to}</td><td>${subs(p.before)}</td><td>${subs(p.after, p.before)}</td>
      <td>${steps ? `<details><summary>${(p.steps || []).length} 個門檻</summary><table>${steps}</table></details>` : '<span class="sub">—</span>'}</td>
      <td>${status(r)}</td><td>${upl(r)}</td><td>${repCell(r)}</td></tr>`;
  });
  document.getElementById('enhance').innerHTML = `<p class="note">圓圈數字＝該條累計命中次數；金色＝這次強化有增加的詞條。門檻＝逐步強化時每一步的結果。</p>` +
    table([['時間'], ['聖遺物'], ['初始'], ['等級'], ['強化前'], ['強化後'], ['逐門檻'], ['狀態'], ['統計'], ['']], rows);
}

function reshape() {
  const rows = byTime(recs().filter(r => r.kind === 'reshape')).map(r => {
    const a = artById[r.artifact_id], p = r.payload;
    return `<tr><td>${esc(r.at_hour)}<div class="sub">${esc(r.source)} ${r.video_t.toFixed(1)}s</div></td><td>${name(a)}</td>
      <td>${(p.pair || []).map(s => STAT[s]).join('＋')}</td><td class="num">${p.guarantee ?? '?'}</td><td class="num">${p.pair_hits}</td><td class="num">${p.dust ?? '?'}</td>
      <td>${subs(p.before)}</td><td>${subs(p.after)}</td><td>${keptTxt(p)}</td><td>${status(r)}</td><td>${upl(r)}</td><td>${repCell(r)}</td></tr>`;
  });
  document.getElementById('reshape').innerHTML = table([['時間'], ['聖遺物'], ['選擇的兩條'], ['保底','num'], ['選中命中','num'], ['啟聖之塵','num'], ['重塑前'], ['重塑結果'], ['選擇'], ['狀態'], ['統計'], ['']], rows);
}

// 共用篩選的套裝、部位（2026-12-26）：套裝的件數＝符合其他篩選的聖遺物件數；選了的套裝即使是 0 件也留著，才能取消
function filterBar() {
  const setN = {}, seen = new Set();
  recs(true).forEach(r => { if (seen.has(r.artifact_id)) return; seen.add(r.artifact_id); const k = artSet(r); setN[k] = (setN[k] || 0) + 1; });
  WH.sets.forEach(k => setN[k] = setN[k] || 0);
  const nameOf = sid => setName(DATA.artifacts.find(a => String(a.set_id || 0) === sid)) || '未知套裝';
  const chips = Object.entries(setN).sort((x, y) => y[1] - x[1]).map(([sid, n]) =>
    `<button class="setchip${WH.sets.has(sid) ? ' on' : ''}" data-set="${sid}" title="${esc(nameOf(sid))}">${icon(+sid || 0, 28)}<span>${esc(nameOf(sid))}</span><span class="sub">${n}</span></button>`).join('');
  const fs = document.getElementById('f_sets'), fl = document.getElementById('f_slots');
  fs.innerHTML = `<span class="lbl">套裝</span><button class="chip${WH.sets.size ? '' : ' on'}" data-set="">全部</button>${chips}`;
  fl.innerHTML = `<span class="lbl">部位</span>` + [['', '全部'], ...SLOTS.map(s => [s, SLOT[s]])].map(([k, l]) =>
    `<button class="chip${WH.slot === k ? ' on' : ''}" data-slot="${k}">${l}</button>`).join('');
  fs.querySelectorAll('[data-set]').forEach(b => b.onclick = () => { const k = b.dataset.set; if (!k) WH.sets.clear(); else WH.sets.has(k) ? WH.sets.delete(k) : WH.sets.add(k); render(); });
  fl.querySelectorAll('[data-slot]').forEach(b => b.onclick = () => { WH.slot = b.dataset.slot; render(); });
}

const WKINDS = {acquire: ['acquire', 'bag_view', 'other'], consume: ['synth_consume', 'enhance_fodder'], enhance: ['enhance'], reshape: ['reshape']};
function render() {
  setIcons();
  filterBar(); overview(); artifacts(); acquire(); consume(); enhance(); reshape();
  const R = recs(), on = filtering();
  document.getElementById('f_count').textContent = on ? `符合 ${R.length} 筆` : '';
  document.getElementById('f_clear').hidden = !on;
  // 子分頁標籤上的筆數（取得只算五星取得，不含查看）
  const n = {acquire: R.filter(r => r.kind === 'acquire').length, consume: R.filter(r => WKINDS.consume.includes(r.kind)).length,
    enhance: R.filter(r => r.kind === 'enhance').length, reshape: R.filter(r => r.kind === 'reshape').length,
    artifacts: WH.listN};
  document.querySelectorAll('#wtabs button').forEach(b => { const k = b.dataset.id; b.innerHTML = esc(WTABS.find(t => t[0] === k)[1]) + (k in n ? `<span class="sub"> ${n[k]}</span>` : ''); });
}

/* ── 報錯（計畫書 6.2.1）：本地隱藏、不計入統計；紀錄已上傳的話一併送到伺服器 ── */
const LIVE_PAGE = location.protocol.startsWith('http');
async function postTool(path, body) {
  const r = await fetch(path, {method: 'POST', headers: {'Content-Type': 'application/json', 'X-Tool': '1'}, body: JSON.stringify(body)});
  if (!r.ok) throw new Error(r.status);
  return r.json();
}
async function refreshData() {
  try { DATA = await (await fetch('/api/data')).json(); artById = Object.fromEntries(DATA.artifacts.map(a => [a.id, a])); await loadShotIdx(false); render(); } catch (e) {}
}
async function loadShotIdx(draw = true) {
  if (!LIVE_PAGE) return;
  try { SHOTIDX = (await (await fetch('/api/shots/index')).json()).index || {}; if (draw) render(); } catch (e) {}
}
/* 查看紀錄對應的截圖（2026-12-03）：開「保留截圖」時，可以拿截圖和讀到的內容手動對照 */
async function openShots(id) {
  const r = DATA.records.find(x => x.id === id);
  if (!r) return;
  const a = artById[r.artifact_id], p = r.payload || {};
  const read = r.kind === 'enhance' ? `<div class="ba"><div><div class="sub">強化前</div>${subs(p.before)}</div><div><div class="sub">強化後</div>${subs(p.after, p.before)}</div></div>`
    : r.kind === 'reshape' ? `<div class="ba"><div><div class="sub">重塑前</div>${subs(p.before)}</div><div><div class="sub">重塑結果</div>${subs(p.after)}</div></div>`
    : subs(p.subs);
  const dlg = document.getElementById('modal');
  document.getElementById('modal-body').innerHTML = `<h2 style="margin-top:0">紀錄 #${id} 的截圖</h2>
    <p class="sub">${esc(KIND[r.kind] || r.kind)}・${esc(r.at_hour)}${a ? '・' + esc(pieceName(a) || '（未讀到名稱）') + '（' + (SLOT[a.slot] || '?') + '）' : ''}・${status(r)}</p>
    <h3>讀到的內容</h3>${read}
    <h3>對應的截圖</h3><div id="shotmain" class="sub">讀取中…</div>
    <div id="shotmore"></div>
    <div class="btns">${r.report ? '' : `<button class="btn" data-rep="${id}">這筆讀錯了，報錯</button>`}</div>`;
  dlg.showModal(); dlg.scrollTop = 0;
  try {
    const d = await (await fetch('/api/report/shots?record=' + id)).json();
    const main = d.shots.filter(x => x.main), more = d.shots.filter(x => !x.main);
    const big = x => `<figure class="shotbig"><a href="/shot?name=${encodeURIComponent(x.name)}" target="_blank" rel="noopener"><img loading="lazy" src="/shot?name=${encodeURIComponent(x.name)}" alt="截圖 ${esc(x.time)}"></a>
      <figcaption class="sub">${esc(x.time)}・${esc(SV(x.kind))}</figcaption></figure>`;
    document.getElementById('shotmain').outerHTML = main.length
      ? `<p class="note">${main.length > 1 && CARD_KINDS.has(r.kind) ? '這筆是舊紀錄，沒有記下是哪一張，列出紀錄時間前 15 秒內的卡片截圖。' : ''}點圖片可以在新分頁看原尺寸。</p>${main.map(big).join('')}`
      : '<p class="sub">找不到對應的截圖（可能已超過保留期限被刪除）。</p>';
    if (more.length) document.getElementById('shotmore').innerHTML = `<details><summary>前後其他截圖（${more.length} 張）</summary><div class="shots">${more.map(x =>
      `<a href="/shot?name=${encodeURIComponent(x.name)}" target="_blank" rel="noopener" class="shotthumb"><img loading="lazy" src="/shot?name=${encodeURIComponent(x.name)}" alt="截圖 ${esc(x.time)}"><span class="cap">${esc(x.time)}・${esc(SV(x.kind))}</span></a>`).join('')}</div></details>`;
  } catch (e) { document.getElementById('shotmain').textContent = '讀不到截圖清單。'; }
}
const CARD_KINDS = new Set(['acquire', 'synth_consume', 'enhance_fodder', 'bag_view', 'other']);
async function openReport(id) {
  if (!LIVE_PAGE) { alert('請在統計工具開著時，從工具的主畫面（http://127.0.0.1:8770/）報錯。'); return; }
  const r = DATA.records.find(x => x.id === id);
  const a = r && artById[r.artifact_id];
  const dlg = document.getElementById('modal');
  document.getElementById('modal-body').innerHTML = `<div class="repform"><h2 style="margin-top:0">報錯：紀錄 #${id}</h2>
    <p class="sub">${esc(KIND[r.kind] || r.kind)}・${esc(r.at_hour)}${a ? '・' + esc(pieceName(a) || '') + '（' + (SLOT[a.slot] || '?') + '）' : ''}</p>
    <p>哪裡讀錯了？請寫出正確的內容，例如「暴擊率應該是 3.9%，讀成 3.1%」。</p>
    <textarea id="repdesc" maxlength="1000" placeholder="錯誤描述（必填）"></textarea>
    <h3>附上截圖（選填，最多 4 張）</h3><div id="repshots" class="sub">讀取中…</div>
    <p class="sub">報錯後，這筆紀錄會在本地隱藏、不計入本地統計，之後可以撤回。如果這筆已經上傳，報錯會一併送到伺服器等人工審核；附圖送出前會自動塗掉右下角的 UID。</p>
    <div class="btns"><button class="btn primary" id="repgo">送出報錯</button><button class="btn" id="repno">取消</button></div></div>`;
  dlg.showModal(); dlg.scrollTop = 0;
  document.getElementById('repno').onclick = () => dlg.close();
  const picked = new Set();
  try {
    const d = await (await fetch('/api/report/shots?record=' + id)).json();
    const box = document.getElementById('repshots');
    if (!d.shots.length) box.textContent = '這段時間沒有保留的截圖（要先在「運作」打開「保留截圖」才會有）。';
    else {
      box.className = 'shots';
      box.innerHTML = d.shots.map(x => `<label data-n="${esc(x.name)}"><img loading="lazy" src="/shot?name=${encodeURIComponent(x.name)}" alt="截圖 ${esc(x.time)}">
        <input type="checkbox"><span class="cap">${esc(x.time)}・${esc(SV(x.kind))}</span></label>`).join('');
      box.querySelectorAll('label').forEach(l => l.querySelector('input').onchange = e => {
        if (e.target.checked && picked.size >= 4) { e.target.checked = false; alert('最多 4 張'); return; }
        e.target.checked ? picked.add(l.dataset.n) : picked.delete(l.dataset.n);
        l.classList.toggle('on', e.target.checked);
      });
    }
  } catch (e) { document.getElementById('repshots').textContent = '讀不到截圖清單。'; }
  document.getElementById('repgo').onclick = async () => {
    const desc = document.getElementById('repdesc').value.trim();
    if (!desc) { alert('請填寫錯誤描述'); return; }
    try {
      const res = await postTool('/api/report', {record: id, desc, images: [...picked]});
      if (res.ok === false) { alert(SV(res.error)); return; }
      dlg.close(); refreshData();
    } catch (e) { alert('工具沒有回應：' + e.message); }
  };
}
document.addEventListener('click', async e => {
  const rep = e.target.closest('[data-rep]'), wd = e.target.closest('[data-wd]'), sh = e.target.closest('[data-shot]');
  if (sh) { e.stopPropagation(); openShots(+sh.dataset.shot); }
  else if (rep) { e.stopPropagation(); openReport(+rep.dataset.rep); }
  else if (wd) {
    e.stopPropagation();
    if (!LIVE_PAGE) { alert('請在統計工具開著時操作。'); return; }
    if (!confirm('撤回這筆報錯？紀錄會恢復顯示並計入統計；已送到伺服器的報錯也會一併撤回。')) return;
    try { const r = await postTool('/api/report/withdraw', {record: +wd.dataset.wd}); if (r.ok === false) alert(SV(r.error)); else { document.getElementById('modal').close(); refreshData(); } }
    catch (err) { alert('工具沒有回應：' + err.message); }
  }
}, true);
document.getElementById('showrep').onchange = e => { showRep = e.target.checked; render(); };
// 網站登入（2026-12-09 移到頂端列，註冊後才顯示）與工作人員名單
document.getElementById('bUpLogin').onclick = async () => {
  const el = document.getElementById('upcode'), code = el.value.trim();
  if (!code) return;
  if (!confirm(`確認讓 sywdatalab.com 用短碼 ${code.toUpperCase()} 登入你的帳號？
只在你自己正在登入網站時確認。`)) return;
  const r = await upAct('login', {code});
  if (r) { el.value = ''; alert('已確認，網站那邊會自動登入。'); }
};
const uil = document.getElementById('uilang');
uil.value = UILANG;
uil.onchange = async () => {
  if (!LIVE_PAGE) return;
  try { await postTool('/api/ui_lang', {lang: uil.value}); location.reload(); } catch (e) { alert('工具沒有回應：' + e.message); }
};
document.getElementById('upcode').onkeydown = e => { if (e.key === 'Enter') document.getElementById('bUpLogin').click(); };
document.getElementById('tbcredits').onclick = e => {
  e.preventDefault();
  document.getElementById('modal-body').innerHTML = `<h2 style="margin-top:0">工作人員</h2>
    <dl class="credits"><dt>製作</dt><dd>Claude、一個杯子</dd><dt>協助測試</dt><dd>天才沫大王、不要再吃了(悲、Prinnr</dd></dl>
    <p class="sub">聖遺物數據實驗室・<a href="https://sywdatalab.com/__HOME__" target="_blank" rel="noopener">sywdatalab.com ↗</a></p>`;
  document.getElementById('modal').showModal();
};
(function setupFilters() {
  const LN = {'zh-Hans': '簡體中文', 'zh-Hant': '繁體中文', en: '英文', ja: '日文', ko: '韓文'};
  const opts = (id, vals, label) => { const el = document.getElementById(id);
    vals.forEach(v => el.add(new Option(v === NONE ? '未記錄（0.5.14 以前）' : label(v), v))); };
  const uniq = k => [...new Set(DATA.records.map(r => r[k] || NONE))].sort((a, b) => a === NONE ? 1 : b === NONE ? -1 : b.localeCompare(a, undefined, {numeric: true}));
  opts('f_tool', uniq('tool'), v => v);
  opts('f_lang', uniq('lang'), v => LN[v] || v);
  const clear = document.getElementById('f_clear');
  const sync = () => {
    for (const k in FILTER) FILTER[k] = document.getElementById('f_' + k).value;
    render();
  };
  for (const k in FILTER) document.getElementById('f_' + k).onchange = sync;
  // 日期欄的範圍限制在有紀錄的日子
  const days = DATA.records.map(r => r.at_hour.slice(0, 10)).sort();
  if (days.length) for (const k of ['from', 'to']) { const el = document.getElementById('f_' + k); el.min = days[0]; el.max = days[days.length - 1]; }
  clear.onclick = () => {
    for (const k in FILTER) document.getElementById('f_' + k).value = '';
    WH.sets.clear(); WH.slot = ''; uid = '全部'; showRep = false;
    document.getElementById('uid').value = '全部'; document.getElementById('showrep').checked = false;
    sync();
  };
})();
const sel = document.getElementById('uid');
['全部', ...DATA.uids.map(u => u.uid)].forEach(u => sel.add(new Option(u === '全部' ? '全部 UID' : u, u)));
sel.onchange = () => { uid = sel.value; render(); };
const nav = document.getElementById('tabs');
function showTab(id) {
  nav.querySelectorAll('button').forEach(x => x.className = x.dataset.id === id ? 'on' : '');
  document.querySelectorAll('main > section').forEach(s => s.classList.toggle('on', s.id === id));
  try { sessionStorage.setItem('tab', id); } catch (e) {}
}
TABS.forEach(([id, label]) => { const b = document.createElement('button'); b.textContent = label; b.dataset.id = id;
  b.onclick = () => showTab(id); nav.appendChild(b); });
const wnav = document.getElementById('wtabs');
function showSub(id) {
  wnav.querySelectorAll('button').forEach(b => b.classList.toggle('on', b.dataset.id === id));
  document.querySelectorAll('#wh .wsub').forEach(x => x.classList.toggle('on', x.id === id));
  try { sessionStorage.setItem('wsub', id); } catch (e) {}
}
WTABS.forEach(([id, label]) => { const b = document.createElement('button'); b.className = 'slottab'; b.textContent = label; b.dataset.id = id;
  b.onclick = () => showSub(id); wnav.appendChild(b); });
let startTab = 'wh', startSub = 'overview';
try { startTab = sessionStorage.getItem('tab') || startTab; startSub = sessionStorage.getItem('wsub') || startSub; } catch (e) {}
if (WTABS.some(t => t[0] === startTab)) { startSub = startTab; startTab = 'wh'; }   // 0.6.15 以前存的是舊的分頁名稱
showTab(TABS.some(t => t[0] === startTab) ? startTab : 'wh');
showSub(WTABS.some(t => t[0] === startSub) ? startSub : 'overview');
const meta = () => document.getElementById('meta').textContent = `${DATA.sources.length} 個來源・${DATA.uids.length} 個 UID・資料時間 ${DATA.generated}`;
meta();
render();

/* ── 運作：本地讀字（OCR）的狀態、工作日誌與控制 ──
   頁面由工具本身（http://127.0.0.1）提供時才能連線；直接打開 html 檔只有說明。 */
const LIVE = location.protocol.startsWith('http');
const RUN = { rev: null, since: 0, lines: [], st: null, follow: true, busy: false, lastData: 0 };
const LAMP = {'記錄中': 'ok', '已停止': 'paused', '錯誤': 'warn', '正在儲存…': 'busy', '等待原神': ''};  // i18n:keep
const ENG = {idle: '平常（找詳情卡、W/S 圖示）', page: '強化／重塑頁', burst: '強化結果（全速）'};
async function api(path, body) {
  const r = await fetch(path, body === undefined ? {} : {method: 'POST', headers: {'Content-Type': 'application/json', 'X-Tool': '1'}, body: JSON.stringify(body)});
  if (!r.ok) throw new Error(r.status);
  return r.json();
}
function runSkeleton() {
  const el = document.getElementById('run');
  if (!LIVE) {
    el.innerHTML = `<div class="kv"><span class="k">狀態</span><span>這份頁面是直接打開的檔案，看不到本地讀字的運作情況。</span>
      <span class="k">怎麼開</span><span>雙擊「聖遺物統計工具.exe」（0.5.15 以前是「啟動統計工具.bat」），工具會在背景執行並自動打開這個頁面（網址 http://127.0.0.1:8770/）。</span></div>`;
    return;
  }
  el.innerHTML = `<div class="runhead"><span class="lamp" id="rl"></span><span class="big" id="rmode">連線中…</span><span class="sub" id="rerr"></span></div>
    <div class="kv" id="rkv"></div>
    <div class="btns">
      <button class="btn" id="bBoot" title="開機登入 Windows 後在背景自動啟動工具（不打開主畫面），玩原神時不用先手動開工具"></button>
      <button class="btn" id="bShots" title="每張送去讀字的畫面都另存一份，檔名含秒數與種類，可以對照工作日誌檢查。有開啟上傳時，讀取不完整的紀錄會自動附上對應截圖（UID 已塗掉）。最多保留 14 天、總量 2 GB，較舊的自動刪除（報錯用到的截圖會保留）"></button>
      <button class="btn" id="bShotDir">開啟截圖資料夾</button>
      <button class="btn" id="bWin"></button>
      <button class="btn" id="bLogDir">開啟日誌資料夾</button>
      <label class="sub" title="遊戲介面的語言決定用哪個辨識模型。自動判斷會依畫面上的文字（例如「获得／獲得」）切換">遊戲介面語言 <select id="rlang"></select></label>
      <button class="btn" id="bQuit" style="margin-left:auto">結束工具</button>
    </div>
    <div class="upbox"><h2>上傳</h2><div id="upmain">讀取中…</div></div>
    <div class="logtools"><h2>工作日誌</h2><label class="sub"><input type="checkbox" id="rfollow" checked> 自動捲到最新</label></div>
    <div class="logbox" id="rlog"></div>`;
  const act = (path, body) => async () => { try { await api(path, body()); poll(); } catch (e) { alert('工具沒有回應：' + e.message); } };
  document.getElementById('bShots').onclick = act('/api/shots', () => ({on: !RUN.st.shots}));
  document.getElementById('bBoot').onclick = act('/api/autostart', () => ({on: !(RUN.st.autostart || {}).on}));
  document.getElementById('bShotDir').onclick = act('/api/open', () => ({what: 'shots'}));
  document.getElementById('bLogDir').onclick = act('/api/open', () => ({what: 'logs'}));
  document.getElementById('bWin').onclick = act('/api/window', () => ({show: !RUN.st.window}));
  document.getElementById('bQuit').onclick = () => { if (confirm('結束工具？會先等背景讀字做完、把資料存好再關閉。')) act('/api/quit', () => ({}))(); };
  document.getElementById('rfollow').onchange = e => RUN.follow = e.target.checked;
  document.getElementById('rlang').onchange = e => act('/api/lang', () => ({lang: e.target.value}))();
}
const LANGNAME = (l, code) => SV((l.choices.find(c => c.code === code) || {name: code}).name);
function runRender(st) {
  document.getElementById('runchip').hidden = false;
  document.getElementById('runlamp').className = 'lamp ' + (st ? LAMP[st.mode] ?? '' : 'warn');
  document.getElementById('runtxt').textContent = st ? `本地讀字：${SV(st.mode)}` : '本地讀字：工具未執行';
  if (!st) {
    document.getElementById('rmode').textContent = '工具沒有在執行';
    document.getElementById('rl').className = 'lamp warn';
    document.getElementById('rerr').textContent = '請雙擊「聖遺物統計工具.exe」重新啟動';
    document.querySelectorAll('#run > .btns .btn').forEach(b => b.disabled = true);
    return;
  }
  document.querySelectorAll('#run > .btns .btn').forEach(b => b.disabled = st.mode === '正在儲存…');  // i18n:keep
  document.getElementById('rl').className = 'lamp ' + (LAMP[st.mode] ?? '');
  document.getElementById('rmode').textContent = SV(st.mode);
  document.getElementById('rerr').textContent = st.error ? '錯誤：' + SV(st.error) : '';
  const e = st.engine, c = st.counts;
  const rows = [['原神視窗', SV(st.game)], ['引擎狀態', e ? (ENG[e.state] || e.state) + (e.screen ? `（介面：${SV(e.screen)}）` : '') : '—'], ['檢查速度', e ? `每秒 ${e.fps.toFixed(0)} 幀` + (e.why ? `（${SV(e.why)}）` : '') : '—'],
    ['背景讀字', e ? `排隊 ${e.queue} 件${e.queue >= 10 ? '（落後中）' : ''}・已完成 ${e.done} 件・累計 ${e.busy.toFixed(0)} 秒` : '—'],
    ['介面語言', st.lang ? (LANGNAME(st.lang, st.lang.current) + (st.lang.setting === 'auto' ? '（自動判斷）' : '（手動設定）')) : '—'],
    ['UID', st.uid || '尚未讀到'], ['本次紀錄', c ? `詳情卡 ${c.card}・鎖頭變化 ${c.lock}・強化 ${c.enhance}・重塑 ${c.reshape}` : '—'],
    ['保留截圖', st.shots ? `開啟・本次已存 ${st.shot_count} 張（${st.shot_dir}）・最多保留 14 天、2 GB，較舊的自動刪除・紀錄旁的「截圖」可以對照讀出那筆的畫面` : '關閉'], ['狀態視窗', st.window ? '顯示中' : '隱藏（在背景執行）'],
    ['開機自動啟動', !st.autostart ? '—' : !st.autostart.available ? '這個執行方式不支援（只有正式安裝的工具會設定）'
      : st.autostart.error ? '設定失敗：' + st.autostart.error : st.autostart.on ? '開啟・登入 Windows 後在背景啟動' : '關閉']];
  document.getElementById('rkv').innerHTML = rows.map(([k, v]) => `<span class="k">${k}</span><span class="${k === '背景讀字' && e && e.queue >= 10 ? 'warn' : ''}">${esc(v)}</span>`).join('');
  const bShots = document.getElementById('bShots');
  bShots.textContent = st.shots ? '保留截圖：開' : '保留截圖：關';
  bShots.className = 'btn' + (st.shots ? ' on' : '');
  const bBoot = document.getElementById('bBoot'), boot = st.autostart || {};
  bBoot.hidden = !boot.available;
  bBoot.textContent = boot.on ? '開機自動啟動：開' : '開機自動啟動：關';
  bBoot.className = 'btn' + (boot.on ? ' on' : '');
  document.getElementById('bWin').textContent = st.window ? '隱藏狀態視窗' : '顯示狀態視窗';
  const sel = document.getElementById('rlang');
  if (st.lang && document.activeElement !== sel) {
    const opts = [['auto', '自動判斷'], ...st.lang.choices.map(c => [c.code, SV(c.name)])];
    const html = opts.map(([v, n]) => `<option value="${v}">${esc(n)}</option>`).join('');
    if (sel.dataset.h !== html) { sel.innerHTML = html; sel.dataset.h = html; }
    sel.value = st.lang.setting;
  }
  upRender(st.upload);
  updRender(st);
  setupRender(st);
}

/* ── 第一次設定（新安裝時跳出；2026-12-10，原本是 Windows 彈窗）── */
const SETUP = { shown: false };
function setupRender(st) {
  if (!st.first_run || SETUP.shown) return;
  SETUP.shown = true;
  const d = document.getElementById('setup'), $ = id => document.getElementById(id);
  const reg = $('su_reg'), auto = $('su_auto'), ok = $('su_ok'), err = $('su_err');
  // 不註冊就不能自動上傳：取消勾選註冊時一併取消；再勾回來時恢復勾選
  // 「上傳 UID」也跟著註冊（2026-12-11 改成同一層）：沒註冊時不能選，保留原本的勾選
  const uidBox = $('su_uid');
  reg.onchange = () => {
    auto.checked = reg.checked;
    [auto, uidBox].forEach(b => { b.disabled = !reg.checked; b.closest('.opt').classList.toggle('off', !reg.checked); });
  };
  d.addEventListener('cancel', e => e.preventDefault());     // 要按「完成」才關（Esc 不關）
  // 註冊／儲存期間選項上鎖（2026-12-10）：結束後恢復（沒勾註冊時「自動上傳」維持不能勾）
  const boxes = ['su_reg', 'su_auto', 'su_uid', 'su_boot', 'su_shots'].map($);
  const lock = on => {
    boxes.forEach(b => { b.disabled = on || ((b === auto || b === uidBox) && !reg.checked); b.closest('.opt').classList.toggle('off', b.disabled); });
  };
  ok.onclick = async () => {
    ok.disabled = true; err.hidden = true; lock(true);
    ok.textContent = reg.checked ? '註冊中…（約數秒）' : '儲存中…';
    try {
      const r = await api('/api/firstrun', {register: reg.checked, auto_upload: auto.checked, send_uid: $('su_uid').checked, shots: $('su_shots').checked, autostart: $('su_boot').checked});
      if (r.ok === false) {
        err.textContent = `註冊失敗：${SV(r.error) || ''}。可以再按一次「完成」重試，或取消勾選「註冊這台裝置」，之後再到「運作」註冊。`;
        err.hidden = false;
        return;
      }
      d.close();
      if (reg.checked) showTab('run');           // 註冊完到「運作」看上傳狀態（恢復碼預設不產生，需要時在那裡產生）
    } catch (e) {
      err.textContent = '工具沒有回應：' + e.message; err.hidden = false;
    } finally {
      ok.disabled = false; ok.textContent = '完成'; lock(false);
    }
  };
  d.showModal();
}

/* ── 上傳（計畫書 6.2、6.6）── */
const UP = { key: null, busy: false };
const UP_INTRO = `開啟後，會把這個 UID 的全部紀錄上傳到 sywdatalab.com（包括開啟前的紀錄，以及讀取可疑、推算的紀錄，供除錯與審核），之後每天（上傳日結束時）自動上傳一次當天的紀錄；開啟後第一天結束前不會送出任何紀錄，可以先「預覽將上傳的資料」確認。按「立即上傳」可以馬上送出。

上傳的內容：UID（可選擇不上傳）、聖遺物數值、事件時間（只到小時）、工具版本、遊戲語言與解析度。
UID 不論是否上傳，都不會出現在任何公開的頁面或數據裡。
不上傳：截圖、電腦資訊、帳號密碼。

計入統計的規則（採納）：
・只算開啟上傳之後、狀態正常的紀錄；開啟前的紀錄與可疑、推算的紀錄只供除錯，不計入統計。
・從開啟的那一刻起每 24 小時算一個「上傳日」，每天結束時送出當天的清單。關閉上傳要等當天結束才生效。
・要連續上傳滿 7 天，之後的紀錄才計入統計；關閉再開啟要重新累積（避免只在好結果時上傳）。
・秘境、合成台掉落的五星聖遺物不一定要每件都點開看，看過的都會計入。但從開啟上傳起每 7 天結算一次「獲得列表上有、卻沒有點開」的件數：整整 7 天都開著上傳、沒點開的不超過這 7 天掉落的 15%，這一期才算通過（只看想看的，掉落數據會偏）。第一期、或上一期沒通過時，這一期要結算通過後才整組計入；上一期通過的話，掉落上傳後馬上計入（這一期結算沒通過的話會撤掉）。強化、重塑等其他紀錄不受影響。
・關閉生效後的紀錄不會上傳。
・不能刪除單筆紀錄（避免只挑好的結果上傳）；讀錯的紀錄可以報錯，真的需要廢除請寫信說明。
・公開數據會去識別化（不含 UID 與任何使用者代號、以日為單位）。

開啟「保留截圖」時，讀取不完整或可疑的紀錄會自動附上時間最接近的截圖（每筆最多 3 張，送出前塗掉右下角 UID），用來改善辨識。

開啟前可以按「預覽將上傳的資料」看實際會送出的內容。
詳細說明（收集什麼、存在哪裡、怎麼要求刪除）請看頁面最上方的「隱私政策」。

要開啟嗎？`;
async function upAct(what, body) {
  UP.busy = true; upRender(RUN.st && RUN.st.upload);
  try {
    const r = await api('/api/upload/' + what, body || {});
    if (r.ok === false) { alert(SV(r.error) || '失敗'); return false; }
    return true;
  } catch (e) { alert('工具沒有回應：' + e.message); return false; }
  finally { UP.busy = false; poll(); }
}
function updRender(st) {
  // 頂端列：有新版本時顯示。可攜版會自動下載，原神沒開時自動更新；也可以按「立即更新」
  const ud = document.getElementById('tbupd'), u = st.upload || {}, g = st.updater || {};
  if (!u.update) { ud.hidden = true; return; }
  ud.hidden = false;
  // 不能自動更新（從原始碼執行）：只提示有新版本、連到下載頁，不寫版本號（版本號只在檢查時更新，可能已經過時）
  if (!g.available) { ud.href = u.update.download || 'https://sywdatalab.com/beta/'; ud.textContent = '有新版本 ↗'; ud.onclick = null; return; }
  ud.removeAttribute('href');
  const pct = Math.round((g.progress || 0) * 100);
  ud.textContent = g.state === 'downloading' ? `下載新版 ${u.update.latest}… ${pct}%`
    : g.state === 'ready' ? `新版 ${u.update.latest} 已下載：立即更新`
    : g.state === 'applying' ? '更新中，工具會自動重新啟動…'
    : g.state === 'error' ? `更新失敗（${SV(g.error)}）：重試` : `有新版本 ${u.update.latest}：立即更新`;
  ud.onclick = async () => {
    if (g.state === 'applying' || g.state === 'downloading') return;
    if (!confirm(`更新到 ${u.update.latest}？工具會先結束、換成新版再自動啟動（約 10～30 秒）。紀錄不受影響。`)) return;
    try { const r = await api('/api/update/apply', {}); if (r.ok === false) alert(SV(r.error)); } catch (e) {}
  };
}
function upRender(u) {
  if (u && u.version) document.getElementById('tbver').textContent = 'v' + u.version;
  document.getElementById('uplogin').hidden = !(u && u.registered);   // 頂端列的網站登入：註冊後才顯示
  const el = document.getElementById('upmain');
  if (!el) return;
  const key = JSON.stringify([u, UP.busy]);
  if (key === UP.key) return;            // 沒變就不重畫（避免打斷正在點的按鈕）
  UP.key = key;
  if (!u) { el.textContent = '工具沒有在執行。'; return; }
  if (u.unavailable) { el.innerHTML = `<p class="warn">${esc(SV(u.unavailable))}</p>`; return; }
  let h = '';
  if (u.recovery) {
    h += `<div class="recov"><b>恢復碼（只顯示這一次）</b><br><code>${esc(u.recovery)}</code>
      <p>換電腦或重灌時，用這組碼把新電腦加回同一個帳號。請抄下來或存在安全的地方，不要給別人。<br>
      遺失的話，只要這台電腦還在，可以再產生一組新的（舊的會作廢）。</p>
      <button class="btn primary" data-up="ack">我已經存好了</button></div>`;
  }
  if (!u.registered) {
    h += `<p>還沒註冊。註冊後才能上傳紀錄、登入網站查看自己的資料。</p>
      <p><b>註冊後，所有 UID 預設開啟上傳</b>（包括註冊前的紀錄，以及之後才讀到的新 UID）；不想上傳的 UID 可以再關閉。
      沒有註冊時，工具不會送出任何資料。</p>
      <p class="sub">註冊不需要帳號密碼：會在這台電腦產生一把裝置金鑰（只存在這台電腦，用 Windows 帳號加密保護）；恢復碼之後需要時再產生。
      註冊要做一次數秒的計算（防止有人大量註冊假帳號）。
      收集哪些資料、存在哪裡、怎麼要求刪除，請看頁面最上方的「隱私政策」。</p>`;
    if (u.uids.length) {
      h += `<table class="uptable"><tr><th>UID</th><th>待上傳（筆）</th><th title="註冊前決定；不論是否上傳，UID 都不會公開">上傳 UID</th></tr>`;
      for (const x of u.uids)
        h += `<tr><td>${esc(x.uid)}<div><button class="repbtn" data-prev="${esc(x.uid)}">預覽將上傳的資料</button> ${rmBtn(x, true)}</div></td><td>${x.total}</td>
          <td><input type="checkbox" data-up="senduid" data-uid="${esc(x.uid)}"${x.send_uid ? ' checked' : ''}></td></tr>`;
      h += `</table><p class="sub">「上傳 UID」：勾選時上傳 UID，營運者可用來確認帳號存在、擋假資料；不勾時改送一個只有這台電腦算得出的代號。
        不論哪一種，UID 都不會出現在任何公開的頁面或數據裡。<b>要在註冊前決定</b>，上傳期間不能更改。</p>`;
    }
    h += `<button class="btn primary" data-up="register"${UP.busy ? ' disabled' : ''}>${UP.busy ? '註冊中…（約數秒）' : '註冊這台裝置'}</button>`;
    el.innerHTML = h; upBind(el); return;
  }
  h += `<p class="sub">帳號 ${esc(u.account)}・裝置 ${esc(u.device)}…・上次同步 ${esc(u.last_sync || '—')}${u.busy ? '・同步中…' : ''}</p>`;
  if (u.error) h += `<p class="warn">${esc(SV(u.error))}</p>`;
  if (!u.uids.length) h += `<p>還沒讀到 UID。進遊戲後打開背包或角色頁，讀到 UID 後會自動開啟上傳。</p>`;
  else {
    h += `<table class="uptable"><tr><th>UID</th><th>狀態</th><th>已上傳／待上傳（筆）</th><th title="開啟上傳前決定；不論是否上傳，UID 都不會公開">上傳 UID</th><th></th></tr>`;
    for (const x of u.uids) {
      const unit = x.period_days === 7 ? '週' : '天';
      const state = x.on ? `上傳中：第 ${x.seq} ${unit}（${esc(x.week_start)} ～ ${esc(x.week_end)}）<div class="sub">下次自動上傳：${esc(x.week_end)}</div>`
        : x.stopping ? `<span class="warn">將於 ${esc(x.stop_at)} 停止</span>（當${unit}照樣上傳）` : x.ever ? '已關閉' : u.auto_upload ? '即將自動開啟' : '未開啟';
      const pd = x.period;
      const mo = pd ? `<div class="sub${pd.over ? ' warn' : ''}">本期 ${esc(pd.start)} ～ ${esc(pd.end)}：掉落 ${pd.drops} 件、沒點開 ${pd.missing} 件${pd.drops ? `（${Math.round(100 * pd.missing / pd.drops)}%）` : ''}${pd.over ? '：目前超過 15%，結算時仍超過的話，這一期的掉落不計入統計' : '・期末結算'}${pd.first ? '・第一期：結算通過後才計入' : ''}</div>` : '';
      const btn = x.on ? `<button class="btn" data-up="off" data-uid="${esc(x.uid)}">關閉上傳</button>`
        : `<button class="btn primary" data-up="on" data-uid="${esc(x.uid)}">${x.stopping ? '繼續上傳' : '開啟上傳'}</button>`;
      h += `<tr><td>${esc(x.uid)}<div><button class="repbtn" data-prev="${esc(x.uid)}">預覽將上傳的資料</button> ${rmBtn(x)}</div></td><td>${state}${mo}</td><td>${x.sent}／${x.waiting}<div class="sub">清單 ${x.weeks} 份</div></td>
        <td><input type="checkbox" data-up="senduid" data-uid="${esc(x.uid)}"${x.send_uid ? ' checked' : ''}${x.on || x.stopping ? ' disabled title="上傳期間不能更改"' : ''}></td><td>${btn}</td></tr>`;
    }
    h += `</table><p class="sub">「上傳 UID」：勾選時上傳 UID，營運者可用來確認帳號存在、擋假資料；不勾時改送一個只有這台電腦算得出的代號。
      不論哪一種，UID 都不會出現在任何公開的頁面或數據裡。要在開啟上傳前決定，上傳期間不能更改。
      新讀到的 UID 會自動開啟上傳；關閉過的 UID 不會被自動重新開啟。</p>
      <p class="sub"><b>掉落要點開看：</b>秘境、合成台的獲得列表出現後，點開看過的五星聖遺物都會計入，不用每件都看。
      但從開啟上傳起每 7 天結算一次「列表上有、卻沒有點開」的件數：整整 7 天都開著上傳、沒點開的不超過 15% 才算通過；第一期或上一期沒通過時，這一期結算通過後才計入（強化、重塑不受影響）
      （只點開想看的，數據會偏向好結果）。期中只是目前的比例，結算前還來得及拉回來。上面「本期」是這台電腦算的，伺服器以收到的資料為準。</p>`;
  }
  h += `<p class="sub">要刪除伺服器上的資料，請寫信到 admin@sywdatalab.com 並附上帳號代號（詳見頁面最上方的「隱私政策」）。</p>`;
  h += `<div class="btns"><button class="btn" data-up="sync">立即上傳</button>
    <button class="btn" data-up="rotate">${u.recovery_made ? '產生新的恢復碼' : '產生恢復碼'}</button></div>`;
  if (!u.recovery_made && !u.recovery)
    h += `<p class="sub">還沒有恢復碼。恢復碼用在換電腦或重灌時，把新電腦加回同一個帳號；沒有的話，換電腦後只能重新註冊一個新帳號。需要時按「產生恢復碼」（只顯示一次）。</p>`;
  el.innerHTML = h; upBind(el);
}
const UPKIND = {acquire: '取得', consume: '消耗', enhance: '強化', reshape: '重塑', view: '查看', other: '其他'};
const UPSTATUS = {ok: '正常', inferred: '推算', suspicious: '可疑', incomplete: '不完整'};
function upSubs(xs) { return (xs || []).map(x => `${STAT[x.stat] || x.stat} ${x.value}${x.pending ? '（待激活）' : ''}`).join('、'); }
function upSummary(r) {
  if (r.kind === 'enhance') return `+${r.level_from}→+${r.level_to}：${upSubs(r.before)} → ${upSubs(r.after)}`;
  if (r.kind === 'reshape') return `選 ${(r.pair || []).map(p => STAT[p] || p).join('＋')}・保底 ${r.guarantee ?? '?'}・${KEPT[r.kept] || '選擇不明'}：${upSubs(r.before)} → ${upSubs(r.after)}`;
  return `+${r.level ?? 0}：${upSubs(r.subs)}`;
}
async function upPreview(uid) {
  const dlg = document.getElementById('modal'), body = document.getElementById('modal-body');
  body.innerHTML = '<p class="sub">讀取中…</p>';
  dlg.showModal();
  let d;
  try { d = await api('/api/upload/preview?uid=' + encodeURIComponent(uid)); } catch (e) { body.innerHTML = `<p class="warn">讀取失敗：${esc(e.message)}</p>`; return; }
  if (d.error) { body.innerHTML = `<p class="warn">${esc(SV(d.error))}</p>`; return; }
  const nShots = Object.values(d.shots).reduce((n, l) => n + l.length, 0);
  const head = d.enabled
    ? `UID ${esc(d.uid)} 已開啟上傳${d.on ? '' : '（已關閉，只剩關閉生效前的紀錄）'}。以下是<b>還沒送出、下次上傳會送出</b>的 ${d.count} 筆（已送出 ${d.sent} 筆）。${d.next ? `下次自動上傳：${esc(d.next)}（按「立即上傳」可以馬上送出）。` : ''}`
    : `UID ${esc(d.uid)} 還沒開啟上傳（註冊後會自動開啟）。<b>開啟後會上傳以下全部 ${d.count} 筆</b>（包括開啟前的紀錄；只有開啟上傳之後、狀態正常的紀錄會計入統計）。`;
  const rows = d.records.map(r => `<tr><td class="num">${esc(r.rid)}</td><td>${esc(r.hour.replace('T', ' ').replace('Z', ' 時 UTC'))}</td>
    <td>${UPKIND[r.kind] || esc(r.kind)}</td><td>${esc(upSummary(r))}${r._incomplete ? ' <span class="tag warn">讀取不完整</span>' : ''}</td>
    <td>${UPSTATUS[r.status] || esc(r.status)}${r.uploadable || r.kind === 'acquire' ? '' : '<div class="sub">未完成</div>'}</td>
    <td>${(d.shots[r.rid] || []).length ? `<span class="tag">附 ${d.shots[r.rid].length} 張截圖</span>` : ''}
      <details><summary class="sub">原始內容</summary><pre style="white-space:pre-wrap;font-size:11px;margin:4px 0 0">${esc(JSON.stringify(Object.fromEntries(Object.entries(r).filter(([k]) => !k.startsWith('_'))), null, 1))}</pre></details></td></tr>`);
  const shotsHtml = nShots ? `<h3>會附上的截圖（${nShots} 張，送出前塗掉右下角 UID）</h3><div class="shots">${Object.entries(d.shots).flatMap(([rid, names]) => names.map(n =>
      `<label><img loading="lazy" src="/shot?name=${encodeURIComponent(n)}" alt="紀錄 ${esc(rid)} 的截圖"><span class="cap">紀錄 #${esc(rid)}</span></label>`)).join('')}</div>` : '';
  body.innerHTML = `<h2 style="margin-top:0">將上傳的資料：UID ${esc(d.uid)}</h2>
    <p>${head}</p>
    <p class="sub">送出的身分：${d.mode === 'raw' ? `UID ${esc(d.uid_sent)}` : `代號 ${esc(d.uid_sent)}（不上傳 UID）`}・工具版本 ${esc(d.tool)}・截圖附件 ${d.shots_on ? '開（讀取不完整的紀錄自動附上）' : '關（保留截圖沒開）'}
      ${d.shown < d.count ? `・只顯示前 ${d.shown} 筆` : ''}</p>
    <div class="btns"><button class="btn" id="prevDl">下載完整內容（JSON）</button></div>
    ${rows.length ? table([['編號', 'num'], ['時間'], ['種類'], ['內容'], ['工具狀態'], ['']], rows) : '<div class="empty">沒有要上傳的資料</div>'}
    ${shotsHtml}`;
  document.getElementById('prevDl').onclick = () => {
    const out = {uid: d.uid_sent, uid_mode: d.mode === 'raw' ? 'raw' : 'alias', records: d.records.map(r => Object.fromEntries(Object.entries(r).filter(([k]) => !k.startsWith('_')))), screenshots: d.shots};
    const a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([JSON.stringify(out, null, 1)], {type: 'application/json'}));
    a.download = `將上傳_${d.uid}.json`; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  };
}
// 本地移除 UID（2026-12-10）：連同這台電腦上的紀錄一起刪除。上傳中的 UID 要先關閉、等生效後才能移除
const rmBtn = (x, free) => !free && (x.on || x.stopping)
  ? `<button class="repbtn" disabled title="上傳中不能移除：先關閉上傳，等關閉生效後再移除">移除</button>`
  : `<button class="repbtn" data-rmuid="${esc(x.uid)}" data-n="${x.total}">移除</button>`;
async function removeUid(uid, n) {
  const typed = prompt(`移除 UID ${uid}？
這台電腦上這個 UID 的 ${n} 筆紀錄、聖遺物與對應的截圖會永久刪除，無法復原。
已上傳到伺服器的資料不受影響（要刪除請寫信）。之後再讀到這個 UID 時會重新開始記錄。

確定要移除的話，請輸入這個 UID：`);
  if (typed === null) return;
  if (typed.trim() !== uid) { alert('輸入的 UID 不一致，沒有移除。'); return; }
  try {
    const r = await api('/api/uid/remove', {uid});
    if (r.ok === false) { alert(SV(r.error)); return; }
    location.reload();
  } catch (e) { alert('工具沒有回應：' + e.message); }
}
function upBind(el) {
  el.querySelectorAll('[data-prev]').forEach(b => b.onclick = () => upPreview(b.dataset.prev));
  el.querySelectorAll('[data-rmuid]').forEach(b => b.onclick = () => removeUid(b.dataset.rmuid, b.dataset.n));
  el.querySelectorAll('[data-up]').forEach(b => {
    const what = b.dataset.up, uid = b.dataset.uid;
    const handler = async () => {
      if (what === 'on' && !confirm(UP_INTRO)) return;
      if (what === 'off' && !confirm('關閉上傳？今天剩下的紀錄照樣會上傳，明天起才停止。\n重新開啟後要再連續上傳滿 7 天，之後的紀錄才計入統計。')) return;
      if (what === 'rotate' && (RUN.st && RUN.st.upload && RUN.st.upload.recovery_made) && !confirm('產生新的恢復碼？舊的會立刻作廢。')) return;
      if (what === 'on' || what === 'off') return upAct('toggle', {uid, on: what === 'on'});
      if (what === 'senduid') return upAct('senduid', {uid, send: b.checked});
      return upAct(what);
    };
    if (b.type === 'checkbox') b.onchange = handler; else b.onclick = handler;
  });
}
async function poll() {
  if (RUN.busy) return;
  RUN.busy = true;
  try {
    const st = await api('/api/status?since=' + RUN.since);
    // 連線恢復：版本變了（剛更新完）就重新載入整個頁面，換成新版的畫面（2026-12-03）
    const ver = st.upload && st.upload.version;
    if (RUN.offline && RUN.ver && ver && ver !== RUN.ver) { location.reload(); return; }
    RUN.offline = false; RUN.ver = ver || RUN.ver;
    RUN.upd = (st.updater || {}).state; RUN.updTo = st.upload && st.upload.update && st.upload.update.latest;
    document.getElementById('offline').hidden = true;
    RUN.st = st;
    if (st.lines.length) {
      if (st.reset) RUN.lines = [];
      RUN.lines.push(...st.lines);
      if (RUN.lines.length > 1000) RUN.lines.splice(0, RUN.lines.length - 1000);
      RUN.since = st.total;
      const box = document.getElementById('rlog');
      box.textContent = RUN.lines.join('\n');
      if (RUN.follow) box.scrollTop = box.scrollHeight;
    }
    runRender(st);
    // 有新紀錄就重新抓資料（最多每 3 秒一次），停在原本的分頁
    if (RUN.rev !== null && st.rev !== RUN.rev && Date.now() - RUN.lastData > 3000) {
      RUN.lastData = Date.now();
      RUN.rev = st.rev;
      DATA = await api('/api/data');
      artById = Object.fromEntries(DATA.artifacts.map(a => [a.id, a]));
      await loadShotIdx(false);
      meta(); render();
    }
    if (RUN.rev === null) RUN.rev = st.rev;
  } catch (e) {
    RUN.st = null; runRender(null);
    // 連不上：剛在套用更新就說明正在更新（不是壞掉），否則提示工具已結束；兩種都會在工具回來後自動重新連線
    RUN.offline = true;
    const box = document.getElementById('offline');
    box.textContent = RUN.upd === 'applying' || RUN.upd === 'ready'
      ? `工具正在更新${RUN.updTo ? '到 ' + RUN.updTo + ' ' : ''}並重新啟動（約 10～30 秒），完成後這個頁面會自動重新連線，不用關掉。`
      : '連不到統計工具：工具可能已經結束。重新啟動工具（雙擊「聖遺物統計工具.exe」）後，這個頁面會自動重新連線。';
    box.hidden = false;
  } finally { RUN.busy = false; }
}
runSkeleton();
if (LIVE) { poll(); setInterval(poll, 1000); loadShotIdx(); }
document.getElementById('runchip').onclick = () => showTab('run');
</script>
</body>
</html>
'''


def icons(keys, size=72):
    """套裝與各部位圖示縮成 72px 嵌進頁面（單一檔案、離線可用）。key＝「套裝id」或「套裝id_部位」。"""
    import base64, cv2, numpy as np
    out = {}
    for key in keys:
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data', 'icons', f'{key}.png')
        if not os.path.exists(path):
            continue
        img = cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_UNCHANGED)
        img = cv2.resize(img, (size, size), interpolation=cv2.INTER_AREA)
        out[key] = 'data:image/png;base64,' + base64.b64encode(cv2.imencode('.png', img)[1].tobytes()).decode()
    return out


def build_data(db_path=DB):
    """從資料庫整理出頁面要的資料（工具的本地網頁 /api/data 也用這個）。"""
    from datetime import datetime, timedelta
    db = sqlite3.connect(db_path)
    db.row_factory = sqlite3.Row
    src = {r['id']: r['name'] for r in db.execute('SELECT * FROM sources')}
    data = {
        'generated': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
        'sources': [dict(r) for r in db.execute('SELECT * FROM sources ORDER BY started_at')],
        'uids': [dict(r) for r in db.execute('SELECT * FROM uids ORDER BY first_seen')],
        'artifacts': [dict(r) for r in db.execute('SELECT * FROM artifacts')],
        'records': [],
    }
    arts = {a['id']: a for a in data['artifacts']}
    for a in data['artifacts']:
        a['subs'] = [x for x in json.loads(a.pop('subs_json') or '[]') if x.get('stat')]
    keys = {str(a['set_id']) for a in data['artifacts'] if a['set_id']} | {f"{a['set_id']}_{a['slot']}" for a in data['artifacts'] if a['set_id'] and a['slot']}
    data['icons'] = icons(keys)
    last_kind = {}
    for r in db.execute('SELECT artifact_id, kind FROM records ORDER BY at_hour, source_id, video_t'):
        last_kind[r['artifact_id']] = r['kind']
    for a in data['artifacts']:
        # 存在狀態：最後一筆是被消耗（合成台、強化素材）＝已消耗；其餘目前都算存在（「不明」待盤點機制，見計畫書）
        a['exist'] = 'consumed' if last_kind.get(a['id']) in ('synth_consume', 'enhance_fodder') else 'present'
        # 只持續追蹤上鎖的；沒上鎖且 30 天沒看到就封存（隱藏，紀錄保留）。計畫書 3.5
        if a['exist'] == 'present' and not a.get('locked') and a.get('last_seen'):
            try:
                if datetime.now() - datetime.strptime(a['last_seen'], '%Y-%m-%d %H:%M') > timedelta(days=30):
                    a['exist'] = 'archived'
            except ValueError:
                pass
    reported = {}
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='record_reports'").fetchone():
        reported = {r['record_id']: {'desc': r['desc'], 'created': r['created'], 'sent': bool(r['sent_at'])}
                    for r in db.execute("SELECT record_id, \"desc\", created, sent_at FROM record_reports WHERE status='active'")}
    for r in db.execute('SELECT * FROM records ORDER BY at_hour, source_id, video_t'):
        d = dict(r)
        d['report'] = reported.get(d['id'])     # 報錯中：本地隱藏、不計入統計（計畫書 6.2.1）
        d['payload'] = json.loads(d['payload'] or '{}')
        d['source'] = src.get(d['source_id'], '')
        a = arts.get(d['artifact_id'])
        d['slot'] = a['slot'] if a else None
        d['main_id'] = a['main_id'] if a else None
        data['records'].append(d)
    data['locks'] = {}
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='lock_events'").fetchone():
        for r in db.execute('SELECT artifact_id, locked, at FROM lock_events ORDER BY at'):
            data['locks'].setdefault(r['artifact_id'], []).append({'locked': r['locked'], 'at': r['at']})
    # 獲得列表（2026-12-26）：每一批有幾件五星、點開看了幾件。倉庫總覽顯示「沒點開」的比例
    data['drops'] = []
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='drops'").fetchone():
        data['drops'] = [{'uid': r['uid'], 'source': r['source'], 'n': r['n'] or 0, 'seen': r['seen'] or 0,
                          'at': (r['at'] or '').replace('T', ' ')[:16]}
                         for r in db.execute('SELECT uid, source, n, seen, at FROM drops ORDER BY utc')]
    db.close()
    data['names'] = set_names({a['set_id'] for a in data['artifacts'] if a['set_id']})
    return data


def set_names(ids):
    """用到的套裝在各介面語言的套裝名與單件名（data/sets.json），讓畫面不受遊戲語言影響。"""
    try:
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data', 'sets.json'), encoding='utf-8') as f:
            sets = json.load(f)
    except Exception:
        return {}
    out = {}
    for s in sets:
        if s['id'] not in ids:
            continue
        n = s.get('names', {})
        out[s['id']] = {'zh-Hans': {'name': s['name'], 'pieces': s.get('pieces', {})},
                        'zh-Hant': n.get('zh-Hant'), 'en': n.get('en')}
        out[s['id']] = {k: v for k, v in out[s['id']].items() if v and v.get('pieces')}
    return out


def render_page(data, lang='zh-Hant'):
    """lang：工具介面語言 zh-Hant／zh-Hans／en（2026-12-09）。頁面原文是繁中，其他語言由 i18n 依對照表換字。"""
    import i18n
    return i18n.page(PAGE, lang).replace('__DATA__', json.dumps(data, ensure_ascii=False).replace('</', '<' + chr(92) + '/'))


def build_report(db_path=DB, out_path=None, lang='zh-Hant'):
    """寫成單一 html 檔（離線也能看，但沒有「運作」的即時狀態）。"""
    path = out_path or os.path.join(OUT, '錄屏測試紀錄.html')   # 離線錄屏測試；即時版的在 本地資料/本地紀錄.html
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        f.write(render_page(build_data(db_path), lang))
    return path


if __name__ == '__main__':
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument('--db', default=DB)
    ap.add_argument('--out', default=None)
    a = ap.parse_args()
    print(build_report(a.db, a.out))
