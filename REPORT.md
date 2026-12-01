# Báo cáo Lab Day 17 — Agent Knowledge Base

**Họ tên:** Phạm Công Dũng · **MSSV:** 2A202603428 · **Provider / model:** `LLM_PROVIDER=openai` (endpoint OpenAI-compatible của Gemini, free tier), `MODEL_STRONG=gemini-3.5-flash-lite`, `MODEL_FAST=gemini-3.1-flash-lite`

> Giá dùng cho cột chi phí: giá niêm yết trả phí của Gemini (USD / 1M token, vào / ra): strong 0.30 / 2.50, fast 0.25 / 1.50. Thực tế chạy trên free tier (0 USD). `gemini-2.5-*` trả 404 và các model Flash lớn trả 503 (quá tải) tại thời điểm chạy, nên dùng hai model Flash-Lite.

## 0. Đọc repo (mục 0.1)

1. **Công bằng:** mọi hệ thống gọi cùng `llm.chat()` với cùng model, cùng `generate()` + `ANSWER_SYSTEM`, cùng `max_tokens=500`; chỉ *ngữ cảnh* khác nhau. Cache theo hash (model, system, prompt, max_tokens) nên chạy lại cho cùng kết quả, cache hit vẫn cộng latency gốc. Token tính theo `Usage` thread-local; trong `llm.imap`, mỗi worker `reset_usage()` rồi `_merge()` phần của nó vào `Usage` của thread gọi (dưới `_lock`), nên token của thread song song được cộng về thread cha (vd. tổng chi phí index).
2. **Metadata:** `url, title, section, prev, next, links, symbols` (+ `slug`, `markdown`). `next` → cạnh `NEXT` (Part 5) và tool `follow_links` (Part 3); `links` → `LINKS_TO` và `follow_links`; `symbols` → node `sym:`/`obj:`, cạnh `MENTIONS`/`MEMBER_OF`, nguồn của `RELATED` và seed GraphRAG (Part 6).
3. **Loại câu (25):** single_hop 13, multi_hop 4, cross_component 3, aggregation 2, unanswerable 2, conflict 1. Dự đoán trước khi chạy: flat thua ở *conflict* (q11: chọn một phía) và *multi_hop / cross_component* (thông tin nằm ở 2 trang).

## 1. Khám phá corpus

| Section | Số trang | | Section | Số trang |
|---|---|---|---|---|
| timeline-js | 24 | | basics | 8 |
| timeline-react | 21 | | best-practices | 7 |
| examples | 13 | | integrations | 6 |
| features | 12 | | about | 5 |
| installing | 10 | | graph-nexus / site | 3 / 1 |

110 trang, 443 612 ký tự. Dài nhất: `graph-nexus-timeline-js-api` (41 246 ký tự), `timeline-react-api` (34 757); ngắn nhất: `examples-teammessages` (105). **16 cặp gần trùng** (Jaccard shingle 5 từ ≥ 0.5, khác section) — *tất cả* là `timeline-react-*` → `timeline-js-*`, J từ 0.52 đến 0.98 (`handling-time` 0.98, `time-zones` 0.97). 266 symbol khác nhau, top: `Chart.load` (12 trang), `Chart.layout` (10), `Chart.foreground` (8); 76/110 trang không có symbol nào.

**Nhận xét:** (1) ~1/3 corpus là bản sao Timeline JS/React → top-k bị lấp bởi hai chunk gần giống nhau, tốn chỗ; (2) thông tin quan trọng rải trên nhiều trang (yêu cầu PDF export ở 3 trang, beta ở 2 trang); (3) có mâu thuẫn thật (PDF export, Mục 4) mà chunk retrieval chỉ "thấy" một phía nếu không lấy đủ trang; (4) 3 trang API rất dài, cắt cố định sẽ trộn nhiều chủ đề trong một chunk.

## 2. Chunking, BM25, flat RAG

Đo trên **23 câu có gold** (BM25, top-6 chunk, `out/analysis/part2.txt`):

