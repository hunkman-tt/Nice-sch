#!/usr/bin/env python3
"""Compare a declared circuit with CAD readback; standard library only.

Usage:
    python compare_connectivity.py expected.json actual.json --report report.json
    python compare_connectivity.py expected.json actual.json --net-map rename.json

Required input on BOTH sides (no inferred defaults):
  {"instances": [{"name": "M1", "lib": "pdk", "cell": "nmos",
    "view": "symbol", "numInst": 1, "params": {"w": "1u", "nf": "2"},
    "terms": {"D": "OUT", "G": "IN", "S": "VSS", "B": "VSS"}}],
    "pins": {"IN": {"direction": "input", "numBits": 1, "net": "IN"}}}

A simplified manifest may use an instances dictionary keyed by instance name,
master={lib,cell,view}, and the aliases library/parameters/terminals/multiplicity.
Aliases may not be supplied simultaneously with their canonical field. A
master string or a missing view/multiplicity is NOT sufficient evidence.

The instance set, master (including view), multiplicity, terminal set and each
terminal's net must match exactly. All parameters explicitly declared by the
expected instance are checked; extra actual CDF parameters are allowed. Supply
model and every relevant size/m/nf/fingers/value parameter in expected.params.
An explicit empty params object asserts no parameter checks for that instance;
the report names such instances. This is intentionally weaker than a full
readback expected file and never certifies omitted parameters.

pins is REQUIRED; {} explicitly means no external pins. Missing/null pins,
empty input objects, zero instances, missing terms and unsupported structures
are input errors, never a PASS. Pin names/direction/numBits must match; optional
declared pin fields are net, sigType, isGlobal (alias global). Optional nets
objects declare net names and numBits/sigType/isGlobal/connections fields; when
present in expected, actual must supply the same net set and declared fields.
Geometry, positions, orientation and root-level descriptive metadata are not
electrical evidence and are ignored. Unexpected electrical declaration keys
inside pins/nets are rejected, not silently discarded.

Numeric equality is exact for complete decimal/scientific literals optionally
followed by ONE supported engineering prefix: T G M Meg k K m u \u00b5 \u03bc n p f a.
M is mega and m is milli. Decimal tuple arithmetic avoids float tolerance and
rounding. Expressions/other strings compare verbatim, including whitespace.
No algebraic rewriting, m/nf/fingers conversion, terminal swapping, bulk
omission, automatic net renaming, hierarchy flattening or graph isomorphism is
performed. A literal such as '1um' or '1kOhm' is opaque, not partially parsed.

An optional --net-map JSON object maps ACTUAL net names to EXPECTED names.
Mappings must be explicit, bijective over used names, and may not collapse an
unmapped actual net. Instance names, port names and hierarchy are never mapped.
This is a structural comparison, not independent proof that a screenshot was
read correctly, a CAD wire physically touches a pin, or the circuit meets specs.

stdout is always a JSON report. Exit codes: 0 PASS, 1 FAIL, 2 ERROR (input/IO).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass


class InputError(ValueError):
    """Missing, ambiguous or unsupported electrical evidence."""


PREFIX_EXPONENTS = {
    "": 0, "T": 12, "G": 9, "M": 6, "Meg": 6, "k": 3, "K": 3,
    "m": -3, "u": -6, "\u00b5": -6, "\u03bc": -6, "n": -9, "p": -12,
    "f": -15, "a": -18,
}
NUMBER_RE = re.compile(
    r"([+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?)"
    r"(Meg|[TGMkKmu\u00b5\u03bcnpfa]?)\Z"
)
MISSING = object()


def fail(path: str, message: str) -> None:
    raise InputError(f"{path}: {message}")


def object_pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result = {}
    for key, value in pairs:
        if key in result:
            raise InputError(f"duplicate JSON key {key!r}")
        result[key] = value
    return result


def read_json(path: str) -> tuple[Any, str]:
    try:
        raw = Path(path).read_bytes()
        data = json.loads(
            raw.decode("utf-8-sig"), object_pairs_hook=object_pairs,
            parse_float=Decimal,
            parse_constant=lambda value: fail(path, f"non-finite JSON number {value}"),
        )
    except (OSError, UnicodeError, ValueError) as exc:
        raise InputError(f"cannot read {path}: {exc}") from exc
    return data, hashlib.sha256(raw).hexdigest()


def require_object(value: Any, path: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        fail(path, "must be a JSON object")
    return value


def require_name(value: Any, path: str) -> str:
    if not isinstance(value, str) or not value.strip():
        fail(path, "must be a nonempty string")
    return value


def field(data: dict[str, Any], key: str, path: str, alias: str | None = None) -> Any:
    if key in data and alias is not None and alias in data:
        fail(path, f"ambiguous aliases {key!r} and {alias!r}")
    if key in data:
        return data[key]
    if alias is not None and alias in data:
        return data[alias]
    fail(path, f"missing required field {key!r}")


def positive_int(value: Any, path: str) -> int:
    # Metadata is an integer count, never a scaled expression or boolean.
    if isinstance(value, bool) or not isinstance(value, (int, Decimal, str)):
        fail(path, "must be a positive integer")
    if isinstance(value, str) and not re.fullmatch(r"\+?[0-9]+", value):
        fail(path, "must be a positive integer literal")
    try:
        parsed = Decimal(value)
        if not parsed.is_finite() or parsed != parsed.to_integral_value() or parsed <= 0:
            fail(path, "must be a positive integer")
        return int(parsed)
    except (InvalidOperation, OverflowError, ValueError) as exc:
        fail(path, f"invalid positive integer: {exc}")


def numeric_key(value: Any) -> tuple[Any, ...] | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, Decimal)):
        token, exponent = str(value), 0
    elif isinstance(value, str):
        match = NUMBER_RE.fullmatch(value.strip())
        if match is None:
            return None
        token, exponent = match.group(1), PREFIX_EXPONENTS[match.group(2)]
    else:
        return None
    try:
        number = Decimal(token)
    except InvalidOperation as exc:
        raise InputError(f"numeric literal exceeds supported decimal range: {value!r}") from exc
    if not number.is_finite():
        return None
    sign, digits_tuple, power = number.as_tuple()
    digits = list(digits_tuple)
    if not any(digits):
        return (0, (0,), 0)
    power += exponent
    while digits[-1] == 0:
        digits.pop()
        power += 1
    return (sign, tuple(digits), power)


def values_equal(expected: Any, actual: Any) -> bool:
    expected_number = numeric_key(expected)
    actual_number = numeric_key(actual)
    if expected_number is not None and actual_number is not None:
        return expected_number == actual_number
    # Avoid Python's True == 1; opaque expressions compare byte-for-byte text.
    return type(expected) is type(actual) and expected == actual


def scalar(value: Any, path: str) -> Any:
    if not isinstance(value, (str, int, Decimal, bool)):
        fail(path, "parameter must be a non-null scalar (string/number/boolean)")
    if isinstance(value, Decimal) and not value.is_finite():
        fail(path, "non-finite parameter")
    return value


def normalize_instance(raw: Any, path: str, key_name: str | None) -> dict[str, Any]:
    data = require_object(raw, path)
    allowed = {
        "name", "master", "lib", "library", "cell", "view", "numInst", "multiplicity",
        "params", "parameters", "terms", "terminals", "xy", "orient", "bBox",
    }
    unknown = set(data) - allowed
    if unknown:
        fail(path, f"unsupported instance fields {sorted(unknown)}; electrical parameters belong in params")
    name = require_name(data.get("name", key_name), path + ".name")
    if key_name is not None and name != key_name:
        fail(path, "instance dictionary key disagrees with name")
    if "master" in data:
        if any(key in data for key in ("lib", "library", "cell", "view")):
            fail(path, "master object conflicts with flat master fields")
        master = require_object(data["master"], path + ".master")
        unknown = set(master) - {"lib", "library", "cell", "view"}
        if unknown:
            fail(path + ".master", f"unsupported fields {sorted(unknown)}")
    else:
        master = data
    normalized_master = {
        "lib": require_name(field(master, "lib", path, "library"), path + ".lib"),
        "cell": require_name(field(master, "cell", path), path + ".cell"),
        "view": require_name(field(master, "view", path), path + ".view"),
    }
    params = require_object(field(data, "params", path, "parameters"), path + ".params")
    for key, value in params.items():
        require_name(key, path + ".params.key")
        scalar(value, path + ".params." + key)
    terms = require_object(field(data, "terms", path, "terminals"), path + ".terms")
    if not terms:
        fail(path + ".terms", "must declare at least one terminal")
    for term, net in terms.items():
        require_name(term, path + ".terms.key")
        require_name(net, path + ".terms." + term)
    return {
        "name": name, "master": normalized_master,
        "numInst": positive_int(field(data, "numInst", path, "multiplicity"), path + ".numInst"),
        "params": params, "terms": dict(terms),
    }


def normalize_declarations(raw: Any, path: str, is_pin: bool) -> dict[str, dict[str, Any]]:
    data = require_object(raw, path)
    result = {}
    allowed = {"numBits", "sigType", "isGlobal", "global"}
    allowed |= {"direction", "net"} if is_pin else {"connections"}
    for name, value in data.items():
        require_name(name, path + ".key")
        item_path = path + "." + name
        declaration = dict(require_object(value, item_path))
        unknown = set(declaration) - allowed
        if unknown:
            fail(item_path, f"unsupported declaration fields {sorted(unknown)}")
        if "global" in declaration:
            if "isGlobal" in declaration:
                fail(item_path, "ambiguous aliases global and isGlobal")
            declaration["isGlobal"] = declaration.pop("global")
        if is_pin:
            require_name(field(declaration, "direction", item_path), item_path + ".direction")
            declaration["numBits"] = positive_int(
                field(declaration, "numBits", item_path), item_path + ".numBits"
            )
        elif "numBits" in declaration:
            declaration["numBits"] = positive_int(declaration["numBits"], item_path + ".numBits")
        for key in ("sigType", "net"):
            if key in declaration:
                require_name(declaration[key], item_path + "." + key)
        if "isGlobal" in declaration and not isinstance(declaration["isGlobal"], bool):
            fail(item_path + ".isGlobal", "must be a JSON boolean")
        if "connections" in declaration:
            connections = declaration["connections"]
            if not isinstance(connections, list):
                fail(item_path + ".connections", "must be a string list")
            for connection in connections:
                require_name(connection, item_path + ".connections")
            if len(set(connections)) != len(connections):
                fail(item_path + ".connections", "contains duplicate endpoints")
            declaration["connections"] = sorted(connections)
        result[name] = declaration
    return result


def normalize(data: Any, side: str) -> dict[str, Any]:
    data = require_object(data, side)
    instances = field(data, "instances", side)
    result = {}
    if isinstance(instances, list):
        iterator = [(None, item) for item in instances]
    elif isinstance(instances, dict):
        iterator = list(instances.items())
    else:
        fail(side + ".instances", "must be a list or a name-keyed object")
    if not iterator:
        fail(side + ".instances", "must contain at least one instance")
    for index, (key_name, raw) in enumerate(iterator):
        if key_name is not None:
            require_name(key_name, side + ".instances.key")
        item = normalize_instance(raw, f"{side}.instances[{index}]", key_name)
        if item["name"] in result:
            fail(side + ".instances", f"duplicate instance name {item['name']!r}")
        result[item["name"]] = item
    normalized = {
        "instances": result,
        "pins": normalize_declarations(field(data, "pins", side), side + ".pins", True),
    }
    if "nets" in data:
        normalized["nets"] = normalize_declarations(data["nets"], side + ".nets", False)
    return normalized


def used_nets(circuit: dict[str, Any]) -> set[str]:
    names = {net for item in circuit["instances"].values() for net in item["terms"].values()}
    names.update(circuit.get("nets", {}))
    names.update(pin["net"] for pin in circuit["pins"].values() if "net" in pin)
    return names


def rename_nets(actual: dict[str, Any], expected: dict[str, Any], raw_map: Any) -> dict[str, str]:
    mapping = require_object(raw_map, "net-map")
    for source, target in mapping.items():
        require_name(source, "net-map source")
        require_name(target, "net-map." + source)
    if len(set(mapping.values())) != len(mapping):
        fail("net-map", "many-to-one net mappings are forbidden")
    actual_names, expected_names = used_nets(actual), used_nets(expected)
    for source, target in mapping.items():
        if source not in actual_names:
            fail("net-map", f"source net {source!r} is absent from actual evidence")
        if target not in expected_names:
            fail("net-map", f"target net {target!r} is absent from expected evidence")
    effective = {name: mapping.get(name, name) for name in actual_names}
    if len(set(effective.values())) != len(effective):
        fail("net-map", "mapping collides with another mapped or unmapped actual net")
    for item in actual["instances"].values():
        item["terms"] = {term: effective[net] for term, net in item["terms"].items()}
    for pin in actual["pins"].values():
        if "net" in pin:
            pin["net"] = effective[pin["net"]]
    if "nets" in actual:
        actual["nets"] = {effective[name]: declaration for name, declaration in actual["nets"].items()}
    return mapping


def compare(expected: dict[str, Any], actual: dict[str, Any]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    differences = []
    parameter_checks = 0
    terminal_checks = 0

    def difference(kind: str, path: str, wanted: Any = MISSING, got: Any = MISSING) -> None:
        item = {"kind": kind, "path": path}
        if wanted is not MISSING:
            item["expected"] = wanted
        if got is not MISSING:
            item["actual"] = got
        differences.append(item)

    def compare_sets(wanted: dict[str, Any], got: dict[str, Any], path: str) -> list[str]:
        for name in sorted(set(wanted) - set(got)):
            difference("missing", path + "." + name, wanted[name])
        for name in sorted(set(got) - set(wanted)):
            difference("unexpected", path + "." + name, got=got[name])
        return sorted(set(wanted) & set(got))

    for name in compare_sets(expected["instances"], actual["instances"], "instances"):
        wanted, got = expected["instances"][name], actual["instances"][name]
        path = "instances." + name
        for key in ("lib", "cell", "view"):
            if wanted["master"][key] != got["master"][key]:
                difference("master", path + ".master." + key, wanted["master"][key], got["master"][key])
        if wanted["numInst"] != got["numInst"]:
            difference("multiplicity", path + ".numInst", wanted["numInst"], got["numInst"])
        for terminal in compare_sets(wanted["terms"], got["terms"], path + ".terms"):
            terminal_checks += 1
            if wanted["terms"][terminal] != got["terms"][terminal]:
                difference("net", path + ".terms." + terminal, wanted["terms"][terminal], got["terms"][terminal])
        for param, value in sorted(wanted["params"].items()):
            parameter_checks += 1
            param_path = path + ".params." + param
            if param not in got["params"]:
                difference("missing_parameter", param_path, value)
            elif not (
                (type(value) is type(got["params"][param]) and value == got["params"][param])
                if param.lower() in {"model", "modelname"}
                else values_equal(value, got["params"][param])
            ):
                difference("parameter", param_path, value, got["params"][param])

    for kind in ("pins", "nets"):
        if kind not in expected:
            continue
        if kind not in actual:
            # A missing evidence category is an input error, not inferred empty.
            fail("actual." + kind, "missing category declared by expected")
        for name in compare_sets(expected[kind], actual[kind], kind):
            wanted, got = expected[kind][name], actual[kind][name]
            for key, value in sorted(wanted.items()):
                path = f"{kind}.{name}.{key}"
                if key not in got:
                    fail("actual." + path, "missing field declared by expected")
                # Names, directions and net declarations are exact, not SI values.
                if type(value) is not type(got[key]) or value != got[key]:
                    difference("declaration", path, value, got[key])

    checked = {
        "expected_instances": len(expected["instances"]),
        "actual_instances": len(actual["instances"]),
        "matched_terminal_pairs": terminal_checks,
        "declared_parameters": parameter_checks,
        "expected_pins": len(expected["pins"]),
        "actual_pins": len(actual["pins"]),
        "pins_without_net_assertions": sorted(n for n, p in expected["pins"].items() if "net" not in p),
        "expected_nets": len(expected["nets"]) if "nets" in expected else None,
        "instances_without_parameter_assertions": sorted(
            name for name, item in expected["instances"].items() if not item["params"]
        ),
    }
    return differences, checked


class JsonArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        raise InputError("arguments: " + message)


def report_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2, default=lambda item: str(item)) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = JsonArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("expected", help="declared expected circuit JSON")
    parser.add_argument("actual", help="actual CAD readback JSON")
    parser.add_argument("--net-map", help="explicit actual-to-expected net-name JSON object")
    parser.add_argument("--require-pin-nets", action="store_true", help="Require a net for every declared pin on both sides")
    parser.add_argument("--report", help="also save the JSON report at this path")
    args = None
    report_writable = False
    report: dict[str, Any] = {"schema": "analog-schematic-connectivity-report/v1"}
    exit_code = 2
    try:
        args = parser.parse_args(argv)
        if args.report:
            inputs = [args.expected, args.actual] + ([args.net_map] if args.net_map else [])
            if any(Path(args.report).resolve() == Path(path).resolve() for path in inputs):
                fail("--report", "must not overwrite an input evidence file")
            report_writable = True
        expected_raw, expected_hash = read_json(args.expected)
        actual_raw, actual_hash = read_json(args.actual)
        report["inputs"] = {
            "expected": {"path": Path(args.expected).name, "sha256": expected_hash},
            "actual": {"path": Path(args.actual).name, "sha256": actual_hash},
        }
        expected = normalize(expected_raw, "expected")
        actual = normalize(actual_raw, "actual")
        if args.require_pin_nets:
            for side, manifest in (("expected", expected), ("actual", actual)):
                for pin, fields in manifest["pins"].items():
                    if "net" not in fields:
                        fail(f"{side}.pins.{pin}", "missing required pin net")
        net_map = {}
        if args.net_map:
            raw_map, map_hash = read_json(args.net_map)
            net_map = rename_nets(actual, expected, raw_map)
            report["inputs"]["net_map"] = {
                "path": Path(args.net_map).name, "sha256": map_hash,
            }
        differences, checked = compare(expected, actual)
        report.update({
            "status": "FAIL" if differences else "PASS",
            "differences": differences, "difference_count": len(differences),
            "checked": checked, "explicit_net_map": net_map,
            "limits": [
                "Only expected-declared parameter fields are asserted; extra actual CDF parameters are allowed.",
                "Geometry and root-level descriptive metadata are outside this electrical comparison.",
                "No graph isomorphism, inferred defaults, hierarchy renaming or model equivalence.",
                "A shared wrong source/reference can pass; screenshot interpretation needs an independent check.",
            ],
        })
        exit_code = 1 if differences else 0
    except (InputError, OSError, ValueError) as exc:
        report.update({"status": "ERROR", "errors": [str(exc)]})
    report["exit_code"] = exit_code
    if args is not None and args.report and report_writable:
        try:
            report_path = Path(args.report)
            report_path.parent.mkdir(parents=True, exist_ok=True)
            report_path.write_text(report_json(report), encoding="utf-8")
        except OSError as exc:
            report.update({"status": "ERROR", "exit_code": 2})
            report.setdefault("errors", []).append(f"cannot write report {args.report}: {exc}")
            exit_code = 2
    sys.stdout.write(report_json(report))
    return exit_code


if __name__ == "__main__":
    if hasattr(sys.stdout,"reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
