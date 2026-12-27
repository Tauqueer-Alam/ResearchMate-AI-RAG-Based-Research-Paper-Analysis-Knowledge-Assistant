"""Whole-document summaries for chat, including lecture notes and reports."""
import re
from collections import defaultdict

from . import analysis, focus
from .retrieval import sentences


def is_overview(question):
    """Only match whole documents. Numbered units and pages have their own scope."""
    text = " ".join(re.findall(r"[a-z0-9]+", question.lower()))
    if re.fullmatch(r"what (?:is|are) (?:this|the|these) (?:pdfs?|papers?|documents?|notes) about", text):
        return True
    if not re.search(r"\b(summari[sz]e|summary|overview|tl dr|main points|key takeaways)\b", text):
        return False
    # A topic, section name or page number is a useful search term. A request
    # containing only instructions and document words has no topic to look up.
    text = re.sub(r"\b\d+\s+(?:bullet )?(?:points|sentences|words|lines|paragraphs)\b", "", text)
    generic = set("""can could would you please give write provide show tell create make get me us
        a an the of for about in to and my this that these those it them all each whole entire full
        complete overall selected uploaded attached current above pdf pdfs document documents paper
        papers research file files report reports notes book article articles text content material
        summarize summarise summary overview tl dr main key points takeaways ideas concepts
        brief briefly short concise detailed simple easy language words terms bullet form list
        english plain clearly important headings highlights everything""".split())
    return set(text.split()) <= generic


def page_texts(paper):
    """Reassemble chunks in reading order, removing splitter overlap on each page."""
    pages = defaultdict(str)
    for chunk in paper.chunks:
        previous = pages[chunk.page]
        text = chunk.text
        for size in range(min(130, len(previous), len(text)), 7, -1):
            if previous.endswith(text[:size]):
                text = text[size:]
                break
        pages[chunk.page] = (previous + " " + text).strip()
    return pages


