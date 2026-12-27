"""Build author-only TeX locally, after the anonymous scientific record has been verified."""
import re

from journal_values import require
from journal_export import latex, tex


def form(state,human):
    return dict(article_sha256=state["article_hash"],
                authors=[dict(name="",affiliations=[""],corresponding_email="")],
                confirmed=dict(all_authors_approved=False,contributions=False,own_work_and_ideas=False,corresponding_orcid=False,
                               funding_and_competing_interests=False,ai_disclosure=False,
                               data_and_code_rights=False,journal_requirements=False),
                ethics_statement="" if human else None,code_availability="",author_verification="",
                cover=dict(contribution="",relation_to_prior_work="",prior_contact="",
                           suggested_editors="",opposed_reviewers=""))


def present(s):
    return isinstance(s,str) and 0<len(s.strip())<=2400 and s.isprintable()


def typeset(blocks,byline,*,revision=False):
    """Keep the reviewed text intact. Apply display corrections in the author edition only."""
    def counts(match):
        errors,passes=match.groups()
        error="error" if errors=="1" else "errors"
        passed="pass" if passes=="1" else "passes"
        return f"{errors} {error} among {passes} {passed}"
    revised=[(kind,re.sub(r"(?<![\w.,])(\d+) errors among (\d+) passes\b",counts,x) if kind=="p" else x)
             for kind,x in blocks]
    return re.sub(r"\bq = 1 \+ sqrt\((\d+(?:\.\d+)?)\)",r"$q=1+\\sqrt{\1}$",latex(revised,byline,revision=revision))


def prepare(state,blocks,human,entry):
    expected=form(state,human)
    require(set(entry)==set(expected) and entry["article_sha256"]==state["article_hash"],
            "Use the author form for the current verified article")
    require(state["accepted_as_written"] or state["corrections_verified"],
            "Required corrections are still open")
    confirm=entry["confirmed"]
    require(isinstance(confirm,dict) and set(confirm)==set(expected["confirmed"])
            and all(v is True for v in confirm.values()),"Complete the author confirmations locally")
    authors=entry["authors"]
    require(isinstance(authors,list) and authors,"Author information is missing")
    affiliations=[]
    names=[]
    contacts=[]
    for a in authors:
        require(set(a)==set(expected["authors"][0]) and present(a["name"]) and
                isinstance(a["affiliations"],list) and a["affiliations"] and all(map(present,a["affiliations"])),
                "Provide the name and all affiliations for every author")
        ids=[]
        for item in a["affiliations"]:
            if item not in affiliations:
                affiliations.append(item)
            ids.append(str(1+affiliations.index(item)))
        names.append(a["name"]+" ("+", ".join(ids)+")")
        if a["corresponding_email"]!="":
            require(present(a["corresponding_email"]) and re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+",a["corresponding_email"]),
                    "Check the corresponding address")
            contacts.append(a["name"]+", "+a["corresponding_email"])
    require(len(contacts)==1,"Provide a corresponding email for the submitting author")
    byline=[", ".join(names),*[f"{n}. {a}" for n,a in enumerate(affiliations,1)],
            "Corresponding author. "+contacts[0]]
    revised=list(blocks)
    ethics=entry["ethics_statement"]
    if human:
        require(present(ethics),"Supply the verified ethics statement or exemption basis for these data")
        at=revised.index(("section","Materials and methods"))+1
        revised[at:at]=[("sub","Ethics statement"),("p",ethics)]
    else:
        require(ethics is None,"Check the human data declaration in the protocol")
    require(present(entry["code_availability"]),"State how the analysis code can be accessed")
    require(present(entry["author_verification"]),"Describe how the authors checked the AI-assisted work")
    revised.insert(revised.index(("section","Results")),("p",entry["author_verification"]))
    revised.insert(revised.index(("section","References")),("p",entry["code_availability"]))
    cover=entry["cover"]
    require(set(cover)==set(expected["cover"]) and all(map(present,cover.values())),
            "Complete all cover letter fields, including prior contact and reviewer preferences")
    paragraphs=["Dear Editors of PLOS ONE,",
                "Please consider our research article “"+blocks[0][1]+"” for publication in PLOS ONE.",
                cover["contribution"],cover["relation_to_prior_work"],
                "Prior correspondence with PLOS. "+cover["prior_contact"],
                "Suggested Academic Editors. "+cover["suggested_editors"],
                "Opposed reviewers. "+cover["opposed_reviewers"],
                "Sincerely,",contacts[0]]
    letter=r"""\documentclass[letterpaper,11pt]{article}
\usepackage[margin=1in]{geometry}
\usepackage{amsmath,amssymb,xurl}
\usepackage[hidelinks]{hyperref}
\urlstyle{same}
\pagestyle{empty}
\setlength{\parskip}{9pt}
\setlength{\parindent}{0pt}
\begin{document}
\raggedright
"""
    letter+="\n\n".join(tex(s) for s in paragraphs)+"\n"+r"\end{document}"+"\n"
    return dict(paper=typeset(revised,byline,revision=state.get("revision",False)),cover=letter)
