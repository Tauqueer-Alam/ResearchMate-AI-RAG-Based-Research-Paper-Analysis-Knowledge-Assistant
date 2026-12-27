# ResearchMate AI

[Open ResearchMate AI](https://researchmate-ai-sepia.vercel.app) and start a guest library without signing in. Upload text-based PDFs, search them, ask questions, follow citations to the original pages, and compare up to five papers.

### Try it without uploading a PDF

Open **Samples** in Paper Library. Choose **Dense Passage Retrieval** and click **Chat** to try “How does dense passage retrieval compare with BM25?” Click a citation to open the source page. Choose **Compare samples** to compare the three papers.

Guest mode loads three [ACL Anthology papers](output/pdf/README.md) once at server startup. They are read-only, use no guest upload space and stay separate from searches of your own PDFs. You can select both samples and personal papers in **Choose papers**. AI request limits still apply.

Each guest library is linked to this browser profile by a cookie. Keep your original PDFs. Clearing cookies, using another browser or opening a different domain starts a separate library. Guest libraries expire after 30 days of inactivity. Use **Settings → Clear guest library** to delete your data sooner.

The hosted setup uses Vercel for the interface, Docker on Render for FastAPI and Neon PostgreSQL for storage. Only the backend needs database credentials and the optional Gemini key. See [the hosting guide](docs/hosting.md) before deploying.

[Open the app](http://127.0.0.1:8000) · [Explore the API](http://127.0.0.1:8000/docs) · [Follow the code](docs/how-it-works.md)

[Deploy the API to Render](https://render.com/deploy?repo=https://github.com/Tauqueer-Alam/ResearchMate-AI-RAG-Based-Research-Paper-Analysis-Knowledge-Assistant) · [Deploy the interface to Vercel](https://vercel.com/new/clone?repository-url=https%3A%2F%2Fgithub.com%2FTauqueer-Alam%2FResearchMate-AI-RAG-Based-Research-Paper-Analysis-Knowledge-Assistant&env=RENDER_ORIGIN) · [Hosting guide](docs/hosting.md)

![ResearchMate library with eight example papers](docs/library.png)

## Run this workspace on Windows

This workspace has a virtual environment. If the app is already open, use the link above. To start it after closing it or restarting Windows, open PowerShell in the project folder and run

```
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

You can also use `.\start.ps1`. Leave the terminal open while using the app. Press Ctrl+C in that terminal to stop a foreground server. For an already running background server, use the server PID in Task Manager. Only run one copy at a time.

## Try the five main features

1. **Library** — Upload up to 15 PDFs per batch. Select a collection during upload. Click a title for its details or use the row menu to correct metadata. Search matches titles, authors, years, collections, filenames and phrases within passages.
2. **Research Chat** — Select papers and click **Ask AI**. Try “Summarize the whole PDF”, “Explain pages 2–4” or “Summarize Unit 1”. PDF pages start at 1, including the cover. Unit and chapter filters look for numbered headings near the top of each page, including Roman numerals. Click a citation to open the PDF. Expand **Sources** to check the evidence. Answers marked **Library details** use the saved record. For uploads, the year may come from the PDF creation date. You can correct it under **Edit details**.
3. **Summary** — Open a title and choose **Summarize**. Review the objective, methodology, findings and limitations. If the app finds no matching research sections, it creates a cited overview of the document.
4. **Comparison** — Select two to five papers and ask “Compare the selected papers” in chat, or open **Compare** for a side-by-side table. If Gemini omits a paper from its citations, the app falls back to local evidence from each paper.
5. **Analytics** — Click **Select relevant papers** beside a question. Mark every paper that should have been retrieved, including any that were missed. **Run RAGAS** saves all three scores in one request. The app calculates precision and recall from your selections, then asks Gemini to evaluate faithfulness. To keep an existing faithfulness score and avoid an API call, leave the optional manual field blank and click **Save review**.

## Set up a fresh copy

Use Python 3.12. From PowerShell in the project folder, run

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
.\.venv\Scripts\python.exe -m uvicorn app.main:app
```

On macOS or Linux, use `python3.12 -m venv .venv` and replace `.\.venv\Scripts\python.exe` with `.venv/bin/python`. Copy `.env.example` to `.env` if it does not already exist. The frontend needs no Node.js installation.

The basic setup uses SQLite, embedded Qdrant, word-feature vectors, BM25 and local excerpts. To load the eight optional [arXiv examples](docs/how-it-works.md#example-papers), stop the server, run `.\.venv\Scripts\python.exe -m app.examples` and restart. Examples import once per database. You can delete them individually. For an empty new library set `LOAD_EXAMPLES=false` before first use.

### Enable Gemini and neural retrieval

1. Get a [Gemini API key](https://aistudio.google.com/apikey) and set `GEMINI_API_KEY` in the local `.env`. Generation works with the basic dependencies. The model is configurable through `GEMINI_MODEL`. This project uses [Google's compatible chat endpoint](https://ai.google.dev/gemini-api/docs/openai).
2. For neural retrieval and automated grading, run `.\.venv\Scripts\python.exe -m pip install -r requirements-ai.txt`. This includes PyTorch and needs considerably more disk space.
3. Set `EMBEDDINGS=neural` to use MiniLM. Optionally set `RERANK=true` and `SEMANTIC_CHUNKING=true`. The first use downloads the models unless they are already cached. Set `HF_HUB_OFFLINE=1` only when those model files are available locally.
4. Restart the server. Check **Settings** to see the active options. Changing the embedding model rebuilds stored vectors. Changing the chunking option affects new imports. Reimport a paper to change its chunk boundaries.

With a configured key, questions, recent chat turns, paper titles and relevant excerpts are sent to Gemini for analysis. RAGAS sends the question, answer and evidence when you request scoring. API usage may incur costs. Clear the key and restart for local excerpts. Keep the key private and never commit `.env` or `data/`.

### Docker with PostgreSQL and Qdrant

The Dockerfile has two build targets. The default `hosted` image uses compact ONNX models, semantic chunking, cross-encoder reranking and RAGAS. Docker Compose selects the `local` target with PyTorch, PostgreSQL and Qdrant.

Install Docker with Compose. Stop the local app first. The local and Docker databases are separate. Compose reads settings from `.env`. For a new deployment set `POSTGRES_PASSWORD` to a long URL-safe value before creating the volume.

```sh
docker compose up --build
```

Open [ResearchMate](http://127.0.0.1:8000). Compose binds the web port to localhost. PostgreSQL and Qdrant use private service addresses and named volumes. The host `data/` directory supplies the optional examples and stores the container's model cache. Stop the services with `docker compose down`. Preserve the volumes to keep your database.

## Test and troubleshoot

```powershell
.\.venv\Scripts\python.exe -m pytest -q
node --test tests/library-startup.test.mjs
```

Tests use temporary SQLite storage, embedded Qdrant, small PDFs generated with PyMuPDF, and simulated model responses. The optional RAGAS test is skipped in the basic setup. Tests never use your key or your research library.

- **First answer is slow** — Neural models load on first use. CPU speed, paper count and Gemini availability affect latency.
- **Gemini cannot answer** — Check the key, configured model and network. The app retries transient server failures and labels the fallback as local excerpts. RAGAS leaves an unavailable score unmeasured.
- **Scanned or encrypted papers** — Run OCR or remove the password before importing. Each PDF is limited to 25 MB, 500 pages and two million extracted characters.
- **Moving this project** — Recreate the virtual environment on the destination machine. Back up `data/library.db` with the server stopped. It contains PDFs, metadata, embeddings and saved chat evaluations.

Local runs default to a personal library on localhost. Set `PUBLIC_GUESTS=true` before startup for separate guest libraries. Guest mode uses separate tables, so an existing personal library stays private. PDF metadata can be missing, and excerpts can miss context in figures, tables or complex layouts. Verify generated claims against the linked pages.
