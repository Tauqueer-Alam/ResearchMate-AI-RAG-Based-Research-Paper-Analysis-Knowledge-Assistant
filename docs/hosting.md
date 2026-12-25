# Deploy ResearchMate AI with Neon, Render and Vercel

Vercel serves the interface. It forwards requests for `/api/*`, `/plotly.js` and `/healthz` to FastAPI on Render. The backend stores PDFs, extracted text, vectors and analytics in Neon PostgreSQL. It rebuilds the in-memory Qdrant index when it starts.

**Public guest mode** gives each browser profile a separate workspace on the site. An HTTP-only cookie grants access. Anyone sharing the same browser profile can open that library. Keep original PDFs because lost cookies cannot be recovered. Guest sessions expire after 30 days of inactivity. A periodic cleanup runs on library visits. Visitors can also clear their data in Settings.

Guest data uses separate `guest_` tables and an independent Qdrant index. The original private library stays in its existing tables. Public limits include 15 papers, 25 MB and 1,200 chunks per guest, with 150 MB of PDF storage and 6,000 chunks across the service. The app allows up to 10 AI actions per guest and 100 across the service per UTC day. Provider limits and charges still apply. Keep one worker and review your provider's billing limits before promoting the site.

## 1. Connect Neon PostgreSQL

In the [Neon console](https://console.neon.tech/), open your project and select **Connect**. Use the pooled PostgreSQL connection string for the intended database and branch. Keep its SSL settings. This is a secret. Store it only on the backend.

For local development you can use the same `DATABASE_URL` in your ignored `.env`. A local server using that URL shares the cloud library. Stop other instances before editing it. Leave `DATABASE_URL` empty for a separate local SQLite library. Switching databases leaves existing files in place and starts with the contents of the selected database.

## 2. Deploy FastAPI on Render

1. [Create a Render Blueprint](https://render.com/deploy?repo=https://github.com/Tauqueer-Alam/ResearchMate-AI-RAG-Based-Research-Paper-Analysis-Knowledge-Assistant) from the repository. When using a fork, select your own repository in Render instead. Enter the Neon connection string for `DATABASE_URL`. The Blueprint creates a single free web service. If the service already exists, update `DATABASE_URL` in its **Environment** tab.
2. The Blueprint selects Docker. For an existing Python service, change the runtime in **Settings → Build → Source** to **Docker**, using `./Dockerfile` and the repository root as the context. Set `EMBEDDINGS=onnx`, `SEMANTIC_CHUNKING=true`, and `RERANK=true`. Wait for a successful deploy. Copy the HTTPS address ending in `.onrender.com`. Opening `/healthz` there should return `{"status":"ok"}`.
3. The Blueprint sets `PUBLIC_GUESTS=true` so visitors can start immediately. For a personal deployment, set it to `false` and configure a strong `WORKSPACE_PASSWORD` on Render. Private mode uses the username `researcher`.
4. To enable Gemini, add `GEMINI_API_KEY` to the Render web service's environment and save. You can also set `GEMINI_MODEL` to an available model. The key belongs only on the backend. Without it, the app quotes local passages.

[Render's free tier](https://render.com/docs/free) can sleep after 15 minutes without traffic, so the first request may be slow. Your papers remain in Neon while the web service sleeps.

## 3. Connect the Vercel interface

1. In [Vercel](https://vercel.com/new), import the same GitHub repository. Use the repository root and the **Other** framework preset. Keep the settings from `vercel.json`.
2. Add the environment variable `RENDER_ORIGIN`. Paste your own service's HTTPS address without a path. Check the hostname carefully because this server receives your sign-in and PDF uploads.
3. Deploy. The build script copies only the browser assets and creates the proxy routes. If you change the Render address later, update the variable and redeploy Vercel.
4. Open the Vercel address. Try a small PDF and ask “Summarize the whole PDF”. Click a citation to verify the page link. A fresh private browser window should show an empty guest library.

## What runs on the free backend

The hosted Docker image installs `requirements-render.txt`. It uses BM25 and MiniLM embeddings with embedded Qdrant, then a small cross-encoder ranks the passages. The image downloads checksum-verified [MiniLM](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2) and [MS MARCO](https://huggingface.co/cross-encoder/ms-marco-MiniLM-L-2-v2) ONNX models at build time. It prepares the three public samples and runs an offline retrieval and RAGAS test. Uploaded documents stay in Neon. A single process keeps the search index consistent.

Changing the embedding model rebuilds stored vectors at startup. Semantic chunking groups sentences during import, so existing papers keep their original passage boundaries. The hosted default is `gemini-3.1-flash-lite`. With a Gemini key, **Run RAGAS** scores faithfulness on demand. Selecting the relevant papers supplies the reference set for precision and recall. Gemini can time out or hit quota limits even when all three features are enabled. If that happens, chat shows local excerpts with page links.

If an upload exceeds a proxy limit, try a smaller batch. Share only the Vercel address with visitors. The Render address has its own browser cookies and opens a separate guest library.
