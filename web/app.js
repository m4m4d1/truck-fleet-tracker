// Truck Fleet Tracking System dashboard. Talks to the API; when there is no API
// (the GitHub Pages demo) it reads the same responses from data/demo.json.
(function () {
  "use strict";
  var root = document.documentElement;
  var demo = null;
  var selected = null;
  var chart = null;
  var corridorFilter = "";

  // ---- language ---------------------------------------------------------
  try {
    var saved = localStorage.getItem("lang") || ((navigator.language || "").slice(0, 2) === "id" ? "id" : "en");
    root.dataset.lang = saved;
  } catch (e) {}
  function lang() { return root.dataset.lang === "id" ? "id" : "en"; }
  document.querySelector(".lang").addEventListener("click", function () {
    root.dataset.lang = root.dataset.lang === "en" ? "id" : "en";
    try { localStorage.setItem("lang", root.dataset.lang); } catch (e) {}
    labelFilter();
    if (trucksCache.length) { renderTable(trucksCache); select(selected); }
  });

  function esc(s) { var d = document.createElement("div"); d.textContent = s == null ? "" : String(s); return d.innerHTML; }
  function t(en, id) { return '<span class="t-en">' + esc(en) + '</span><span class="t-id">' + esc(id) + "</span>"; }
  function fmt(v, digits) { return v == null ? "–" : Number(v).toFixed(digits == null ? 1 : digits); }
  function when(iso, withDay) {
    if (!iso) return "–";
    var opts = { hour: "2-digit", minute: "2-digit" };
    if (withDay) opts.weekday = "short";
    return new Date(iso).toLocaleString(lang() === "id" ? "id-ID" : "en-GB", opts);
  }
  function delayText(min) {
    if (min == null) return "–";
    return (min > 0 ? "+" : "") + min;
  }
  function delayClass(trip, limit) {
    if (!trip || trip.delay_min == null) return "num";
    return trip.delay_min > limit ? "num late" : trip.delay_min < 0 ? "num early" : "num";
  }

  // ---- data -------------------------------------------------------------
  async function api(path) {
    if (!demo) {
      try {
        var res = await fetch("api/" + path);
        if (res.ok && (res.headers.get("content-type") || "").indexOf("json") !== -1) return res.json();
      } catch (e) {}
      var file = await fetch("data/demo.json");
      demo = await file.json();
      document.body.classList.add("is-demo");
    }
    return demo.api[path];
  }

  var LATE = 60;          // replaced by the API's thresholds on load
  var MAX_DRIVE = 240;
  var FLAGS = {
    overloaded: ["ODOL", "ODOL"], late: ["LATE", "TELAT"],
    driving_hours: ["HOURS", "JAM"], unexpected_stop: ["STOP", "HENTI"]
  };

  // ---- rendering --------------------------------------------------------
  function stateTag(truck) {
    return '<span class="status s-' + truck.state + '">' + t(truck.state_label.en, truck.state_label.id) + "</span>";
  }
  function flags(truck) {
    return (truck.alert_kinds || []).map(function (k) {
      return '<span class="flag f-' + k + '">' + t(FLAGS[k][0], FLAGS[k][1]) + "</span>";
    }).join("");
  }
  function bar(pct) {
    return '<div class="bar"><i style="width:' + Math.max(0, Math.min(100, pct || 0)) + '%"></i></div>';
  }

  function renderKpis(s) {
    var items = [
      ["var(--accent)", s.en_route + "<small>/" + s.trucks + "</small>", "Trucks on the road", "Truk di jalan"],
      ["var(--good)", s.on_time_pct == null ? "–" : fmt(s.on_time_pct, 0) + "<small>%</small>", "On time (24 h)", "Tepat waktu (24 jam)"],
      ["var(--late)", esc(s.late_trips), "Late trips (24 h)", "Perjalanan terlambat (24 jam)"],
      ["var(--heavy)", esc(s.overloaded_en_route), "Overloaded on the road", "Muatan berlebih di jalan"],
      ["var(--rest)", s.fuel_l_per_100km == null ? "–" : fmt(s.fuel_l_per_100km, 1), "Fuel, L/100 km (72 h)", "BBM, L/100 km (72 jam)"],
      ["var(--muted)", esc(s.alerts_24h), "Alerts (24 h)", "Peringatan (24 jam)"]
    ];
    document.getElementById("kpis").innerHTML = items.map(function (k) {
      return '<div class="kpi" style="--c:' + k[0] + '"><b>' + k[1] + "</b><span>" + t(k[2], k[3]) + "</span></div>";
    }).join("");
  }

  function renderTable(trucks) {
    var order = { stopped: 0, driving: 1, resting: 2, depot: 3 };
    var rows = trucks.filter(function (x) { return !corridorFilter || x.corridor === corridorFilter; }).sort(function (a, b) {
      var da = a.trip && a.trip.status === "en_route" ? a.trip.delay_min : -9999;
      var db = b.trip && b.trip.status === "en_route" ? b.trip.delay_min : -9999;
      return (order[a.state] - order[b.state]) || (db - da);
    });
    document.getElementById("truck-rows").innerHTML = rows.map(function (x) {
      var trip = x.trip || {};
      var onRoad = trip.status === "en_route";
      var route = trip.origin ? esc(trip.origin.split(" (")[0]) + " → " + esc(trip.destination.split(" (")[0]) : "–";
      var next = !onRoad && trip.status === "planned" ? "<small>" + t("departs ", "berangkat ") + esc(when(trip.departure_planned, true)) + "</small>" : "";
      return '<tr data-id="' + esc(x.id) + '"' + (x.id === selected ? ' class="selected"' : "") + ">" +
        "<td><b>" + esc(x.plate) + "</b>" + flags(x) + "<small>" + t(x.type_label.en, x.type_label.id) + "</small></td>" +
        "<td>" + stateTag(x) + "<small>" + esc(x.corridor_name) + "</small></td>" +
        "<td>" + route + next + "</td>" +
        "<td>" + (onRoad ? bar(trip.progress_pct) + '<span class="bar-label">' + fmt(trip.progress_pct, 0) + "% · " + fmt(trip.km_left, 0) + " km</span>" : '<span class="muted">–</span>') + "</td>" +
        '<td class="num">' + (onRoad ? esc(when(trip.eta, true)) : "–") + "</td>" +
        '<td class="' + (onRoad ? delayClass(trip, LATE) : "num") + '">' + (onRoad ? delayText(trip.delay_min) : "–") + "</td>" +
        '<td class="num">' + (onRoad && x.latest ? fmt(x.latest.speed_kmh, 0) : "–") + "</td></tr>";
    }).join("");
  }

  function param(en, id, value, unit, over) {
    return '<div class="param' + (over ? " over" : "") + '"><span>' + t(en, id) + "</span><b>" + value + "</b> <small>" + unit + "</small></div>";
  }

  async function renderDetail(truck) {
    var trip = truck.trip || {};
    var onRoad = trip.status === "en_route";
    document.getElementById("d-name").innerHTML = esc(truck.plate) + flags(truck);
    document.getElementById("d-where").innerHTML = t(truck.type_label.en, truck.type_label.id) + " · " + esc(truck.corridor_name);
    document.getElementById("d-status").innerHTML = stateTag(truck) + (trip.current_stop ?
      ' <span class="muted">' + t("for " + trip.current_stop.minutes + " min", "selama " + trip.current_stop.minutes + " menit") +
      (trip.current_stop.rest_stop ? " · " + esc(trip.current_stop.rest_stop) : "") + "</span>" : "");
    var d = document.getElementById("d-delay");
    d.textContent = onRoad ? delayText(trip.delay_min) : "–";
    d.className = onRoad && trip.delay_min > LATE ? "late" : "";

    var head = trip.origin ? esc(trip.origin) + " → " + esc(trip.destination) + ' <span class="muted">· ' + esc(trip.cargo) + "</span>" : "";
    if (onRoad) head += bar(trip.progress_pct);
    else if (trip.status === "planned") head += '<div class="muted">' + t("Next departure ", "Berangkat berikutnya ") + esc(when(trip.departure_planned, true)) + "</div>";
    document.getElementById("d-route").innerHTML = head;

    var load = trip.load || {};
    document.getElementById("d-params").innerHTML = [
      param("Distance left", "Sisa jarak", onRoad ? fmt(trip.km_left, 0) : "–", "km / " + fmt(trip.km_total, 0)),
      param("ETA", "Perkiraan tiba", onRoad ? esc(when(trip.eta, true)) : esc(when(trip.arrival_planned, true)), ""),
      param("Fuel used", "BBM terpakai", fmt(trip.fuel_l, 0), "L · " + fmt(trip.l_per_100km, 1) + " L/100 km"),
      param("Gross weight", "Berat total", fmt(load.gross_t, 1), "t / JBI " + fmt(load.jbi_t, 1), load.gross_over_pct > load.tolerance_pct),
      param("Heaviest axle", "Sumbu terberat", fmt(load.max_axle_t, 1), "t / MST " + fmt(load.mst_t, 0), load.axle_over_pct > load.tolerance_pct),
      param("Average speed", "Kecepatan rata-rata", fmt(trip.avg_speed_kmh, 0), "km/h")
    ].join("");

    var drivers = (trip.driving && trip.driving.drivers && trip.driving.drivers.length) ? trip.driving.drivers :
      (trip.drivers || []).map(function (x) { return { name: x.name, driving_min: null, continuous_min: null }; });
    document.getElementById("d-drivers").innerHTML = drivers.map(function (x) {
      var over = x.continuous_min > MAX_DRIVE ? ' class="bad"' : "";
      return "<li><span>" + esc(x.name) + "</span><span" + over + ">" +
        (x.driving_min == null ? "–" : fmt(x.driving_min / 60, 1) + " h / " + x.continuous_min + " min") + "</span></li>";
    }).join("") || '<li class="muted">–</li>';

    var history = await api("trucks/" + truck.id + "/pings?hours=24") || [];
    var labels = history.map(function (h) { return when(h.timestamp, true); });
    var style = getComputedStyle(root);
    var datasets = [
      { label: "km/h", data: history.map(function (h) { return h.speed_kmh; }), borderColor: style.getPropertyValue("--accent").trim(), yAxisID: "y" },
      { label: lang() === "id" ? "km perjalanan" : "trip km", data: history.map(function (h) { return h.trip_km; }), borderColor: style.getPropertyValue("--rest").trim(), yAxisID: "y1", spanGaps: false }
    ];
    datasets.forEach(function (x) { x.borderWidth = 2; x.pointRadius = 0; x.tension = 0.25; });
    if (chart) chart.destroy();
    chart = new window.Chart(document.getElementById("d-chart"), {
      type: "line",
      data: { labels: labels, datasets: datasets },
      options: {
        responsive: true, maintainAspectRatio: false, animation: false,
        interaction: { mode: "index", intersect: false },
        plugins: { legend: { labels: { boxWidth: 12, color: style.getPropertyValue("--muted").trim() } } },
        scales: {
          x: { ticks: { maxTicksLimit: 6, color: style.getPropertyValue("--muted").trim() }, grid: { display: false } },
          y: { position: "left", min: 0, title: { display: true, text: "km/h" }, grid: { color: style.getPropertyValue("--line").trim() } },
          y1: { position: "right", min: 0, title: { display: true, text: "km" }, grid: { display: false } }
        }
      }
    });
  }

  // ---- wiring -----------------------------------------------------------
  var trucksCache = [];

  function labelFilter() {
    var first = document.querySelector("#corridor-filter option");
    if (first) first.textContent = lang() === "id" ? "Semua koridor" : "All corridors";
  }

  function fillFilter(trucks) {
    var sel = document.getElementById("corridor-filter");
    if (sel.options.length > 1) return;
    var seen = {};
    trucks.forEach(function (x) {
      if (seen[x.corridor]) return;
      seen[x.corridor] = true;
      var o = document.createElement("option");
      o.value = x.corridor;
      o.textContent = x.corridor_name;
      sel.appendChild(o);
    });
    labelFilter();
  }

  document.getElementById("corridor-filter").addEventListener("change", function (e) {
    corridorFilter = e.target.value;
    renderTable(trucksCache);
    document.dispatchEvent(new CustomEvent("tf:filter", { detail: corridorFilter }));
  });

  function select(id) {
    selected = id;
    var x = trucksCache.find(function (y) { return y.id === id; });
    if (!x) return;
    document.querySelectorAll("#truck-rows tr").forEach(function (tr) { tr.classList.toggle("selected", tr.dataset.id === id); });
    renderDetail(x);
    document.dispatchEvent(new CustomEvent("tf:selected", { detail: x }));
  }

  document.getElementById("truck-rows").addEventListener("click", function (e) {
    var tr = e.target.closest("tr");
    if (tr) select(tr.dataset.id);
  });
  document.addEventListener("tf:select", function (e) { select(e.detail); });

  async function refresh() {
    var results = await Promise.all([api("trucks"), api("summary"), api("meta")]);
    if (results[2]) {
      LATE = results[2].thresholds.late_minutes;
      MAX_DRIVE = results[2].thresholds.max_continuous_drive_min;
    }
    trucksCache = results[0];
    fillFilter(trucksCache);
    renderKpis(results[1]);
    renderTable(trucksCache);
    var latest = trucksCache.map(function (x) { return x.latest && x.latest.timestamp; }).filter(Boolean).sort().pop();
    document.getElementById("updated").textContent = latest ? new Date(latest).toLocaleString() : "–";
    if (!selected && results[1].worst) selected = results[1].worst.truck_id;
    if (!selected && trucksCache.length) selected = trucksCache[0].id;
    select(selected);
    document.dispatchEvent(new CustomEvent("tf:data", { detail: { trucks: trucksCache, api: api } }));
  }

  refresh();
  setInterval(function () { if (!demo) refresh(); }, 60000);
})();
