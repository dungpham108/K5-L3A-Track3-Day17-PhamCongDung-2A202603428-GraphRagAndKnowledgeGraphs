"""Bonus — Global summaries (GraphRAG "global search", Edge et al. 2024, simplified).

Local GraphRAG (graph_rag.py) walks out from entities named in the question, so it struggles with
questions about the corpus as a whole ("which centrality measures ...", "list every ..."). The global
variant pre-computes a report per *community* of the knowledge graph and answers from those reports.

  1. communities  Louvain on an undirected, weighted projection of out/graph.json
                  (structural edges IN_SECTION / NEXT / MEMBER_OF dropped, as in local GraphRAG)
  2. summarise    one strong-model report per community from its llm-layer facts (with evidence)
                  and the titles of its pages, cited by [slug]                          (index time)
  3. answer       rank the community reports by BM25 against the question, read the top ones
                  ("map" step collapsed into ranking to keep one LLM call per question)

    python -m kb.graph_global --build
    python -m kb.graph_global "Which centrality measures take link direction into account?"
"""
from __future__ import annotations

import argparse
import json
import re
from functools import lru_cache

import networkx as nx

from . import config, llm
from .flat_rag import generate
from .graph_build import load
from .graph_rag import SKIP_RELATIONS
from .retriever import BM25, tokenize

COMMUNITY_FILE = config.OUT / "communities.json"
MIN_SIZE = 4                 # smaller communities carry too little to summarise
MAX_FACTS = 60               # facts sent to the summariser per community
TOP_COMMUNITIES = 4          # community reports read per question

SUMMARY_SYSTEM = """You write a community report for a knowledge graph built from the Graph Nexus
JavaScript SDK documentation. Use ONLY the facts and page titles given.
Format:
# <short title naming the shared theme>
<3-5 sentence summary of what this group of pages and entities covers>
## Key facts
- <fact> [source-slug]   (8-15 bullets; every bullet ends with its source slug(s) in square brackets;
  keep exact API names, options, defaults, requirements and limitations; if two facts disagree, keep
  both and write "CONFLICT:" in front of the bullet)"""


def communities(g: nx.MultiDiGraph | None = None, seed: int = 42) -> list[set[str]]:
    """Louvain communities of the semantic graph, largest first (deterministic for a given seed)."""
    g = g if g is not None else load()
    u = nx.Graph()
    for a, b, d in g.edges(data=True):
        if d.get("relation") in SKIP_RELATIONS or a == b:
            continue
        w = u[a][b]["weight"] + 1 if u.has_edge(a, b) else 1
        u.add_edge(a, b, weight=w)
    found = nx.community.louvain_communities(u, weight="weight", seed=seed)
    found = [c for c in found if len(c) >= MIN_SIZE and any(n.startswith("page:") for n in c)]
    return sorted(found, key=lambda c: (-len(c), min(c)))


def _community_input(g: nx.MultiDiGraph, nodes: set[str]) -> tuple[str, list[str]]:
    """Facts (llm edges with both ends inside the community) + page titles, as summariser input."""
    facts = []
    for a, b, d in g.edges(data=True):
        if d.get("layer") == "llm" and a in nodes and b in nodes:
            label = lambda n: g.nodes[n].get("label", n)
            facts.append(f'{label(a)} -[{d["relation"]}]-> {label(b)}  [{d["source"]}] "{d.get("evidence", "")}"')
    facts = sorted(set(facts))[:MAX_FACTS]
    pages = sorted(n[5:] for n in nodes if n.startswith("page:"))
    titles = [f"- {s}: {g.nodes['page:' + s].get('title', s)}" for s in pages]
    text = "Pages in this community:\n" + "\n".join(titles) + "\n\nFacts:\n" + ("\n".join(facts) or "(none)")
    return text, pages


def build(seed: int = 42) -> dict:
    g = load()
    comms = communities(g, seed)
    jobs = [_community_input(g, c) for c in comms]
    llm.reset_usage()
    print(f"  summarising {len(jobs)} communities ...")
    reports = llm.pmap(lambda job: llm.chat(job[0], system=SUMMARY_SYSTEM, tier="strong", max_tokens=1500).strip(),
                       jobs)
    u = llm.reset_usage()
    data = [{"id": i, "size": len(c), "pages": pages, "report": rep}
            for i, (c, (_, pages), rep) in enumerate(zip(comms, jobs, reports))]
    COMMUNITY_FILE.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    stats = {"communities": len(data), "sizes": [d["size"] for d in data], "calls": u.calls,
             "input_tokens": u.input_tokens, "output_tokens": u.output_tokens,
             "llm_seconds": round(u.seconds, 1), "cost_usd": round(u.cost_usd(), 4)}
    from .compile_wiki import _save_index_cost
    _save_index_cost("global", stats)
    return stats


@lru_cache(maxsize=1)
def _index() -> tuple[list[dict], BM25]:
    if not COMMUNITY_FILE.exists():
        raise SystemExit("out/communities.json missing: run `python -m kb.graph_global --build` first")
    data = json.loads(COMMUNITY_FILE.read_text(encoding="utf-8"))
    return data, BM25([tokenize(d["report"]) for d in data])


def answer(question: str, k: int = TOP_COMMUNITIES) -> dict:
    data, bm = _index()
    top = [data[i] for i, _ in bm.top(tokenize(question), k)] or data[:k]
    context = "\n\n".join(f"[community {d['id']}]\n{d['report']}" for d in top)
    known = {s for d in data for s in d["pages"]}
    cited = [s for s in re.findall(r"\[([a-z0-9][a-z0-9-]*)", context) if s in known]
    return {"answer": generate(question, context), "pages": list(dict.fromkeys(cited)),
            "communities": [d["id"] for d in top], "context_tokens": llm.approx_tokens(context)}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("question", nargs="*")
    ap.add_argument("--build", action="store_true", help="detect communities and write their reports")
    args = ap.parse_args()
    if args.build:
        print(json.dumps(build(), indent=2))
    else:
        out = answer(" ".join(args.question) or "Which centrality measures take link direction into account?")
        print(out["answer"], "\n\ncommunities:", out["communities"], "\npages:", ", ".join(out["pages"]))
