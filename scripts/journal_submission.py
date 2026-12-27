"""Build local journal-specific drafts without putting author information in the review packet."""

import re

from journal_export import latex, tex
from journal_values import require
from journal_venue import line
from lookup_orcid import normalize_orcid_input

CHECKS = {
    "all_authors_approved": "저자 명단과 순서, 소속 및 전원의 최종 동의",
    "contributions": "저자별 실제 연구 기여",
    "own_work_and_ideas": "저자 스스로 수행한 연구와 해석 및 논문 전체에 대한 책임",
    "funding_and_competing_interests": "연구비와 이해관계",
    "ai_disclosure": "AI가 수행한 작업과 저자의 직접 검증 내역 및 사용 권한",
    "data_and_code_rights": "자료와 코드의 제공 권한, 보충 코드의 라이선스 및 심사자와 독자의 실행 권한",
    "journal_requirements": "투고 당일의 규정, 중복 투고 금지 및 파일 확인",
    "corresponding_orcid": "투고자 ORCID와 계정 연결",
}


def form(state, human):
    target = state["target"]
    checks = dict.fromkeys(CHECKS, False)
    if not target["limits"]["orcid"]:
        checks.pop("corresponding_orcid")
    return dict(article_sha256=state["article_hash"], issn=target["issn"],
                authors=[dict(name="", affiliations=[""], email="", orcid="", corresponding=False)],
                confirmed=checks, contributions="", funding="", interests="", author_verification="",
                ethics_statement="" if human else None, code_availability="",
                fees_checked="", editorial_clearance="",
                cover=dict(contribution=target["contribution"], relation=target["relation"]))


def authors(items, need_orcid, pending):
    require(isinstance(items, list) and items, "Provide the author list")
    names, lines, contacts = [], [], []
    for i, item in enumerate(items, 1):
        require(set(item) == {"name", "affiliations", "email", "orcid", "corresponding"}
                and type(item["corresponding"]) is bool and isinstance(item["affiliations"], list),
                "Check the private author details")
        name = item["name"]
        if not name:
            pending.append(f"저자 {i} 영문명")
            name = "Name pending"
        require(line(name, 140), "Check author name")
        names.append(name + ("*" if item["corresponding"] else ""))
        if not item["affiliations"] or not all(item["affiliations"]):
            pending.append(f"저자 {i} 소속")
        places = list(filter(None, item["affiliations"]))
        require(all(line(place) for place in places), "Check affiliation")
        lines.append(names[-1] + (" — " + " / ".join(places) if places else ""))
        if item["orcid"]:
            lines.append("ORCID " + normalize_orcid_input(item["orcid"]))
        email = item["email"]
        if email:
            require(line(email, 254) and re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email), "Check author email")
            lines.append("Email " + email)
        else:
            pending.append(f"저자 {i} 이메일")
        if item["corresponding"]:
            contacts.append((name, email))
            if need_orcid and not item["orcid"]:
                pending.append("투고자 ORCID")
    if len(contacts) != 1:
        pending.append("교신저자 한 명 지정")
    return ", ".join(names), lines, contacts


PAGE = r"""\documentclass[11pt,a4paper]{article}
\usepackage[margin=25mm]{geometry}
\usepackage{amsmath,amssymb,graphicx,xcolor,xurl}
\usepackage[hidelinks]{hyperref}
\urlstyle{same}
\definecolor{navy}{HTML}{17384A}
\definecolor{accent}{HTML}{0D706C}
\definecolor{muted}{HTML}{485C69}
\pagestyle{empty}
\setlength{\parindent}{0pt}
\setlength{\parskip}{10pt}
\setlength{\emergencystretch}{3em}
\begin{document}
\raggedright
"""


def page(label, target, draft, content):
    text = label + ("   /   AUTHOR DRAFT" if draft else "")
    return "\n".join([PAGE, r"{\small\sffamily\bfseries\color{accent} " + tex(text) + r"}\par",
                      r"{\large\sffamily\color{navy} " + tex(target["name"]) + r"}\par",
                      r"{\color{accent}\hrule height 0.8pt}\medskip", *content, r"\end{document}", ""])


def prepare(state, blocks, human, entry, *, draft):
    target = state["target"]
    expected = form(state, human)
    require(set(entry) == set(expected) and entry["article_sha256"] == state["article_hash"]
            and entry["issn"] == target["issn"], "Choose the author form for the assessed manuscript and journal")
    require(state["accepted_as_written"] or state["corrections_verified"], "Resolve the scientific issues first")
    confirm = entry["confirmed"]
    require(set(confirm) == set(expected["confirmed"]) and all(type(v) is bool for v in confirm.values()),
            "Check each confirmation independently")
    pending = [CHECKS[k] for k, ok in confirm.items() if not ok]
    names, lines, contacts = authors(entry["authors"], target["limits"]["orcid"], pending)
    for violation in target["violations"]:
        pending.append("학술지 분량 조정 · " + violation)
    if target["fee_status"] != "free" and not line(entry["fees_checked"], 1200):
        pending.append("미확인 또는 유료인 비용 항목의 실제 처리 근거")
    if target["drafting"] != "disclose" and not line(entry["editorial_clearance"], 1200):
        pending.append("AI 집필 허용에 대한 편집부 확인")
    sections = [("Author contributions", "contributions"), ("Funding", "funding"),
                ("Competing interests", "interests"), ("Author verification of AI assistance", "author_verification"),
                ("Code availability", "code_availability")]
    if human:
        sections.append(("Ethics statement", "ethics_statement"))
    else:
        require(entry["ethics_statement"] is None, "Unexpected human research declaration")
    body = list(blocks)
    inserts = []
    for heading, key in sections:
        value = entry[key]
        if not value:
            pending.append(heading)
            continue
        require(line(value, 2400), "Check declaration text")
        inserts.extend([("sub", heading), ("p", value)])
    index = body.index(("section", "References"))
    body[index:index] = inserts
    require(draft or not pending, "Complete the private confirmation list before preparing final files")
    label = "Author draft. Declarations pending. " if draft else ""
    if len(contacts) == 1:
        label += "* Corresponding author"
    article = latex(body, [label, *lines], target=target, compact_title=True)
    cover = entry["cover"]
    require(set(cover) == {"contribution", "relation"} and all(line(t, 1200) for t in cover.values()),
            "Check both introductory paragraphs")
    note = [r"Dear Editors,\par", tex("Please consider the research article “" + target["title"] +
                                     "” for publication in " + target["name"] + ".") + r"\par",
            tex(cover["contribution"]) + r"\par", tex(cover["relation"]) + r"\par",
            tex("The manuscript identifies the data sources and describes AI assistance. "
                "The supporting materials document the calculations.") + r"\par",
            r"Sincerely,\par", tex(contacts[0][0] if len(contacts) == 1 else names) + r"\par"]
    if len(contacts) == 1 and contacts[0][1]:
        note.append(tex(contacts[0][1]) + r"\par")
    elif draft:
        note.append(r"{\small\color{muted}Corresponding author and email pending confirmation.}\par")
    w, h = target["limits"]["figure_mm"]
    graphic = [r"{\Large\bfseries\color{navy} " + tex(target["title"]) + r"}\par",
               tex(names) + r"\par", tex(target["summary"]) + r"\par", r"\begin{center}",
               rf"\includegraphics[width={w}mm,height={h}mm]{{GraphicalAbstract.png}}", r"\end{center}"]
    return dict(paper=article, cover=page("COVER LETTER", target, draft, note),
                graphical=page("GRAPHICAL ABSTRACT", target, draft, graphic),
                pending=pending, draft=draft, disclosure=target["ai"])
