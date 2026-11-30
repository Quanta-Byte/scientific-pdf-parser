#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""query_doc.py — fast command-line lookup into structured.json / result.json.

Reads the compact parser output (sections, tables, formulas, evidence) so an
agent can answer targeted questions without hand-writing JSON filter scripts
inside a 64-request budget.

Usage:
    python3 query_doc.py STRUCTURED.json --summary
    python3 query_doc.py STRUCTURED.json --section "experiments"
    python3 query_doc.py STRUCTURED.json --table all
    python3 query_doc.py STRUCTURED.json --table II
    python3 query_doc.py STRUCTURED.json --search "attention" --context 2
    python3 query_doc.py STRUCTURED.json --page 3
    python3 query_doc.py STRUCTURED.json --block p3-b12
"""
import argparse
import json
import re
import sys


def load(path):
    with open(path, encoding="utf-8-sig") as f:
        return json.load(f)


def _fmt_evidence(doc, e):
    return "[%s p%d %s] %s" % (e.get("block_id"), e.get("page"),
                               ",".join(str(round(v, 1)) for v in e.get("bbox", [])),
                               e.get("text", "")[:300])


def sections_tree(doc, pattern=None):
    rx = re.compile(pattern, re.I) if pattern else None
    out = []
    def walk(ss, depth):
        for s in ss:
            label = "%s %s" % (s.get("number") or "", s.get("title") or "")
            hit = (rx is None or rx.search(label))
            if hit:
                out.append(("%s%s [p%s %s]" % ("  " * depth, label.strip(),
                                               s.get("page"), s.get("block_id"))))
            walk(s.get("children", []), depth + 1)
    walk(doc.get("sections", []), 0)
    return out


def _section_label(s):
    return ("%s %s" % (s.get("number") or "", s.get("title") or "")).strip()


def body_of_section(doc, name):
    rx = re.compile(name, re.I)
    matched = []
    def find(ss):
        for s in ss:
            if rx.search(_section_label(s)):
                matched.append(s)
            find(s.get("children", []))
    find(doc.get("sections", []))
    if not matched:
        return []
    # The matched node owns its body text plus the bodies of all descendant
    # subsections; collect every section label of that subtree and return all
    # matching evidence lines (deduplicated by block_id).
    labels = set()
    def collect(s):
        labels.add(_section_label(s))
        for c in s.get("children", []):
            collect(c)
    for s in matched:
        collect(s)
    seen = set()
    out = []
    for e in doc.get("evidence", []):
        if (e.get("section") or "") in labels and e.get("block_id") not in seen:
            seen.add(e.get("block_id"))
            out.append(_fmt_evidence(doc, e))
    return out


def find_tables(doc, spec):
    out = []
    for t in doc.get("tables", []):
        label = "%s %s" % (t.get("number") or "", t.get("caption") or "")
        if spec and spec.lower() != "all" and not re.search(re.escape(spec), label, re.I):
            continue
        pages = t.get("pages", [t.get("page")])
        out.append(t)
        print("### Table %s [page %s]%s" % (t.get("number") or t.get("table_id"),
                                            ",".join(str(p) for p in pages if p),
                                            " (continued)" if t.get("continued") else ""))
        if t.get("caption"):
            print("> %s" % t["caption"])
        print(t.get("markdown", ""))
        print("evidence_ids: %s" % ", ".join(t.get("evidence_ids", [])[:25]))
        print()
    return out


def search_lines(doc, pattern, context):
    try:
        rx = re.compile(pattern, re.I)
    except re.error as exc:
        print("invalid regex: %s" % exc)
        sys.exit(2)
    ev = doc.get("evidence", [])
    hits = [i for i, e in enumerate(ev) if rx.search(e.get("text", ""))]
    for i in hits:
        for j in range(max(0, i - context), min(len(ev), i + context + 1)):
            prefix = ">>" if j == i else "  "
            print("%s %s" % (prefix, _fmt_evidence(doc, ev[j])))
        print()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("doc")
    ap.add_argument("--summary", action="store_true")
    ap.add_argument("--section", default=None, metavar="KEYWORD")
    ap.add_argument("--table", default=None, metavar="NUMBER|all")
    ap.add_argument("--search", default=None, metavar="PATTERN")
    ap.add_argument("--context", type=int, default=2)
    ap.add_argument("--page", type=int, default=None)
    ap.add_argument("--block", default=None, metavar="BLOCK_ID")
    args = ap.parse_args()
    doc = load(args.doc)
    if args.summary:
        meta = doc.get("metadata") or {}
        print("pdf: %s | engine: %s | pages: %s | status: %s" % (
            doc.get("pdf"), doc.get("engine"), doc.get("num_pages"),
            doc.get("status")))
        print("title: %s" % (meta.get("title") or "(unknown)"))
        print("authors: %s" % (meta.get("authors") or "(unknown)"))
        print("capabilities: %s" % json.dumps(doc.get("capabilities") or {},
                                              ensure_ascii=False))
        print()
        print("## Sections (%d)" % len(doc.get("sections", [])))
        for line in sections_tree(doc):
            print(line)
        print()
        print("## Index")
        print("tables: %d, figures: %d, formulas: %d, algorithms: %d, "
              "footnotes: %d, references: %d" % (
                  len(doc.get("tables", [])), len(doc.get("figures", [])),
                  len(doc.get("formulas", [])), len(doc.get("algorithms", [])),
                  len(doc.get("footnotes", [])), len(doc.get("references", []))))
        for t in doc.get("tables", []):
            print("- Table %s p%s" % (t.get("number") or t.get("table_id"),
                                      ",".join(str(p) for p in t.get("pages", [t.get("page")]) if p)))
        for f in doc.get("formulas", []):
            print("- formula %s number=%s p%s" % (f.get("formula_id"),
                                                  f.get("number"), f.get("page")))
        for f in doc.get("figures", []):
            print("- %s p%s" % (f.get("figure_id"), f.get("page")))
        return 0
    if args.section is not None:
        lines = body_of_section(doc, args.section)
        if not lines:
            print("no section matches '%s'" % args.section)
        for line in lines:
            print(line)
        return 0
    if args.table is not None:
        found = find_tables(doc, args.table)
        if not found:
            print("no table matches '%s'" % args.table)
        return 0
    if args.search is not None:
        search_lines(doc, args.search, max(0, args.context))
        return 0
    if args.page is not None:
        lines = [e for e in doc.get("evidence", []) if e.get("page") == args.page]
        if not lines:
            print("page %d has no evidence lines" % args.page)
        for e in lines:
            print(_fmt_evidence(doc, e))
        return 0
    if args.block is not None:
        found = [e for e in doc.get("evidence", [])
                 if e.get("block_id") == args.block]
        if not found:
            print("block %s not found in evidence" % args.block)
            sys.exit(3)
        for e in found:
            print(_fmt_evidence(doc, e))
        return 0
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
