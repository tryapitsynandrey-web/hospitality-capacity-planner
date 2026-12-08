(function () {
  "use strict";
  // Heatmap toggle: without JS both heatmaps stay visible.
  var toggle = document.querySelector("[data-heat-toggle]");
  if (toggle) {
    var buttons = toggle.querySelectorAll("button");
    var show = function (id) {
      buttons.forEach(function (b) { b.setAttribute("aria-pressed", String(b.dataset.show === id)); });
      document.querySelectorAll("[data-heat]").forEach(function (f) { f.hidden = f.id !== id; });
    };
    buttons.forEach(function (b) { b.addEventListener("click", function () { show(b.dataset.show); }); });
    toggle.hidden = false;
    show("heat-away");
  }

  // Staffing explorer: looks results up in the precomputed grid, computes nothing.
  var root = document.querySelector("[data-explorer]");
  var data = document.getElementById("grid-data");
  if (!root || !data) return;
  var g = JSON.parse(data.textContent);
  var $ = function (id) { return document.getElementById(id); };
  var pct = function (x) { return Math.round(x * 100) + "%"; };
  var day = $("ex-day"), hour = $("ex-hour"), agents = $("ex-agents");

  function render() {
    var d = Number(day.value), h = Number(hour.value), n = Number(agents.value);
    var i = g.agents.indexOf(n);
    var sl = g.service_level[d][h][i], asa = g.asa_min[d][h][i];
    var base = g.baseline[d][h];
    $("ex-agents-out").textContent = n;
    $("ex-arrivals").textContent = g.arrivals[d][h].toFixed(1);
    $("ex-baseline").textContent = base + (base === 1 ? " therapist" : " therapists");
    $("ex-sl").textContent = pct(sl);
    $("ex-asa").textContent = asa === null ? "no steady state" : asa.toFixed(1) + " min";
    var load = g.arrivals[d][h] * g.aht_min / 60;
    $("ex-verdict").textContent = asa === null
      ? "Overloaded: " + load.toFixed(1) + " therapists' worth of work arrives each hour, at least the " + n + " on shift, so the model has no steady state."
      : sl >= g.target_sl
        ? "Meets the target of " + pct(g.target_sl) + " within " + g.target_wait_min + " minutes."
        : "Below the target of " + pct(g.target_sl) + " within " + g.target_wait_min + " minutes.";
    var curve = $("ex-curve");
    curve.textContent = "";
    g.agents.forEach(function (a, k) {
      var v = g.service_level[d][h][k];
      var row = document.createElement("div");
      row.className = "sl-row" + (a === n ? " current" : "");
      var label = document.createElement("span");
      label.textContent = a + (a === 1 ? " therapist" : " therapists") + (a === base ? " (rota)" : "");
      var track = document.createElement("span");
      track.className = "sl-track";
      var fill = document.createElement("span");
      fill.className = "sl-fill";
      fill.style.width = (v * 100).toFixed(1) + "%";
      fill.style.display = "block";
      var target = document.createElement("span");
      target.className = "sl-target";
      target.style.left = (g.target_sl * 100) + "%";
      track.append(fill, target);
      var value = document.createElement("span");
      value.className = "mono";
      value.textContent = pct(v);
      row.append(label, track, value);
      curve.append(row);
    });
  }

  [day, hour, agents].forEach(function (el) { el.addEventListener("input", render); });
  root.hidden = false;
  render();
})();