| Câu hỏi | Gold page | `fixed` top-6 có gold? (recall) | `heading` top-6 có gold? (recall) |
|---|---|---|---|
| q01 WebGL support | integrations-webgl | có (1.00) | có (1.00) |
| q09 combos + map mode | basics-map-mode, basics-combos | 1/2 (0.50) | 1/2 (0.50) |
| q10 3D + map mode | features-3d-view, basics-map-mode | 1/2 (0.50) | 1/2 (0.50) |
| q11 PDF dependency | pdf-export, about-security, third-party-libs | 2/3 (0.67) | **3/3 (1.00)** |
| q18 deprecation/upgrade | deprecation-process, installing-upgrading | 1/2 (0.50) | 1/2 (0.50) |
| q23 performance/combos/layout | 3 trang | 3/3 (1.00) | 3/3 (1.00) |
| **Tổng 23 câu** | | 23/23 có ≥1 gold, recall 0.92, MRR 0.862, 6 654 ký tự ngữ cảnh | 23/23, recall **0.93**, MRR **0.946**, **3 674** ký tự |

`heading` đưa gold lên cao hơn (MRR 0.946 vs 0.862) với **ngữ cảnh chỉ bằng 55%**; khác biệt recall trang chỉ ở q11. **Breadcrumb**: bỏ breadcrumb khỏi chunk heading làm MRR giảm 0.946 → 0.886 — tên trang/section ("WebGL > How to check if your environment supports WebGL") lặp lại từ khoá của câu hỏi trong chính chunk nhỏ, nên BM25 chấm chunk đúng cao hơn, và chunk vẫn có nghĩa khi đứng một mình. **Tokenizer**: tách `GraphNexus.webGLSupport` thành `graphnexus.webglsupport / webglsupport / web gl support` để câu hỏi viết bằng lời ("WebGL support") khớp tên API. Trên 25 câu này, tokenizer đơn giản còn cho MRR 0.924 (thấp hơn 0.946) dù recall nhỉnh hơn ở q10 — lợi ích có nhưng nhỏ vì câu hỏi ít khi gõ đúng tên API.

## 3. Agentic loop

| Câu | Số bước | Chuỗi hành động | Dừng vì |
|---|---|---|---|
| q01 (WebGL) | 1 | search(question) → judge `sufficient=true` → answer | đủ ngữ cảnh ở bước 1 |
| q07 (centrality, aggregation) | 2 | search → `open_page(graph-nexus-features-graph-centrality)` (+1 trang) → answer | đủ sau khi mở cả trang |
| q24 (giá license, unanswerable) | 3 | search → search("…commercial license pricing per developer seat", +2) → search("…license cost", +0) | **kẹt** (không thêm bằng chứng) → "The documentation does not cover this." |

q13 cũng 2 bước (search thêm "Timeline 2.0 lens" vì thiếu phần "what replaced closed groups"). Trong 25 câu, judge **không lần nào chọn `follow_links`** (21 câu dừng ở bước 1, 2 câu 2 bước, q24/q25 3 bước và đều dừng vì kẹt) — với corpus này một lần search BM25 + `open_page` đã đủ, nên tôi không có trace `follow_links` thật để báo. **Chi phí:** agentic 2.24 lời gọi/câu (flat 1.0), 2 052 vs 1 051 token vào (×1.95), 0.00080 vs 0.00047 USD/câu (+69%), median latency 13.2 s vs 1.4 s. Đổi lại +4 điểm % accuracy (98% vs 94%), xem CI ở mục 7.

## 4. Compiled wiki

