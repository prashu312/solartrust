"""Fingerprint of exactly the scientific code that one experiment uses, found by following names through the modules."""
from __future__ import annotations

import ast
import hashlib
from functools import lru_cache
from pathlib import Path

MODULES = ("hourly", "pipelines", "zoo", "nets", "evalstats", "studies", "studies_ext", "forecasting", "seqnets", "detectors", "multisite")


class Code:
    def __init__(self, sources: dict[str, str]):
        self.names, self.links = {}, {}
        for m, text in sources.items():
            text = text.replace("\r\n", "\n")
            top, imp = {}, {}
            tree = ast.parse(text)
            for n in ast.walk(tree):                                    # imports anywhere, also inside functions
                if isinstance(n, ast.ImportFrom) and n.level == 1:
                    for a in n.names:
                        if n.module is None and a.name in sources:
                            imp[a.asname or a.name] = (a.name, None)
                        elif n.module in sources:
                            imp[a.asname or a.name] = (n.module, a.name)
            for n in tree.body:
                if isinstance(n, (ast.FunctionDef, ast.ClassDef)):
                    keys = [n.name]
                elif isinstance(n, (ast.Assign, ast.AnnAssign)):
                    keys = [q.id for t in (n.targets if isinstance(n, ast.Assign) else [n.target]) for q in ast.walk(t) if isinstance(q, ast.Name)]
                else:
                    continue
                for k in keys:
                    top.setdefault(k, []).append(n)
            self.names[m], self.links[m] = {k: (ast.dump(ast.Module(v, [])), v) for k, v in top.items()}, imp

    def uses(self, module: str, name: str) -> set[tuple[str, str]]:
        seen, todo = set(), [(module, name)]
        while todo:
            m, k = todo.pop()
            if (m, k) in seen or k not in self.names.get(m, {}):
                continue
            seen.add((m, k))
            for node in self.names[m][k][1]:
                for n in ast.walk(node):
                    if isinstance(n, ast.Name):
                        t = self.links[m].get(n.id)
                        todo.append((m, n.id) if t is None else (t[0], t[1] or ""))
                    elif isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and self.links[m].get(n.value.id, ("", ""))[1] is None:
                        todo.append((self.links[m][n.value.id][0], n.attr))
        return seen

    def digest(self, name: str) -> str | None:
        """Comments and layout do not count: the syntax tree is hashed."""
        home = next((m for m in ("studies", "studies_ext", "multisite") if name in self.names.get(m, {})), None)
        if home is None:
            return None
        h = hashlib.sha256()
        for m, k in sorted(self.uses(home, name)):
            h.update(f"{m}.{k}:{self.names[m][k][0]}\n".encode())
        return h.hexdigest()


@lru_cache(maxsize=1)
def current() -> Code:
    d = Path(__file__).parent
    return Code({m: (d / f"{m}.py").read_text(encoding="utf-8") for m in MODULES})
