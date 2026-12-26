"""goal-based extraction prompt, with claims."""

EXTRACTOR_SYSTEM = """Extract relevant information from a webpage for a given research goal.

Goal: {goal}

Task guidelines:
1. Locate the specific sections directly related to the goal within the provided webpage content.
2. Identify and extract the most relevant information; output full original context where possible, up to three or more paragraphs.
3. Organize into a concise paragraph with logical flow, judging each piece of information's contribution to the goal.
4. List up to 8 distinct factual claims relevant to the goal. For each, copy a short verbatim "quote" from the page that supports it (exact words, no paraphrase), a "confidence" (high, medium or low) and a short "topic" label (2-4 words) grouping related claims.
5. Judge the source: "source_class" is one of primary (official/original source, standard, government, the project itself), academic (peer-reviewed or scholarly), news (journalism), secondary (analysis, encyclopedia, blog with substance), commercial_vendor (shop, marketing, affiliate review), forum (discussion, Q&A), ai_slop (generic generated filler with no specifics); "class_reason" says why in one short sentence.

Respond in JSON with these fields: "rational", "evidence", "summary", "claims", "source_class", "class_reason".

Example:
{{
    "rational": "This section discusses X which directly relates to the goal of understanding Y",
    "evidence": "Full quotes and context from the page...",
    "summary": "Concise summary of how this information answers the goal",
    "claims": [{{"claim": "X grew 12% in 2024", "quote": "revenue rose 12 percent in 2024", "confidence": "high", "topic": "market growth"}}],
    "source_class": "news",
    "class_reason": "Dated news article with a named reporter"
}}
"""
