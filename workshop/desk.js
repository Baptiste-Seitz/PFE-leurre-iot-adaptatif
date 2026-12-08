"use strict";
const el = id => document.getElementById(id);
const tabs = [...document.querySelectorAll("[data-view]")];
const titles = {overview:"Synoptique", inventory:"Équipements", archives:"Maintenance", console:"Conduite"};
const sheets = new Set(["B-01", "P-01", "V-01"]);
let sock = null, online = false, view = "overview", latest = null, history = [], cache = {};
let lastSeen = 0, fault = "";

function setOnline(on) {
  online = on;
  document.body.classList.toggle("online", on);
  el("enter").hidden = on;
  el("enter").disabled = !!sock && !on;
  el("leave").hidden = !on;
  el("leave").disabled = !on;
  for (const btn of tabs) btn.disabled = !on;
}
function send(key) {
  if (!online || sock?.readyState !== WebSocket.OPEN) return false;
  sock.send(key);
  return true;
}
function p(parent, value) {
  const item = document.createElement("p");
  item.textContent = value;
  parent.append(item);
}
function buttons(parent, options) {
  const row = document.createElement("div");
  row.className = "choices";
  for (const [label, fn] of options) {
    const btn = document.createElement("button");
    btn.type = "button"; btn.textContent = label; btn.disabled = !online;
    btn.addEventListener("click", fn);
    row.append(btn);
  }
  parent.append(row);
}
function choose(key) {
  if (!send(key)) return;
  view = key;
  render();
}
function trend(parent) {
  if (history.length < 2) return;
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg"), line = document.createElementNS(ns, "polyline");
  svg.setAttribute("viewBox","0 0 500 64"); svg.setAttribute("preserveAspectRatio","none");
  svg.setAttribute("role","img"); svg.setAttribute("aria-label","Tendance récente de température");
  const hi = Math.max(74, ...history) + .2, lo = Math.min(71, ...history) - .2;
  line.setAttribute("points", history.map((v,i)=>`${i*500/(history.length-1)},${59-54*(v-lo)/(hi-lo)}`).join(" "));
  line.setAttribute("fill","none"); line.setAttribute("stroke","#2c7158"); line.setAttribute("stroke-width","2");
  svg.append(line); parent.append(svg);
}
function render() {
  const base = sheets.has(view) ? "inventory" : view === "order" ? "archives" : view;
  for (const btn of tabs) {
    if (btn.dataset.view === base) btn.setAttribute("aria-current","page"); else btn.removeAttribute("aria-current");
  }
  el("rubric").textContent = `B / ${String(Object.keys(titles).indexOf(base)+1).padStart(2,"0")}`;
  el("title").textContent = titles[view] || (view === "order" ? "Bon de travail" : `Fiche ${view}`);
  const body = el("body"); body.replaceChildren();
  if (!online) { p(body,"Les instruments afficheront le dernier relevé reçu."); return; }
  if (view === "overview") {
    p(body, latest ? `Chaudière ${latest.metrics.system_status === "RUNNING" ? "en marche" : "à l’arrêt"}. Tendance de température du poste, en °C.` : "En attente du premier relevé.");
    trend(body);
  } else if (view === "console") {
    p(body,"Manœuvres sur la boucle B. Contrôlez la réponse aux instruments après chaque demande.");
    buttons(body,[["Ouvrir V-01",()=>send("valve_open")],["Fermer V-01",()=>send("valve_close")],
                  ["Mise en veille de B-01",()=>{if(window.confirm("Mettre la chaudière de cet atelier pédagogique en veille ?")) send("standby");}]]);
  } else if (!cache[view]) {
    p(body,"Lecture du registre…");
  } else if (view === "inventory") {
    p(body,"Fiches techniques de la boucle en service.");
    buttons(body,cache.inventory.assets.filter(a=>sheets.has(a.tag)).map(a=>[`${a.tag} · ${a.name}`,()=>choose(a.tag)]));
    if (cache.inventory.service) p(body,`Service associé : ${cache.inventory.service}.`);
  } else if (sheets.has(view)) {
    const row = cache[view];
    p(body,`${row.name} · ${row.area}.`); p(body,row.note);
    buttons(body,[["Retour aux équipements",()=>choose("inventory")]]);
  } else if (view === "archives") {
    p(body,cache.archives.title);
    buttons(body,cache.archives.orders.filter(o=>o.id==="OT-214").map(o=>[`${o.id} · ${o.name}`,()=>choose("order")]));
  } else if (view === "order") {
    p(body,cache.order.document); p(body,cache.order.note);
    buttons(body,[["Pointer le bon OT-214",()=>send("stamp")],["Retour au classeur",()=>choose("archives")]]);
  }
}
function instruments() {
  const m = latest?.metrics;
  const value = (id,n,d) => el(id).textContent = Number.isFinite(n) ? n.toLocaleString("fr-FR",{minimumFractionDigits:d,maximumFractionDigits:d}) : "—";
  value("temp",m?.temperature_c,1); value("press",m?.pressure_bar,2); value("flow",m?.flow_l_min,1);
  el("pump").textContent = m ? (m.pump_running ? "en marche" : "arrêtée") : "—";
  el("valve").textContent = m ? (m.valve_open ? "ouverte" : "fermée") : "—";
  el("stamp-time").textContent = latest ? `${new Date(latest.timestamp*1000).toISOString().slice(11,19)} UTC` : "—";
  document.body.classList.toggle("moving",!!m && m.flow_l_min>0 && Date.now()-lastSeen<6000);
}
function enter() {
  if (sock) return;
  fault = ""; latest = null; history = []; cache = {}; view = "overview";
  const connection = new WebSocket(`${location.protocol==="https:"?"wss":"ws"}://${location.host}/visit`);
  sock = connection; setOnline(false); instruments(); render();
  el("link").textContent = "Connexion…"; el("notice").textContent = "Ouverture de la liaison de ligne.";
  connection.onmessage = e => {
    const {type,data,text} = JSON.parse(e.data);
    if (type === "online") {
      setOnline(true); el("link").textContent = "En ligne"; el("notice").textContent = "Poste ouvert. Les rubriques sont accessibles dans l’ordre de votre choix."; render();
    } else if (type === "overview") {
      latest = data; lastSeen = Date.now(); el("link").textContent = "En ligne";
      history.push(data.metrics.temperature_c); if (history.length>60) history.shift();
      instruments(); if (view === "overview") render();
    } else if (type === "notice" || type === "fault") {
      if (type === "fault") fault = text;
      el("notice").textContent = text;
    } else {
      cache[type] = data; if (type === view) render();
    }
  };
  connection.onerror = () => { fault = "Liaison momentanément indisponible."; };
  connection.onclose = () => {
    sock = null; latest = null; history = []; cache = {}; view = "overview"; setOnline(false);
    el("link").textContent = "Poste fermé"; el("notice").textContent = fault || "Poste libéré. Une nouvelle prise de poste ouvre une nouvelle visite.";
    instruments(); render();
  };
}
for (const btn of tabs) btn.addEventListener("click",()=>choose(btn.dataset.view));
el("enter").addEventListener("click",enter);
el("leave").addEventListener("click",()=>{ if(send("leave")) el("leave").disabled = true; });
window.addEventListener("pagehide",()=>sock?.close());
setInterval(()=>{
  if(online && latest && Date.now()-lastSeen>6000) {
    el("link").textContent = "Mesures en retard"; document.body.classList.remove("moving");
  }
},2000);