- Dòng `CONFLICT:` tìm được (topic `export`, nguyên văn): *"CONFLICT: PDF export needs no dependency [graph-nexus-features-pdf-export] vs PDF export requires the PDFKit library [graph-nexus-integrations-third-party-libraries]."* **Kiểm tra trên trang gốc:** `graph-nexus-features-pdf-export.md` dòng 20: "None. The PDF writer is built into Nexus, so there is nothing extra to install…"; `graph-nexus-about-security.md` dòng 27: "Using PDF chart export requires importing PDFKit and optionally SVG-to-PDFKit as third-party plugins"; `graph-nexus-integrations-third-party-libraries.md` dòng 25: "PDF export uses PDFKit…". → **Mâu thuẫn có thật.** Tổng cộng `_lint.md` có 17 dòng CONFLICT; ngoài PDF còn một số đúng (beta "safe to deploy" vs "should not be used in production" giữa `about-alpha-beta-features` và `timeline-js-alpha-beta-features`; obfuscation) và một số dương tính giả (WebGL "default" vs "3.5 and later default" là cùng một ý; EigenCentrality vs PageRank không mâu thuẫn).
- Chi phí index wiki (`out/index_costs.json`): **132 lời gọi** (110 fast + 22 strong), **189 201 token vào / 45 194 ra**, **0.1422 USD**. (LLM time 1 459.6 s bị thổi phồng vì lúc build, thời gian chờ retry do giới hạn 15 request/phút của free tier còn bị tính vào; đã sửa trong `kb/llm.py` trước khi chạy graph và benchmark.)

## 5. Knowledge graph

| Loại node / quan hệ | Số lượng | Lớp |
|---|---|---|
| Page / Section / Symbol / Object | 110 / 11 / 266 / 11 | deterministic |
| Option 74, Feature 65, Method 32, Library 24, Value 21, Component 18, Mode 13, Event 10 | 257 | llm |
| MENTIONS 434, LINKS_TO 347, MEMBER_OF 256, IN_SECTION 110, NEXT 95 | 1 242 cạnh | deterministic |
| CONFIGURED_BY 105, PART_OF 100, REQUIRES 67, DEFAULT_IS 34, IGNORES 11, ALTERNATIVE_TO 8, REPLACED_BY 7, INCOMPATIBLE_WITH 4 | 336 cạnh | llm |
| MENTIONED_IN 470, RELATED 308 | 778 cạnh | derived |
| **Tổng** | **655 node / 2 356 cạnh** (bản `--no-llm`: 398 / 1 398) | |

- Triple bị loại: model đề xuất 340, giữ 336. **Sai ontology 0%**, **sai evidence 1.2%** (4 triple; vd. evidence `"<Chart ... options={options} ... />"` — model chèn `...` nên không còn là trích dẫn nguyên văn). Tỉ lệ loại thấp vì prompt liệt kê đúng 8 quan hệ và Flash-Lite trích evidence khá trung thực.
- 3 triple hữu ích nhất: `3D view -[INCOMPATIBLE_WITH]-> map mode` [features-3d-view] (trả lời thẳng q10); `PDF chart export -[REQUIRES]-> PDFKit` [about-security] (một phía của q11); `map mode -[REQUIRES]-> Leaflet.js` [basics-map-mode] (q08, cùng 6 nguồn xác nhận).
- Triple sai lọt lưới: `Nexus -[PART_OF]-> PDF Export` [graph-nexus], evidence *"Graph Centrality Graph Engine Node and Combo Styling PDF Export Right-to-Left Text"* — là **menu điều hướng**, chiều quan hệ còn bị đảo. Lọt vì evidence đúng là chuỗi con của trang (bộ lọc chỉ kiểm tra *trích dẫn có thật*, không kiểm tra *trích dẫn có chứng minh quan hệ*). Tương tự `Graph Engine -[PART_OF]-> Library`.

## 6. GraphRAG

