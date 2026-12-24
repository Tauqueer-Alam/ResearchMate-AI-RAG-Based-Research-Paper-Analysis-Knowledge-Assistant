"""Paper-level retrieval metrics and optional claim-level RAGAS evaluation."""
import asyncio
import json
import math
import re

import pandas as pd
import plotly.graph_objects as go

from . import analysis


def grade(run, relevant):
    retrieved = {s["paper_id"] for s in run.sources}
    expected = set(relevant)
    hits = len(retrieved & expected)
    run.relevant = sorted(expected)
    run.precision = hits / len(retrieved) if retrieved else 0
    run.recall = hits / len(expected)


def ragas_score(run):
    from ragas.llms.base import InstructorBaseRagasLLM
    from ragas.metrics.collections import Faithfulness

    class GeminiJudge(InstructorBaseRagasLLM):
        """RAGAS provides the evaluation prompt and a Pydantic response type."""
        def generate(self, prompt, response_model):
            schema = json.dumps(response_model.model_json_schema())
            instructions = "Return only a JSON object matching this schema: " + schema
            return response_model.model_validate(analysis.gemini_json(instructions, prompt))

        async def agenerate(self, prompt, response_model):
            return await asyncio.to_thread(self.generate, prompt, response_model)

    metric = Faithfulness(llm=GeminiJudge())
    result = asyncio.run(metric.ascore(
        user_input=run.question,
        response=re.sub(r"\[\d+\]", "", run.answer),
        retrieved_contexts=[s["text"] for s in run.sources],
    ))
    score = float(result.value)
    if not math.isfinite(score) or not 0 <= score <= 1:
        raise ValueError("No score")
    return score


def aggregate(runs):
    if not runs:
        return {"averages": {}, "chart": None}
    names = ["precision", "recall", "faithfulness", "latency_ms"]
    table = pd.DataFrame([{n: getattr(r, n) for n in names} for r in runs], dtype=float)
    # Missing labels are unknown, so they must not be counted as zero.
    means = {n: float(table[n].mean()) if table[n].count() else None for n in names}
    fig = go.Figure(go.Scatter(
        x=list(range(1, len(runs) + 1)), y=table.latency_ms.tolist()[::-1],
        mode="lines+markers", fill="tozeroy", fillcolor="rgba(109,79,239,.08)",
        line={"color": "#704cec", "width": 3}, marker={"size": 8},
        hovertemplate="Question %{x} · %{y} ms<extra></extra>",
    ))
    fig.update_layout(height=225, margin=dict(t=15, r=20, b=35, l=60), template=None,
                      font=dict(family="Inter, sans-serif", color="#62677c"),
                      xaxis=dict(tickmode="linear", dtick=max(1, len(runs)//10), fixedrange=True),
                      yaxis=dict(rangemode="tozero", ticksuffix=" ms", gridcolor="#efeff6", fixedrange=True))
    return {"averages": means, "chart": fig.to_plotly_json()}
