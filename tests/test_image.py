"""Every module the server imports goes into the image: named in the Dockerfile and let through .dockerignore."""
import ast
import os
import unittest

ROOT = os.path.join(os.path.dirname(__file__), "..")


def local_modules():
    have = {f[:-3] for f in os.listdir(ROOT) if f.endswith(".py")}
    seen, todo = set(), ["server"]
    while todo:
        m = todo.pop()
        if m in seen:
            continue
        seen.add(m)
        tree = ast.parse(open(os.path.join(ROOT, m + ".py")).read())
        for node in ast.walk(tree):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module] if isinstance(node, ast.ImportFrom) and node.module else []
            todo += [n.split(".")[0] for n in names if n.split(".")[0] in have]
    return seen


class Image(unittest.TestCase):
    def test_every_imported_module_is_in_the_image(self):
        docker = open(os.path.join(ROOT, "Dockerfile")).read()
        ignore = open(os.path.join(ROOT, ".dockerignore")).read().split()
        for m in sorted(local_modules()):
            self.assertRegex(docker, rf"COPY [^\n]*\b{m}\.py\b", f"{m}.py is imported but not copied in the Dockerfile")
            self.assertIn(f"!{m}.py", ignore, f"{m}.py is imported but .dockerignore leaves it out")


if __name__ == "__main__":
    unittest.main()
