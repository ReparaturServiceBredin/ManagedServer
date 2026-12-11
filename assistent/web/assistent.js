/* Einrichtungs-Assistent – Oberfläche. Spricht über window.pywebview.api mit Python (assistent/fenster.py). */
"use strict";
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => Array.from(el.querySelectorAll(s));
let merk = {};
let beschaeftigt = false;
let letzterZugang = null;

/* ---------------------------------------------------------------- Seiten */
function zeigeSeite(name) {
  $$(".seite").forEach(s => { s.hidden = s.id !== "seite-" + name; });
  $$("#navigation a").forEach(a => a.classList.toggle("aktiv", a.dataset.seite === name));
  window.scrollTo(0, 0);
}
$$("#navigation a").forEach(a => a.addEventListener("click", e => { e.preventDefault(); zeigeSeite(a.dataset.seite); }));
$$("[data-gehe]").forEach(b => b.addEventListener("click", () => zeigeSeite(b.dataset.gehe)));

/* ---------------------------------------------------------------- Anzeige */
function text(el, t) { el.textContent = t == null ? "" : String(t); }

function darstellen() {
  const kunden = merk.kunden || [];
  text($("#zahl-kunden"), kunden.length);
  text($("#zahl-plattform"), merk.plattform_url ? merk.plattform_url.replace("https://", "") : "Plattform noch nicht eingerichtet");
  schritt("plattform", !!merk.plattform_url, merk.plattform_url ? "Eingerichtet" + (merk.plattform_eingerichtet ? " am " + merk.plattform_eingerichtet : "") : "Noch nicht eingerichtet");
  schritt("email", !!merk.email_eingerichtet, merk.email_eingerichtet ? "Versand über " + merk.email_eingerichtet : "Noch nicht eingetragen");
  schritt("kunden", kunden.length > 0, kunden.length ? kunden.length + (kunden.length === 1 ? " Server verbunden" : " Server verbunden") : "Noch keiner verbunden");
  $("#schritt-plattform button").textContent = merk.plattform_url ? "Aktualisieren" : "Einrichten";
  $("#schritt-kunden button").textContent = kunden.length ? "Weiteren verbinden" : "Verbinden";

  const tb = $("#kunden-tabelle");
  tb.replaceChildren();
  if (!kunden.length) {
    const tr = document.createElement("tr"); tr.className = "leer";
    const td = document.createElement("td"); td.colSpan = 5;
    td.textContent = "Noch kein Kundenserver verbunden.";
    tr.append(td); tb.append(tr);
  }
  kunden.slice().reverse().forEach(k => {
    const tr = document.createElement("tr");
    const status = document.createElement("td");
    status.className = "nowrap";
    status.innerHTML = '<span class="punkt gruen"></span> verbunden';
    const name = document.createElement("td"); const b = document.createElement("b"); text(b, k.name); name.append(b);
    const ip = document.createElement("td"); text(ip, k.ip);
    const datum = document.createElement("td"); text(datum, k.verbunden || "–");
    const aktion = document.createElement("td");
    const knopf = document.createElement("button");
    knopf.type = "button"; knopf.className = "klein zweitrangig"; knopf.textContent = "Erneut verbinden";
    knopf.addEventListener("click", () => {
      const f = $("#form-kunde"); f.name.value = k.name; f.ip.value = k.ip; f.passwort.value = "";
      zeigeSeite("kunden"); f.passwort.focus();
    });
    aktion.append(knopf);
    tr.append(status, name, ip, datum, aktion);
    tb.append(tr);
  });
}

function schritt(name, erledigt, stand) {
  const el = $("#schritt-" + name);
  el.classList.toggle("erledigt", erledigt);
  text($(".stand", el), stand);
}

function felderVorbelegen() {
  if (merk.plattform_ip) $("#plattform_ip").value = merk.plattform_ip;
  if (merk.plattform_benutzer) $("#plattform_benutzer").value = merk.plattform_benutzer;
  if (merk.adresse) $("#adresse").value = merk.adresse;
  if (merk.warn_email) $("#warn_email").value = merk.warn_email;
}

/* ---------------------------------------------------------------- Ablauf */
function ablaufStart(titel) {
  beschaeftigt = true;
  $$("button[type=submit], #test-email").forEach(b => { b.disabled = true; });
  const a = $("#ablauf");
  a.hidden = false; a.classList.remove("ok", "fehler");
  $("#ablauf-zeichen").className = "drehen";
  text($("#ablauf-titel"), titel + " …");
  text($("#ablauf-letzte"), "Verbinde …");
  text($("#ablauf-text"), "");
  $("#ablauf-schliessen").hidden = true;
}

function ablaufEnde(ok, titel) {
  beschaeftigt = false;
  $$("button[type=submit], #test-email").forEach(b => { b.disabled = false; });
  const a = $("#ablauf");
  a.classList.add(ok ? "ok" : "fehler");
  $("#ablauf-zeichen").className = ok ? "zeichen-ok" : "zeichen-fehler";
  text($("#ablauf-titel"), titel);
  $("#ablauf-schliessen").hidden = false;
}