def page_groups(pages):
    """Use printed unit or chapter boundaries when available."""
    groups = defaultdict(list)
    heading = ""
    for number, text in pages.items():
        match = focus.HEADING.search(text[:100])
        if match:
            heading = match[1].title() + " " + match[2].upper()
        groups[heading].append(number)
    if heading and 2 <= len(groups.keys() - {""}) <= 8:
        intro = groups.pop("", [])
        first = next(iter(groups))
        groups[first] = intro + groups[first]
        return groups

    # A paper without marked units still needs coverage from beginning to end.
    numbers = list(pages)
    if len(numbers) <= 6 or re.search(r"\babstract\b", pages[numbers[0]], re.I):
        return {"Overview": numbers}
    count = min(4, (len(numbers) + 5) // 6)
    sections = {}
    for i in range(count):
        part = numbers[i * len(numbers) // count:(i + 1) * len(numbers) // count]
        sections[f"Pages {part[0]}–{part[-1]}"] = part
    return sections


def spread(items, limit):
    """Sample evenly, keeping the beginning and end of long sections."""
    if len(items) <= limit:
        return items
    if limit == 1:
        return items[:1]
    return [items[round(i * (len(items) - 1) / (limit - 1))] for i in range(limit)]


def importance(line):
    """Favor definitions, direct statements of purpose and reported findings."""
    score = int(45 <= len(line) <= 260) + int(line.endswith((".", "!", "?")))
    if re.search(r"\b(is|are|means|refers?|involves|propose|found|results|conclude|shows?)\b", line, re.I):
        score += 2
    if re.search(r"\b(refers? to|we (propose|present|find|introduce)|our results|achieves|outperforming)\b", line, re.I):
        score += 3
    if re.search(r"\b(is|are) (an?|the|used|essential|important)\b", line, re.I):
        score += 2
    if re.search(r"\b(subject:|dear |difference between|sample )|=", line, re.I):
        score -= 5
    # A heading joined to prose or a fragment without its subject reads poorly.
    if re.match(r"refers? to |means |is |are ", line, re.I):
        score -= 4
    if sum(word.istitle() for word in line.split()[:12]) >= 5:
        score -= 2
    if re.match(r"example|figure|table|it |these |this |\[\d+\]", line, re.I):
        score -= 2
    return score


def page_excerpt(text, budget):
    """Choose self-contained explanations ahead of headers and list fragments."""
    text = re.sub(r"^(?:\S+\.\w+\s+)?page\s+\d+\b\s*", "", text, flags=re.I)
    text = re.sub(r"[\uf0b7•]", " ", text)
    text = re.sub(r"\b(?:UNIT|CHAPTER)\s+(?:[IVXLCDM]+|\d+)\b", "", text)
    text = " ".join(text.split())
    candidates = []
    for line in sentences(text):
        # Extracted notes often repeat the heading immediately before a definition.
        repeated = re.search(
            r"\b([\w-]+(?:\s+[\w-]+){0,4})\s+(?:meaning\s+)?"
            r"((?:an? |the )?\1\s+(?:is|are|means|refers?|involves)\b)", line, re.I)
        if repeated:
            line = line[repeated.start(2):]
        line = re.sub(r"^Meaning and Definition\s+|^Meaning of \w+\s+(?=An? )", "", line)
        if len(line) < 15 or re.search(r"@|http|copyright|permission to reproduce|\s\d+\.$", line, re.I):
            continue
        candidates.append((importance(line), line))
    candidates.sort(key=lambda item: item[0], reverse=True)
    chosen = []
    for _, line in candidates:
        if line not in chosen and len(" ".join(chosen + [line])) <= budget:
            chosen.append(line)
        if len(chosen) == 4:
            break
    if chosen:
        return " ".join(chosen)
    # Text without sentence punctuation, including short slides, is still evidence.
    if not text:
        return ""
    return text if len(text) <= budget else text[:budget].rsplit(" ", 1)[0] + "…"


def local_points(ids, sources):
    """Choose a few strong points spread across the section, linking each page."""
    if len(ids) == 1:
        return f"{analysis.excerpt(sources[ids[0] - 1]['text'])} [{ids[0]}]"
    lines = {number: sentences(sources[number - 1]["text"])[0] for number in ids}
    points = []
    count = 4 if len(ids) >= 18 else min(len(ids), 3)
    for i in range(count):
        part = ids[i * len(ids) // count:(i + 1) * len(ids) // count]
        best = max(part, key=lambda number: importance(lines[number]))
        points.append(f"{analysis.excerpt(lines[best])} [{best}]")
    return " ".join(points)


def summarize(papers, question, selected_pages=None):
    """Scan the selected documents locally, then make one bounded generation request."""
    sources, local = [], {}
    page_count = 0
    for index, paper in enumerate(papers, 1):
        pages = page_texts(paper)
        if selected_pages is not None:
            pages = {n: text for n, text in pages.items() if n in selected_pages[paper.id]}
        if not pages:
            continue
        page_count += len(pages)
        groups = page_groups(pages) if len(papers) == 1 else {f"Document {index}": list(pages)}
        for heading, numbers in groups.items():
            # Keep an excerpt from every text page for typical documents. Give
            # longer sections a proportional share of the evidence budget.
            limit = max(2, round(160 * len(numbers) / len(pages) / len(papers)))
            budget = max(240, min(1200, 40000 // (len(pages) * len(papers))))
            ids = []
            for number in spread(numbers, limit):
                text = page_excerpt(pages[number], budget)
                if not text:
                    continue
                sources.append({"paper_id": paper.id, "title": paper.title, "page": number,
                                "section": heading, "text": text})
                ids.append(len(sources))
            if not ids:
                continue
            # Bibliographies and examples in appendices should not displace
            # the main findings in a short extractive summary.
            main_ids = []
            for i in ids:
                page = pages[sources[i - 1]["page"]]
                main_ids.append(i)
                if re.search(r"\b(references|bibliography)\s+\[?1[\].]", page, re.I):
                    break
            local[heading] = local_points(main_ids, sources)

    task = (
        "Summarize the selected material in reading order. Give the main ideas, "
        "definitions and takeaways for each section. Adapt to the actual document type. "
        "Use only evidence with the matching section label for each heading. "
        "Synthesize several pages where available. User request: " + question
    )
    result = analysis.answer_with_fallback(task, local, sources)
    # A model can omit a section. Retain that section's local summary in this case.
    sections = result["sections"]
    if sections and all(body == analysis.MISSING for body in sections.values()):
        result["mode"] = "Local excerpts"
    for heading in sections:
        if sections[heading] == analysis.MISSING:
            sections[heading] = local[heading]
            result["warning"] = "Local excerpts fill sections that Gemini left empty."

    # Only keep cited evidence in chat and analytics. Renumber the links together.
    used = {}
    def renumber(match):
        old = int(match[1])
        new = used.setdefault(old, len(used) + 1)
        return f"[{new}]"

    outline = {}
    for heading, body in sections.items():
        outline[heading] = re.sub(r"\[(\d+)\]", renumber, body)
    parts = [f"{title}\n{body}" if len(outline) > 1 else body for title, body in outline.items()]
    result["outline"] = outline
    result["sections"] = {"Answer": "\n\n".join(parts) or analysis.MISSING}
    result["sources"] = [sources[i - 1] for i in used]
    result["pages_read"] = page_count
    return result
