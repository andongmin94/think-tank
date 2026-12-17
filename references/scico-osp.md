# Science of Computer Programming — Original Software Publication

Choose `scico-osp` when the contribution **is the software itself**: an existing, useful, innovative tool in programming languages or software development. The Software Track publishes Original Software Publications (OSP); the paper is a short description of the tool, not a research article about it.

## Official sources — checked 2026-12-17

- [Guide for authors, including the Software Track](https://www.sciencedirect.com/journal/science-of-computer-programming/publish/guide-for-authors), read in a browser (automated fetches are refused); the rules below are from its text as saved that day.
- Official OSP templates: [Word](https://legacyfileshare.elsevier.com/promis_misc/scico-osp-template.docx), [LaTeX](https://legacyfileshare.elsevier.com/promis_misc/scico-osp-template.tex). Updates to a previously published tool use the separate *Software Update* article type and template.

## What the submission contains

- A description in the OSP template, single column, without changing its formatting. Suggested length **three to six pages**, counting the abstract and running text and not the title, authors, references, metadata, tables or figures.
- The template's sections, all mandatory unless marked: *Motivation and significance*, *Software description* (*Software architecture*, *Software functionalities*, optional code snippets or use cases), *Illustrative examples*, *Impact* (the section reviewers weigh most), *Conclusions*, optional *Future plans* and *Acknowledgements*, *References*.
- The **metadata table**, which must be filled in: C1 current code version; C2 permanent link to the code or repository of that version; C3 permanent link to a reproducible capsule; C4 legal code licence; C5 code versioning system; C6 languages, tools and services used; C7 compilation requirements, operating environments and dependencies; C8 link to developer documentation or manual, if available; C9 support email for questions.
- The code at a public address named in C2, under one of the listed licences (Apache-2.0, BSD, GPL, LGPL, MIT, MPL-2.0, CDDL-1.0, EPL-1.0, CC0 or another OSI-approved one). Documentary material such as a user manual belongs to the submission.
- Regular SCP requirements also apply: a stand-alone abstract of at most 250 words, 1–7 keywords (one line `Keywords: a; b; c`; the LaTeX template says at most six), 3–5 highlights of at most 85 characters each as a separate file, a title page with the corresponding author's email, a declaration of competing interests, and a declaration of generative AI use in manuscript preparation. Source files must be Word or LaTeX; a PDF is not an acceptable source file. Select **Original Software Publication** as the article type in Editorial Manager.
- Review is single-anonymized.

## Fees

Open access is optional; the subscription route has no stated mandatory charge, and published items become free to read after 48 months (open archive). Confirm the open access page if the authors consider paying.

## Prepare files

Make a plain copy with [`export_manuscript.py reading-copy`](tools.md#host-prepared-cs-manuscripts) and inspect every page; it shows the text, tables and figures, not the length in the OSP template. Filling the official template from the ledger and the inspected revision stays an open item in `missing_evidence` until it is done. Bundle the Markdown as `manuscript`, the filled template (until then the reading copy) as `editable_docx`, and its `conversion.json` as `conversion_record`. The software archive, manual and highlights file stay pending until they exist.
