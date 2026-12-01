"""Part 6 — GraphRAG: answer by walking the knowledge graph, not by ranking chunks.

    seeds     entities/symbols named in the question  +  pages BM25 likes best
    expand    breadth-first walk up to `hops`, skipping structural edges and hub nodes
    textualize  typed facts  "head -[REL]-> tail  (source; evidence)"  + best chunk per reached page

Global/community summaries (Edge et al., 2024) are a stretch goal; this is the *local* variant.

    python -m kb.graph_rag "Can I use the 3D view together with map mode?"
    python -m kb.graph_rag --related "map mode"
"""
from __future__ import annotations

import argparse
import re
from collections import deque
from functools import lru_cache

from . import llm
from .flat_rag import generate
from .graph_build import canon, load
from .retriever import get_retriever, tokenize

SKIP_RELATIONS = {"IN_SECTION", "NEXT", "MEMBER_OF"}   # structural: they connect everything to everything
HUB_DEGREE = 40                                        # do not expand *through* nodes busier than this
MAX_FACTS = 40
MAX_PAGES = 6
FACT_RELATIONS = {"RELATED", "LINKS_TO", "MENTIONS"}   # non-llm edges worth showing as facts


@lru_cache(maxsize=1)
def graph():
    return load()


def _label(g, n: str) -> str:
    return g.nodes[n].get("label", n)


# --------------------------------------------------------------------------- seeds
def seeds(question: str, g=None, k_pages: int = 3) -> list[str]:
    """Return seed node ids for the question, most specific first, no duplicates:
      1. every Symbol / Entity node whose canonical label occurs in the question
         (match whole words; for single-word labels require length >= 4 to avoid noise),
      2. the pages of the top-`k_pages` BM25 chunks for the question ("page:<slug>").
    """
    g = g or graph()
    by_label: dict[str, list[str]] = {}
    for n, d in g.nodes(data=True):
        if n.startswith("sym:") or n.startswith("ent:"):
            key = canon(d.get("label", ""))
            if key and (" " in key or "." in key or len(key) >= 4):   # short single words are noise
                by_label.setdefault(key, []).append(n)
    text = " " + canon(question.replace("()", "")) + " "
    out: list[str] = []
    for key in sorted(by_label, key=len, reverse=True):              # longest label first
        m = re.search(rf"(?<![\w.]){re.escape(key)}(?![\w])", text)
        if not m:
            continue
        out.extend(by_label[key])
        # blank the matched span so "map" cannot match again inside an already-matched "map mode"
        text = text[:m.start()] + " " * (m.end() - m.start()) + text[m.end():]
    for hit in get_retriever().search(question, k_pages * 3):
        node = f"page:{hit['slug']}"
        if node in g and node not in out:
            out.append(node)
            if sum(o.startswith("page:") for o in out) >= k_pages:
                break
    return list(dict.fromkeys(out))


# --------------------------------------------------------------------------- expand
def expand(g, start: list[str], hops: int = 2) -> tuple[set[str], list[tuple]]:
    """Breadth-first walk from the seeds over edges in BOTH directions (g.out_edges and
    g.in_edges), up to `hops` steps. Ignore edges whose relation is in SKIP_RELATIONS.
    A node with total degree > HUB_DEGREE may be reached but is not expanded further
    (seeds are always expanded). Returns (visited nodes, list of traversed edges as
    (u, v, data) tuples, each edge once)."""
    seeds_ = [s for s in dict.fromkeys(start) if s in g]
    visited: set[str] = set(seeds_)
    seen_edges: set[tuple] = set()
    edges: list[tuple] = []
    frontier = list(seeds_)
    for _ in range(hops):
        nxt = []
        for n in frontier:
            if n not in seeds_ and g.degree(n) > HUB_DEGREE:   # hub: reachable, but not a bridge
                continue
            for u, v, k, d in list(g.out_edges(n, keys=True, data=True)) + list(g.in_edges(n, keys=True, data=True)):
                if d.get("relation") in SKIP_RELATIONS:
                    continue
                if (u, v, k) not in seen_edges:
                    seen_edges.add((u, v, k))
                    edges.append((u, v, d))
                other = v if u == n else u
                if other not in visited:
                    visited.add(other)
                    nxt.append(other)
        frontier = nxt
    return visited, edges


# --------------------------------------------------------------------------- textualize
def _edge_score(d: dict, question_tokens: set[str], g, u, v) -> float:
    """Prefer semantic (llm) edges and edges whose endpoints share words with the question."""
    words = set(tokenize(_label(g, u) + " " + _label(g, v)))
    return {"llm": 3.0, "derived": 1.0}.get(d.get("layer"), 0.5) + len(words & question_tokens)