- **q11:** seed = `ent:pdf export`, `ent:library`, `ent:nexus` + 3 trang BM25 (`third-party-libraries`, `about-security`, `basics-architecture`). Subgraph 2-hop: 141 node / 310 cạnh; cả **3 trang gold đều lọt vào** (pdf-export, about-security, third-party-libraries), cùng `installing-upgrading`, `with-rollup`, `with-webpack`, `chart-export`. Top-6 của flat cũng chứa đủ 3 gold. Khác biệt nằm ở *facts*: graph có 6 fact `PDF Export -[REQUIRES]-> PDFKit / extra dependencies / pdfkit.standalone.cjs` nhưng **không có fact nào cho phía "None"** — ontology không có quan hệ "không phụ thuộc", nên trang pdf-export chỉ góp `CONFIGURED_BY chart.export`. Kết quả graph/hybrid nghiêng hẳn về "Yes, requires PDFKit" (0.5), giống flat.
- **Bỏ hub cut-off** (HUB_DEGREE = ∞): subgraph tăng 141 → **222 node, 310 → 492 cạnh (+59%)**; hub lớn nhất là `page:graph-nexus-api-signatures` (bậc 172), `page:graph-nexus-basics-combos` (107), `page:graph-nexus` (96), `obj:Chart` (69). Top trang của q11 không đổi vì xếp hạng theo số fact trích dẫn, nhưng 40 fact phải cạnh tranh với nhiều cạnh `MENTIONS`/`RELATED` của hub hơn. (Không chạy lại generator cho biến thể này để tiết kiệm quota, nên không có số accuracy.)

## 7. Benchmark

| system | accuracy | gold-page recall | latency (s)* | LLM calls | tokens in / out | cost / q (USD) | errors |
|---|---|---|---|---|---|---|---|
| closed_book | 36% | 0% | 1.60 | 1.0 | 41 / 76 | 0.0002 | 0 |
| flat | 94% | 93% | 1.62 | 1.0 | 1051 / 63 | 0.0005 | 0 |
| agentic | 98% | 92% | 47.82 | 2.2 | 2052 / 120 | 0.0008 | 0 |
| wiki | 64% | 94% | 1.49 | 1.0 | 1560 / 42 | 0.0006 | 0 |
| graph | 78% | 93% | 1.58 | 1.0 | 2750 / 49 | 0.0009 | 0 |
| hybrid | 84% | 98% | 1.55 | 1.0 | 2878 / 52 | 0.0010 | 0 |

\*Trung bình. Agentic bị thổi phồng bởi các lần SDK tự retry khi free tier trả 429 (q13: 623 s); **median** latency: closed_book 1.3, flat 1.4, agentic 13.2, wiki 1.4, graph 1.3, hybrid 1.4 s.

