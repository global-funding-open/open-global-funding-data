// The page of one listing: the copy button, and a note once the deadline has passed.
(function () {
  var button = document.getElementById("copy"), said = document.getElementById("copied"), ended = document.getElementById("ended");
  if (ended && Number(ended.dataset.closes) <= Date.now()) ended.hidden = false;
  if (!button) return;
  function done() { said.textContent = "Copied. Paste it into a post, a group or a message."; }
  // Older browsers cannot copy for us, so show the words ready to copy by hand.
  function byHand() {
    var box = document.createElement("textarea");
    box.value = button.dataset.text; box.rows = 9; box.readOnly = true; box.setAttribute("aria-label", "Text to copy");
    said.replaceChildren("Select this text and copy it.", box); box.select();
  }
  button.hidden = false;
  button.onclick = function () {
    try { navigator.clipboard.writeText(button.dataset.text).then(done, byHand); } catch (e) { byHand(); }
  };
})();
