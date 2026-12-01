# Báo cáo Lab Day 17 — Agent Knowledge Base

**Họ tên:** Phạm Công Dũng · **MSSV:** 2A202603428 · **Provider / model:** `LLM_PROVIDER=openai` (endpoint OpenAI-compatible của Gemini, free tier), `MODEL_STRONG=gemini-3.5-flash-lite`, `MODEL_FAST=gemini-3.1-flash-lite`

> Chi phí tính theo giá niêm yết trả phí của Gemini (USD / 1M token vào / ra): strong 0.30 / 2.50, fast 0.25 / 1.50; thực tế chạy free tier. `gemini-2.5-*` trả 404 và các model Flash lớn trả 503 lúc chạy nên dùng hai model Flash-Lite.

## 0. Đọc repo

1. Mọi hệ thống gọi cùng `llm.chat()` (cùng model, `generate()` + `ANSWER_SYSTEM`, `max_tokens=500`); chỉ **ngữ cảnh** khác nhau. Cache theo hash (model, system, prompt, max_tokens), cache hit vẫn cộng latency gốc. Token đếm trong `Usage` thread-local; `llm.imap` cho mỗi worker `reset_usage()` rồi `_merge()` vào `Usage` của thread gọi (dưới `_lock`).
2. Metadata: `url, title, section, prev, next, links, symbols`. `next`/`links` → cạnh `NEXT`/`LINKS_TO` (Part 5) và tool `follow_links` (Part 3); `symbols` → node `sym:`/`obj:`, cạnh `MENTIONS`/`MEMBER_OF`, nguồn của `RELATED` và seed GraphRAG (Part 6).
3. 25 câu: single_hop 13, multi_hop 4, cross_component 3, aggregation 2, unanswerable 2, conflict 1. Dự đoán: flat thua ở conflict (q11) và multi_hop / cross_component.

## 1. Khám phá corpus

| Section | Trang | Section | Trang | Section | Trang |
|---|---|---|---|---|---|
| timeline-js | 24 | installing | 10 | about | 5 |
| timeline-react | 21 | basics | 8 | graph-nexus | 3 |
| examples | 13 | best-practices | 7 | site | 1 |
| features | 12 | integrations | 6 | **Tổng** | **110** |

Dài nhất `timeline-js-api` (41 246 ký tự), ngắn nhất `examples-teammessages` (105). **16 cặp gần trùng** (Jaccard shingle-5 ≥ 0.5, khác section), *tất cả* là `timeline-react-*` → `timeline-js-*` (J 0.52–0.98). 266 symbol; top `Chart.load` (12 trang), `Chart.layout` (10), `Chart.foreground` (8); 76/110 trang không có symbol. **Nhận xét:** ~1/3 corpus là bản sao Timeline nên top-k bị lấp bởi chunk gần giống nhau; thông tin rải nhiều trang (yêu cầu của PDF export ở 3 trang); có mâu thuẫn thật (mục 4); 3 trang API rất dài nên cắt cố định trộn nhiều chủ đề.

## 2. Chunking, BM25, flat RAG

BM25 top-6 chunk trên 23 câu có gold (`fixed` 1200/200 ký tự vs `heading`):

| Câu hỏi | Gold page | `fixed` có gold? | `heading` có gold? |
|---|---|---|---|
| q01 WebGL support | integrations-webgl | có | có |
| q09 combos + map mode | basics-map-mode, basics-combos | 1/2 | 1/2 |
| q10 3D + map mode | features-3d-view, basics-map-mode | 1/2 | 1/2 |
| q11 PDF dependency | pdf-export, about-security, third-party-libraries | 2/3 | **3/3** |
| q18 deprecation / upgrade | deprecation-process, installing-upgrading | 1/2 | 1/2 |
| **23 câu** | | recall 0.92, MRR 0.862, 6 654 ký tự | recall **0.93**, MRR **0.946**, **3 674** ký tự |

