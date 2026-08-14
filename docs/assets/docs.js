/* ===========================================================================
   Documentation runtime: navigation, theme, table of contents, search,
   syntax highlighting, copy buttons.

   No dependencies and no build step. These pages open straight off the file
   system, which matters for docs that describe a local-first system — you
   should not need a server running to read how the thing works.
   =========================================================================== */
(function () {
  "use strict";

  /* ---------------------------------------------------------------------- */
  /* Navigation model — one definition, rendered into every page             */
  /* ---------------------------------------------------------------------- */
  var NAV = [
    {
      group: "Start here",
      items: [
        { href: "index.html", title: "Overview", blurb: "What this is and the one rule everything follows" },
        { href: "getting-started.html", title: "Getting started", blurb: "Run it in ten minutes" },
        { href: "customs-primer.html", title: "Customs in 15 minutes", blurb: "The domain, for programmers" },
      ],
    },
    {
      group: "How it is built",
      items: [
        { href: "architecture.html", title: "Architecture", blurb: "Layers, boundaries, request lifecycle" },
        { href: "data-model.html", title: "Data model", blurb: "25 tables, and why each exists" },
        { href: "rules-engine.html", title: "The rules engine", blurb: "Where every dollar figure comes from" },
        { href: "pipeline.html", title: "The pipeline", blurb: "Document in, costed options out" },
        { href: "knowledge-graph.html", title: "Knowledge graph", blurb: "Apache AGE, and what it confirms" },
        { href: "rule-updates.html", title: "Rule updates", blurb: "The local LLM proposes; people decide" },
      ],
    },
    {
      group: "Surfaces",
      items: [
        { href: "api-reference.html", title: "API reference", blurb: "All 49 endpoints" },
        { href: "frontend.html", title: "Frontend", blurb: "React, theming, and the design system" },
      ],
    },
    {
      group: "Working on it",
      items: [
        { href: "testing.html", title: "Testing & verification", blurb: "72 unit tests + a manual checklist" },
        { href: "gotchas.html", title: "Gotchas", blurb: "Hard-won lessons, do not rediscover" },
        { href: "glossary.html", title: "Glossary", blurb: "Every term in one place" },
      ],
    },
  ];

  var FLAT = NAV.reduce(function (acc, g) { return acc.concat(g.items); }, []);

  function currentFile() {
    var parts = location.pathname.split("/");
    var file = parts[parts.length - 1];
    return file === "" ? "index.html" : file;
  }

  /* ---------------------------------------------------------------------- */
  /* Theme — three states, matching the application                          */
  /* ---------------------------------------------------------------------- */
  var THEME_KEY = "customs.docs.theme";

  function readTheme() {
    try {
      var t = localStorage.getItem(THEME_KEY);
      return t === "light" || t === "dark" || t === "system" ? t : "system";
    } catch (e) { return "system"; }
  }
  function applyTheme(t) {
    if (t === "system") document.documentElement.removeAttribute("data-theme");
    else document.documentElement.setAttribute("data-theme", t);
    try { localStorage.setItem(THEME_KEY, t); } catch (e) { /* private mode */ }
  }
  // Applied before first paint via an inline call in each page's <head>.
  window.__docsPrimeTheme = function () { applyTheme(readTheme()); };

  var ICONS = {
    light: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/></svg>',
    system: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="2" y="4" width="20" height="13" rx="2"/><path d="M8 21h8M12 17v4"/></svg>',
    dark: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/></svg>',
  };
  var LABELS = { light: "Light", system: "Match system", dark: "Dark" };

  function buildThemeToggle() {
    var wrap = document.createElement("div");
    wrap.className = "theme-toggle";
    wrap.setAttribute("role", "group");
    wrap.setAttribute("aria-label", "Colour theme");
    ["light", "system", "dark"].forEach(function (t) {
      var b = document.createElement("button");
      b.type = "button";
      b.innerHTML = ICONS[t];
      b.title = LABELS[t];
      b.setAttribute("aria-label", LABELS[t]);
      b.setAttribute("aria-pressed", String(readTheme() === t));
      b.addEventListener("click", function () {
        applyTheme(t);
        Array.prototype.forEach.call(wrap.children, function (c, i) {
          c.setAttribute("aria-pressed", String(["light", "system", "dark"][i] === t));
        });
      });
      wrap.appendChild(b);
    });
    return wrap;
  }

  /* ---------------------------------------------------------------------- */
  /* Syntax highlighting                                                     */
  /* ---------------------------------------------------------------------- */
  // Tokenising runs on RAW source text and escapes each fragment as it emits,
  // so an entity can never be produced and then re-matched by a later rule —
  // the classic way naive highlighters mangle `a < b` or `Dict[str, Any]`.
  var GRAMMARS = {
    python: [
      ["comment", /#[^\n]*/],
      ["string", /"""[\s\S]*?"""|'''[\s\S]*?'''|[frbu]*"(?:\\.|[^"\\])*"|[frbu]*'(?:\\.|[^'\\])*'/],
      ["decorator", /@[A-Za-z_][\w.]*/],
      ["keyword", /\b(?:def|class|return|yield|if|elif|else|for|while|break|continue|pass|in|not|and|or|is|import|from|as|async|await|with|try|except|finally|raise|lambda|global|nonlocal|del|assert|None|True|False)\b/],
      ["builtin", /\b(?:self|cls|str|int|float|bool|bytes|dict|list|set|tuple|Decimal|date|datetime|print|len|sum|max|min|round|sorted|any|all|isinstance|enumerate|zip|range|super)\b/],
      ["number", /\b\d[\d_]*(?:\.\d+)?\b/],
    ],
    typescript: [
      ["comment", /\/\/[^\n]*|\/\*[\s\S]*?\*\//],
      ["string", /`(?:\\.|[^`\\])*`|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'/],
      ["keyword", /\b(?:const|let|var|function|return|if|else|for|while|do|break|continue|switch|case|default|new|class|extends|implements|interface|type|enum|import|export|from|as|async|await|try|catch|finally|throw|typeof|instanceof|in|of|delete|void|null|undefined|true|false|this|super|readonly|public|private|protected|static)\b/],
      ["builtin", /\b(?:string|number|boolean|any|unknown|never|Promise|Array|Record|Map|Set|useState|useEffect|useMemo|useCallback|useRef|useContext|React)\b/],
      ["number", /\b\d[\d_]*(?:\.\d+)?\b/],
    ],
    sql: [
      ["comment", /--[^\n]*|\/\*[\s\S]*?\*\//],
      ["string", /'(?:''|[^'])*'/],
      ["keyword", /\b(?:SELECT|INSERT|UPDATE|DELETE|FROM|WHERE|JOIN|LEFT|RIGHT|INNER|OUTER|LATERAL|ON|AND|OR|NOT|NULL|IS|IN|AS|ORDER|GROUP|BY|HAVING|LIMIT|OFFSET|CREATE|TABLE|INDEX|UNIQUE|VIEW|PRIMARY|FOREIGN|KEY|REFERENCES|CHECK|DEFAULT|CONSTRAINT|ALTER|DROP|CASCADE|VALUES|INTO|SET|WITH|CASE|WHEN|THEN|ELSE|END|DISTINCT|COALESCE|COUNT|SUM|MAX|MIN|EXISTS|BETWEEN|ASC|DESC|RETURNING|CONFLICT|DO|NOTHING|MATCH|RETURN|MERGE)\b/i],
      ["builtin", /\b(?:TEXT|INTEGER|SERIAL|NUMERIC|BOOLEAN|DATE|TIMESTAMPTZ|JSONB|VECTOR|now|CURRENT_DATE)\b/],
      ["number", /\b\d[\d_]*(?:\.\d+)?\b/],
    ],
    bash: [
      ["comment", /#[^\n]*/],
      ["string", /"(?:\\.|[^"\\])*"|'(?:[^'])*'/],
      ["keyword", /\b(?:cd|docker|compose|npm|npx|python|pip|git|curl|export|set|if|then|else|fi|for|do|done|echo)\b/],
      ["number", /\b\d+\b/],
    ],
    json: [
      ["string", /"(?:\\.|[^"\\])*"/],
      ["keyword", /\b(?:true|false|null)\b/],
      ["number", /-?\b\d[\d_]*(?:\.\d+)?\b/],
    ],
    css: [
      ["comment", /\/\*[\s\S]*?\*\//],
      ["string", /"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'/],
      // Custom properties and at-rules are the parts worth picking out here.
      ["decorator", /@[\w-]+|--[\w-]+/],
      ["keyword", /:root|:not|:hover|:focus[\w-]*|!important/],
      ["builtin", /\b(?:var|calc|cubic-bezier|rgba?|linear-gradient|translateY|scale|saturate|blur|min|max|clamp)(?=\()/],
      ["number", /-?\b\d[\d_]*(?:\.\d+)?(?:px|em|rem|%|ms|s|deg|vh|vw|fr)?\b|#[0-9a-fA-F]{3,8}\b/],
    ],
  };
  GRAMMARS.tsx = GRAMMARS.typescript;
  GRAMMARS.ts = GRAMMARS.typescript;
  GRAMMARS.js = GRAMMARS.typescript;
  GRAMMARS.py = GRAMMARS.python;
  GRAMMARS.powershell = GRAMMARS.bash;
  GRAMMARS.sh = GRAMMARS.bash;

  function esc(s) {
    return s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  }

  function highlight(source, lang) {
    var rules = GRAMMARS[lang];
    if (!rules) return esc(source);
    var master = new RegExp(
      rules.map(function (r) { return "(" + r[1].source + ")"; }).join("|"),
      "g" + (rules.some(function (r) { return r[1].flags.indexOf("i") >= 0; }) ? "i" : "")
    );
    var out = "";
    var last = 0;
    var m;
    while ((m = master.exec(source)) !== null) {
      if (m.index > last) out += esc(source.slice(last, m.index));
      // Group i+1 corresponds to rules[i]; find which one matched.
      var cls = null;
      for (var i = 0; i < rules.length; i++) {
        if (m[i + 1] !== undefined) { cls = rules[i][0]; break; }
      }
      out += '<span class="tok-' + cls + '">' + esc(m[0]) + "</span>";
      last = m.index + m[0].length;
      if (m[0].length === 0) master.lastIndex++;  // never loop on an empty match
    }
    out += esc(source.slice(last));
    return out;
  }

  function decorateCode() {
    document.querySelectorAll("pre > code").forEach(function (code) {
      var lang = (code.className.match(/lang-([\w]+)/) || [])[1];
      var raw = code.textContent;
      // Trim the leading newline that HTML indentation always introduces, and
      // remove the common indent so snippets are not pushed off to the right.
      raw = raw.replace(/^\n/, "").replace(/\s+$/, "");
      var lines = raw.split("\n");
      var indents = lines.filter(function (l) { return l.trim(); })
        .map(function (l) { return l.match(/^ */)[0].length; });
      var strip = indents.length ? Math.min.apply(null, indents) : 0;
      raw = lines.map(function (l) { return l.slice(strip); }).join("\n");
      code.dataset.raw = raw;
      code.innerHTML = highlight(raw, lang);
    });

    document.querySelectorAll("figure.code").forEach(function (fig) {
      var cap = fig.querySelector("figcaption");
      if (!cap || cap.querySelector(".copy-btn")) return;
      var btn = document.createElement("button");
      btn.className = "copy-btn";
      btn.type = "button";
      btn.textContent = "Copy";
      btn.addEventListener("click", function () {
        var code = fig.querySelector("code");
        var text = code ? (code.dataset.raw || code.textContent) : "";
        navigator.clipboard.writeText(text).then(function () {
          btn.textContent = "Copied";
          btn.classList.add("done");
          setTimeout(function () { btn.textContent = "Copy"; btn.classList.remove("done"); }, 1600);
        });
      });
      cap.appendChild(btn);
    });
  }

  /* ---------------------------------------------------------------------- */
  /* Chrome: header, sidebar, TOC, pager                                     */
  /* ---------------------------------------------------------------------- */
  function slug(text) {
    return text.toLowerCase().replace(/[^\w\s-]/g, "").trim().replace(/\s+/g, "-");
  }

  function buildChrome() {
    var here = currentFile();

    /* --- header --- */
    var top = document.createElement("header");
    top.className = "top";
    top.innerHTML =
      '<button class="menu-btn" type="button" aria-label="Toggle navigation">☰</button>' +
      '<a class="logo" href="index.html"><b>Customs Optimization Engine</b><span>documentation</span></a>' +
      '<div class="grow"></div>' +
      '<div class="right">' +
        '<div class="searchbox">' +
          '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"><circle cx="11" cy="11" r="7"/><path d="M20 20l-3.5-3.5"/></svg>' +
          '<input type="search" id="doc-search" placeholder="Search docs…" autocomplete="off" spellcheck="false">' +
        "</div>" +
      "</div>";
    document.body.insertBefore(top, document.body.firstChild);
    top.querySelector(".right").appendChild(buildThemeToggle());

    /* --- shell --- */
    var article = document.querySelector("main");
    var shell = document.createElement("div");
    shell.className = "shell";
    article.parentNode.insertBefore(shell, article);

    var nav = document.createElement("nav");
    nav.className = "sidenav";
    var n = 0;
    NAV.forEach(function (group) {
      var h = document.createElement("h5");
      h.textContent = group.group;
      nav.appendChild(h);
      group.items.forEach(function (item) {
        n++;
        var a = document.createElement("a");
        a.href = item.href;
        a.innerHTML = '<span class="num">' + n + "</span>" + item.title;
        if (item.href === here) a.className = "current";
        nav.appendChild(a);
      });
    });
    shell.appendChild(nav);
    shell.appendChild(article);

    var toc = document.createElement("aside");
    toc.className = "toc";
    shell.appendChild(toc);

    top.querySelector(".menu-btn").addEventListener("click", function () {
      nav.classList.toggle("open");
    });

    /* --- table of contents --- */
    var heads = article.querySelectorAll("h2, h3");
    if (heads.length) {
      var html = "<h6>On this page</h6>";
      heads.forEach(function (h) {
        if (!h.id) h.id = slug(h.textContent);
        html += '<a href="#' + h.id + '" class="' + h.tagName.toLowerCase() + '">' +
                esc(h.textContent) + "</a>";
      });
      toc.innerHTML = html;

      // Highlight the heading currently in view. rootMargin pins the "active"
      // band near the top of the viewport, which is where a reader's eye is.
      var links = {};
      toc.querySelectorAll("a").forEach(function (a) { links[a.getAttribute("href").slice(1)] = a; });
      var seen = new Set();
      var obs = new IntersectionObserver(function (entries) {
        entries.forEach(function (e) {
          if (e.isIntersecting) seen.add(e.target.id); else seen.delete(e.target.id);
        });
        Object.keys(links).forEach(function (id) { links[id].classList.remove("active"); });
        for (var i = 0; i < heads.length; i++) {
          if (seen.has(heads[i].id)) { links[heads[i].id].classList.add("active"); break; }
        }
      }, { rootMargin: "-72px 0px -70% 0px" });
      heads.forEach(function (h) { obs.observe(h); });
    }

    /* --- prev / next --- */
    var idx = FLAT.findIndex(function (i) { return i.href === here; });
    if (idx >= 0) {
      var prev = FLAT[idx - 1], next = FLAT[idx + 1];
      if (prev || next) {
        var pager = document.createElement("nav");
        pager.className = "pager";
        pager.innerHTML =
          (prev ? '<a href="' + prev.href + '"><span class="dir">← Previous</span><span class="ttl">' + prev.title + "</span></a>" : "<span style='flex:1'></span>") +
          (next ? '<a class="next" href="' + next.href + '"><span class="dir">Next →</span><span class="ttl">' + next.title + "</span></a>" : "<span style='flex:1'></span>");
        article.appendChild(pager);
      }
    }

    buildSearch(article, here);
  }

  /* ---------------------------------------------------------------------- */
  /* Search — headings on this page plus every page title                    */
  /* ---------------------------------------------------------------------- */
  // Deliberately not a full-text index: these pages open from the file system,
  // so there is no server to fetch a prebuilt index from, and crawling sibling
  // pages over file:// is blocked. Headings + page blurbs cover the real need,
  // which is "which page talks about X".
  function buildSearch(article, here) {
    var input = document.getElementById("doc-search");
    var box = null;
    var entries = [];

    FLAT.forEach(function (p) {
      entries.push({ page: p.title, title: p.title, blurb: p.blurb, href: p.href });
    });
    article.querySelectorAll("h2, h3").forEach(function (h) {
      var page = FLAT.find(function (p) { return p.href === here; });
      entries.push({
        page: (page ? page.title : "This page") + " · section",
        title: h.textContent,
        blurb: "",
        href: "#" + h.id,
      });
    });

    function close() { if (box) { box.remove(); box = null; } }

    input.addEventListener("input", function () {
      var q = input.value.trim().toLowerCase();
      close();
      if (q.length < 2) return;
      var hits = entries.filter(function (e) {
        return (e.title + " " + e.blurb + " " + e.page).toLowerCase().indexOf(q) >= 0;
      }).slice(0, 12);
      box = document.createElement("div");
      box.className = "search-results";
      box.innerHTML = hits.length
        ? hits.map(function (h) {
            return '<a href="' + h.href + '"><span class="sr-page">' + esc(h.page) + "</span>" +
                   '<span class="sr-title">' + esc(h.title) + "</span></a>";
          }).join("")
        : '<div class="sr-none">Nothing matches “' + esc(input.value) + "”.</div>";
      input.parentNode.appendChild(box);
      box.querySelectorAll("a").forEach(function (a) {
        a.addEventListener("click", function () { input.value = ""; close(); });
      });
    });

    input.addEventListener("keydown", function (e) { if (e.key === "Escape") { input.value = ""; close(); } });
    document.addEventListener("click", function (e) {
      if (box && !input.parentNode.contains(e.target)) close();
    });
    // "/" focuses search, the convention every docs site uses.
    document.addEventListener("keydown", function (e) {
      if (e.key === "/" && document.activeElement !== input) { e.preventDefault(); input.focus(); }
    });
  }

  /* ---------------------------------------------------------------------- */
  document.addEventListener("DOMContentLoaded", function () {
    applyTheme(readTheme());
    buildChrome();
    decorateCode();
  });
})();
