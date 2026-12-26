// Filters for the Resources page and the Find providers page.
// Every item is already on the page. This only hides the ones that do not fit, so both pages also work without it.
"use strict";
(function () {
  const $ = id => document.getElementById(id), form = $("pick"), search = $("search"), more = $("more"), kinds = $("kinds");
  const items = [...document.querySelectorAll("[data-item]")], choices = JSON.parse($("choices").textContent);
  const selects = [...form.querySelectorAll("select")], keys = selects.map(s => s.id), step = Number(form.dataset.step) || Infinity;
  const plain = s => s.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase(), texts = new Map(items.map(i => [i, plain(i.textContent)]));
  const first = Object.fromEntries(selects.map(s => [s.id, s.dataset.any]));
  let limit = step, all = false;
  // An item without a country is open to many countries, so it fits each of them.
  const fits = (item, key, value) => !value || (item.dataset[key] ? item.dataset[key].split("|").includes(value) : key === "country");
  const chosen = () => Object.fromEntries(keys.map(k => [k, $(k).value]));
  const found = item => !search || plain(search.value).split(/\s+/).every(w => texts.get(item).includes(w));

  function menus(now) {
    // Offer only choices that lead somewhere.
    for (const key of keys) {
      const others = items.filter(i => found(i) && keys.every(k => k === key || fits(i, k, now[k])));
      const list = choices[key].filter(([v]) => v === now[key] || others.some(i => fits(i, key, v)));
      $(key).replaceChildren(new Option(first[key], ""), ...list.map(([v, t]) => new Option(t, v)));
      $(key).value = now[key];
    }
  }
  function show(now) {
    menus(now);
    const picked = keys.some(k => now[k]) || !!(search && search.value.trim());
    let left = items.filter(i => found(i) && keys.every(k => fits(i, k, now[k])));
    // Offices in the chosen country come first.
    if (now.country && form.dataset.step) {
      left = [...left.filter(i => i.dataset.country), ...left.filter(i => !i.dataset.country)];
      left.forEach(i => i.parentNode.append(i));
    }
    const seen = new Set(left.slice(0, limit));
    items.forEach(i => { i.hidden = !seen.has(i); });
    // Without a filter, the Find providers page shows the list of services instead of a very long table.
    const start = kinds && !picked && !all;
    if (kinds) { kinds.hidden = !start; $("find").hidden = start; }
    document.querySelectorAll(".group[data-group]").forEach(g => {
      const n = g.querySelectorAll("[data-item]:not([hidden])").length;
      g.hidden = !n; g.open = picked; g.querySelector("summary span").textContent = `(${n})`;
    });
    const local = !now.country || left.some(i => i.dataset.country), place = now.country && $("country").selectedOptions[0].text;
    $("count").textContent = !left.length ? (kinds ? "Nothing here yet. Clear a filter, use another word, or email us below." : "Nothing fits. Clear a filter or use another word.")
      : left.length + (left.length === 1 ? " result" : " results") + (local ? "" : `. We have no local offices for ${place} yet, but these are open to people there.`);
    if (kinds && !local) $("count").textContent = $("count").textContent.replace(" results", " providers");
    if (kinds && local && left.length) $("count").textContent = start ? "Choose a service" : left.length + (left.length === 1 ? " provider" : " providers");
    if (more) { more.hidden = !start && left.length <= limit; more.textContent = start ? `Show all ${left.length} providers` : "Show more"; }
    $("clear").hidden = !picked;
    const q = new URLSearchParams(Object.entries(now).filter(([, v]) => v)).toString();
    return location.pathname + (q ? "?" + q : "");
  }
  const update = () => { limit = step; all = false; history.replaceState(null, "", show(chosen())); };
  const asked = new URLSearchParams(location.search);
  show(Object.fromEntries(keys.map(k => [k, choices[k].some(([v]) => v === asked.get(k)) ? asked.get(k) : ""])));
  form.hidden = $("found").hidden = false;
  form.onchange = update;
  form.onsubmit = e => e.preventDefault();
  if (search) search.oninput = update;
  if (more) more.onclick = () => { if (!$("find").hidden) limit += step; all = true; show(chosen()); };
  $("clear").onclick = () => { if (search) search.value = ""; keys.forEach(k => { $(k).value = ""; }); update(); selects[0].focus(); };
  if (asked.size && !location.hash) $(kinds ? "pick" : "find").scrollIntoView();
})();
