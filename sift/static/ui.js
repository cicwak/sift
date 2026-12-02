"use strict";
const byId = (id) => document.getElementById(id);
function el(tag, text, cls) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (cls) node.className = cls;
  return node;
}
function button(text, cls, click) {
  const node = el("button", text, cls);
  node.onclick = click;
  return node;
}
let rootSlice,
  rootSymbols,
  data,
  symbols,
  current,
  file,
  direction = "out",
  history = [],
  initial;
function choose(id, site, remember = true) {
  if (remember && current) rememberView();
  current = id;
  file = (site || symbols.get(id).span).file;
  const declaration = symbols.get(id).span;
  draw(
    site || {
      ...declaration,
      end_line: declaration.line,
      end_column: declaration.column,
    },
  );
}
function picker() {
  const dialog = byId("picker"),
    filter = byId("filter");
  function list() {
    const choices = initial.candidates.filter((s) =>
      s.qualified.toLowerCase().includes(filter.value.toLowerCase()),
    );
    byId("choices").replaceChildren(
      ...choices.map((s) => {
        const row = button(s.qualified, "", async () => {
          start(await read("/data?id=" + encodeURIComponent(s.id)));
          dialog.close();
        });
        row.append(el("small", s.span.file + ":" + s.span.line));
        return row;
      }),
    );
    if (!choices.length)
      byId("choices").append(el("p", "Символов не найдено", "empty"));
  }
  filter.oninput = list;
  filter.value = "";
  list();
  dialog.showModal();
  filter.focus();
}
const expanded = new Set();
const contexts = new Map();
let activeSite = null;
let navigation = 0;
function rememberView() {
  history.push({
    data,
    current,
    file,
    direction,
    site: activeSite,
    folds: new Set(expanded),
    top: byId("viewer").scrollTop,
    left: byId("code").scrollLeft,
  });
}
function back() {
  navigation++;
  const previous = history.pop();
  ({ data, current, file, direction } = previous);
  symbols = new Map(data.symbols.map((s) => [s.id, s]));
  expanded.clear();
  for (const key of previous.folds) expanded.add(key);
  draw(previous.site);
  byId("viewer").scrollTop = previous.top;
  byId("code").scrollLeft = previous.left;
}
function openInSlice(slice, id) {
  rememberView();
  data = slice;
  symbols =
    slice === rootSlice
      ? rootSymbols
      : new Map(slice.symbols.map((s) => [s.id, s]));
  direction = "out";
  choose(id, null, false);
}
async function definition(id) {
  if (rootSymbols.has(id)) return openInSlice(rootSlice, id);
  if (symbols.has(id)) return choose(id);
  const request = ++navigation;
  try {
    const next = await read("/data?id=" + encodeURIComponent(id));
    if (request !== navigation) return;
    openInSlice(next, id);
  } catch {
    if (request === navigation)
      byId("status").textContent = "Не удалось открыть определение";
  }
}
function goToDefinitions(ids) {
  if (ids.length === 1) return definition(ids[0]);
  const dialog = byId("definitions");
  byId("targets").replaceChildren(
    ...ids.map((id) =>
      button(id, "", () => {
        dialog.close();
        definition(id);
      }),
    ),
  );
  dialog.showModal();
}
function start(result) {
  navigation++;
  expanded.clear();
  contexts.clear();
  data = result;
  symbols = new Map(data.symbols.map((s) => [s.id, s]));
  rootSlice = result;
  rootSymbols = symbols;
  history = [];
  buildTree();
  const origin = symbols.get(result.focus);
  const home = byId("origin");
  home.hidden = false;
  home.textContent = origin.qualified || origin.name;
  home.title =
    "К исходному символу · " + origin.span.file + ":" + origin.span.line;
  home.onclick = () => openInSlice(rootSlice, rootSlice.focus);
  current = null;
  direction = "out";
  choose(data.focus, null, false);
}
function buildTree() {
  const root = byId("tree");
  root.replaceChildren();
  const branches = new Map([["", root]]);
  for (const f of rootSlice.files) {
    const parts = f.path.split("/");
    let prefix = "",
      parent = root;
    for (const part of parts.slice(0, -1)) {
      prefix += "/" + part;
      if (!branches.has(prefix)) {
        const group = el("details");
        group.open = true;
        const body = el("div");
        group.append(el("summary", part), body);
        parent.append(group);
        branches.set(prefix, body);
      }
      parent = branches.get(prefix);
    }
    const fileButton = button(parts.at(-1), "file", () => {
      const first =
        rootSlice.symbols.find(
          (s) => s.id === rootSlice.focus && s.span.file === f.path,
        ) ||
        rootSlice.symbols.find(
          (s) => s.span.file === f.path && s.kind !== "module",
        ) ||
        rootSlice.symbols.find((s) => s.span.file === f.path);
      if (first) return openInSlice(rootSlice, first.id);
      rememberView();
      data = rootSlice;
      symbols = rootSymbols;
      current = rootSlice.focus;
      file = f.path;
      draw();
    });
    fileButton.dataset.path = f.path;
    parent.append(fileButton);
  }
}
function sourceLine(container, line, site) {
  const text = Array.from(line.text),
    cuts = new Set([0, text.length]);
  const highlight =
    site && line.number >= site.line && line.number <= site.end_line;
  const start = highlight && line.number === site.line ? site.column - 1 : 0;
  const end =
    highlight && line.number === site.end_line
      ? site.end_column - 1
      : text.length;
  if (highlight) {
    cuts.add(start);
    cuts.add(end);
  }
  for (const [a, b] of line.tokens) {
    cuts.add(a);
    cuts.add(b);
  }
  for (const [a, b] of line.references) {
    cuts.add(a);
    cuts.add(b);
  }
  const points = [...cuts].sort((a, b) => a - b);
  for (let i = 1; i < points.length; i++) {
    const a = points[i - 1],
      b = points[i];
    const token = line.tokens.find(([left, right]) => a >= left && a < right);
    const cls = token?.[2];
    const piece = el(
      highlight && a >= start && b <= end ? "mark" : "span",
      text.slice(a, b).join(""),
      cls === "number" ? "number-token" : cls,
    );
    const ref = line.references.find(([left, right]) => a >= left && a < right);
    if (ref) {
      piece.classList.add("reference");
      piece.tabIndex = 0;
      piece.setAttribute("role", "link");
      piece.title = "Перейти к определению · ⌘/Ctrl + клик";
      piece.onclick = (event) => {
        if (event.metaKey || event.ctrlKey) {
          event.preventDefault();
          goToDefinitions(ref[2]);
        }
      };
      piece.onkeydown = (event) => {
        if (event.key === "Enter") {
          event.preventDefault();
          goToDefinitions(ref[2]);
        }
      };
    }
    container.append(piece);
  }
}
function codeRow(line, site) {
  const row = el("div", undefined, "row");
  const source = el("span", undefined, "source");
  sourceLine(source, line, site);
  row.append(el("span", String(line.number), "number"), source);
  return row;
}
function fold(path, first, last) {
  const key = new URLSearchParams({ file: path, first, last }).toString();
  const group = el("details", undefined, "fold");
  const toggle = el("summary", "…");
  const body = el("div");
  group.append(toggle, body);
  group.open = expanded.has(key);
  async function sync() {
    const action = group.open ? "Свернуть" : "Показать";
    toggle.title =
      action +
      (first === last ? " строку " + first : " строки " + first + "–" + last);
    toggle.setAttribute("aria-label", toggle.title);
    if (!group.open) {
      expanded.delete(key);
      body.replaceChildren();
      return;
    }
    expanded.add(key);
    if (!contexts.has(key)) contexts.set(key, read("/context?" + key));
    try {
      const rows = await contexts.get(key);
      if (group.open && !body.childElementCount) {
        const fragment = document.createDocumentFragment();
        for (const line of rows) fragment.append(codeRow(line, null));
        body.append(fragment);
      }
    } catch {
      contexts.delete(key);
      body.replaceChildren(
        el(
          "div",
          "Не удалось загрузить строки. Сверните и откройте участок ещё раз.",
          "warning",
        ),
      );
    }
  }
  group.ontoggle = sync;
  sync();
  return group;
}
function draw(site) {
  navigation++;
  activeSite = site;
  byId("status").textContent = "";
  for (const item of byId("tree").querySelectorAll(".file")) {
    item.classList.toggle("active", item.dataset.path === file);
  }
  const symbol = symbols.get(current);
  byId("title").textContent = symbol.qualified || symbol.name;
  byId("crumb").textContent = [data.project, ...file.split("/")].join("  ›  ");
  const code = byId("code");
  code.replaceChildren();
  let prev = 0,
    selected;
  const sourceFile = data.files.find((f) => f.path === file);
  const visible = [...sourceFile.lines, ...sourceFile.context_lines].sort(
    (a, b) => a.number - b.number,
  );
  for (const line of visible) {
    if (line.number > prev + 1)
      code.append(fold(file, prev + 1, line.number - 1));
    prev = line.number;
    const row = codeRow(line, site);
    if (site && site.line === line.number) {
      row.classList.add("selected");
      selected = row;
    }
    code.append(row);
    for (const issue of data.issues.filter(
      (i) => i.file === file && i.line === line.number,
    ))
      code.append(el("div", issue.message, "warning"));
  }
  if (prev < sourceFile.line_count)
    code.append(fold(file, prev + 1, sourceFile.line_count));
  const area = byId("links");
  area.replaceChildren();
  if (history.length) area.append(button("← Назад", "back", back));
  if (initial.candidates) area.append(button("Выбрать символ", "back", picker));
  for (const mode of ["inc", "out"]) {
    const tab = byId(mode);
    tab.classList.toggle("active", direction === mode);
    tab.setAttribute("aria-pressed", String(direction === mode));
    tab.onclick = () => {
      direction = mode;
      draw();
    };
  }
  const incoming = direction === "inc";
  const edges = data.edges.filter(
    (e) => (incoming ? e.target : e.source) === current,
  );
  for (const e of edges) {
    const next = incoming ? e.source : e.target,
      target = symbols.get(next);
    const row = el("div", undefined, "link");
    const go = button(target.qualified || target.name, "target", () =>
      choose(next, incoming ? e.site : null),
    );
    go.title = target.span.file + ":" + target.span.line;
    const location = button(
      e.site.file.split("/").at(-1) + ":" + e.site.line,
      "site",
      () => choose(e.source, e.site),
    );
    location.title =
      e.site.file + ":" + e.site.line + " — открыть место использования";
    row.append(go, location, el("span", e.reason, "reason"));
    area.append(row);
  }
  if (!edges.length)
    area.append(el("p", "Связей в этом направлении не найдено", "empty"));
  for (const issue of data.issues.filter(
    (i) =>
      !data.files.some(
        (f) => f.path === i.file && f.lines.some((l) => l.number === i.line),
      ),
  ))
    area.append(
      el("p", issue.file + ":" + issue.line + " · " + issue.message, "warning"),
    );
  if (selected)
    selected.scrollIntoView({ block: "nearest", inline: "nearest" });
}
async function read(url) {
  const response = await fetch(url);
  if (!response.ok) throw new Error("Не удалось загрузить результат");
  return response.json();
}
(async () => {
  initial = await read("/data");
  byId("project").textContent = initial.project;
  document.title = initial.project + " · sift";
  if (initial.candidates) {
    byId("title").textContent = initial.file;
    byId("code").append(button("Выбрать символ", "back", picker));
    picker();
  } else start(initial);
})().catch((err) => {
  byId("title").textContent = err.message;
});