window.ablaufZeilen = function (zeilen) {
  const pre = $("#ablauf-text");
  const unten = pre.scrollTop + pre.clientHeight >= pre.scrollHeight - 30;
  pre.append(document.createTextNode(zeilen.join("\n") + "\n"));
  if (unten) pre.scrollTop = pre.scrollHeight;
  const sinnvoll = zeilen.map(z => z.trim()).filter(z => z && !/^[.=\-]+$/.test(z));
  if (sinnvoll.length) text($("#ablauf-letzte"), sinnvoll[sinnvoll.length - 1]);
};

$("#ablauf-details").addEventListener("click", () => {
  const pre = $("#ablauf-text");
  pre.hidden = !pre.hidden;
  text($("#ablauf-details"), pre.hidden ? "Details anzeigen" : "Details ausblenden");
  pre.scrollTop = pre.scrollHeight;
});
$("#ablauf-schliessen").addEventListener("click", () => { $("#ablauf").hidden = true; });

/* ---------------------------------------------------------------- Dialoge */
function meldung(titel, inhalt, knoepfe) {
  const d = $("#dlg-meldung");
  text($("#m-titel"), titel); text($("#m-text"), inhalt);
  const reihe = $("#m-knoepfe"); reihe.replaceChildren();
  (knoepfe || [{ text: "OK" }]).forEach(k => {
    const b = document.createElement("button");
    b.type = "button"; b.textContent = k.text;
    if (k.zweitrangig) b.className = "zweitrangig";
    b.addEventListener("click", () => { d.close(); if (k.aktion) k.aktion(); });
    reihe.append(b);
  });
  d.showModal();
}
$$("dialog [data-schliessen]").forEach(b => b.addEventListener("click", () => b.closest("dialog").close()));

function fehlerZeigen(r, nochmal) {
  if (r.buchhaltung && r.danebenAusfuehren) {
    meldung("Plattform neben der Buchhaltung einrichten?", r.fehler, [
      { text: "Ja, dort mit einrichten", aktion: r.danebenAusfuehren },
      { text: "Abbrechen", zweitrangig: true },
    ]);
  } else if (r.fingerabdruck) {
    meldung("Server neu installiert?", r.fehler, [
      { text: "Ja, neu installiert – fortfahren", aktion: async () => { await api().fingerabdruck_vergessen(r.fingerabdruck); nochmal(); } },
      { text: "Abbrechen", zweitrangig: true },
    ]);
  } else {
    meldung("Das hat nicht geklappt", r.fehler || "Unbekannter Fehler", [
      { text: "OK" },
      { text: "Details anzeigen", zweitrangig: true, aktion: () => { $("#ablauf-text").hidden = false; text($("#ablauf-details"), "Details ausblenden"); } },
    ]);
  }
}

async function kopieren(id, knopf) {
  const wert = $("#" + id).textContent;
  try { await navigator.clipboard.writeText(wert); } catch (e) {
    const t = document.createElement("textarea"); t.value = wert; document.body.append(t); t.select();
    document.execCommand("copy"); t.remove();
  }
  const alt = knopf.textContent; knopf.textContent = "Kopiert ✓"; setTimeout(() => { knopf.textContent = alt; }, 1500);
}
$$("[data-kopiere]").forEach(b => b.addEventListener("click", () => kopieren(b.dataset.kopiere, b)));

/* ---------------------------------------------------------------- Aufrufe */
function api() { return window.pywebview.api; }
function plattformZugang() {
  return { plattform_ip: $("#plattform_ip").value.trim(), plattform_benutzer: $("#plattform_benutzer").value.trim(),
           plattform_passwort: $("#plattform_passwort").value };
}
function formular(f) { return Object.fromEntries(new FormData(f).entries()); }
function plattformPruefen() {
  const z = plattformZugang();
  if (!z.plattform_ip || !z.plattform_passwort) {
    meldung("Plattform-Server fehlt", "Bitte oben IP-Adresse und Passwort des Plattform-Servers eintragen.\n\nBeides finden Sie im IONOS-Kundenbereich unter Server & Cloud → Ihr Server.");
    (z.plattform_ip ? $("#plattform_passwort") : $("#plattform_ip")).focus();
    return null;
  }
  return z;
}

async function schrittAusfuehren(titel, fertigTitel, aufruf, beiErfolg) {
  if (beschaeftigt) return;
  ablaufStart(titel);
  let r;
  try { r = await aufruf(); } catch (e) { r = { ok: false, fehler: String(e) }; }
  if (r.merk) { merk = r.merk; darstellen(); }
  if (r.ok) { ablaufEnde(true, fertigTitel); if (beiErfolg) beiErfolg(r); }
  else if (r.buchhaltung) { ablaufEnde(true, "Rückfrage"); r.danebenAusfuehren = () => schrittAusfuehren(titel, fertigTitel, () => aufruf(true), beiErfolg); fehlerZeigen(r); }
  else { ablaufEnde(false, titel + " – fehlgeschlagen"); fehlerZeigen(r, () => schrittAusfuehren(titel, fertigTitel, aufruf, beiErfolg)); }
}

