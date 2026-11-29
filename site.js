// Shared behaviour for every page. The theme itself is applied by a small
// inline script in <head> (see build.py) so the page never flashes the wrong
// colours; this file only wires up the controls.
(function () {
  "use strict";

  var root = document.documentElement;
  var THEME_KEY = "deceptiverat-theme";

  var themeBtn = document.getElementById("theme-toggle");
  if (themeBtn) {
    themeBtn.addEventListener("click", function () {
      var next = root.getAttribute("data-theme") === "light" ? "dark" : "light";
      root.setAttribute("data-theme", next);
      try {
        localStorage.setItem(THEME_KEY, next);
      } catch (_) {}
    });
  }

  var projectGrids = document.querySelectorAll(".projects-grid");

  // Two-column grids: hide a grid with no visible cards, and let an odd
  // last visible card span the whole row so no card sits alone.
  function layoutGrids() {
    projectGrids.forEach(function (grid) {
      var visible = [];
      Array.prototype.forEach.call(grid.children, function (card) {
        card.classList.remove("span-full");
        if (!card.hidden) visible.push(card);
      });
      grid.hidden = visible.length === 0;
      if (visible.length % 2 === 1) visible[visible.length - 1].classList.add("span-full");
    });
  }
  layoutGrids();

  // Each filter bar filters the items (anything with data-categories) in its own section.
  document.querySelectorAll(".filter-bar").forEach(function (bar) {
    var scope = bar.closest("section, main") || document;
    var buttons = bar.querySelectorAll(".filter-btn");
    var items = scope.querySelectorAll("[data-categories]");
    buttons.forEach(function (btn) {
      btn.addEventListener("click", function () {
        var filter = btn.dataset.filter;
        buttons.forEach(function (b) {
          var active = b === btn;
          b.classList.toggle("active", active);
          b.setAttribute("aria-pressed", String(active));
        });
        items.forEach(function (item) {
          var cats = (item.dataset.categories || "").split(" ");
          item.hidden = !(filter === "all" || cats.indexOf(filter) !== -1);
        });
        layoutGrids();
      });
    });
  });

  var copyBtn = document.getElementById("copy-email");
  if (copyBtn) {
    var addr = copyBtn.dataset.u + "@" + copyBtn.dataset.d;
    var idleText = addr + " [copy]";
    copyBtn.textContent = idleText;
    copyBtn.addEventListener("click", function () {
      var done = function () {
        copyBtn.textContent = copyBtn.dataset.copied || "copied";
        setTimeout(function () {
          copyBtn.textContent = idleText;
        }, 1600);
      };
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(addr).then(done, function () {
          window.location.href = "mailto:" + addr;
        });
      } else {
        window.location.href = "mailto:" + addr;
      }
    });
  }

  // Résumé: the address is assembled here so it never appears whole in the HTML.
  document.querySelectorAll("[data-email]").forEach(function (link) {
    var address = link.dataset.u + "@" + link.dataset.d;
    link.textContent = address;
    link.href = "mailto:" + address;
  });

  document.querySelectorAll("[data-print]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      window.print();
    });
  });

  var navLinks = document.querySelectorAll(".nav-link[data-section]");
  var sections = document.querySelectorAll("main .section");
  if (navLinks.length && sections.length && "IntersectionObserver" in window) {
    var observer = new IntersectionObserver(
      function (entries) {
        entries.forEach(function (entry) {
          if (entry.isIntersecting) {
            var id = entry.target.getAttribute("id");
            navLinks.forEach(function (link) {
              link.classList.toggle("active", link.dataset.section === id);
            });
          }
        });
      },
      { rootMargin: "-20% 0px -65% 0px", threshold: 0 }
    );
    sections.forEach(function (sec) {
      observer.observe(sec);
    });
  }
})();
