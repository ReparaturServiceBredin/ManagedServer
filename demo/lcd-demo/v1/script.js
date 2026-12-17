/* Lier Car Detail – Demo. Kein Tracking, keine Cookies. */
(function () {
  "use strict";
  var $ = function (s, el) { return (el || document).querySelector(s); };
  var $$ = function (s, el) { return Array.prototype.slice.call((el || document).querySelectorAll(s)); };

  /* Fehlende Bilder/Logos: Platzhalter statt kaputtem Bild */
  function bildFehlt(img) {
    var p = img.parentElement;
    if (p) p.classList.add("fehlt");
    img.setAttribute("hidden", "");
  }
  $$("img[src]").forEach(function (img) {
    if (img.complete && img.naturalWidth === 0) bildFehlt(img);
    img.addEventListener("error", function () { bildFehlt(img); });
    img.addEventListener("load", function () { if (img.parentElement) img.parentElement.classList.add("da"); });
    if (img.complete && img.naturalWidth > 0 && img.parentElement) img.parentElement.classList.add("da");
  });

  /* Kopfzeile: Schatten beim Scrollen */
  var kopf = $("#kopf");
  function scroll() { if (kopf) kopf.classList.toggle("gescrollt", window.scrollY > 10); }
  window.addEventListener("scroll", scroll, { passive: true });
  scroll();

  /* Burger-Menü */
  var burger = $("#burger"), menue = $("#menue");
  if (burger && menue) {
    burger.addEventListener("click", function () {
      var offen = document.body.classList.toggle("menue-offen");
      burger.setAttribute("aria-expanded", offen ? "true" : "false");
      burger.setAttribute("aria-label", offen ? "Menü schließen" : "Menü öffnen");
    });
    $$("a", menue).forEach(function (a) {
      a.addEventListener("click", function () {
        document.body.classList.remove("menue-offen");
        burger.setAttribute("aria-expanded", "false");
      });
    });
  }

  /* Sanftes Einblenden beim Scrollen */
  var ruhig = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  if ("IntersectionObserver" in window && !ruhig) {
    document.documentElement.classList.add("animiert");
    var io = new IntersectionObserver(function (eintraege) {
      eintraege.forEach(function (e) {
        if (e.isIntersecting) { e.target.classList.add("sichtbar"); io.unobserve(e.target); }
      });
    }, { rootMargin: "0px 0px -8% 0px", threshold: 0.08 });
    $$(".fade").forEach(function (el, i) {
      el.style.transitionDelay = (i % 3) * 70 + "ms";
      io.observe(el);
    });
  }

  /* Vorher/Nachher-Regler */
  $$(".vn").forEach(function (vn) {
    var regler = $(".vn-regler", vn);
    function setzen() { vn.style.setProperty("--pos", regler.value + "%"); }
    regler.addEventListener("input", setzen);
    setzen();
  });

  /* Lightbox für die Galerie */
  var lb = $("#lightbox");
  if (lb && typeof lb.showModal === "function") {
    var lbBild = $("img", lb);
    $$(".kachel").forEach(function (k) {
      k.addEventListener("click", function () {
        var img = $("img", k);
        if (!img || img.hasAttribute("hidden") || !img.naturalWidth) return;   // Platzhalter: nichts zu zeigen
        lbBild.src = img.src;
        lbBild.alt = img.alt;
        lb.showModal();
      });
    });
    $(".lb-zu", lb).addEventListener("click", function () { lb.close(); });
    lb.addEventListener("click", function (e) { if (e.target === lb) lb.close(); });
  }
})();