$("#form-plattform").addEventListener("submit", e => {
  e.preventDefault();
  const z = plattformPruefen(); if (!z) return;
  const d = Object.assign(formular(e.target), z);
  schrittAusfuehren("Plattform wird eingerichtet (5–10 Minuten)", "Plattform ist eingerichtet",
    neben => api().plattform_einrichten(neben ? Object.assign({}, d, { neben: true }) : d), r => zugangZeigen(r.zugang));
});

function zugangZeigen(z) {
  letzterZugang = z;
  text($("#z-url"), z.url);
  text($("#z-benutzer"), z.benutzer || "admin (schon vorhanden)");
  text($("#z-passwort"), z.passwort || "unverändert – wurde beim ersten Einrichten angezeigt");
  text($("#z-schluessel"), z.hauptschluessel);
  text($("#z-beszel"), z.beszel_benutzer ? z.beszel_benutzer + "  /  " + z.beszel_passwort : "–");
  $("#z-passwort").classList.toggle("leise", !z.passwort);
  $$("#dlg-zugang [data-kopiere=z-passwort]").forEach(b => { b.hidden = !z.passwort; });
  $("#dlg-zugang").showModal();
}
$("#z-speichern").addEventListener("click", async () => {
  const r = await api().zugang_speichern(letzterZugang);
  if (r.ok) text($("#z-speichern"), "Gespeichert ✓");
});
$("#z-oeffnen").addEventListener("click", () => plattformOeffnen());

$("#form-kunde").addEventListener("submit", e => {
  e.preventDefault();
  const z = plattformPruefen(); if (!z) return;
  const f = e.target;
  const d = Object.assign(formular(f), z);
  if (!d.name.trim() || !d.ip.trim() || !d.passwort) {
    meldung("Angaben fehlen", "Bitte Name, IP-Adresse und Passwort des Kundenservers eintragen."); return;
  }
  schrittAusfuehren("„" + d.name.trim() + "“ wird verbunden", "„" + d.name.trim() + "“ ist verbunden",
    () => api().kunde_verbinden(d), () => {
      f.reset();
      meldung("✓ Kundenserver verbunden", "„" + d.name.trim() + "“ ist verbunden und erscheint in etwa einer Minute in der Übersicht der Plattform.", [
        { text: "Zur Plattform →", aktion: () => plattformOeffnen() },
        { text: "Weiteren Server verbinden", zweitrangig: true, aktion: () => f.name.focus() },
      ]);
    });
});

function einstellungenSenden(f, titel) {
  const z = plattformPruefen(); if (!z) return;
  const d = Object.assign(formular(f), z);
  schrittAusfuehren(titel + " werden gespeichert", titel + " gespeichert", () => api().einstellungen_speichern(d), () => {
    const pw = f.querySelector("[name=SMTP_PASSWORT]"); if (pw) pw.value = "";
    meldung("✓ Gespeichert", f.id === "form-email"
      ? "Die E-Mail-Einstellungen sind eingetragen. Mit „Test-E-Mail senden“ prüfen Sie, ob Nachrichten ankommen."
      : "Beszel ist eingetragen. Verbinden Sie schon verbundene Kundenserver unter „3 · Kundenserver“ noch einmal, damit sie in Beszel erscheinen.");
  });
}
$("#form-email").addEventListener("submit", e => { e.preventDefault(); einstellungenSenden(e.target, "E-Mail-Einstellungen"); });
$("#form-beszel").addEventListener("submit", e => { e.preventDefault(); einstellungenSenden(e.target, "Beszel-Einstellungen"); });

$("#test-email").addEventListener("click", () => {
  const z = plattformPruefen(); if (!z) return;
  schrittAusfuehren("Test-E-Mail wird gesendet", "Test-E-Mail gesendet", () => api().test_email(z),
    () => meldung("✓ Test-E-Mail gesendet", "Bitte im Postfach nachsehen (auch im Spam-Ordner)."));
});

async function plattformOeffnen(url) {
  const r = await api().plattform_oeffnen(url || merk.plattform_url || "");
  if (!r.ok) meldung("Plattform öffnen", r.fehler);
}
$("#plattform-oeffnen").addEventListener("click", () => plattformOeffnen());
$("#beszel-oeffnen").addEventListener("click", () => {
  if (!merk.plattform_url) { meldung("Beszel öffnen", "Bitte zuerst die Plattform einrichten."); return; }
  plattformOeffnen(merk.plattform_url.replace("https://", "https://beszel."));
});

/* ---------------------------------------------------------------- Start */
async function starten() {
  const z = await api().zustand();
  merk = z.merk || {};
  felderVorbelegen();
  darstellen();
  zeigeSeite(window.STARTSEITE || "start");
  $(merk.plattform_ip ? "#plattform_passwort" : "#plattform_ip").focus();
  window.assistentBereit = true;
}
if (window.pywebview && window.pywebview.api) starten();
else window.addEventListener("pywebviewready", starten);
