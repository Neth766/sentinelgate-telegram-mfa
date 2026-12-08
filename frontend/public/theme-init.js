// Applies the saved theme before first paint (external file to keep CSP free of inline scripts).
(function () {
  try {
    var t = localStorage.getItem("sg-theme");
    if (!t) t = window.matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark";
    document.documentElement.dataset.theme = t;
  } catch (e) { document.documentElement.dataset.theme = "dark"; }
})();
