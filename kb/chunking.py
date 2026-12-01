"""Part 2a — Chunking.

Two strategies so you can *measure* the difference in the benchmark:

  fixed    - sliding window of N characters (the naive baseline, provided)
  heading  - one chunk per markdown section, prefixed with a breadcrumb
             "Page title > H2 > H3" so a chunk still makes sense out of context (you write it)

Every chunk is a dict:
    {"id": "graph-nexus-features-pdf-export#3", "slug": ..., "title": ..., "section": ...,
     "breadcrumb": "PDF Export > Dependencies", "text": "PDF Export > Dependencies\n\nNone. ..."}
"""
from __future__ import annotations

import re

from .crawl import load_pages

_HEADING = re.compile(r"^(#{1,6})\s+(.*)$")
_FENCE = re.compile(r"^```")


def fixed_chunks(page: dict, size: int = 1200, overlap: int = 200) -> list[dict]:
    """Naive baseline: cut the page body every `size` characters with `overlap`."""
    body = page["markdown"]
    out, start, i = [], 0, 0
    while start < len(body):
        text = body[start:start + size]
        out.append(_chunk(page, i, page["title"], text))
        i += 1
        start += size - overlap
    return out


def heading_chunks(page: dict, max_chars: int = 2000) -> list[dict]:
    """One chunk per section, text prefixed with its breadcrumb.

    Rules:
      * A heading line (`## Foo`) starts a new section. Lines inside ``` code fences are
        never headings (code comments often start with '#').
      * The breadcrumb is the page title followed by the *current* H2/H3/... path, e.g.
        "Combos > Arrangements > Lens". The H1 is the page title, do not repeat it.
      * Skip sections whose body (without the breadcrumb) is empty.
      * If a section is longer than `max_chars`, split it on blank lines into pieces of at
        most ~max_chars, each piece keeping the same breadcrumb.
      * Chunk text = breadcrumb + "\\n\\n" + body. Use _chunk() to build the dict.
    """
    title = page["title"]
    path: list[tuple[int, str]] = []          # heading stack below the H1: [(level, text), ...]
    body: list[str] = []
    out: list[dict] = []

    def flush() -> None:
        breadcrumb = " > ".join([title] + [t for _, t in path])
        for piece in _split_body(body, max_chars):
            out.append(_chunk(page, len(out), breadcrumb, f"{breadcrumb}\n\n{piece}"))

    in_code = False
    for line in page["markdown"].splitlines():
        if _FENCE.match(line.strip()):
            in_code = not in_code
        m = None if in_code else _HEADING.match(line)
        if m:
            flush()
            body = []
            level, text = len(m.group(1)), m.group(2).strip()
            path = [(lv, t) for lv, t in path if lv < level]
            if level > 1:                     # the H1 is the page title: never part of the path
                path.append((level, text))
            continue
        body.append(line)
    flush()
    return out


def _split_body(lines: list[str], max_chars: int) -> list[str]:
    """Section body -> pieces of at most ~max_chars, cut only on blank lines outside code fences.

    Blocks (paragraphs, lists, whole code fences) are kept intact; a single block longer than
    max_chars becomes its own piece rather than being cut mid-way. Empty bodies give no piece."""
    blocks, cur, in_code = [], [], False
    for line in lines:
        if _FENCE.match(line.strip()):
            in_code = not in_code
        if not line.strip() and not in_code:
            if cur:
                blocks.append("\n".join(cur))
                cur = []
            continue
        cur.append(line)
    if cur:
        blocks.append("\n".join(cur))

    # An oversized prose block (e.g. a long table) is cut on line boundaries; a code fence is not.
    split_blocks = []
    for block in blocks:
        if len(block) <= max_chars or block.lstrip().startswith("```"):
            split_blocks.append(block)
            continue
        part = ""
        for line in block.split("\n"):
            if part and len(part) + 1 + len(line) > max_chars:
                split_blocks.append(part)
                part = line
            else:
                part = f"{part}\n{line}" if part else line
        if part:
            split_blocks.append(part)
    blocks = split_blocks

    pieces, cur_piece = [], ""
    for block in blocks:
        if cur_piece and len(cur_piece) + 2 + len(block) > max_chars:
            pieces.append(cur_piece)
            cur_piece = block
        else:
            cur_piece = f"{cur_piece}\n\n{block}" if cur_piece else block
    if cur_piece.strip():
        pieces.append(cur_piece)
    return pieces


def _chunk(page: dict, i: int, breadcrumb: str, text: str) -> dict:
    return {"id": f"{page['slug']}#{i}", "slug": page["slug"], "title": page["title"],
            "section": page.get("section", ""), "breadcrumb": breadcrumb, "text": text}


def build_chunks(strategy: str = "heading", pages: list[dict] | None = None) -> list[dict]:
    pages = pages if pages is not None else load_pages()
    fn = heading_chunks if strategy == "heading" else fixed_chunks
    return [c for p in pages for c in fn(p)]


if __name__ == "__main__":
    for strategy in ("fixed", "heading"):
        chunks = build_chunks(strategy)
        sizes = sorted(len(c["text"]) for c in chunks)
        print(f"{strategy:8s} {len(chunks):5d} chunks, median {sizes[len(sizes) // 2]} chars, max {sizes[-1]}")
    sample = [c for c in build_chunks("heading") if c["slug"].endswith("pdf-export")][:3]
    for c in sample:
        print("\n---", c["id"], "|", c["breadcrumb"], "\n", c["text"][:300])
