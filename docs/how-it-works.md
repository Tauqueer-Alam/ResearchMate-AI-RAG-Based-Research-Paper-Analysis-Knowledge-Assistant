# Follow one question through ResearchMate

Start with the question “How much did solar efficiency increase?” Suppose page two of a paper contains “Solar efficiency increased by 12 percent.” The app first looks for evidence, then uses that evidence to answer. This pattern is called retrieval-augmented generation, or RAG.

## 1. Read the PDF

Open [app/ingest.py](../app/ingest.py). `read_pdf` extracts metadata and the text of each page with PyMuPDF. `split_page` divides the text into small, overlapping pieces called chunks. A chunk always belongs to one physical PDF page. This lets the app link to page two even if a journal uses different printed page numbers.

`make_paper` gives each chunk an embedding, a list of numbers used for comparing text. The SQL database keeps the original PDF, the chunks and their embeddings. The search index can be rebuilt from these records.

## 2. Find the passages

Start with `chat` in [app/main.py](../app/main.py), then open `retrieve` in [app/retrieval.py](../app/retrieval.py). If you chose two papers, both keyword and vector retrieval operate inside that set.

| Technique | Where to look | What happens |
| --- | --- | --- |
| Recursive splitting | `ingest.split_page` | LangChain cuts a page into pieces of up to 900 characters with up to 130 characters of overlap. |
| Semantic chunking | `ingest.split_page` | Optional. A low cosine similarity between adjacent sentences starts a new group once the current group is long enough. Use neural embeddings for semantic similarity. |
| Vector search | `embeddings.embed`, `retrieval.retrieve` | Qdrant ranks chunks by cosine similarity. Neural mode uses Sentence Transformers MiniLM. Simple mode hashes words into a fixed-size vector. |
| Hybrid search | `retrieval.retrieve` | BM25 rewards keyword matches, including technical terms and numbers. Its normalized scores are combined with vector scores. |
| Multi-query retrieval | `retrieval.queries` | Rules expand common terms like RAG or methodology into up to three queries. Each passage keeps its best score. |
| Reranking | `embeddings.reranker` | An optional cross-encoder reads a question and each of up to 25 candidate passages together. |
| Maximal marginal relevance | `retrieval.diverse_results` | MMR balances search score with how similar a passage is to those already chosen. It selects up to six passages. |
| Contextual compression | `retrieval.compress` | For long passages the app keeps a short window near a sentence with matching keywords. |
| Conversational retrieval | `retrieval.queries`, `analysis.generate` | Short follow-ups can reuse the previous question. Gemini also receives up to four previous turns. The conversation resets on a page reload. |
| RAGAS | `metrics.ragas_score` | On request, [RAGAS faithfulness](https://docs.ragas.io/en/stable/concepts/metrics/available_metrics/faithfulness/) breaks a response into claims and checks each one against the retrieved passages. |

## 3. Build an answer

[app/analysis.py](../app/analysis.py) assigns a number to each passage. Gemini returns claims with these numbers. The server checks that every cited ID exists and looks up its title and page. The number validates the source link. It cannot guarantee that an interpretation is correct.

For example, `Solar efficiency increased by 12 percent. [1]` links to the page stored for passage 1. When no key is configured, the app selects matching sentences directly. If it cannot find suitable evidence, it says so.

The summary and comparison routes search the full set of stored chunks for sentences about objectives, methods, findings and limitations. They pass the chosen evidence to Gemini when available. The comparison table always keeps local evidence accessible alongside the synthesis.

When you ask chat to “summarize the whole PDF”, [app/overview.py](../app/overview.py) reads the selected documents in page order. A broad request has no topic to look up. The app groups text by unit, chapter or page range and chooses representative excerpts across the document. For long documents it spaces the samples across sections to limit the Gemini request size. The page count shows how many text pages were scanned locally. Only the cited excerpts appear under Sources. If Gemini is unavailable, the app provides local excerpts from each section. A more specific request such as “summarize unit 1” still uses regular search.

## 4. Measure the result

[app/metrics.py](../app/metrics.py) calculates paper-level retrieval quality. If the retriever found A, B and C and you marked B and D relevant, B is the single correct hit.

- Precision is 1 divided by 3, or 33%. It measures the share of retrieved papers that were relevant.
- Recall is 1 divided by 2, or 50%. It measures the share of relevant papers that were found.
- Faithfulness measures the share of claims supported by the evidence. A high score can coexist with low recall. Check the label to distinguish a human score from a RAGAS score.
- Latency measures elapsed server time for retrieval and answer generation. It excludes the later evaluation call.

Pandas averages available scores for the last 100 questions. Missing reviews stay blank. The Plotly chart displays measured latency, oldest question first.

## 5. Find your way around the code

- [app/database.py](../app/database.py) defines the SQL tables with SQLAlchemy. [app/schemas.py](../app/schemas.py) validates incoming data with Pydantic.
- [static/index.html](../static/index.html) holds the page frame. [static/style.css](../static/style.css) controls colors, spacing and phone layouts.
- [static/app.js](../static/app.js) switches pages. [static/library.js](../static/library.js) manages uploads and filters. [static/research.js](../static/research.js) handles chat, comparison and evaluation.
- [tests/test_api.py](../tests/test_api.py) provides working examples of requests. The [API explorer](http://127.0.0.1:8000/docs) lets you try requests from a browser.

## Example papers

The [example importer](../app/examples.py) uses these public arXiv PDFs. It records short author credits and publication years for easier browsing. The files are downloaded into local data and excluded from version control.

- [Attention Is All You Need](https://arxiv.org/abs/1706.03762)
- [Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks](https://arxiv.org/abs/2005.11401)
- [Deep Residual Learning for Image Recognition](https://arxiv.org/abs/1512.03385)
- [BERT](https://arxiv.org/abs/1810.04805)
- [Denoising Diffusion Probabilistic Models](https://arxiv.org/abs/2006.11239)
- [Dense Passage Retrieval for Open-Domain Question Answering](https://arxiv.org/abs/2004.04906)
- [An Image Is Worth 16x16 Words](https://arxiv.org/abs/2010.11929)
- [Adam](https://arxiv.org/abs/1412.6980)

## Interface assets

The frontend bundles [Inter](../static/inter-LICENSE.txt) and a subset of [Lucide icons](../static/lucide-LICENSE.txt). The [illustration notes](illustration.md) include the original image prompt.
