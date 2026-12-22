// Light is the default. The choice is remembered on this device.
(function () {
  var root = document.documentElement;
  function saved() { try { return localStorage.getItem("theme"); } catch (e) { return null; } }
  function apply(theme) { root.dataset.theme = theme === "dark" ? "dark" : "light"; }
  apply(saved());
  addEventListener("DOMContentLoaded", function () {
    var button = document.getElementById("theme");
    function label() {
      var dark = root.dataset.theme === "dark", words = dark ? "Light mode" : "Dark mode";
      button.textContent = dark ? "☀" : "☾";
      button.setAttribute("aria-label", "Switch to " + words.toLowerCase());
      button.title = "Switch to " + words.toLowerCase();
    }
    label();
    button.hidden = false;
    button.onclick = function () {
      apply(root.dataset.theme === "dark" ? "light" : "dark");
      try { localStorage.setItem("theme", root.dataset.theme); } catch (e) {}
      label();
    };
  });
})();
