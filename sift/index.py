"""Project-local Python bindings, expression resolution and reference sites."""

import ast
import builtins
import importlib.util
import os
import tokenize
from collections import defaultdict
from pathlib import Path

from .model import Edge, Span, Symbol

FUNCTION = (ast.FunctionDef, ast.AsyncFunctionDef)
SCOPE = (
    *FUNCTION,
    ast.ClassDef,
    ast.Lambda,
    ast.ListComp,
    ast.SetComp,
    ast.DictComp,
    ast.GeneratorExp,
)
SKIP = {
    ".git",
    ".venv",
    "venv",
    "__pycache__",
    "node_modules",
    "site-packages",
    "dist-packages",
    "build",
    "dist",
    ".tox",
    ".nox",
}
REASONS = {
    "call": "вызов",
    "method": "вызов метода",
    "read": "чтение",
    "type": "ссылка на тип",
    "default": "значение по умолчанию",
    "decorator": "декоратор",
    "value": "передача значения",
    "write": "присваивание",
    "base": "наследование",
    "dependency": "зависимость FastAPI",
    "route": "HTTP-маршрут",
    "dispatch": "выбор HTTP-метода",
    "include": "подключение маршрутов",
}


class Project:
    def __init__(self, root):
        self.root = Path(root).resolve()
        self.symbols, self.nodes, self.parents, self.scope = {}, {}, {}, {}
        self.files, self.modules, self.module_name = {}, {}, {}
        self.bindings = defaultdict(lambda: defaultdict(list))
        self.aliases = defaultdict(dict)
        self.star_imports = defaultdict(list)
        self.values, self.locations = defaultdict(list), defaultdict(list)
        self.scope_id, self.node_id, self.node_file = {}, {}, {}
        self.declarations = defaultdict(dict)
        self.returns = defaultdict(list)
        self.edges, self.issues = set(), []
        for directory, dirs, names in os.walk(self.root):
            dirs[:] = sorted(
                d
                for d in dirs
                if d not in SKIP
                and not d.startswith(".")
                and not (Path(directory) / d / "pyvenv.cfg").exists()
            )
            for name in sorted(names):
                path = Path(directory) / name
                if name.endswith(".py") and not path.is_symlink():
                    self.load(path)
        for file, (_, tree) in self.files.items():
            self.collect(tree, self.modules[self.module_name[file]], file)
        for file, (_, tree) in self.files.items():
            for node in ast.walk(tree):
                if isinstance(node, ast.Call):
                    self.bind_arguments(node)
        from .frameworks import routes

        routes(self)
        for _, tree in self.files.values():
            for node in ast.walk(tree):
                self.references(node)

    def load(self, path):
        file = path.relative_to(self.root).as_posix()
        try:
            with tokenize.open(path) as stream:
                source = stream.read()
            lines = source.split("\n")
            tree = ast.parse(source, filename=file)
        except (OSError, UnicodeError, SyntaxError, ValueError) as error:
            self.issues.append(
                {
                    "file": file,
                    "line": getattr(error, "lineno", 1) or 1,
                    "message": str(error),
                }
            )
            return
        parts = list(Path(file).with_suffix("").parts)
        if parts[0] == "src" and len(parts) > 1:
            parts.pop(0)
        if parts[-1] == "__init__":
            parts.pop()
        if (self.root / "__init__.py").is_file():
            parts.insert(0, self.root.name)
        module = ".".join(parts)
        self.files[file] = (lines, tree)
        sid = file + "::<module>"
        self.modules[module] = sid
        self.module_name[file] = module
        self.symbols[sid] = Symbol(
            sid, file, "", "module", Span(file, 1, 1, 1, 1), None
        )

    def span(self, node):
        file = self.node_file[node]
        lines = self.files[file][0]

        def column(line, offset):
            return len(lines[line - 1].encode()[:offset].decode()) + 1

        return Span(
            file,
            node.lineno,
            column(node.lineno, node.col_offset),
            node.end_lineno,
            column(node.end_lineno, node.end_col_offset),
        )

    def define(self, node, scope, name, kind, site=None):
        parent = self.symbols[scope]
        qual = ".".join(filter(None, (parent.qualified, name)))
        span = self.span(site or node)
        sid = f"{span.file}::{qual}@{span.line}:{span.column}"
        self.symbols[sid] = Symbol(sid, name, qual, kind, span, scope)
        self.nodes[sid] = node
        self.bindings[scope][name].append(sid)
        self.node_id[node] = sid
        return sid

    def enclosing_class(self, scope):
        while scope:
            if self.symbols[scope].kind == "class":
                return scope
            scope = self.symbols[scope].parent

    def collect(self, node, scope, file):
        self.node_file[node], self.scope[node] = file, scope
        for child in ast.iter_child_nodes(node):
            self.parents[child] = node
        if isinstance(node, ast.Return) and node.value:
            self.returns[scope].append(node.value)
        if isinstance(node, ast.Global):
            self.declarations[scope].update(dict.fromkeys(node.names, "global"))
        if isinstance(node, ast.Nonlocal):
            self.declarations[scope].update(dict.fromkeys(node.names, "nonlocal"))
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            module = self.module_name[file]
            package = (
                module if file.endswith("__init__.py") else module.rpartition(".")[0]
            )
            base = getattr(node, "module", "") or ""
            if getattr(node, "level", 0):
                try:
                    base = importlib.util.resolve_name("." * node.level + base, package)
                except (ImportError, ValueError):
                    base = ""
            for alias in node.names:
                if alias.name == "*":
                    self.star_imports[scope].append((base, node))
                    continue
                dest = ".".join(filter(None, (base, alias.name)))
                key = alias.asname or alias.name.split(".")[0]
                self.aliases[scope][key] = (dest if alias.asname or base else key, node)
        if isinstance(node, SCOPE):
            name = getattr(node, "name", f"<{type(node).__name__}>")
            kind = "class" if isinstance(node, ast.ClassDef) else "function"
            sid = self.define(node, scope, name, kind)
            self.scope_id[node] = sid
            if isinstance(node, ast.Lambda):
                parent = self.parents.get(node)
                if isinstance(parent, (ast.Assign, ast.AnnAssign, ast.NamedExpr)):
                    for lhs in getattr(
                        parent, "targets", [getattr(parent, "target", None)]
                    ):
                        if lhs in self.node_id:
                            self.edge(self.node_id[lhs], sid, "value", node)
            if isinstance(
                node, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)
            ):
                self.edge(self.owner(node), sid, "call", node, "выражение-генератор")
            for field, value in ast.iter_fields(node):
                for child in value if isinstance(value, list) else [value]:
                    if isinstance(child, ast.AST):
                        inner = field in {
                            "args",
                            "body",
                            "elt",
                            "key",
                            "value",
                            "generators",
                        }
                        self.collect(child, sid if inner else scope, file)
            return
        if isinstance(node, ast.comprehension):
            enclosing = self.parents[node]
            first = enclosing.generators[0] is node
            for child in ast.iter_child_nodes(node):
                outer = self.symbols[scope].parent
                self.collect(
                    child, outer if first and child is node.iter else scope, file
                )
            return
        if isinstance(node, ast.arguments):
            for field, value in ast.iter_fields(node):
                for child in value if isinstance(value, list) else [value]:
                    if isinstance(child, ast.AST):
                        outer = self.symbols[scope].parent
                        self.collect(
                            child, outer if field.endswith("defaults") else scope, file
                        )
            return
        if isinstance(
            node, (ast.MatchAs, ast.MatchStar, ast.MatchMapping, ast.ExceptHandler)
        ):
            name = getattr(node, "name", None) or getattr(node, "rest", None)
            if name:
                existing = self.bindings[scope].get(name)
                sid = (
                    existing[-1]
                    if existing
                    else self.define(node, scope, name, "variable")
                )
                self.node_id[node] = sid
                self.edge(self.owner(node), sid, "write", node)
        if isinstance(node, ast.arg):
            sid = self.define(node, scope, node.arg, "parameter")
            if node.annotation:
                self.values[sid].append((node.annotation, True))
        if isinstance(node, (ast.Name, ast.Attribute)) and isinstance(
            node.ctx, ast.Store
        ):
            owner = scope
            if isinstance(node, ast.Name):
                name = node.id
                decl = self.declarations[scope].get(name)
                if decl == "global":
                    owner = self.modules[self.module_name[file]]
                elif decl == "nonlocal":
                    owner = self.symbols[scope].parent or scope
                    while (
                        self.symbols[owner].parent and name not in self.bindings[owner]
                    ):
                        owner = self.symbols[owner].parent
            elif isinstance(node.value, ast.Name) and node.value.id in {"self", "cls"}:
                name, owner = node.attr, self.enclosing_class(scope)
            else:
                name, owner = "", None
            if owner:
                ids = self.bindings[owner][name]
                sid = (
                    ids[-1]
                    if ids and self.symbols[ids[-1]].kind in {"variable", "parameter"}
                    else self.define(node, owner, name, "variable")
                )
                self.node_id[node] = sid
                stmt = self.parents[node]
                while stmt in self.parents and isinstance(
                    stmt, (ast.Tuple, ast.List, ast.Starred)
                ):
                    stmt = self.parents[stmt]
                self.locations[sid].append(
                    stmt
                    if isinstance(
                        stmt, (ast.Assign, ast.AnnAssign, ast.NamedExpr, ast.AugAssign)
                    )
                    else node
                )
                for field in ("value", "annotation"):
                    expr = getattr(stmt, field, None)
                    if expr and expr is not node:
                        self.values[sid].append((expr, field == "annotation"))
        for child in ast.iter_child_nodes(node):
            self.collect(child, scope, file)

    def lookup(self, scope, name):
        while scope:
            if self.declarations[scope].get(name) == "global":
                scope = self.modules[self.module_name[self.symbols[scope].span.file]]
            found = self.bindings[scope].get(name)
            if found:
                return set(found)
            if name in self.aliases[scope]:
                path, _ = self.aliases[scope][name]
                return self.absolute(path)
            imported = set()
            for module, _ in self.star_imports[scope]:
                imported.update(self.star_targets(module, name))
            if imported:
                return imported
            scope = self.symbols[scope].parent
            while scope and self.symbols[scope].kind == "class":
                scope = self.symbols[scope].parent
        return {"!" + name} if hasattr(builtins, name) else set()

    def star_targets(self, module, name):
        source = self.modules.get(module)
        if source is None:
            return set()
        exported = set()
        for binding in self.bindings[source].get("__all__", []):
            for value, _ in self.values[binding]:
                if isinstance(value, (ast.List, ast.Tuple)):
                    exported.update(
                        x.value for x in value.elts if isinstance(x, ast.Constant)
                    )
        if (exported and name not in exported) or (
            not exported and name.startswith("_")
        ):
            return set()
        if name in self.aliases[source] or self.bindings[source].get(name):
            return self.absolute(module + "." + name)
        return set()

    def absolute(self, path, seen=frozenset()):
        if path in self.modules:
            return {self.modules[path]}
        mod, _, name = path.rpartition(".")
        owner = self.modules.get(mod)
        if owner and self.bindings[owner].get(name):
            return set(self.bindings[owner][name])
        if owner and name in self.aliases[owner] and path not in seen:
            return self.absolute(self.aliases[owner][name][0], seen | {path})
        return {"!" + path}

    def member(self, sid, name, seen):
        if (sid, name) in seen:
            return set()
        seen = seen | {(sid, name)}
        if sid.startswith("!"):
            return self.absolute(sid[1:] + "." + name)
        if self.bindings[sid].get(name):
            return set(self.bindings[sid][name])
        sym = self.symbols[sid]
        if sym.kind == "module":
            return self.absolute(self.module_name[sym.span.file] + "." + name)
        results = set()
        if sym.kind == "class":
            for base in self.nodes[sid].bases:
                for parent in self.resolve(base, seen):
                    results.update(self.member(parent, name, seen))
        if sym.kind == "parameter" and sym.name in {"self", "cls"}:
            owner = self.enclosing_class(sym.parent)
            if owner:
                results.update(self.member(owner, name, seen))
        for expr, annotation in self.values[sid]:
            for typ in self.types(expr, seen, annotation):
                results.update(self.member(typ, name, seen))
        return results

    def types(self, expr, seen, annotation=False):
        if (
            isinstance(expr, ast.Constant)
            and isinstance(expr.value, str)
            and annotation
        ):
            names = expr.value.split(".")
            found = self.lookup(self.scope[expr], names[0])
            for name in names[1:]:
                found = set().union(*(self.member(s, name, seen) for s in found))
            return found
        if isinstance(expr, ast.BinOp) and isinstance(expr.op, ast.BitOr):
            return self.types(expr.left, seen, True) | self.types(
                expr.right, seen, True
            )
        if isinstance(expr, ast.Subscript):
            args = (
                expr.slice.elts if isinstance(expr.slice, ast.Tuple) else [expr.slice]
            )
            name = ast.unparse(expr.value).split(".")[-1]
            if name in {"Annotated", "Optional", "Union"}:
                return set().union(
                    *(
                        self.types(a, seen, True)
                        for a in (args[:1] if name == "Annotated" else args)
                    )
                )
            if annotation:
                return self.resolve(expr.value, seen)
        return self.resolve(expr, seen)

    def resolve(self, expr, seen=frozenset()):
        if expr in seen or expr is None:
            return set()
        seen = seen | {expr}
        if isinstance(expr, ast.Lambda):
            return {self.scope_id[expr]}
        if isinstance(expr, ast.ClassDef):
            return {self.scope_id[expr]}
        if isinstance(expr, ast.Name):
            return self.lookup(self.scope[expr], expr.id)
        if isinstance(expr, ast.Attribute):
            return set().union(
                *(
                    self.member(s, expr.attr, seen)
                    for s in self.resolve(expr.value, seen)
                )
            )
        if isinstance(expr, ast.IfExp):
            return self.resolve(expr.body, seen) | self.resolve(expr.orelse, seen)
        if isinstance(expr, ast.Await):
            return self.resolve(expr.value, seen)
        if isinstance(expr, ast.Call):
            if (
                isinstance(expr.func, ast.Name)
                and expr.func.id == "getattr"
                and self.resolve(expr.func, seen) == {"!getattr"}
            ):
                if (
                    len(expr.args) >= 2
                    and isinstance(expr.args[1], ast.Constant)
                    and isinstance(expr.args[1].value, str)
                ):
                    return set().union(
                        *(
                            self.member(s, expr.args[1].value, seen)
                            for s in self.resolve(expr.args[0], seen)
                        )
                    )
                return set()
            if isinstance(expr.func, ast.Name) and expr.func.id == "super":
                owner = self.enclosing_class(self.scope[expr])
                if owner:
                    return set().union(
                        *(self.resolve(b, seen) for b in self.nodes[owner].bases)
                    )
            result = set()
            for sid in self.resolve(expr.func, seen):
                node = self.nodes.get(sid)
                if isinstance(node, FUNCTION):
                    if node.returns:
                        result.update(self.types(node.returns, seen, True))
                    else:
                        for value in self.returns[sid]:
                            result.update(self.resolve(value, seen))
                else:
                    result.add(sid)
            return result
        return set()

    def bind_arguments(self, call):
        """Carry actual arguments into local parameter bindings for type inference."""
        for target in self.resolve(call.func):
            fn = self.nodes.get(target)
            if not isinstance(fn, FUNCTION):
                continue
            positional = fn.args.posonlyargs + fn.args.args
            if isinstance(call.func, ast.Attribute) and positional:
                receivers = self.resolve(call.func.value)
                class_access = any(
                    isinstance(self.nodes.get(s), ast.ClassDef) for s in receivers
                )
                if positional[0].arg == "cls" or (
                    positional[0].arg == "self" and not class_access
                ):
                    positional = positional[1:]
            pairs = []
            for formal, actual in zip(positional, call.args):
                if isinstance(actual, ast.Starred):
                    break
                pairs.append((formal, actual))
            names = {arg.arg: arg for arg in fn.args.args + fn.args.kwonlyargs}
            pairs.extend(
                (names[k.arg], k.value) for k in call.keywords if k.arg in names
            )
            for formal, actual in pairs:
                if formal.annotation is None:
                    self.values[self.node_id[formal]].append((actual, False))

    def callable_targets(self, sid, seen=frozenset()):
        if sid in seen:
            return set()
        symbol = self.symbols.get(sid)
        if symbol is None or symbol.kind in {"function", "class"}:
            return {sid}
        result = set()
        for value, annotation in self.values[sid]:
            if isinstance(value, ast.Call) or annotation:
                for typ in self.types(value, set(), annotation):
                    result.update(self.member(typ, "__call__", set()))
            else:
                for target in self.resolve(value):
                    result.update(self.callable_targets(target, seen | {sid}))
        return result

    def owner(self, node):
        while node in self.parents:
            parent = self.parents[node]
            if parent in self.scope_id:
                return self.scope_id[parent]
            node = parent
        return self.modules[self.module_name[self.node_file[node]]]

    def edge(self, source, target, kind, node, reason=None):
        if target in self.symbols:
            self.edges.add(
                Edge(source, target, kind, self.span(node), reason or REASONS[kind])
            )

    def references(self, node):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            parent = self.parents.get(node)
            if node is getattr(parent, "annotation", None) or node is getattr(
                parent, "returns", None
            ):
                for target in self.types(node, set(), True):
                    self.edge(self.owner(node), target, "type", node)
        if not isinstance(node, (ast.Name, ast.Attribute, ast.Call)):
            return
        owner = self.owner(node)
        parent = self.parents.get(node)
        if node in self.node_id:
            self.edge(owner, self.node_id[node], "write", node)
            return
        call = isinstance(node, ast.Call)
        if not call and isinstance(parent, ast.Call) and parent.func is node:
            return
        expr = node.func if call else node
        targets = self.resolve(expr)
        kind = (
            "method"
            if call and isinstance(expr, ast.Attribute)
            else "call"
            if call
            else "read"
        )
        if not call:
            p, child = parent, node
            while p and not isinstance(p, ast.stmt):
                if isinstance(p, ast.arg) and child is p.annotation:
                    kind = "type"
                elif (
                    isinstance(p, ast.arguments) and child in p.defaults + p.kw_defaults
                ):
                    kind = "default"
                elif isinstance(p, ast.Call) and kind == "read":
                    kind = "value"
                child, p = p, self.parents.get(p)
            if child in getattr(p, "decorator_list", []):
                kind = "decorator"
            elif child is getattr(p, "returns", None) or child is getattr(
                p, "annotation", None
            ):
                kind = "type"
            elif child in getattr(p, "bases", []):
                kind = "base"
        if isinstance(parent, ast.Attribute) and parent.value is node:
            targets = {
                sid
                for sid in targets
                if sid not in self.symbols or self.symbols[sid].kind != "module"
            }
        if call:
            for sid in tuple(targets):
                if sid in self.symbols and self.symbols[sid].kind in {
                    "parameter",
                    "variable",
                }:
                    self.edge(owner, sid, "read", expr)
                    targets.discard(sid)
                    targets.update(self.callable_targets(sid))
            for sid in list(targets):
                if sid in self.symbols and self.symbols[sid].kind == "class":
                    for method in ("__init__", "__new__"):
                        for impl in self.member(sid, method, set()):
                            self.edge(
                                owner, impl, "method", expr, "конструктор " + method
                            )
        if kind == "read" and any(
            isinstance(self.nodes.get(s), FUNCTION) for s in targets
        ):
            kind = "value"
        context = ""
        if call:
            child, ancestor = node, parent
            while ancestor and not isinstance(ancestor, ast.stmt):
                if (
                    isinstance(ancestor, ast.arguments)
                    and child in ancestor.defaults + ancestor.kw_defaults
                ):
                    context = " · значение по умолчанию"
                child, ancestor = ancestor, self.parents.get(ancestor)
            if child in getattr(ancestor, "decorator_list", []):
                context = " · декоратор"
        for sid in targets:
            reason = REASONS[kind] + context
            if len(targets) > 1:
                reason += " · возможная цель по типу или присваиванию"
            self.edge(owner, sid, kind, expr, reason)
        if call and not targets:
            self.issues.append(
                {
                    "file": self.node_file[node],
                    "line": node.lineno,
                    "column": self.span(expr).column,
                    "owner": owner,
                    "message": "Цель вызова не определена: " + ast.unparse(expr),
                }
            )
        # Dependencies of an assignment must also be reachable from the variable itself.
        p = node
        while p in self.parents:
            p = self.parents[p]
            if isinstance(p, (ast.Assign, ast.AnnAssign, ast.NamedExpr)):
                for lhs in getattr(p, "targets", [getattr(p, "target", None)]):
                    for dest in ast.walk(lhs):
                        if dest in self.node_id:
                            for sid in targets:
                                if self.node_id[dest] != sid:
                                    self.edge(self.node_id[dest], sid, kind, expr)
                break
            if isinstance(p, (ast.stmt, *SCOPE)):
                break
