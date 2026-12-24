# Deploy ResearchMate AI with Neon, Render and Vercel

Vercel serves the interface. It forwards requests for `/api/*`, `/plotly.js` and `/healthz` to FastAPI on Render. The backend stores PDFs, extracted text, vectors and analytics in Neon PostgreSQL. It rebuilds the in-memory Qdrant index when it starts.

**This setup is for one workspace.** Anyone with the password can read the papers, change the library and use the Gemini quota. Keep the password and API key private.

## 1. Connect Neon PostgreSQL

In the [Neon console](https://console.neon.tech/), open your project and select **Connect**. Use the pooled PostgreSQL connection string for the intended database and branch. Keep its SSL settings. This is a secret. Store it only on the backend.

For local development you can use the same `DATABASE_URL` in your ignored `.env`. A local server using that URL shares the cloud library. Stop other instances before editing it. Leave `DATABASE_URL` empty for a separate local SQLite library. Switching databases leaves existing files in place and starts with the contents of the selected database.

## 2. Deploy FastAPI on Render

1. [Create a Render Blueprint](https://render.com/deploy?repo=https://github.com/Tauqueer-Alam/ResearchMate-AI-RAG-Based-Research-Paper-Analysis-Knowledge-Assistant) from the repository. When using a fork, select your own repository in Render instead. Enter the Neon connection string for `DATABASE_URL`. The Blueprint creates a single free web service. If the service already exists, update `DATABASE_URL` in its **Environment** tab.
2. Open the web service and wait for the first successful deploy. Copy its HTTPS address ending in `.onrender.com`. Opening `/healthz` on that address should return `{"status":"ok"}`.
3. In the web service's **Environment** tab, find the generated `WORKSPACE_PASSWORD`. The username is `researcher`.
4. To enable Gemini, add `GEMINI_API_KEY` to the Render web service's environment and save. You can also set `GEMINI_MODEL` to an available model. The key belongs only on the backend. Without it, the app quotes local passages.

[Render's free tier](https://render.com/docs/free) can sleep after 15 minutes without traffic, so the first request may be slow. Your papers remain in Neon while the web service sleeps.

## 3. Connect the Vercel interface

1. In [Vercel](https://vercel.com/new), import the same GitHub repository. Use the repository root and the **Other** framework preset. Keep the settings from `vercel.json`.
2. Add the environment variable `RENDER_ORIGIN`. Paste your own service's HTTPS address without a path. Check the hostname carefully because this server receives your sign-in and PDF uploads.
3. Deploy. The build script copies only the browser assets and creates the proxy routes. If you change the Render address later, update the variable and redeploy Vercel.
4. Open the Vercel address. Use `researcher` and the generated password when prompted. Try a small PDF and ask “Summarize the whole PDF”. Click a citation to verify the page link. A private browser window should require the password again.

## What runs on the free backend

The default cloud install uses `requirements.txt`, BM25, word vectors, embedded Qdrant, Gemini when configured, and manual evaluation. It uses one worker to keep the search index consistent. Neural embeddings, semantic splitting with MiniLM, cross-encoder ranking and RAGAS require more memory. To use those, choose an instance with enough memory and change the build command to install `requirements-ai.txt` with CPU PyTorch. Set `EMBEDDINGS=neural`, `SEMANTIC_CHUNKING=true` and `RERANK=true` before importing papers. See [the model setup](../README.md#enable-gemini-and-neural-retrieval).

If an upload or long-running request exceeds a proxy limit, open the protected Render address directly and try a smaller batch. It serves the same interface and uses the same database.