`heading` đưa gold lên cao hơn với ngữ cảnh chỉ 55%. Bỏ breadcrumb: MRR 0.946 → 0.886 — breadcrumb ("WebGL > How to check if your environment supports WebGL") lặp từ khoá của câu hỏi trong chunk nhỏ nên BM25 chấm chunk đúng cao hơn, và chunk tự đủ nghĩa. Tokenizer tách `GraphNexus.webGLSupport` thành `webglsupport / web gl support` để câu hỏi bằng lời khớp tên API; tokenizer đơn giản cho MRR 0.924 — lợi ích có nhưng nhỏ trên bộ câu này.

## 3. Agentic loop

| Câu | Bước | Chuỗi hành động | Dừng vì |
|---|---|---|---|
| q01 | 1 | search(question) → judge `sufficient` → answer | đủ ngay bước 1 |
| q07 | 2 | search → `open_page(graph-nexus-features-graph-centrality)` (+1) → answer | đủ sau khi mở cả trang |
| q24 | 3 | search → search("…license pricing per developer seat", +2) → search("…license cost", +0) | **kẹt** → "The documentation does not cover this." |

21/25 câu dừng ở bước 1, q07/q13 2 bước, q24/q25 dừng vì kẹt. Judge **không lần nào chọn `follow_links`** trên 25 câu (search + `open_page` đã đủ), nên không có trace `follow_links` thật. **So với flat:** 2.24 vs 1.0 lời gọi/câu, 2 052 vs 1 051 token vào (×1.95), 0.00080 vs 0.00047 USD (+69%), median latency 13.2 vs 1.4 s.

## 4. Compiled wiki

- `CONFLICT:` (topic `export`, nguyên văn): *"PDF export needs no dependency [graph-nexus-features-pdf-export] vs PDF export requires the PDFKit library [graph-nexus-integrations-third-party-libraries]"*. **Kiểm tra trang gốc:** `features-pdf-export` dòng 20 "None. The PDF writer is built into Nexus…"; `about-security` dòng 27 "Using PDF chart export requires importing PDFKit…"; `integrations-third-party-libraries` dòng 25 "PDF export uses PDFKit…" → **mâu thuẫn có thật**. `_lint.md` có 17 dòng; có dòng đúng khác (beta "safe to deploy" vs "should not be used in production") và dương tính giả (WebGL "default" vs "3.5 and later default").
- Chi phí index: **132 lời gọi** (110 fast + 22 strong), **189 201 / 45 194 token**, **0.1422 USD** (thời gian LLM 1 459.6 s bị thổi phồng bởi chờ quota 15 request/phút).

## 5. Knowledge graph

| Loại node / quan hệ | Số lượng | Lớp |
|---|---|---|
| Page 110, Section 11, Symbol 266, Object 11 | 398 node | deterministic |
| Option 74, Feature 65, Method 32, Library 24, Value 21, Component 18, Mode 13, Event 10 | 257 node | llm |
| MENTIONS 434, LINKS_TO 347, MEMBER_OF 256, IN_SECTION 110, NEXT 95 | 1 242 cạnh | deterministic |
| CONFIGURED_BY 105, PART_OF 100, REQUIRES 67, DEFAULT_IS 34, IGNORES 11, ALTERNATIVE_TO 8, REPLACED_BY 7, INCOMPATIBLE_WITH 4 | 336 cạnh | llm |
| MENTIONED_IN 470, RELATED 308 | 778 cạnh | derived |

Tổng 655 node / 2 356 cạnh (chi phí 110 lời gọi, 127 119 / 26 538 token, 0.1045 USD). Đề xuất 340 triple, giữ 336: **sai ontology 0%, sai evidence 1.2%** (4; vd. evidence `"<Chart ... options={options} ... />"` có `...` do model chèn). **Hữu ích nhất:** `3D view -[INCOMPATIBLE_WITH]-> map mode` [features-3d-view] (trả lời thẳng q10); `PDF chart export -[REQUIRES]-> PDFKit` [about-security]; `map mode -[REQUIRES]-> Leaflet.js` [basics-map-mode]. **Sai lọt lưới:** `Nexus -[PART_OF]-> PDF Export` [graph-nexus], evidence *"Graph Centrality Graph Engine Node and Combo Styling PDF Export…"* là **menu điều hướng**, chiều còn bị đảo — lọt vì bộ lọc chỉ kiểm tra trích dẫn *có thật*, không kiểm tra trích dẫn *chứng minh* quan hệ.

