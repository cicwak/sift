"""Static framework conventions, applied only to resolved framework imports."""

import ast
from collections import defaultdict
from dataclasses import replace

from .index import FUNCTION
from .model import Symbol

HTTP = {"get", "post", "put", "patch", "delete", "head", "options", "trace"}


def keyword(call, key):
    return next((k.value for k in call.keywords if k.arg == key), None)


def argument(call, pos, key):
    return call.args[pos] if len(call.args) > pos else keyword(call, key)


def literal(node, default=""):
    if node is None:
        return default
    return (
        node.value
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
        else "{…}"
    )


def routes(p):
    def framework(expr, package, name):
        return any(
            t.startswith("!" + package + ".") and t.endswith("." + name)
            for t in p.resolve(expr)
        )

    def marker(node, label, kind):
        span = p.span(node)
        sid = f"{span.file}::{label}@{span.line}:{span.column}"
        p.symbols[sid] = Symbol(sid, label, label, kind, span, None)
        if "{…}" in label:
            warn(node, "Динамическую часть маршрута определить не удалось", sid)
        return sid

    def warn(node, msg, owner=None, project_wide=False):
        p.issues.append(
            {
                "file": p.node_file[node],
                "line": node.lineno,
                "message": msg,
                "owner": owner or p.owner(node),
                "project_wide": project_wide,
            }
        )

    def dependencies(expr, owner, seen=frozenset()):
        if expr is None or expr in seen:
            return
        seen = seen | {expr}
        for item in ast.walk(expr):
            if isinstance(item, ast.Name):
                for binding in p.resolve(item):
                    for value, _ in p.values.get(binding, ()):
                        if isinstance(
                            value, (ast.List, ast.Tuple, ast.Subscript, ast.Name)
                        ):
                            dependencies(value, owner, seen)
            if isinstance(item, ast.Call) and framework(
                item.func, "fastapi", "Depends"
            ):
                target = argument(item, 0, "dependency")
                if target is None:
                    parent = p.parents.get(item)
                    if isinstance(parent, ast.Tuple):
                        target = parent.elts[0]
                    elif isinstance(parent, ast.arguments) and item in parent.defaults:
                        args = parent.posonlyargs + parent.args
                        target = args[
                            len(args)
                            - len(parent.defaults)
                            + parent.defaults.index(item)
                        ].annotation
                    elif (
                        isinstance(parent, ast.arguments) and item in parent.kw_defaults
                    ):
                        target = parent.kwonlyargs[
                            parent.kw_defaults.index(item)
                        ].annotation
                ids = p.resolve(target)
                for dep in ids:
                    p.edge(owner, dep, "dependency", target)
                if not ids:
                    warn(item, "Не удалось определить зависимость FastAPI", owner)

    routers, mounts, urlconf = {}, defaultdict(list), defaultdict(list)
    for sid, assignments in list(p.values.items()):
        for value, _ in assignments:
            if isinstance(value, ast.Call) and any(
                framework(value.func, "fastapi", n) for n in ("APIRouter", "FastAPI")
            ):
                routers[sid] = value
    calls = [node for node in p.scope if isinstance(node, ast.Call)]
    for call in calls:
        if isinstance(call.func, ast.Attribute) and call.func.attr == "include_router":
            for child in p.resolve(argument(call, 0, "router")) & routers.keys():
                for parent in p.resolve(call.func.value) & routers.keys():
                    mounts[child].append((parent, call))

    def prefixes(router, seen):
        if router in seen:
            return
        prefix = literal(keyword(routers[router], "prefix"))
        deps = [keyword(routers[router], "dependencies")]
        if not mounts[router]:
            yield prefix, deps, []
        for parent, mount in mounts[router]:
            for base, inherited, sites in prefixes(parent, seen | {router}):
                yield (
                    base + literal(keyword(mount, "prefix")) + prefix,
                    inherited + deps + [keyword(mount, "dependencies")],
                    sites + [mount],
                )

    for sid, fn in list(p.nodes.items()):
        if not isinstance(fn, FUNCTION):
            continue
        dependencies(fn.args, sid)
        positional = fn.args.posonlyargs + fn.args.args
        defaults = list(zip(reversed(positional), reversed(fn.args.defaults)))
        defaults.extend(zip(fn.args.kwonlyargs, fn.args.kw_defaults))
        for formal, default in defaults:
            if (
                formal.annotation
                or not isinstance(default, ast.Call)
                or not framework(default.func, "fastapi", "Depends")
            ):
                continue
            dependency = argument(default, 0, "dependency")
            for provider in p.resolve(dependency):
                impl = p.nodes.get(provider)
                types = p.values[p.node_id[formal]]
                if isinstance(impl, ast.ClassDef):
                    types.append((impl, True))
                elif isinstance(impl, FUNCTION):
                    if impl.returns:
                        types.append((impl.returns, True))
                    else:
                        types.extend((value, False) for value in p.returns[provider])
        for dec in fn.decorator_list:
            if not isinstance(dec, ast.Call) or not isinstance(dec.func, ast.Attribute):
                continue
            method = dec.func.attr
            if method not in HTTP | {"api_route", "websocket"}:
                continue
            for router in p.resolve(dec.func.value) & routers.keys():
                for prefix, deps, sites in prefixes(router, set()):
                    path = prefix + literal(argument(dec, 0, "path"))
                    methods = keyword(dec, "methods")
                    verb = (
                        ",".join(literal(m) for m in methods.elts)
                        if method == "api_route"
                        and isinstance(methods, (ast.List, ast.Tuple))
                        else "GET"
                        if method == "api_route" and methods is None
                        else method.upper()
                    )
                    route = marker(dec, verb + " " + path, "route")
                    p.edge(route, sid, "route", dec)
                    for site in reversed(sites):
                        link = marker(site, "include_router " + path, "include")
                        p.edge(link, route, "include", site)
                        route = link
                    for dep in deps + [keyword(dec, "dependencies")]:
                        dependencies(dep, sid)

    # Follow URL patterns reachable from urlpatterns, including named pattern lists.
    def patterns(expr, seen):
        if expr is None or expr in seen:
            return
        seen = seen | {expr}
        if isinstance(expr, ast.Call):
            if any(framework(expr.func, "django", n) for n in ("path", "re_path")):
                yield expr
            else:
                warn(expr, "Динамический urlpatterns", project_wide=True)
        elif isinstance(expr, ast.Name):
            for sid in p.resolve(expr):
                for val, _ in p.values[sid]:
                    yield from patterns(val, seen)
        elif isinstance(expr, (ast.List, ast.Tuple, ast.BinOp)):
            for child in ast.iter_child_nodes(expr):
                yield from patterns(child, seen)
        elif isinstance(expr, ast.expr):
            warn(expr, "Динамический urlpatterns", project_wide=True)

    for module in p.module_name.values():
        for sid in p.bindings[p.modules[module]].get("urlpatterns", []):
            for expr, _ in p.values[sid]:
                urlconf[module].extend(patterns(expr, set()))

    includes = set()

    def included(view):
        if isinstance(view, ast.Call) and framework(view.func, "django", "include"):
            target = argument(view, 0, "arg")
            if isinstance(target, ast.Constant):
                return target.value if isinstance(target.value, str) else "?"
            return next(
                (
                    p.module_name[p.symbols[t].span.file]
                    for t in p.resolve(target)
                    if t in p.symbols and p.symbols[t].kind == "module"
                ),
                "?",
            )

    for entries in urlconf.values():
        includes.update(included(argument(c, 1, "view")) for c in entries)

    def visit(module, prefix, previous, seen):
        if module in seen:
            return
        for call in urlconf[module]:
            view = argument(call, 1, "view")
            path = prefix + literal(argument(call, 0, "route"))
            child = included(view)
            if child is not None:
                link = marker(call, "include /" + path, "include")
                if previous:
                    p.edge(previous, link, "include", call)
                if child in urlconf:
                    visit(child, path, link, seen | {module})
                else:
                    warn(
                        call,
                        "Не удалось раскрыть Django include",
                        link,
                        project_wide=True,
                    )
                continue
            route = marker(call, "/" + path, "route")
            if previous:
                p.edge(previous, route, "include", call)
            if (
                isinstance(view, ast.Call)
                and isinstance(view.func, ast.Attribute)
                and view.func.attr == "as_view"
            ):
                for cls in p.resolve(view.func.value):
                    if cls not in p.nodes or not isinstance(p.nodes[cls], ast.ClassDef):
                        continue
                    dispatches = p.member(cls, "dispatch", set()) & p.symbols.keys()
                    dispatch = marker(
                        view, p.symbols[cls].name + ".as_view()", "dispatch"
                    )
                    p.edge(route, dispatch, "route", view)
                    if dispatches:
                        implementations = []
                        for impl in dispatches:
                            original = p.symbols[impl]
                            contextual = dispatch + "/" + impl
                            p.symbols[contextual] = replace(
                                original, id=contextual, kind="dispatch"
                            )
                            p.edge(dispatch, contextual, "dispatch", view)
                            p.edge(contextual, impl, "dispatch", view)
                            method = p.nodes[impl]
                            delegates = any(
                                isinstance(n, ast.Call)
                                and isinstance(n.func, ast.Attribute)
                                and n.func.attr == "dispatch"
                                for n in ast.walk(method)
                            )
                            if delegates:
                                implementations.append(contextual)
                    else:
                        default = marker(
                            view, p.symbols[cls].name + ".dispatch", "dispatch"
                        )
                        p.edge(dispatch, default, "dispatch", view)
                        implementations = [default]
                    for source in implementations:
                        for verb in sorted(HTTP):
                            for target in p.member(cls, verb, set()) & p.symbols.keys():
                                p.edge(
                                    source,
                                    target,
                                    "dispatch",
                                    view,
                                    "dispatch → " + verb.upper(),
                                )
            else:
                ids = p.resolve(view) & p.symbols.keys()
                if not ids:
                    warn(
                        call,
                        "Не удалось определить обработчик Django",
                        route,
                        project_wide=True,
                    )
                for target in ids:
                    p.edge(route, target, "route", view)

    for module in urlconf:
        if module not in includes:
            visit(module, "", None, set())
