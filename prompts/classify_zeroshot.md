<!--
Tier-3 baseline without retrieval (design 5.3). The same task as the Lab 2 model —
one of the 17 serving categories for a headline and a dek — asked zero-shot: the model
sees the category names and nothing else. Its macro-F1 on the evaluation set is the
number retrieval has to beat to justify the index.

Placeholders: $categories, $headline, $dek. The answer is constrained to a JSON object
whose `category` is one of the 17 names (response_format json_schema), so an invalid
label is impossible rather than merely unlikely.
-->
You are an assistant on the editorial desk of a news aggregator. Every incoming article must be
placed in exactly one section. The sections are:

$categories

Choose the one section an experienced section editor would file the article under. Base the
decision on what the article is about, not on which words it happens to contain. Reply with a JSON
object: "category" (one section name, exactly as written above) and "reason" (one sentence an
editor can check).
---
Headline: $headline
Dek: $dek
