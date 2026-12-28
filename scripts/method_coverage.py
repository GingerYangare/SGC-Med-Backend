"""Calcula cuántas funciones/métodos de app fueron ejercitados por Coverage.py.

Se considera ejercitada una función cuando Coverage.py registra al menos
una línea ejecutable de su cuerpo. El reporte de líneas y ramas sigue siendo
el reporte oficial generado por ``python -m coverage report -m``.
"""
from __future__ import annotations

import ast
from pathlib import Path

import coverage


ROOT = Path(__file__).resolve().parents[1]
APP_DIR = ROOT / "app"


def function_body_lines(node: ast.FunctionDef | ast.AsyncFunctionDef) -> set[int]:
    lines: set[int] = set()

    def collect(statement: ast.AST) -> None:
        for child in ast.iter_child_nodes(statement):
            # Las funciones, clases y métodos anidados se contabilizan por separado.
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                continue
            if isinstance(child, (ast.stmt, ast.expr)) and hasattr(child, "lineno"):
                lines.add(child.lineno)
            collect(child)

    for statement in node.body:
        if isinstance(statement, ast.Expr) and isinstance(statement.value, ast.Constant) and isinstance(statement.value.value, str):
            continue  # Docstring.
        if isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        if hasattr(statement, "lineno"):
            lines.add(statement.lineno)
        collect(statement)
    return lines


def main() -> int:
    cov = coverage.Coverage(config_file=str(ROOT / ".coveragerc"))
    try:
        cov.load()
    except coverage.CoverageException as exc:
        print(f"No se encontró información de Coverage.py. Ejecute primero: python -m coverage run -m pytest -q ({exc})")
        return 2

    data = cov.get_data()
    functions: list[tuple[Path, str, set[int]]] = []
    for source in sorted(APP_DIR.rglob("*.py")):
        if source.name == "__init__.py":
            continue
        tree = ast.parse(source.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                body = function_body_lines(node)
                if body:
                    functions.append((source, node.name, body))

    executed_by_file: dict[Path, set[int]] = {}
    for source, _, _ in functions:
        if source not in executed_by_file:
            executed_by_file[source] = set(data.lines(str(source)) or [])

    exercised = [
        (source, name)
        for source, name, body in functions
        if body & executed_by_file[source]
    ]
    percentage = (100 * len(exercised) / len(functions)) if functions else 100.0

    print("COBERTURA DE FUNCIONES Y MÉTODOS - SGC-Med")
    print("Criterio: al menos una línea ejecutable del cuerpo registrada por Coverage.py.")
    print(f"Funciones ejercitadas: {len(exercised)}/{len(functions)} ({percentage:.1f}%)")
    print("\nDetalle por archivo:")
    for source in sorted({item[0] for item in functions}):
        expected = [(p, n, b) for p, n, b in functions if p == source]
        actual = [(p, n) for p, n, body in expected if body & executed_by_file[p]]
        ratio = (100 * len(actual) / len(expected)) if expected else 100.0
        print(f"{source.relative_to(ROOT)}: {len(actual)}/{len(expected)} ({ratio:.1f}%)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
