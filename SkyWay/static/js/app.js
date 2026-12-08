// Draws every <canvas data-chart='{...}'> on the page with Chart.js.
document.addEventListener("DOMContentLoaded", function () {
  var palette = ["#1f5eff", "#f59e0b", "#12a150", "#7c5cf0", "#ef4444", "#0ea5e9"];
  if (window.Chart) {
    Chart.defaults.font.family = 'Inter, -apple-system, "Segoe UI", Roboto, "PingFang SC", sans-serif';
    Chart.defaults.color = "#64748b";
  }
  document.querySelectorAll("canvas[data-chart]").forEach(function (canvas) {
    var cfg = JSON.parse(canvas.dataset.chart);
    var isPie = cfg.type === "pie" || cfg.type === "doughnut";
    var money = !!cfg.money;
    var fmt = function (v) {
      return money ? "¥" + Number(v).toLocaleString(undefined, { maximumFractionDigits: 2 }) : Number(v).toLocaleString();
    };
    new Chart(canvas, {
      type: cfg.type || "bar",
      data: {
        labels: cfg.labels,
        datasets: [{
          label: cfg.label || "",
          data: cfg.values,
          backgroundColor: isPie ? palette : (cfg.color || "#1f5eff"),
          borderRadius: isPie ? 0 : 8,
          maxBarThickness: 56,
          borderWidth: isPie ? 2 : 0,
          borderColor: "#fff"
        }]
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        animation: { duration: 900, easing: "easeOutQuart",
                     delay: function (c) { return c.type === "data" && c.mode === "default" ? c.dataIndex * 70 : 0; } },
        plugins: {
          legend: { display: isPie, position: "bottom", labels: { usePointStyle: true, boxWidth: 8, padding: 16 } },
          tooltip: { backgroundColor: "#0a1b36", padding: 10, cornerRadius: 8, callbacks: { label: function (c) { return " " + (isPie ? c.label + ": " : "") + fmt(c.parsed.y !== undefined && !isPie ? c.parsed.y : c.parsed); } } }
        },
        scales: isPie ? {} : {
          y: { beginAtZero: true, ticks: { callback: fmt, precision: 0 }, grid: { color: "#eef2f7" }, border: { display: false } },
          x: { grid: { display: false } }
        }
      }
    });
  });

  // swap source / destination on search forms
  document.querySelectorAll("[data-swap]").forEach(function (btn) {
    btn.addEventListener("click", function (e) {
      e.preventDefault();
      var f = btn.closest("form");
      var a = f.querySelector("[name=source]"), b = f.querySelector("[name=destination]");
      var t = a.value; a.value = b.value; b.value = t;
    });
  });
});


