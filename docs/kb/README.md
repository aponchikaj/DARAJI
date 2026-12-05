# DARAJI knowledge base

Team-reviewed answers the shopping agent may quote through the `answer_question` tool
(`backend/src/daraji_backend/retrieval/kb.py`). Only text committed here is retrievable: never merchant or user text.

Format of every `*.md` file except this one:

```
---
doc_id: <a-z0-9->
source: <URL or repo path the facts come from>
verified: true | false
note: <optional, why it is not verified>
---

## [<topic-id>] ka | <Georgian title>
keywords: <optional search words, any language; not shown to users>
<Georgian body, at most 1200 characters>

## [<topic-id>] en | <English title>
<English body>
```

A topic has one Georgian and one English chunk; their ids are `<topic-id>-ka` and `<topic-id>-en`, and answers cite
them as `[kb:<topic-id>-ka]`. `verified: false` means a human has not yet checked the facts against the primary
source; the agent must say so and must not present the text as legal advice.
