"""Select a symbol and project a bidirectional slice onto original source lines."""

import ast
import io
import keyword
import re
import token
import tokenize
from collections import defaultdict, deque
from dataclasses import asdict


def parse_selector(selector):
    path, sep, name = selector.partition("::")
    position = None
    match = re.fullmatch(r"(.+):(\d+):(\d+)", path)
    if match and not sep:
        path, line, col = match.groups()
        position = (int(line), int(col))
    return path, name if sep else None, position


def select(project, selector):
    path, name, position = parse_selector(selector)
    file = (project.root / path).resolve().relative_to(project.root).as_posix()
    if file not in project.files:
        msg = next(
            (i["message"] for i in project.issues if i["file"] == file),
            "файл отсутствует в индексе",
        )
        raise ValueError(f"{file}: {msg}")
    symbols = [
        s
        for s in project.symbols.values()
        if s.span.file == file and s.kind != "module"
    ]
    if position:
        hits = []
        for n in project.scope:
            if project.node_file[n] != file or not isinstance(
                n, (ast.Name, ast.Attribute, ast.arg, ast.Call)
            ):
                continue
            r = project.span(n)
            if (r.line, r.column) <= position < (r.end_line, r.end_column):
                ids = (
                    {project.node_id[n]}
                    if n in project.node_id
                    else project.resolve(n.func if isinstance(n, ast.Call) else n)
                )
                ids &= project.symbols.keys()
                if ids:
                    hits.append(((r.end_line - r.line, r.end_column - r.column), ids))
        if hits:
            size = min(h[0] for h in hits)
            return file, sorted(
                set.union(*(ids for length, ids in hits if length == size))
            )
        symbols = [
            s
            for s in symbols
            if (s.span.line, s.span.column)
            <= position
            < (s.span.end_line, s.span.end_column)
        ]
        if symbols:
            length = min(s.span.end_line - s.span.line for s in symbols)
            symbols = [s for s in symbols if s.span.end_line - s.span.line == length]
    elif name is not None:
        exact = [s for s in symbols if s.qualified == name]
        symbols = exact or [s for s in symbols if s.name == name]
    if (position or name is not None) and not symbols:
        raise ValueError(f"Символ не найден: {selector}")
    return file, [s.id for s in symbols]


def syntax(lines):
    out = defaultdict(list)
    for t in tokenize.generate_tokens(io.StringIO("\n".join(lines)).readline):
        category = token.tok_name[t.type].lower()
        if category == "name":
            category = "keyword" if keyword.iskeyword(t.string) else "name"
        if category not in {"keyword", "comment", "string", "number"}:
            continue
        for line in range(t.start[0], t.end[0] + 1):
            start = t.start[1] if line == t.start[0] else 0
            end = t.end[1] if line == t.end[0] else len(lines[line - 1])
            out[line].append([start, end, category])
    return out


def short_gap_lines(visible, count):
    """Include one- and two-line gaps as preview context, including file edges."""
    previous = 0
    for boundary in (*visible, count + 1):
        gap = boundary - previous - 1
        if 0 < gap < 3:
            yield from range(previous + 1, boundary)
        previous = boundary