def textualize(g, question: str, nodes: set[str], edges: list[tuple]) -> tuple[str, list[str]]:
    """Turn the subgraph into LLM context. Returns (context text, page slugs used).

    * Facts: keep llm-layer and RELATED/LINKS_TO/MENTIONS edges, rank them with _edge_score,
      keep the top MAX_FACTS, one line each:
          Chart.layout -[REQUIRES]-> chart.load   [graph-nexus-api-chart-layout] "evidence..."
      (llm edges carry an evidence quote; other edges just the source slug).
    * Passages: for the reached pages (page:<slug> nodes), rank them by how many kept facts
      cite them, keep MAX_PAGES, and add the best BM25 chunk *from that page* for the question.
      Format passages as "[slug] text" so generate() can cite them.
    """
    q_tokens = set(tokenize(question))
    keep = [(u, v, d) for u, v, d in edges
            if d.get("layer") == "llm" or d.get("relation") in FACT_RELATIONS]
    keep.sort(key=lambda e: -_edge_score(e[2], q_tokens, g, e[0], e[1]))
    keep = keep[:MAX_FACTS]

    def name(n: str) -> str:
        return f"page {n[5:]}" if n.startswith("page:") else _label(g, n)

    def cited(u: str, v: str, d: dict) -> list[str]:
        """Page slugs a fact is about: its source page plus any page endpoints."""
        out = [n[5:] for n in (u, v) if n.startswith("page:")]
        if d.get("layer") == "llm" and d.get("source"):
            out.insert(0, d["source"])
        return list(dict.fromkeys(out))

    fact_lines, cite_count = [], {}
    for u, v, d in keep:
        srcs = cited(u, v, d)
        for s in srcs:
            cite_count[s] = cite_count.get(s, 0) + 1
        line = f"{name(u)} -[{d['relation']}]-> {name(v)}   [{', '.join(srcs) or d.get('source', '')}]"
        if d.get("evidence"):
            line += f' "{d["evidence"]}"'
        fact_lines.append(line)

    # passages: reached pages ranked by how many kept facts cite them (BM25 order breaks ties)
    retriever = get_retriever()
    scores = retriever.bm25.scores(tokenize(question))
    best_chunk: dict[str, int] = {}
    for i, c in enumerate(retriever.chunks):
        j = best_chunk.get(c["slug"])
        if j is None or scores[i] > scores[j]:
            best_chunk[c["slug"]] = i
    reached = [n[5:] for n in nodes if n.startswith("page:") and n[5:] in best_chunk]
    reached.sort(key=lambda s: (-cite_count.get(s, 0), -scores[best_chunk[s]], s))
    top_pages = reached[:MAX_PAGES]
    passages = [f"[{s}] {retriever.chunks[best_chunk[s]]['text']}" for s in top_pages]

    context = "Knowledge-graph facts (head -[RELATION]-> tail   [source pages] \"evidence\"):\n"
    context += "\n".join(fact_lines) or "(none)"
    context += "\n\nPassages:\n\n" + "\n\n".join(passages)
    llm_sources = [d["source"] for _, _, d in keep if d.get("layer") == "llm" and d.get("source")]
    return context, list(dict.fromkeys(top_pages + llm_sources))


# --------------------------------------------------------------------------- answer
def answer(question: str, hops: int = 2, hybrid: bool = False) -> dict:
    """GraphRAG answer. hybrid=True also appends the flat-RAG top-4 chunks (graph + text)."""
    g = graph()
    start = seeds(question, g)
    nodes, edges = expand(g, start, hops)
    context, pages = textualize(g, question, nodes, edges)
    if hybrid:
        extra = [c for c in get_retriever().search(question, 4) if c["slug"] not in pages]
        context += "\n\n" + "\n\n".join(f"[{c['slug']}] {c['text']}" for c in extra)
        pages += list(dict.fromkeys(c["slug"] for c in extra))
    return {"answer": generate(question, context), "pages": pages, "seeds": start[:10],
            "subgraph": {"nodes": len(nodes), "edges": len(edges)},
            "context_tokens": llm.approx_tokens(context)}


def related(entity: str, g=None) -> list[str]:
    """Every semantic (llm-layer) edge touching an entity, for exploration in class."""
    g = g or graph()
    key = canon(entity)
    nodes = [n for n, d in g.nodes(data=True) if canon(d.get("label", "")) == key]
    out = []
    for n in nodes:
        for u, v, d in list(g.out_edges(n, data=True)) + list(g.in_edges(n, data=True)):
            if d.get("layer") == "llm":
                out.append(f"{_label(g, u)} -[{d['relation']}]-> {_label(g, v)}  [{d['source']}]")
    return sorted(set(out))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("question", nargs="*")
    ap.add_argument("--related")
    ap.add_argument("--hybrid", action="store_true")
    args = ap.parse_args()
    if args.related:
        print("\n".join(related(args.related)) or "(no semantic edges: did you build with the LLM layer?)")
    else:
        q = " ".join(args.question) or "Can I use the 3D view together with map mode?"
        out = answer(q, hybrid=args.hybrid)
        print(out["answer"], "\n\npages:", ", ".join(out["pages"]))
        print("seeds:", out["seeds"], "| subgraph:", out["subgraph"])
