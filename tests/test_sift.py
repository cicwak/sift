import ast
import json
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.request import urlopen

from sift.cli import main
from sift.index import Project
from sift.slice import Slice, parse_selector, select, short_gap_lines


class SiftTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def write(self, file, source):
        path = self.root / file
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(textwrap.dedent(source).lstrip())

    def result(self, selector):
        project = Project(self.root)
        _, ids = select(project, selector)
        self.assertEqual(len(ids), 1)
        return Slice(project).result(ids[0])

    def test_fastapi(self):
        self.write(
            "app/service.py",
            """
            from enum import Enum
            class Status(Enum):
                OK = 1
                BAD = 2
            class Service:
                def run(self):
                    return Status.OK
                def unused(self):
                    return 9
        """,
        )
        self.write(
            "app/views.py",
            """
            from fastapi import APIRouter, Depends
            from typing import Annotated
            from .service import Service as Handler
            def db(): pass
            def auth(conn=Depends(db)): pass
            def service() -> Handler: return Handler()
            router = APIRouter(prefix="/orders", dependencies=[Depends(auth)])
            @router.get("/{id}")
            def get(s: Annotated[Handler, Depends(service)]):
                return s.run()
            @router.post("/")
            def unrelated(): pass
        """,
        )
        self.write(
            "main.py",
            """
            from fastapi import FastAPI
            from app.views import router
            app = FastAPI()
            app.include_router(router, prefix="/v1")
            raise RuntimeError("must never execute")
        """,
        )
        result = self.result("app/views.py::get")
        names = {s["qualified"] for s in result["symbols"]}
        self.assertTrue(
            {"GET /v1/orders/{id}", "auth", "db", "service", "Service.run"} <= names,
            names,
        )
        source = "\n".join(l["text"] for f in result["files"] for l in f["lines"])
        self.assertIn("BAD = 2", source)
        self.assertNotIn("def unused", source)
        self.assertNotIn("def unrelated", source)

    def test_django(self):
        self.write(
            "project/urls.py",
            """
            from django.urls import include, path
            urlpatterns = [path("api/", include("app.urls")), path("v1/", include("app.urls"))]
        """,
        )
        self.write(
            "app/urls.py",
            """
            from django.urls import re_path
            from .views import Orders
            urlpatterns = [re_path("orders", Orders.as_view())]
        """,
        )
        self.write(
            "app/views.py",
            """
            from django.views import View
            def service(): pass
            class Base(View):
                def dispatch(self, *args, **kwargs):
                    return super().dispatch(*args, **kwargs)
            class Orders(Base):
                def get(self):
                    return service()
                def post(self):
                    return "unused"
        """,
        )
        result = self.result("app/views.py::service")
        names = {s["qualified"] for s in result["symbols"]}
        self.assertTrue(
            {"/api/orders", "/v1/orders", "Base.dispatch", "Orders.get"} <= names, names
        )
        self.assertFalse(
            any("def post" in l["text"] for f in result["files"] for l in f["lines"])
        )
        self.assertNotIn(
            "Orders.post",
            {
                s["qualified"]
                for s in self.result("app/views.py::Orders.get")["symbols"]
            },
        )

    def test_bindings(self):
        self.write(
            "x.py",
            """
            class A:
                def save(self): pass
            class B:
                def save(self): pass
            def f(choice, mystery):
                имя = A() if choice else B()
                имя.save()
                mystery.go()
                if choice: f(False, mystery)
            def other():
                имя = 8
                return имя
        """,
        )
        p = Project(self.root)
        _, ids = select(p, "x.py:7:6")
        self.assertEqual([p.symbols[i].qualified for i in ids], ["f.имя"])
        data = Slice(p).result(ids[0])
        self.assertNotIn("other", {s["name"] for s in data["symbols"]})
        data = self.result("x.py::f")
        calls = {
            e["target"].split("::")[1].split("@")[0]
            for e in data["edges"]
            if e["kind"] == "method"
        }
        self.assertEqual(calls, {"A.save", "B.save"})
        self.assertTrue(any("mystery.go" in x["message"] for x in data["issues"]))
        self.assertTrue(
            any(e["source"] == e["target"] == data["focus"] for e in data["edges"])
        )

    def test_cli_picker_and_side_effect(self):
        self.write(
            "mod.py",
            """
            from pathlib import Path
            Path("IMPORTED").touch()
            def run(): pass
        """,
        )
        cli = [sys.executable, "-m", "sift", "--root", str(self.root)]
        data = json.loads(
            subprocess.check_output([*cli, "--format", "json", "mod.py"], cwd=self.root)
        )
        self.assertEqual([s["name"] for s in data["candidates"]], ["run"])
        with (
            patch("sys.argv", ["sift", "--root", str(self.root), "mod.py::run"]),
            patch("sift.cli.serve") as serve,
        ):
            main()
        self.assertTrue(serve.call_args.args[-1])
        self.assertFalse((self.root / "IMPORTED").exists())

    def test_preview_folds_gaps_from_three_lines(self):
        for size in (1, 2, 3, 4):
            with self.subTest(size=size):
                visible = [size + 1, 2 * size + 2]
                count = visible[-1] + size
                expected = [
                    n for n in range(1, count + 1) if n not in visible and size < 3
                ]
                self.assertEqual(list(short_gap_lines(visible, count)), expected)

    def test_installed_preview_matches_json(self):
        self.write(
            "main.py",
            """
            # начало
            def helper(): return 42
            def unused(): return 0
            def entry(): return helper()
            # конец
        """,
        )
        exe = shutil.which(
            "sift", path=str(Path(sys.executable).parent)
        ) or shutil.which("sift")
        self.assertIsNotNone(exe, "Install the project to run its CLI acceptance test")
        args = [exe, "--root", str(self.root), "main.py::entry"]
        expected = json.loads(subprocess.check_output([*args, "--format", "json"]))
        with subprocess.Popen(
            [*args, "--no-open"], stdout=subprocess.PIPE, text=True
        ) as server:
            try:
                url = server.stdout.readline().strip()
                self.assertTrue(url.startswith("http://127.0.0.1:"))
                self.assertEqual(json.load(urlopen(url + "data", timeout=5)), expected)
                source = expected["files"][0]
                self.assertEqual(source["line_count"], 5)
                self.assertEqual(
                    [r["number"] for r in source["context_lines"]], [1, 3, 5]
                )
                self.assertEqual([row["number"] for row in source["lines"]], [2, 4])
                # Expansion uses the indexed snapshot even after the working copy changes.
                (self.root / "main.py").write_text("changed = True")
                for number, text in [
                    (1, "# начало"),
                    (3, "def unused(): return 0"),
                    (5, "# конец"),
                ]:
                    endpoint = f"{url}context?file=main.py&first={number}&last={number}"
                    rows = json.load(urlopen(endpoint, timeout=5))
                    self.assertEqual(
                        [(r["number"], r["text"]) for r in rows], [(number, text)]
                    )
                self.assertIn(b"/ui.js", urlopen(url, timeout=5).read())
                self.assertIn(b"sourceLine", urlopen(url + "ui.js", timeout=5).read())
            finally:
                server.terminate()

    def test_with_comprehension_and_callable_alias(self):
        self.write(
            "main.py",
            """
            def helper(x): return x
            def entry(factory):
                func = helper
                with factory() as items:
                    return [func(i) for i in items]
        """,
        )
        data = self.result("main.py::entry")
        self.assertTrue(
            any(
                "::helper@" in edge["target"] and edge["kind"] == "call"
                for edge in data["edges"]
            )
        )
        self.assertTrue(any("factory" in issue["message"] for issue in data["issues"]))

    def test_shared_dispatch_does_not_mix_routes(self):
        self.write(
            "urls.py",
            """
            from django.urls import path
            from django.views import View
            class Base(View):
                def dispatch(self, *args): return super().dispatch(*args)
            class One(Base):
                def get(self): return 1
            class Two(Base):
                def get(self): return 2
            urlpatterns = [
                path("one", One.as_view()),
                path("two", Two.as_view()),
            ]
        """,
        )
        result = self.result("urls.py::One.get")
        names = {s["qualified"] for s in result["symbols"]}
        self.assertIn("/one", names)
        self.assertNotIn("/two", names)

    def test_closure_constructor_and_super(self):
        self.write(
            "core.py",
            """
            class Base:
                def run(self): return 1
            class Child(Base):
                def __init__(self): self.ready = True
                def run(self): return super().run()
                def unrelated(self): pass
            def handle(obj):
                def inner(): return obj.run()
                return inner()
        """,
        )
        self.write(
            "entry.py",
            """
            from core import *
            def start(): return handle(Child())
        """,
        )
        result = self.result("entry.py::start")
        names = {s["qualified"] for s in result["symbols"]}
        self.assertTrue(
            {"handle.inner", "Base.run", "Child.run", "Child.__init__"} <= names, names
        )
        self.assertNotIn("Child.unrelated", names)

    def test_definition_sites_distinguish_receiver_method_and_unknown_attribute(self):
        self.write(
            "models.py",
            """
            class Left:
                def run(self): pass
            class Right:
                def run(self): pass
        """,
        )
        self.write(
            "app.py",
            """
            from models import Left as First, Right
            def handle(объект: First | Right):
                объект.run()
                объект.unknown()
        """,
        )
        project = Project(self.root)
        sites = Slice(project).definition_sites("app.py")

        def labels(line):
            source = project.files["app.py"][0][line - 1]
            return {
                source[a:b]: {project.symbols[t].qualified for t in ids}
                for a, b, ids in sites[line]
            }

        self.assertEqual(
            labels(3), {"объект": {"handle.объект"}, "run": {"Left.run", "Right.run"}}
        )
        self.assertNotIn("unknown", labels(4))
        self.assertEqual(labels(1)["First"], {"Left"})

    def test_windows_drive_is_part_of_the_selector_path(self):
        path = r"C:\work\app.py"
        self.assertEqual(parse_selector(path), (path, None, None))
        self.assertEqual(parse_selector(path + "::run"), (path, "run", None))
        self.assertEqual(parse_selector(path + ":42:3"), (path, None, (42, 3)))

    def test_parser_walk(self):
        self.write(
            "all.py",
            """
            async def it(source):
                async with source():
                    async for x in source:
                        match x:
                            case [a, *rest] if a:
                                yield {v for v in rest}
        """,
        )
        p = Project(self.root)
        tree = p.files["all.py"][1]
        self.assertFalse(set(ast.walk(tree)) - set(p.scope))


if __name__ == "__main__":
    unittest.main()