## 6. GraphRAG

- **q11:** seed `ent:pdf export`, `ent:library`, `ent:nexus` + 3 trang BM25. Subgraph 141 node / 310 cạnh, **cả 3 trang gold đều lọt vào** (flat top-6 cũng có đủ 3). Nhưng facts có 6 cạnh `PDF Export -[REQUIRES]-> PDFKit / extra dependencies / pdfkit.standalone.cjs` và **không có fact nào cho phía "None"** — ontology không có quan hệ phủ định — nên graph/hybrid nghiêng về "Yes, requires PDFKit" (0.5).
- **Bỏ hub cut-off** (chạy lại generator + judge trên 8 câu multi_hop/cross_component/conflict): subgraph trung bình **183 → 335 node** (q11: 141 → 222; q17: 125 → 297), accuracy **62% → 56%** (q18 từ 0.5 xuống 0: ngữ cảnh bị lấp bởi fact của hub `graph-nexus-api-signatures` bậc 172, `basics-combos` 107, `obj:Chart` 69). Hub cut-off giữ subgraph nhỏ mà không làm mất câu nào.

## 7. Benchmark

| system | accuracy | gold-page recall | latency (s)* | LLM calls | tokens in / out | cost / q (USD) | errors |
|---|---|---|---|---|---|---|---|
| closed_book | 36% | 0% | 1.60 | 1.0 | 41 / 76 | 0.0002 | 0 |
| flat | 94% | 93% | 1.62 | 1.0 | 1051 / 63 | 0.0005 | 0 |
| agentic | 98% | 92% | 47.82 | 2.2 | 2052 / 120 | 0.0008 | 0 |
| wiki | 64% | 94% | 1.49 | 1.0 | 1560 / 42 | 0.0006 | 0 |
| graph | 78% | 93% | 1.58 | 1.0 | 2750 / 49 | 0.0009 | 0 |
| hybrid | 84% | 98% | 1.55 | 1.0 | 2878 / 52 | 0.0010 | 0 |

\*Trung bình; agentic bị thổi phồng bởi SDK tự retry khi free tier trả 429 (q13: 623 s). **Median:** flat 1.4, agentic 13.2, các hệ khác 1.3–1.4 s.

