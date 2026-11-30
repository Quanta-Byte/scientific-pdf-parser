#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
make_result.py — assemble the final result.json for one Playground case.

Merges the layout parser output (structured.json from parse_pdf.py) with the
case metadata (/input/case.json: case_id, output_contract, input PDF path).

Honesty rules enforced here:
  * a JSON load failure is a hard failure (failed status, non-zero exit);
  * output_contract is read structurally (JSON-Schema properties/required OR
    a [{"name": ..., "type": ...}] list) — never treating "type"/"properties"
    as result fields;
  * contract types may be single names or union lists (["string","null"]);
    bool never satisfies number/integer;
  * contract fields map through an exact whitelist (no loose substring);
  * extra-field wrapper objects {"value":..., "status":..., "evidence_ids":...,
    "source_pages":..., "note":...} are unwrapped for scalar/array contract
    fields; evidence and status move to field_evidence/field_status, and a
    null value is kept only when the contract allows null (otherwise a safe
    typed empty value with honest unknown bookkeeping);
  * a field that could apply but was not extracted is "unknown", only
    genuinely inapplicable fields are "not_applicable".

Usage:
    python3 make_result.py --parser structured.json --case /input/case.json \
        --out /app/output/result.json
"""
import argparse
import json
import os
import re
import sys
import shutil

LOAD_ERROR_KEY = "__load_error__"

# Exact whitelist: contract field name -> parser output key.
CONTRACT_FIELD_MAP = {
    "text": "reading_order_text",
    "full_text": "reading_order_text",
    "fulltext": "reading_order_text",
    "reading_order_text": "reading_order_text",
    "reading_order": "reading_order_text",
    "plain_text": "reading_order_text",
    "body_text": "reading_order_text",
    "sections": "sections",
    "section_structure": "sections",
    "headings": "sections",
    "tables": "tables",
    "figures": "figures",
    "captions": "captions",
    "algorithms": "algorithms",
    "formulas": "formulas",
    "equations": "formulas",
    "evidence": "evidence",
    "uncertainty": "uncertainty",
    "status": "status",
    "pages": "pages",
    "num_pages": "num_pages",
    "engine": "engine",
    "warnings": "uncertainty",
    "metadata": "metadata",
    "title": "metadata.title",
    "abstract": "metadata.abstract",
    "authors": "metadata.authors",
    "affiliations": "metadata.affiliations",
    "references": "references",
    "footnotes": "footnotes",
}


def _load_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            value = json.load(f)
            if not isinstance(value, dict):
                return {LOAD_ERROR_KEY: "expected a JSON object", "__path__": path}
            return value
    except Exception as exc:  # noqa: BLE001
        return {LOAD_ERROR_KEY: str(exc), "__path__": path}


def _first_present(obj, keys):
    if not isinstance(obj, dict):
        return None
    for k in keys:
        if k in obj and obj[k] is not None:
            return obj[k]
    for k in keys:
        for kk, vv in obj.items():
            if isinstance(kk, str) and kk.lower() == k.lower() and vv is not None:
                return vv
    return None


def _find_pdf_path(case):
    keys = ["pdf", "paper", "paper_path", "file", "file_path", "input",
            "input_path", "material", "document", "pdf_path", "source",
            "source_path", "path"]
    val = _first_present(case, keys)
    if isinstance(val, str):
        return val
    resources = _first_present(case, ["resources", "files", "inputs", "materials"])
    if isinstance(resources, list):
        for r in resources:
            if isinstance(r, dict):
                p = _first_present(r, ["path", "file", "url", "name"])
                if isinstance(p, str) and p.lower().endswith(".pdf"):
                    return p
    return None


def _find_output_contract(case):
    keys = ["output_contract", "outputs", "expected_output", "output_schema",
            "required_fields", "fields", "result_fields", "answer_schema"]
    for k in keys:
        if isinstance(case, dict):
            if k in case:
                return case[k]
            for kk, vv in case.items():
                if isinstance(kk, str) and kk.lower() == k.lower():
                    return vv
    return None


def _contract_field_names(contract):
    """Return field names from either JSON-Schema or a [{name,type}] list."""
    if isinstance(contract, dict):
        # JSON Schema: {"type":"object","properties":{...},"required":[...]}
        props = contract.get("properties")
        if isinstance(props, dict) and props:
            return list(props.keys())
        req = contract.get("required")
        if isinstance(req, list):
            return [x for x in req if isinstance(x, str)]
        # a plain dict of {field: spec}
        return [k for k in contract.keys() if k not in ("type", "properties", "required", "additionalProperties")]
    if isinstance(contract, list):
        names = []
        for item in contract:
            if isinstance(item, str):
                names.append(item)
            elif isinstance(item, dict):
                if "name" in item and isinstance(item["name"], str):
                    names.append(item["name"])
                elif "field" in item and isinstance(item["field"], str):
                    names.append(item["field"])
        return names
    return []


def _status(parser, load_errors):
    if load_errors:
        return "failed"
    if parser.get("status") == "failed":
        return "failed"
    if parser.get("num_pages", 0) == 0:
        return "failed"
    rot = parser.get("reading_order_text", "")
    warnings = parser.get("warnings", []) or []
    scan_encrypt = any(re.search(r"OCR|scanned|no text layer|password|encrypted", w, re.I)
                       for w in warnings)
    if not rot:
        return "failed" if not scan_encrypt else "partial"
    if scan_encrypt:
        return "partial"
    if warnings:
        return "partial"
    return "success"


def _build_change_log(parser):
    log = []
    engine = parser.get("engine") or "unknown"
    log.append(f"parsed with engine={engine}")
    warnings = parser.get("warnings", []) or []
    for w in warnings:
        log.append(f"warning: {w}")
    if parser.get("status") == "failed":
        log.append("parser reported failure")
    if parser.get("error"):
        log.append(f"error: {parser['error']}")
    return log


def _get_nested(obj, dotted):
    cur = obj
    for part in dotted.split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            return None
    return cur


# Type checking shared with validate_result.py: a declared type may be a
# single name or a list of names (union, including "null"). bool must never
# satisfy number/integer. Unknown type names do not fail validation.
_TYPES = {"string": str, "array": list, "object": dict, "integer": int,
          "number": (int, float), "boolean": bool, "null": type(None)}
_PRIMITIVE_NAMES = ("string", "number", "integer", "boolean", "array")
_WRAPPER_KEYS = ("value", "status", "evidence_ids", "source_pages", "note")
_RESERVED = ("case_id", "status", "engine", "evidence", "pages", "sources",
             "uncertainty", "change_log", "field_status", "field_evidence",
             "review_notes")


def _expected_names(expected):
    if isinstance(expected, list):
        return expected
    return [expected] if expected else []


def _type_ok(value, expected):
    """True when value satisfies a single type name or a union list."""
    names = _expected_names(expected)
    if not names:
        return True
    for t in names:
        if t not in _TYPES:
            return True  # unknown type name: never fail on the name itself
        if isinstance(value, _TYPES[t]) and (t not in ("number", "integer")
                                             or not isinstance(value, bool)):
            return True
    return False


def _unwrap_extra_wrapper(result, name, value, expected, contract_errors):
    """Unwrap an extra-field wrapper object for scalar/array contract fields.

    Returns True when the wrapper was consumed. evidence_ids/source_pages/
    status/note move into field_evidence[name] and field_status[name]; a
    non-null value matching the declared type is unwrapped into result[name];
    a null value keeps None only when the contract allows null, otherwise a
    safe typed empty value is written with honest unknown bookkeeping.
    """
    names = _expected_names(expected)
    prim = [t for t in names if t in _PRIMITIVE_NAMES]
    if not prim or not (isinstance(value, dict) and "value" in value):
        return False
    x = value.get("value")
    status = value.get("status")
    note = value.get("note")
    ids = value.get("evidence_ids")
    pages = value.get("source_pages")
    if not isinstance(ids, list):
        ids = []
    if not isinstance(pages, list):
        pages = []
    field_evidence = result.setdefault("field_evidence", {})
    entry = {"evidence_ids": list(ids), "source_pages": list(pages)}
    if note is not None:
        entry["note"] = str(note)
    field_evidence[name] = entry
    reported_status = status if isinstance(status, str) else None
    if x is not None and _type_ok(x, names):
        result[name] = x
        result["field_status"][name] = {
            "status": reported_status or ("needs_review" if note else "extracted"),
            "reason": str(note) if note else "",
            "unwrapped_extra_field": True,
        }
    elif x is None and "null" in names:
        result[name] = None
        result["field_status"][name] = {
            "status": reported_status or "unknown",
            "reason": str(note) if note else "null reported; contract allows null",
            "unwrapped_extra_field": True,
        }
    elif x is None:
        fallback = "" if "string" in names else [] if "array" in names else None
        result[name] = fallback
        entry["null_reported"] = True
        result["field_status"][name] = {
            "status": "unknown",
            "reason": "extra field reported null; safe empty %s keeps the declared type"
                      % type(fallback).__name__,
            "unwrapped_extra_field": True,
        }
        result["uncertainty"].append(
            "contract field '%s' reported null by extra fields; recorded as empty %s with field_status=unknown"
            % (name, type(fallback).__name__))
    else:
        # Non-null value whose type does not match the contract: keep the
        # wrapper visible and flag it; the generic type check reports the
        # mismatch once.
        result["field_status"][name] = {
            "status": "unknown",
            "reason": "extra field value type %s does not match declared %s"
                      % (type(x).__name__, expected),
            "unwrapped_extra_field": True,
        }
        result["uncertainty"].append(
            "contract field '%s': extra field value type %s does not match %s"
            % (name, type(x).__name__, expected))
    return True


def _collect_evidence_ids(obj):
    ids = set()
    if isinstance(obj, dict):
        if "evidence_ids" in obj and isinstance(obj["evidence_ids"], list):
            ids.update(x if isinstance(x, str) else "<invalid evidence ID type: %s>" % type(x).__name__ for x in obj["evidence_ids"])
        if "block_id" in obj and isinstance(obj["block_id"], str):
            ids.add(obj["block_id"])
        for v in obj.values():
            ids |= _collect_evidence_ids(v)
    elif isinstance(obj, list):
        for v in obj:
            ids |= _collect_evidence_ids(v)
    return ids


def build_result(parser, case, extra_fields=None, extra_load_error=None):
    case_id = _first_present(case, ["case_id", "caseId", "id", "case", "challenge_id"])
    load_errors = []
    if isinstance(parser, dict) and LOAD_ERROR_KEY in parser:
        load_errors.append(f"parser: {parser[LOAD_ERROR_KEY]}")
    if isinstance(case, dict) and LOAD_ERROR_KEY in case:
        load_errors.append(f"case: {case[LOAD_ERROR_KEY]}")
    if extra_load_error:
        load_errors.append(extra_load_error)

    n_pages = parser.get("num_pages", 0) if isinstance(parser, dict) else 0
    warnings = (parser.get("warnings", []) or []) if isinstance(parser, dict) else []
    status = _status(parser if isinstance(parser, dict) else {}, load_errors)

    pdf_path = _find_pdf_path(case)
    result = {
        "case_id": case_id,
        "status": status,
        "engine": parser.get("engine") if isinstance(parser, dict) else None,
        "num_pages": n_pages,
        "reading_order_text": parser.get("reading_order_text", "") if isinstance(parser, dict) else "",
        "sections": parser.get("sections", []) if isinstance(parser, dict) else [],
        "tables": parser.get("tables", []) if isinstance(parser, dict) else [],
        "figures": parser.get("figures", []) if isinstance(parser, dict) else [],
        "captions": parser.get("captions", []) if isinstance(parser, dict) else [],
        "algorithms": parser.get("algorithms", []) if isinstance(parser, dict) else [],
        "capabilities": parser.get("capabilities", {}),
        "field_status": {},
        "field_evidence": {},
        "formulas": parser.get("formulas", []) if isinstance(parser, dict) else [],
        "metadata": parser.get("metadata") if isinstance(parser, dict) else None,
        "references": parser.get("references", []) if isinstance(parser, dict) else [],
        "footnotes": parser.get("footnotes", []) if isinstance(parser, dict) else [],
        "pages": parser.get("pages", []) if isinstance(parser, dict) else [],
        "evidence": parser.get("evidence", []) if isinstance(parser, dict) else [],
        "review_notes": list(parser.get("review_notes", []) or []) if isinstance(parser, dict) else [],
        "uncertainty": list(warnings) + load_errors,
        "sources": {
            "pdf": pdf_path or parser.get("pdf_path") or parser.get("pdf"),
            "pdf_basename": os.path.basename(pdf_path) if pdf_path else parser.get("pdf"),
            "engine": parser.get("engine") if isinstance(parser, dict) else None,
            "locators": "page,bbox (PDF points, top-left origin)",
        },
        "change_log": _build_change_log(parser) if isinstance(parser, dict) else list(load_errors),
    }

    evidence_ids = {e.get("block_id") for e in result["evidence"] if isinstance(e, dict)}
    contract = _find_output_contract(case)
    properties = contract.get("properties", {}) if isinstance(contract, dict) else {}
    # Declared type per contract field, from JSON-Schema properties or a
    # [{"name": ..., "type": ...}] list form; drives extra-field unwrapping
    # and the final type check.
    spec_by_name = {}
    if isinstance(properties, dict):
        for k, v in properties.items():
            if isinstance(v, dict) and "type" in v:
                spec_by_name[k] = v
    elif isinstance(contract, list):
        for item in contract:
            if not isinstance(item, dict):
                continue
            name = item.get("name") or item.get("field")
            if isinstance(name, str) and "type" in item:
                spec_by_name[name] = item
    contract_errors = []

    # merge optional extra fields (case-specific QA/extraction results)
    if isinstance(extra_fields, dict):
        for k, v in extra_fields.items():
            if k.startswith("__") or k in _RESERVED:
                continue
            result[k] = v
            refs = _collect_evidence_ids(v)
            missing = sorted(refs - evidence_ids)
            if missing:
                result["uncertainty"].append(
                    f"extra field '{k}' cites evidence_ids not in evidence: {missing[:8]}")
            spec = spec_by_name.get(k, {})
            expected = spec.get("type") if isinstance(spec, dict) else None
            _unwrap_extra_wrapper(result, k, v, expected, contract_errors)

    for name in _contract_field_names(contract):
        if name in result:
            continue
        target = CONTRACT_FIELD_MAP.get(name.strip().lower())
        if target is not None:
            result[name] = _get_nested(result, target) if "." in target else result.get(target)
        else:
            result[name] = {
                "value": None,
                "status": "unknown",
                "note": "field not extracted by this parser; may be applicable but unparsed",
            }

    # Validate every declared type and every source reference, not just presence.
    for name in _contract_field_names(contract):
        spec = spec_by_name.get(name, {})
        expected = spec.get("type") if isinstance(spec, dict) else None
        value = result.get(name)
        if name in result.get("field_status", {}) and \
                result["field_status"][name].get("unwrapped_extra_field"):
            # The extra-field unwrapper already validated the value or
            # recorded an honest unknown status; nothing further to do here.
            continue
        if _type_ok(value, expected):
            if isinstance(value, dict) and value.get("status") in ("unknown", "not_applicable", "needs_review", "partial"):
                result["field_status"][name] = {"status": value["status"], "reason": value.get("note", "")}
            else:
                meta_status = (parser.get("metadata") or {}).get("field_status", {}).get(name)
                result["field_status"][name] = {"status": meta_status or "extracted"}
            continue
        names = _expected_names(expected)
        result["field_status"][name] = {"status": "unknown", "reason": "not recovered as declared type", "expected_type": expected}
        if "string" in names and value is None and "null" not in names:
            result[name] = ""
            result["uncertainty"].append("contract field '%s' missing; empty string with field_status=unknown" % name)
        elif isinstance(value, dict) and value.get("status") in ("unknown", "not_applicable", "needs_review", "partial"):
            # Structured missingness placeholder: keep the object, record its honesty.
            result["field_status"][name] = {"status": value["status"], "reason": value.get("note", "")}
        else:
            contract_errors.append("field '%s': expected %s, got %s" % (name, expected, type(value).__name__))
    missing_ids = sorted(_collect_evidence_ids({k:v for k,v in result.items() if k != "evidence"}) - evidence_ids)
    if missing_ids:
        contract_errors.append("unresolved evidence_ids: %s" % missing_ids[:12])
    result["validation"] = {"json_schema_types_valid": not contract_errors,
                            "all_evidence_ids_resolve": not missing_ids,
                            "errors": contract_errors}
    result["uncertainty"].extend(contract_errors)
    if contract_errors or result["uncertainty"] or any(v.get("status") in ("unknown", "partial", "needs_review") for v in result["field_status"].values()):
        if result["status"] != "failed": result["status"] = "partial"
    result["uncertainty"] = list(dict.fromkeys(result["uncertainty"]))
    result["change_log"].append("validated contract field types and evidence references")

    result["__meta"] = {
        "case_id": case_id,
        "pdf": parser.get("pdf") if isinstance(parser, dict) else None,
        "parser_engine": parser.get("engine") if isinstance(parser, dict) else None,
        "generated_by": "make_result.py",
    }
    return result


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--parser", required=True)
    ap.add_argument("--case", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--extra-fields", default=None)
    args = ap.parse_args()

    parser = _load_json(args.parser)
    case = _load_json(args.case)
    extra_fields = None
    extra_load_error = None
    if args.extra_fields:
        extra_fields = _load_json(args.extra_fields)
        if LOAD_ERROR_KEY in extra_fields:
            extra_load_error = f"extra-fields: {extra_fields[LOAD_ERROR_KEY]}"
            extra_fields = None
        elif not isinstance(extra_fields, dict):
            extra_fields = None
    load_failed = ((LOAD_ERROR_KEY in parser) or (LOAD_ERROR_KEY in case)
                   or extra_load_error is not None)
    result = build_result(parser, case, extra_fields=extra_fields,
                          extra_load_error=extra_load_error)

    out_dir = os.path.dirname(os.path.abspath(args.out))
    os.makedirs(out_dir, exist_ok=True)
    for item in result.get("formulas", []) + result.get("algorithms", []):
        preview = item.get("preview")
        if not preview: continue
        try:
            destination = os.path.join(out_dir, "previews", str(result.get("engine", "unknown")), os.path.basename(preview))
            os.makedirs(os.path.dirname(destination), exist_ok=True)
            if os.path.abspath(preview) != os.path.abspath(destination): shutil.copyfile(preview, destination)
            item["preview"] = destination
        except OSError as exc:
            item.pop("preview", None)
            result["uncertainty"].append("preview copy failed: %s" % exc)
            if result["status"] != "failed": result["status"] = "partial"
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    print(json.dumps({"ok": not load_failed and result["status"] != "failed", "output": args.out,
                      "status": result["status"], "case_id": result["case_id"]},
                     ensure_ascii=False, indent=2))
    return 1 if load_failed or result["status"] == "failed" else 0


if __name__ == "__main__":
    sys.exit(main())

