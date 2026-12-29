# 컴퓨터교육학회논문지 (JKACE)

Venue `kace` · checked 2026-12-29 · explicit author selection only.

## Review manuscript

Use [the submission rules](https://journal.kace.re.kr/_common/do.php?a=html&b=42) and the [JAMS journal review form](https://kace.jams.or.kr/co/com/EgovMenu.kci?s_url=/po/community/freeBoard/boardView.kci&boarSequ=000000003213&bullScriSequ=000000134504&s_MenuId=MENU-000000000072212&accnId=AC0000000058). The Korean HWP for review and the final and conference forms are different. `python scripts/think_tank.py kace-form review.hwp` retrieves the checked Korean review form without overwriting a file. Fill Korean manuscripts in Hangul. English papers use Word throughout, with no separate Korean abstract.

Use `new`, `check` and `export` with `paper.md --venue kace`. The editable English layout uses the Korean review form's 190 × 260 mm page, title, abstract, two-column body and type hierarchy. The retrieved attachment is HWP. Confirm the current English form with the journal before upload. `--docx-only` skips Microsoft Word rendering. Inspect all pages, fonts, tables and figures. Use 5–6 keywords as the form suggests. Check the abstract covers purpose, method, findings and conclusion. Keep its length close to the current instructions.

Remove the byline, institutional clues, metadata, tracked changes, indirect links and identifying acknowledgments. Mask self-references per article 10, keeping their citation numbers. Number citations in order, supply English reference entries with available DOIs and follow the journal's examples before applying APA defaults.

## Fees and submission

Confirm current membership and dues for all authors, review options and publication costs in [JAMS](https://kace.jams.or.kr/co/main/jmMain.kci) and the [author guide](https://journal.kace.re.kr/_common/do.php?a=html&b=41). Confirm originality, exclusive submission, authorship, copyright transfer and ethics. Read the [AI policy](https://journal.kace.re.kr/_common/do.php?a=html&b=49). Authors own reasoning, interpretation and conclusions. Document the tool, version, actual use and verification as required.

Bundle the English `manuscript` (.md), `editable_docx` and `conversion_record` plus all inputs. Use `portal BUNDLE` to check and `portal BUNDLE --open` to open JAMS. The author chooses 학술지 → 논문제출, reviews metadata, uploads only required files, confirms declarations and submits. Keep the assigned ID locally with `portal BUNDLE --receipt ID`. Never upload the private bundle itself.
