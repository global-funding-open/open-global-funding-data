"""Calculators for the website: one file each in data/calculators/, worked out in the visitor's browser."""

import ast
import html
import math
from pathlib import Path

from jsonschema import Draft202012Validator

from common import ROOT, load_records, read_json

FUNCTIONS = {"max": (2, max), "min": (2, min), "up": (1, lambda x: math.ceil(x - 1e-9))}  # Forgives tiny rounding errors, like the page does.
SIGNS = {ast.Add: lambda a, b: a + b, ast.Sub: lambda a, b: a - b, ast.Mult: lambda a, b: a * b, ast.Div: lambda a, b: a / b}


def work_out(formula, values):
    """The same sums as docs/calculators.html, used to check each formula before it is published."""
    def value(node):
        if isinstance(node, ast.Constant) and type(node.value) in (int, float):
            return node.value
        if isinstance(node, ast.Name):
            if node.id not in values:
                raise ValueError(f"'{node.id}' is not an input or an earlier result")
            return values[node.id]
        if isinstance(node, ast.BinOp) and type(node.op) in SIGNS:
            return SIGNS[type(node.op)](value(node.left), value(node.right))
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in FUNCTIONS and not node.keywords:
            count, function = FUNCTIONS[node.func.id]
            if len(node.args) == count:
                return function(*map(value, node.args))
        raise ValueError(f"cannot read the formula '{formula}'")
    try:
        return value(ast.parse(formula, mode="eval").body)
    except SyntaxError as error:
        raise ValueError(f"cannot read the formula '{formula}'") from error
    except ZeroDivisionError as error:
        raise ValueError(f"the example divides by zero in '{formula}'") from error


def answers(calculator, values=None):
    values = {i["name"]: i["value"] for i in calculator["inputs"]} | (values or {})
    for result in calculator["results"]:
        values[result["name"]] = work_out(result["formula"], values)
    return {r["name"]: values[r["name"]] for r in calculator["results"]}


def load_calculators(root=ROOT):
    found = [{"order": 500, **c, "id": path.stem} for path, c in load_records(Path(root) / "data" / "calculators").items()]
    return sorted(found, key=lambda c: (c["order"], c["title"]))


def check_calculators(root=ROOT):
    root = Path(root)
    records = load_records(root / "data" / "calculators")
    if not records:
        return []
    schema, shared = (read_json(root / "schema" / f"{name}.schema.json") for name in ("calculator", "resource"))
    for field in ("for_types", "for_applicants", "stages"):  # The same choices as every other resource.
        schema["properties"][field] = shared["properties"][field]
    validator, problems = Draft202012Validator(schema), []
    for path, item in records.items():
        errors = [f"{'.'.join(map(str, e.absolute_path)) or 'record'}: {e.message}" for e in validator.iter_errors(item)]
        if not errors and "inputs" in item:
            names = [x["name"] for x in item["inputs"] + item["results"]]
            if len(names) != len(set(names)) or set(names) & set(FUNCTIONS):
                errors.append("names: each input and result needs its own name")
            else:
                try:
                    answers(item)
                except ValueError as error:
                    errors.append(f"results: {error}")
        problems += [f"{path.relative_to(root)}: {e}" for e in errors]
    return problems


def as_resource(calculator):
    """How a calculator is listed on the Resources page."""
    return {"id": f"calculator-{calculator['id']}", "title": calculator["title"], "provider": "", "need": "calculator", "cost": "free",
            "summary": calculator["summary"], "url": f"calculators.html#{calculator['id']}",
            "for_types": calculator["for_types"], "for_applicants": calculator["for_applicants"], "stages": calculator.get("stages", ["before"])}


def show(calculator):
    esc, name = html.escape, calculator["id"]
    if "steps" in calculator:
        fields = f'<div><label for="{name}-date">Deadline</label><input type="date" id="{name}-date" name="date"></div>'
        out = "".join(f'<div data-days="{s["days"]}"><dt></dt><dd>{esc(s["text"])}</dd></div>' for s in calculator["steps"])
    else:
        fields = "".join(
            f'<div><label for="{name}-{i["name"]}">{esc(i["label"])}{" (%)" if i["kind"] == "percent" else ""}</label>'
            + (f'<small id="{name}-{i["name"]}-hint">{esc(i["hint"])}</small>' if "hint" in i else "")
            + f'<input id="{name}-{i["name"]}" name="{i["name"]}" inputmode="decimal" autocomplete="off" value="{i["value"]:,}"'
            + (f' aria-describedby="{name}-{i["name"]}-hint"' if "hint" in i else "") + "></div>" for i in calculator["inputs"])
        out = "".join(f'<div{" class=main" if r.get("main") else ""} data-name="{r["name"]}" data-kind="{r["kind"]}" data-formula="{esc(r["formula"])}"><dt>{esc(r["label"])}</dt><dd></dd></div>'
                      for r in calculator["results"])
    note = f'<p class="note">{esc(calculator["note"])}</p>' if "note" in calculator else ""
    return (f'<details class="card calc" id="{name}">\n<summary>{esc(calculator["title"])}</summary>\n<p>{esc(calculator["summary"])}</p>\n'
            f'<form class="{"plan" if "steps" in calculator else "sums"}"><div class="fields">{fields}</div>\n<dl aria-live="polite">{out}</dl></form>\n{note}\n</details>')