// ---------------------------------------------------------------------------
// Motion: page transitions, count-up numbers, departure board
// ---------------------------------------------------------------------------
(function () {
  var reduce = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  var root = document.documentElement;

  // progress bar at the top of the page
  var bar = document.createElement("div");
  bar.id = "navbar";
  document.body.appendChild(bar);
  function startBar() { bar.classList.add("run"); }

  // sidebar order decides the direction in which the next page slides in
  var links = Array.prototype.slice.call(document.querySelectorAll(".sidebar a"));
  var current = links.findIndex(function (a) { return a.classList.contains("active"); });
  try { sessionStorage.setItem("sidebarIndex", String(current)); } catch (e) {}

  function leave(url, exitY) {
    if (reduce) { window.location.href = url; return; }
    root.style.setProperty("--exit-y", exitY);
    root.classList.add("leaving");
    startBar();
    setTimeout(function () { window.location.href = url; }, 170);
  }

  document.addEventListener("click", function (e) {
    var a = e.target.closest && e.target.closest("a[href]");
    if (!a || e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    if (a.target && a.target !== "_self") return;
    if (a.hasAttribute("download") || a.hasAttribute("data-swap")) return;
    var url = new URL(a.href, window.location.href);
    if (url.origin !== window.location.origin) return;
    if (url.pathname === window.location.pathname && url.search === window.location.search) return;
    var idx = links.indexOf(a);
    var exitY = "-10px";
    if (idx >= 0 && current >= 0) {
      try { sessionStorage.setItem("enterDir", idx > current ? "down" : "up"); } catch (e2) {}
      exitY = idx > current ? "-14px" : "14px";
    } else {
      try { sessionStorage.removeItem("enterDir"); } catch (e3) {}
    }
    e.preventDefault();
    leave(url.href, exitY);
  });

  document.addEventListener("submit", function (e) {
    setTimeout(function () { if (!e.defaultPrevented) startBar(); }, 0);
  });

  // coming back with the browser's back button: undo the leaving state
  window.addEventListener("pageshow", function (e) {
    if (e.persisted) { root.classList.remove("leaving"); bar.classList.remove("run"); }
  });

  // numbers in the stat cards count up from zero
  if (!reduce) {
    document.querySelectorAll(".stat .value").forEach(function (el) {
      var m = el.textContent.trim().match(/^(\u00a5)?([\d,]+)(?:\.(\d+))?$/);
      if (!m) return;
      var target = parseFloat(m[2].replace(/,/g, "") + (m[3] ? "." + m[3] : ""));
      var decimals = m[3] ? m[3].length : 0, prefix = m[1] || "", t0 = null, dur = 900;
      el.textContent = prefix + (0).toLocaleString(undefined, { minimumFractionDigits: decimals });
      function frame(t) {
        if (t0 === null) t0 = t;
        var p = Math.min((t - t0) / dur, 1), eased = 1 - Math.pow(1 - p, 3);
        el.textContent = prefix + (target * eased).toLocaleString(undefined, { minimumFractionDigits: decimals, maximumFractionDigits: decimals });
        if (p < 1) requestAnimationFrame(frame);
      }
      setTimeout(function () { requestAnimationFrame(frame); }, 150);
    });
  }

  // departure board on the home page: cycles through the cities of the airports in the database
  var board = document.querySelector(".nextstop .board");
  if (board && !reduce) {
    var cities = JSON.parse(board.dataset.cities || "[]"), i = 0, label = board.querySelector("span");
    if (cities.length > 1) {
      setInterval(function () {
        board.classList.add("flip");
        setTimeout(function () {
          i = (i + 1) % cities.length;
          label.textContent = cities[i];
          board.classList.remove("flip");
        }, 230);
      }, 2400);
    }
  }
})();


// ---------------------------------------------------------------------------
// Login / register: switch the account type inside the right panel (slide left / right)
// ---------------------------------------------------------------------------
(function () {
  var tabs = document.querySelector(".auth-main .tabs[data-tabs]");
  if (!tabs) return;
  var reduce = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  var main = tabs.closest(".auth-main"), viewport = main.querySelector(".auth-viewport");
  var links = Array.prototype.slice.call(tabs.querySelectorAll("a"));
  var busy = false;

  // sliding pill behind the active tab
  var pill = document.createElement("span");
  pill.className = "tab-pill no-anim";
  tabs.insertBefore(pill, tabs.firstChild);
  tabs.classList.add("has-pill");
  function placePill(animate) {
    var a = tabs.querySelector("a.active");
    if (!a) return;
    pill.classList.toggle("no-anim", !animate);
    pill.style.width = a.offsetWidth + "px";
    pill.style.transform = "translateX(" + a.offsetLeft + "px)";
  }
  placePill(false);
  window.addEventListener("resize", function () { placePill(false); });

  function swapTo(link) {
    var from = links.findIndex(function (a) { return a.classList.contains("active"); });
    var to = links.indexOf(link);
    if (busy || from === to) return;
    busy = true;
    var forward = to > from;
    links.forEach(function (a, i) { a.classList.toggle("active", i === to); });
    placePill(!reduce);

    fetch(link.href, { credentials: "same-origin" }).then(function (r) { return r.text(); }).then(function (html) {
      var doc = new DOMParser().parseFromString(html, "text/html");
      var fresh = doc.querySelector(".auth-pane"), old = main.querySelector(".auth-pane");
      if (!fresh || !old) throw new Error("no pane");

      // the dark side panel (login page) has a role-specific headline
      var side = document.querySelector(".auth-side"), newSide = doc.querySelector(".auth-side");
      if (side && newSide && side.querySelector("h2").textContent !== newSide.querySelector("h2").textContent) {
        side.classList.add("swap");
        setTimeout(function () {
          ["h2", "p"].forEach(function (sel) {
            var a = side.querySelector(sel), b = newSide.querySelector(sel);
            if (a && b) a.textContent = b.textContent;
          });
          side.classList.remove("swap");
        }, 180);
      }

      function show() {
        var h0 = viewport.offsetHeight;
        viewport.style.height = h0 + "px";
        old.replaceWith(fresh);
        fresh.classList.add(forward ? "in-r" : "in-l");
        var h1 = fresh.offsetHeight + parseFloat(getComputedStyle(viewport).paddingBottom);
        requestAnimationFrame(function () { viewport.style.height = h1 + "px"; });
        setTimeout(function () { viewport.style.height = ""; fresh.classList.remove("in-r", "in-l"); busy = false; }, 380);
        history.replaceState(null, "", link.href);
        var first = fresh.querySelector("input:not([type=hidden])");
        if (first) first.focus({ preventScroll: true });
      }
      if (reduce) { show(); } else {
        old.classList.add(forward ? "out-l" : "out-r");
        setTimeout(show, 170);
      }
    }).catch(function () { window.location.href = link.href; });
  }

  links.forEach(function (a) {
    a.addEventListener("click", function (e) {
      if (e.metaKey || e.ctrlKey || e.shiftKey || e.button !== 0) return;
      e.preventDefault();
      swapTo(a);
    });
  });
})();


// ---------------------------------------------------------------------------
// Profile photo: preview the chosen picture before saving
// ---------------------------------------------------------------------------
(function () {
  var input = document.getElementById("avatar-input");
  if (!input) return;
  var preview = document.getElementById("avatar-preview"), save = document.getElementById("avatar-save"),
      hint = document.getElementById("avatar-hint");
  input.addEventListener("change", function () {
    var file = input.files && input.files[0];
    if (!file) return;
    if (file.size > 2 * 1024 * 1024) {
      hint.textContent = "That picture is larger than 2 MB. Please choose a smaller one.";
      input.value = ""; save.hidden = true; return;
    }
    var img = document.createElement("img");
    img.alt = "";
    img.src = URL.createObjectURL(file);
    preview.innerHTML = "";
    preview.appendChild(img);
    preview.classList.remove("picked"); void preview.offsetWidth; preview.classList.add("picked");
    save.hidden = false;
    hint.textContent = "Looks good? Click Save photo to keep it.";
  });
})();
