// The share panel. A phone opens its own list of apps. A computer gets a button for each place.
// The links only open when they are pressed, and nothing here follows the visitor.
function sharePanel(item) { // title, text, and if there is one: link and picture (addresses)
  var q = encodeURIComponent, whole = item.text + (item.link ? "\n\nDetails: " + item.link : "") + "\n\nFound on Open Global Funding Data, free to use.";
  var panel = document.createElement("div"), main = row(), places = row(), said = document.createElement("p"), file;
  var phone = navigator.share && matchMedia("(pointer:coarse)").matches;
  panel.className = "sharepanel"; said.className = "trackinfo"; said.setAttribute("role", "status");
  function row() { var n = document.createElement("div"); n.className = "actions"; return n; }
  function button(words, act, first) { var b = document.createElement("button"); b.type = "button"; b.textContent = words; if (first) b.className = "primary"; b.onclick = act; main.append(b); return b; }
  function place(name, address) { var a = document.createElement("a"); a.className = "btn"; a.href = address; a.textContent = name; if (name !== "Email") { a.target = "_blank"; a.rel = "noopener"; } a.setAttribute("aria-label", "Share by " + name + ": " + item.title); places.append(a); }
  function send(data) { navigator.share(data).catch(function (e) { if (e.name !== "AbortError") said.textContent = "Your device could not open its apps. Copy the text instead."; }); }
  // Older browsers cannot copy for us, so show the words ready to copy by hand.
  function byHand() {
    var box = document.createElement("textarea");
    box.value = whole; box.rows = 9; box.readOnly = true; box.setAttribute("aria-label", "Text to copy");
    said.replaceChildren("Select this text and copy it.", box); box.select();
  }
  function copy() { try { navigator.clipboard.writeText(whole).then(function () { said.textContent = "Copied. Paste it anywhere you like."; }, byHand); } catch (e) { byHand(); } }

  if (navigator.share) button(phone ? "Share to any app" : "Open share menu", function () {
    send(item.link ? { title: item.title, text: item.text, url: item.link } : { title: item.title, text: whole });
  }, phone);
  button("Copy text" + (item.link ? " and link" : ""), copy, !phone);
  if (item.picture) {
    var name = item.picture.split("/").pop();
    // Fetched now, because a browser only shares or saves straight after a press.
    fetch(item.picture).then(function (r) { if (!r.ok) throw 0; return r.blob(); }).then(function (b) { file = new File([b], name, { type: "image/png" }); }).catch(function () {});
    var canSend = false;
    try { canSend = phone && navigator.canShare({ files: [new File([""], name, { type: "image/png" })] }); } catch (e) {}
    button(canSend ? "Share picture" : "Save picture", function () {
      if (canSend && file) return send({ files: [file] });
      var a = document.createElement("a"); a.href = item.picture; a.download = name; a.click();
    });
  }
  if (!phone) {
    place("WhatsApp", "https://wa.me/?text=" + q(whole));
    if (item.link) {
      place("Facebook", "https://www.facebook.com/sharer/sharer.php?u=" + q(item.link));
      place("LinkedIn", "https://www.linkedin.com/sharing/share-offsite/?url=" + q(item.link));
      place("X", "https://twitter.com/intent/tweet?text=" + q(item.title) + "&url=" + q(item.link));
      place("Telegram", "https://t.me/share/url?url=" + q(item.link) + "&text=" + q(item.text));
    }
    place("Email", "mailto:?subject=" + q(item.title) + "&body=" + q(whole));
  }
  panel.append(main); if (!phone) panel.append(places); panel.append(said);
  return panel;
}
// On the page of one listing or one list, the panel goes where the page asks for it.
(function () {
  var here = document.getElementById("sharehere"), ended = document.getElementById("ended");
  if (ended && Number(ended.dataset.closes) <= Date.now()) ended.hidden = false;
  if (here) here.append(sharePanel(here.dataset));
})();
