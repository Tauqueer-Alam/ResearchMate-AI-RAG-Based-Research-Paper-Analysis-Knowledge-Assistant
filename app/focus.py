"""Limit a question to the PDF pages or numbered units the reader requested."""
import re

# Accept 'unit II', 'Chapter 3' and 'pages 4-6'. PDF page numbers start at 1.
NUMBER = r"(?:\d{1,5}|[ivxlcdm]{1,12})\b"
LOCATION = re.compile(
    rf"\b(pages?|units?|chapters?)\s*(?:no\.?\s*|number\s*|[:#-]\s*)?({NUMBER})"
    rf"(?:\s*(-|–|—|to|through|and)\s*({NUMBER}))?", re.I)
HEADING = re.compile(rf"\b(unit|chapter)\s*[:#-]?\s*({NUMBER})", re.I)


def number(value):
    if value.isdigit():
        return int(value)
    # A smaller Roman digit before a larger one is subtracted, as in IV.
    digits = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100, "D": 500, "M": 1000}
    total = previous = 0
    for letter in reversed(value.upper()):
        digit = digits[letter]
        total += -digit if digit < previous else digit
        previous = digit
    return total


def select_pages(question, papers):
    """Return None for ordinary searches, or a set of allowed page numbers per paper."""
    requested = {}
    for match in LOCATION.finditer(question):
        kind, start, separator, end = match.groups()
        kind = kind.lower().rstrip("s")
        first = number(start)
        last = number(end) if end else first
        ranges = requested.setdefault(kind, [])
        if separator and separator.lower() == "and":
            ranges.extend([(first, first), (last, last)])
        else:
            ranges.append((first, last))
    if not requested:
        return None

    selected = {}
    for paper in papers:
        selected[paper.id] = set()
        sections = {}
        for chunk in paper.chunks:
            # A unit continues across pages until the next unit heading.
            if chunk.page == sections.get("page"):
                continue
            sections["page"] = chunk.page
            heading = HEADING.search(chunk.text[:100])
            if heading:
                kind = heading[1].lower()
                if kind == "chapter":
                    sections.pop("unit", None)
                sections[kind] = number(heading[2])
            # "Pages 2 and 4 in Unit I" must also satisfy the unit constraint.
            if all(any(start <= sections.get(kind, -1) <= end for start, end in ranges)
                   for kind, ranges in requested.items()):
                selected[paper.id].add(chunk.page)
    return selected


def wants_summary(question):
    """Distinguish 'explain page 3' from 'which method is used on page 3?'."""
    remaining = LOCATION.sub(" ", question.lower())
    remaining = re.sub(r"\b\d+\s+(?:bullet )?(?:points|sentences|words|lines|paragraphs)\b", "", remaining)
    words = set(re.findall(r"\w+", remaining))
    generic = set("""summarize summarise summary overview explain describe show tell give provide
        what s is are which on in for from of the this these that and to about me please
        can could you a brief short detailed simple words points bullet list key main ideas
        say says does contain contains covered discussed notes pdf paper document whole full
        only just read entire written there""".split())
    return words <= generic