class Slice:
    def __init__(self, p):
        self.p = p
        self.out, self.inc = defaultdict(list), defaultdict(list)
        for e in p.edges:
            self.out[e.source].append(e)
            self.inc[e.target].append(e)
        self.tokens = {}
        self.references = {}

    def definition_sites(self, file):
        """Map identifier tokens to indexed declarations, independently of the slice."""
        if file in self.references:
            return self.references[file]
        p = self.p
        lines, tree = p.files[file]
        sites = defaultdict(list)

        def record(line, start, end, targets):
            local = sorted(t for t in targets if t in p.symbols)
            if local:
                sites[line].append([start, end, local])

        for node in ast.walk(tree):
            if isinstance(node, (ast.Name, ast.Attribute)):
                span = p.span(node)
                targets = {p.node_id[node]} if node in p.node_id else p.resolve(node)
                end = span.end_column - 1
                if isinstance(node, ast.Attribute):
                    # An attribute span also contains its receiver, possibly on an earlier line.
                    start = end
                    text = lines[span.end_line - 1]
                    while start and ("a" + text[start - 1]).isidentifier():
                        start -= 1
                else:
                    start = span.column - 1
                record(span.end_line, start, end, targets)
            elif isinstance(node, ast.alias) and node.name != "*":
                key = node.asname or node.name.split(".")[0]
                binding = p.aliases[p.scope[node]].get(key)
                if not binding or binding[1] is not p.parents[node]:
                    continue
                span = p.span(node)
                targets = p.absolute(binding[0])
                # The imported name and its local alias both lead to the declaration.
                name_end = span.column - 1 + len(node.name)
                record(span.line, span.column - 1, name_end, targets)
                if node.asname:
                    end = span.end_column - 1
                    record(span.end_line, end - len(node.asname), end, targets)
        self.references[file] = sites
        return sites

    def line_count(self, file):
        source = self.p.files[file][0]
        # split("\n") leaves a sentinel after the final newline.
        return len(source) - int(source[-1] == "")

    def source_lines(self, file, numbers):
        source = self.p.files[file][0]
        if file not in self.tokens:
            self.tokens[file] = syntax(source)
        references = self.definition_sites(file)
        return [
            {
                "number": n,
                "text": source[n - 1],
                "tokens": self.tokens[file].get(n, []),
                "references": references.get(n, []),
            }
            for n in numbers
        ]

    def result(self, focus):
        p = self.p
        edges, nodes = set(), {focus}

        def walk(incoming):
            queue, visited = deque([focus]), set()
            while queue:
                current = queue.popleft()
                if current in visited:
                    continue
                visited.add(current)
                for e in (self.inc if incoming else self.out)[current]:
                    if (
                        not incoming
                        and current != focus
                        and p.symbols[current].kind == "class"
                        and e.kind == "write"
                    ):
                        continue
                    edges.add(e)
                    adjacent = e.source if incoming else e.target
                    nodes.add(adjacent)
                    queue.append(adjacent)
                if (
                    not incoming
                    and current == focus
                    and p.symbols[current].kind == "class"
                ):
                    for children in p.bindings[current].values():
                        nodes.update(children)
                        queue.extend(children)

        walk(False)
        walk(True)
        lines = defaultdict(set)

        def add(span, first=None, last=None):
            lines[span.file].update(
                range(first or span.line, (last or span.end_line) + 1)
            )

        def header(node):
            # The first body statement may share the class header line.
            first = node.body[0]
            line = min(
                [first.lineno]
                + [d.lineno for d in getattr(first, "decorator_list", [])]
            )
            return max(node.lineno, line - 1)

        def with_trailing_comments(span):
            source = p.files[span.file][0]
            end = span.end_line
            indent = len(source[span.line - 1]) - len(source[span.line - 1].lstrip())
            for number in range(end + 1, len(source) + 1):
                line = source[number - 1]
                if not line.strip():
                    continue
                if (
                    not line.lstrip().startswith("#")
                    or len(line) - len(line.lstrip()) <= indent
                ):
                    break
                end = number
            return end

        for sid in sorted(nodes):
            s = p.symbols[sid]
            n = p.nodes.get(sid)
            start = min(
                [s.span.line] + [d.lineno for d in getattr(n, "decorator_list", [])]
            )
            if s.kind == "class":
                enum = any(
                    t.startswith("!enum.") for b in n.bases for t in p.resolve(b)
                )
                add(
                    s.span,
                    start,
                    s.span.end_line if enum or sid == focus else header(n),
                )
            elif s.kind == "function":
                add(s.span, start, with_trailing_comments(s.span))
            elif s.kind == "module" and sid == focus:
                add(s.span, 1, max(1, self.line_count(s.span.file)))
            elif s.kind != "module":
                add(s.span, start)
            for loc in p.locations.get(sid, ()):
                add(p.span(loc))
            parent = s.parent
            while parent and parent in p.nodes:
                pn = p.nodes[parent]
                if isinstance(
                    pn, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
                ):
                    add(
                        p.span(pn),
                        min([pn.lineno] + [d.lineno for d in pn.decorator_list]),
                        header(pn),
                    )
                parent = p.symbols[parent].parent
        for e in edges:
            add(e.site)
        # Keep import statements needed to read the included source.
        for n, scope in p.scope.items():
            if not isinstance(n, ast.Name) or n.lineno not in lines.get(
                p.node_file[n], ()
            ):
                continue
            while scope:
                if n.id in p.aliases[scope]:
                    add(p.span(p.aliases[scope][n.id][1]))
                    break
                for module, stmt in p.star_imports[scope]:
                    if p.star_targets(module, n.id):
                        add(p.span(stmt))
                if n.id in p.bindings[scope]:
                    break
                scope = p.symbols[scope].parent
        files = []
        for file in sorted(lines):
            count = self.line_count(file)
            visible = sorted(n for n in lines[file] if n <= count)
            files.append(
                {
                    "path": file,
                    "line_count": count,
                    "lines": self.source_lines(file, visible),
                    "context_lines": self.source_lines(
                        file, short_gap_lines(visible, count)
                    ),
                }
            )
        issues = [
            i
            for i in p.issues
            if i.get("project_wide")
            or i.get("owner") in nodes
            or i.get("line") in lines.get(i["file"], ())
            or i["file"] not in p.files
        ]
        return {
            "version": 1,
            "project": p.root.name,
            "focus": focus,
            "files": files,
            "symbols": [asdict(p.symbols[s]) for s in sorted(nodes)],
            "edges": [
                asdict(e)
                for e in sorted(
                    edges, key=lambda e: (e.site, e.source, e.target, e.kind, e.reason)
                )
            ],
            "issues": issues,
        }
