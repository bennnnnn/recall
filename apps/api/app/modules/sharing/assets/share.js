// A shared chat's page (modules/sharing/page.py): draws its maths with KaTeX and writes its
// date in the page's language. Without it the page still reads: TeX as written, an ISO date.
(function () {
  "use strict";

  function drawMaths() {
    var katex = window.katex;
    if (!katex) return;
    var nodes = document.querySelectorAll("[data-tex]");
    for (var i = 0; i < nodes.length; i += 1) {
      var node = nodes[i];
      try {
        katex.render(node.textContent || "", node, {
          displayMode: node.getAttribute("data-display") === "1",
          throwOnError: false,
          strict: "ignore",
          trust: false,
          output: "html",
        });
      } catch (error) {
        // The TeX stays as written.
      }
    }
  }

  function writeDates() {
    var lang = document.documentElement.lang || "en";
    var nodes = document.querySelectorAll("time[data-local]");
    for (var i = 0; i < nodes.length; i += 1) {
      var node = nodes[i];
      var when = new Date(node.getAttribute("datetime") + "T12:00:00Z");
      if (isNaN(when.getTime())) continue;
      try {
        node.textContent = when.toLocaleDateString(lang, { year: "numeric", month: "long", day: "numeric" });
      } catch (error) {
        // The ISO date stays.
      }
    }
  }

  function run() {
    drawMaths();
    writeDates();
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", run);
  else run();
})();
