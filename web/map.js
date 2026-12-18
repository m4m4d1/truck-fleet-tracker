// Corridor map with live truck markers, and the alerts panel. Listens to the
// dashboard's events from app.js.
(function () {
  "use strict";
  var STATES = {
    driving: ["--good", "Driving", "Berjalan"], resting: ["--rest", "Resting", "Istirahat"],
    stopped: ["--heavy", "Stopped", "Berhenti"], depot: ["--depot", "At depot", "Di depo"]
  };
  var map = null;
  var markers = {};
  var lines = {};
  var corridors = null;
  var trucks = [];

  function esc(s) { var d = document.createElement("div"); d.textContent = s == null ? "" : String(s); return d.innerHTML; }
  function t(en, id) { return '<span class="t-en">' + esc(en) + '</span><span class="t-id">' + esc(id) + "</span>"; }
  function color(state) { return getComputedStyle(document.documentElement).getPropertyValue((STATES[state] || STATES.depot)[0]).trim(); }
  function select(id) { document.dispatchEvent(new CustomEvent("tf:select", { detail: id })); }

  function drawCorridors(list) {
    var bounds = [];
    list.forEach(function (c) {
      lines[c.id] = window.L.polyline(c.path, { color: c.color, weight: 5, opacity: 0.55 })
        .bindTooltip(esc(c.name) + " · " + c.km + " km · MST " + c.mst_t + " t").addTo(map);
      c.rest_stops.forEach(function (r) {
        window.L.circleMarker([r.lat, r.lon], { radius: 3, color: c.color, weight: 1, fillColor: "#fff", fillOpacity: 1 })
          .bindTooltip(esc(r.name) + " · rest stop / tempat istirahat").addTo(map);
      });
      bounds = bounds.concat(c.path);
    });
    map.fitBounds(bounds, { padding: [20, 20] });
    document.getElementById("legend").innerHTML = list.map(function (c) {
      return '<span class="line" style="--lc:' + c.color + '">' + esc(c.name) + "</span>";
    }).join("") + Object.keys(STATES).map(function (k) {
      return '<span class="status s-' + k + '">' + t(STATES[k][1], STATES[k][2]) + "</span>";
    }).join("");
  }

  function popup(x) {
    var trip = x.trip || {};
    var html = "<b>" + esc(x.plate) + "</b> · " + esc(x.corridor_name) + "<br>" + t(STATES[x.state][1], STATES[x.state][2]);
    if (trip.status === "en_route") {
      html += " · " + (x.latest ? Math.round(x.latest.speed_kmh) + " km/h" : "") +
        "<br>" + esc(trip.origin) + " → " + esc(trip.destination) +
        "<br>" + Math.round(trip.progress_pct) + "% · " + t("delay ", "selisih ") + (trip.delay_min > 0 ? "+" : "") + trip.delay_min + " min";
    }
    return html;
  }

  function drawTrucks(list) {
    list.forEach(function (x) {
      if (!x.latest) return;
      var c = color(x.state);
      var icon = window.L.divIcon({
        className: "", iconSize: [26, 26], iconAnchor: [13, 13],
        html: '<div class="truck-pin" style="background:' + c + '">' + esc(x.id.replace("T", "")) + "</div>"
      });
      var pos = [x.latest.lat, x.latest.lon];
      if (markers[x.id]) {
        markers[x.id].setLatLng(pos).setIcon(icon).setPopupContent(popup(x));
      } else {
        markers[x.id] = window.L.marker(pos, { icon: icon, title: x.plate }).bindPopup(popup(x)).addTo(map)
          .on("click", function () { select(x.id); });
      }
    });
  }

  async function drawMap(detail) {
    if (!window.L) return;
    if (!map) {
      map = window.L.map("map", { scrollWheelZoom: false }).setView([-3, 106], 5);
      window.L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
        maxZoom: 13, attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'
      }).addTo(map);
    }
    if (!corridors) {
      corridors = await detail.api("corridors") || [];
      drawCorridors(corridors);
    }
    drawTrucks(detail.trucks);
  }

  function ago(iso) {
    return new Date(iso).toLocaleString(document.documentElement.dataset.lang === "id" ? "id-ID" : "en-GB",
      { weekday: "short", hour: "2-digit", minute: "2-digit" });
  }

  function drawAlerts(alerts) {
    document.getElementById("alert-count").textContent = alerts.length;
    var list = document.getElementById("alerts");
    if (!alerts.length) {
      list.innerHTML = '<li class="empty">' + t("No alerts in the last 24 hours.", "Tidak ada peringatan dalam 24 jam terakhir.") + "</li>";
      return;
    }
    list.innerHTML = alerts.slice(0, 80).map(function (a) {
      return '<li data-id="' + esc(a.truck_id) + '"><span class="when">' + esc(ago(a.timestamp)) + " · " + esc(a.trip_id) + "</span>" +
        "<span><b>" + esc(a.plate) + "</b> " + t(a.title.en, a.title.id) +
        ' <span class="sev sev-' + a.severity + '">' + t(a.severity === "critical" ? "critical" : "warning",
          a.severity === "critical" ? "kritis" : "waspada") + "</span></span>" +
        '<span class="what">' + t(a.detail.en, a.detail.id) + "</span></li>";
    }).join("");
  }

  document.getElementById("alerts").addEventListener("click", function (e) {
    var li = e.target.closest("li[data-id]");
    if (li) select(li.dataset.id);
  });

  document.addEventListener("tf:data", async function (e) {
    trucks = e.detail.trucks;
    await drawMap(e.detail);
    drawAlerts(await e.detail.api("alerts?hours=24") || []);
  });

  document.addEventListener("tf:selected", function (e) {
    var m = markers[e.detail.id];
    if (m && map) { map.panTo(m.getLatLng()); m.openPopup(); }
  });

  document.addEventListener("tf:filter", function (e) {
    if (!map || !corridors) return;
    var c = corridors.find(function (x) { return x.id === e.detail; });
    map.fitBounds(c ? c.path : [].concat.apply([], corridors.map(function (x) { return x.path; })), { padding: [20, 20] });
  });
})();
