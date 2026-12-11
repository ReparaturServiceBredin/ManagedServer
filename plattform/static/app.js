// Kopieren in die Zwischenablage (ohne Inline-Skripte wegen Content-Security-Policy)
document.addEventListener("click", function (e) {
  var knopf = e.target.closest("[data-kopieren]");
  if (!knopf) return;
  navigator.clipboard.writeText(knopf.getAttribute("data-kopieren")).then(function () {
    var alt = knopf.textContent;
    knopf.textContent = "Kopiert ✓";
    setTimeout(function () { knopf.textContent = alt; }, 2000);
  });
});