1. **Thắng theo loại:** single_hop / multi_hop / unanswerable: flat = agentic (100%). cross_component và aggregation: **agentic** (100%) — q09 flat thiếu ý "không mở được combo trong map mode" (0.5); q07 agentic `open_page` cả trang centrality nên đủ Betweenness/PageRank/EigenCentrality. **conflict: wiki** (100%, duy nhất) — q11 wiki nêu "The documentation contains a conflict…" nhờ dòng CONFLICT biên dịch sẵn; các hệ khác chọn phía PDFKit (0.5). Nhóm multi_hop + cross_component + conflict: flat 88%, graph 62%, hybrid 75% → **không đạt bonus "graph thắng"**. Graph trả "does not cover" ở q07, q13, q14, q17 dù gold nằm trong ngữ cảnh: `textualize` chỉ lấy 1 chunk BM25 tốt nhất mỗi trang và 40 fact nhiễu chiếm chỗ; hybrid **bỏ chunk flat nếu trang đã có mặt** (`c["slug"] not in pages`), nên chunk đúng của `timeline-js-migration` cho q13 không được thêm.
2. **Recall không giải thích accuracy:** recall 92–98% mà accuracy 64–98%. Recall = 1 vẫn sai: wiki 11 câu (q03: `layouts.md` có "Organic is the default force-directed layout" nhưng BM25 trên wiki không lấy vào top-6; recall wiki đếm slug được *trích dẫn* trong bài wiki, chi tiết đã mất khi nén), graph 5 câu (q07, q11, q13, q17, q19), flat 2 câu (q07, q11).
3. **Hoà vốn:** chi phí/câu wiki 0.000575, graph 0.000948, hybrid 0.000992 USD — **đều đắt hơn flat (0.000473)** vì ngữ cảnh dài hơn (1 505 / 2 478 / 2 614 vs 953 token). Không tiết kiệm lúc hỏi → **không bao giờ hoà vốn** so với flat. So với agentic (0.000798): wiki rẻ hơn 0.000223/câu → 0.1422 / 0.000223 ≈ **638 câu**, nhưng kém 34 điểm %; graph đắt hơn agentic → không bao giờ.
4. **Kiểm tra tay 5 câu: đồng ý điểm 5/5** — q11-flat 0.5 (chọn một phía), q14-graph 0 ("does not cover" sai), q19-graph 0.5 (có nguyên nhân, thiếu cách sửa), q16-wiki 0.5 (thiếu cách khôi phục), q09-flat 0.5 (thiếu ý 3) — nhưng ở q09 **lý do của judge sai**: nó gọi "arrangement may not be optimal" là "unverified" dù câu đó có ở `basics-map-mode` dòng 161 → judge so với reference chứ không với tài liệu, phạt chi tiết đúng nhưng thừa. Thiên lệch khi judge = generator: ưu tiên văn phong của chính mình (Panickssery et al. 2024), thiên lệch theo độ dài (Zheng et al. 2023), dễ dãi với câu từ chối đúng mẫu.
5. **Bootstrap 95% (1000 lần):** agentic − flat +4 pp [+0, +10] (chạm 0); hybrid − flat −10 [−22, +2]; graph − flat −16 [−32, −2]; wiki − flat −30 [−48, −12]; flat − closed_book +58 [+42, +72]. Với 25 câu cần chênh lệch cỡ ≥ 15–20 pp mới có ý nghĩa.

**Bonus — global summaries** (`kb/graph_global.py`, chạy `--systems global`): Louvain (seed 42) trên graph bỏ cạnh cấu trúc → **14 cộng đồng** (4–111 node), mỗi cộng đồng một báo cáo từ fact LLM + tiêu đề trang (14 lời gọi, 0.0205 USD); lúc hỏi đọc 4 báo cáo BM25 tốt nhất. Kết quả: **aggregation 0% (q07, q21 đều "does not cover")**, toàn bộ 40%, recall 90%, 0.00068 USD/câu. Lý do: báo cáo chỉ dựng từ triple, mà các ý như "Betweenness dùng `directed:true`" hay danh sách ngôn ngữ RTL không thành triple nên bị mất khi tóm tắt; với corpus 110 trang và câu "aggregation" thực chất nằm trong 1 trang, tóm tắt toàn cục kém hơn đọc thẳng chunk.

**Giới hạn:** 25 câu, chạy một lần, judge cùng model với generator; model Flash-Lite nên graph/wiki dễ "abstain" khi ngữ cảnh nhiễu; giá là giá niêm yết áp lên token thật, chạy thực tế free tier; latency trung bình nhiễu do retry quota (dùng median).

## 8. Khuyến nghị

Với tài liệu SDK thật của công ty, tôi chọn **flat RAG (`heading_chunks` + BM25) làm mặc định và agentic loop cho câu nhiều phần**: flat đạt 94% với 1 lời gọi, 0.00047 USD/câu; agentic thêm +4 pp (CI chạm 0) với giá ×1.7, median latency ×9. Wiki không đáng làm hệ thống trả lời (64%, đắt hơn flat mỗi câu) nhưng **đáng chạy như bước lint** (0.14 USD một lần) vì là hệ duy nhất bắt được mâu thuẫn PDF (q11) — nên đưa dòng `CONFLICT:` vào ngữ cảnh của flat/agentic. Graph cần sửa trước khi đáng tiền: thêm quan hệ phủ định, lọc evidence từ menu điều hướng, và trong hybrid giữ chunk BM25 tốt nhất thay vì loại theo trang.
