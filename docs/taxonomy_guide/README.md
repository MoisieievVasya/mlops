# The editorial taxonomy guide

One page per serving category of [`conf/taxonomy.yaml`](../../conf/taxonomy.yaml). This is the
documented corpus of design 5.2 (checklist item 4): the text the tier-3 LLM assist retrieves from
when it explains a suggestion to an editor.

Each page has the same five parts, so a chunk taken from any of them is self-describing:

1. the raw desks of the archive that fold into the category;
2. what belongs here;
3. what does not, and where it goes instead;
4. how to decide the hard cases;
5. three canonical examples — real headlines from the **training window (2012–2016)**, never from
   the 2018+ hold-out the evaluation set is drawn from.

**Who changes it.** The guide is part of the taxonomy contract. Editing a page changes the corpus,
so the index has to be rebuilt (`make index`) and the change shows up as a new `corpus_sha256` on
every LLM run that follows. This file is not indexed; only the seventeen category pages are.

**Public.** Written for this project, MIT like the code. The canonical examples quote HuffPost
headlines from the News Category Dataset (CC BY 4.0).