1. **Thắng theo loại:** single_hop / multi_hop / unanswerable: flat = agentic (100%). cross_component & aggregation: **agentic** (100%) — q09: flat trả lời đúng "đóng khi vào map mode, mở lại khi về" nhưng thiếu "không mở được combo trong map mode" (0.5), agentic có đủ; q07: agentic `open_page` cả trang centrality nên liệt kê đủ Betweenness/PageRank/EigenCentrality. **conflict: wiki** (100%, duy nhất) — q11 wiki trả lời "The documentation contains a conflict… [pdf-export] vs PDFKit [third-party-libraries]" vì dòng CONFLICT đã được biên dịch sẵn; flat/agentic/graph/hybrid đều chọn phía PDFKit (0.5). Graph/hybrid thua flat ở nhóm multi_hop + cross_component + conflict (62% / 75% vs 88%) → **không đạt bonus "graph thắng"**. Nguyên nhân chính: q07, q13, q14, q17 graph trả "does not cover" dù gold có trong ngữ cảnh — `textualize` chỉ lấy *1 chunk BM25 tốt nhất mỗi trang* và 40 fact nhiễu (vd. `Nexus -[PART_OF]-> …` từ menu) chiếm chỗ; ở hybrid, chunk flat bị **bỏ nếu trang đã có mặt** (`c["slug"] not in pages`), nên chunk đúng của `timeline-js-migration` cho q13 không bao giờ được thêm.
2. **Recall không giải thích được accuracy:** recall gần như bằng nhau (92–98%) trong khi accuracy 64–98%. Recall = 1 mà vẫn sai: wiki 11 câu (q03, q08, q13…) — recall của wiki đếm slug được *trích dẫn* trong trang wiki, nhưng chi tiết đã mất khi nén thành ≤10 fact/trang, hoặc BM25 trên wiki lấy nhầm trang (q03: `layouts.md` có "Organic is the default force-directed layout" nhưng không vào top-6 → "does not cover"). Graph 5 câu (q07, q11, q13, q17, q19), flat 2 câu (q07, q11 — có đủ 3 trang gold nhưng vẫn chọn một phía).
3. **Hoà vốn:** chi phí/câu wiki 0.000575, graph 0.000948, hybrid 0.000992 USD — **đều đắt hơn flat (0.000473)** vì ngữ cảnh dài hơn (1 505 / 2 478 / 2 614 vs 953 token ngữ cảnh). Không có tiết kiệm lúc hỏi → **không bao giờ hoà vốn** so với flat (index 0.1422 và 0.1045 USD là chi phí chìm). So với agentic (0.000798): wiki rẻ hơn 0.000223/câu → hoà vốn sau 0.1422 / 0.000223 ≈ **638 câu**, nhưng kém 34 điểm % accuracy; graph đắt hơn agentic → không bao giờ.
4. **Kiểm tra tay 5 câu: đồng ý điểm 5/5.** q11-flat 0.5 (đúng, chọn một phía); q14-graph 0 (đúng, trả "does not cover"); q19-graph 0.5 (đúng, có nguyên nhân nhưng thiếu cách sửa); q16-wiki 0.5 (đúng, thiếu cách khôi phục); q09-flat 0.5 — điểm hợp lý (thiếu ý thứ 3) nhưng **lý do của judge sai**: nó gọi câu "arrangement may not be optimal" là "unverified" trong khi câu đó có ở `basics-map-mode` dòng 161 → judge chấm theo reference chứ không theo tài liệu, phạt câu trả lời dài/thêm chi tiết đúng. Thiên lệch có thể có khi judge = generator: tự ưu tiên văn phong của chính mình (Panickssery et al. 2024), ưu tiên/phạt câu dài (Zheng et al. 2023), và dễ dãi với các câu từ chối đúng mẫu.
5. **Bootstrap 95% (1000 lần, 25 câu):** agentic − flat = +4 pp [+0, +10] (chạm 0 → chưa đủ bằng chứng); hybrid − flat = −10 pp [−22, +2] (chứa 0); graph − flat = −16 pp [−32, −2]; wiki − flat = −30 pp [−48, −12]; flat − closed_book = +58 pp [+42, +72]. Với 25 câu, chỉ chênh lệch cỡ ≥ 15–20 pp mới có ý nghĩa.

**Giới hạn:** 25 câu, chạy một lần, judge cùng model với generator; model Flash-Lite (yếu hơn model mặc định của lab) nên graph/wiki dễ "abstain" khi ngữ cảnh nhiễu; giá là giá niêm yết trả phí áp lên token thật do API báo, còn thực tế chạy free tier; latency trung bình bị nhiễu bởi retry quota (dùng median); thời gian LLM của index wiki bị thổi phồng bởi thời gian chờ retry.

## 8. Khuyến nghị

Với một bộ tài liệu SDK thật của công ty, tôi sẽ chọn **flat RAG với `heading_chunks` + BM25 làm mặc định, và bật agentic loop cho câu nhiều phần / bao quát**: trên corpus này flat đạt 94% với 1 lời gọi và 0.00047 USD/câu, agentic +4 pp (CI chạm 0) với giá ×1.7 và median latency ×9. Wiki **không** đáng làm hệ thống trả lời (64%, đắt hơn flat mỗi câu) nhưng **đáng chạy như một bước lint** (0.14 USD một lần): nó là hệ thống duy nhất phát hiện mâu thuẫn PDF (q11) — nên đưa các dòng `CONFLICT:` vào ngữ cảnh của flat/agentic. Knowledge graph cần sửa trước khi đáng tiền: thêm quan hệ phủ định ("no dependency"), lọc evidence từ menu điều hướng, và trong hybrid giữ chunk BM25 tốt nhất thay vì loại theo trang.
