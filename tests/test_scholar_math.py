"""Paragraphs, checked formulas and the boundary between design constants and measurements."""

import json
import subprocess

import pypandoc
import pytest

from test_scholar import ALLOW, blocked, offline, pin_pre_math, responses, study  # noqa: F401

import _scholar_math as formulas

DESIGN = {
    "hypothesis": "The error decreases exponentially.", "alternative": "The leading error is proportional to h².",
    "method": "Use N equal panels, h=1/N, r=0.8, N=16, 32 and 48, p_0 = 2 and I_Q=-1/6. "
              "T_N-I=h²[f'(1)-f'(0)]/12-h⁴[f'''(1)-f'''(0)]/720. Run binary64 code with λ=0.05.",
    "decision_rule": "Agree within tol=1e-10 and differ from -ln(0.8) by less than 0.003.",
}
KNOWN = formulas.registry(DESIGN)


def test_registry_holds_only_definitions_from_the_design():
    assert KNOWN["values"] == {"r": {"0.8"}, "N": {"16", "32", "48"}, "p_0": {"2"}, "I_Q": {"-1/6"},
                               "lambda": {"0.05"}, "tol": {"10^-10"}}
    assert {"0.8", "0.003", "12", "720", "4", "10", "48"} <= KNOWN["numbers"]
    assert not {"64", "8", "03"} & KNOWN["numbers"]
    assert json.dumps(formulas.describe(DESIGN)) == json.dumps(formulas.describe(dict(DESIGN)))
    # The last term of a sum and an incomplete expression define nothing.
    unrelated = formulas.registry({**DESIGN, "method": "a+f(0)=3, h=1/N, k=2r, m=4-n, S2=x", "decision_rule": "none"})
    assert unrelated["values"] == {}


ACCEPTED = [
    r"r=0.8", r"N=16,32,48", r"N \in \{16, 32, 48\}", r"r=0.8,\; N=16", r"I_Q=-\frac{1}{6}", r"\lambda=0.05",
    r"\mathrm{tol}=10^{-10}", r"p_{0}=2", "0.8", "16", r"-\frac{1}{6}", r"10^{-10}",
    r"P(x)=\frac{1-r^2}{1-2r\cos(2\pi x)+r^2}", r"E_P(N)=\frac{2r^{N}}{1-r^{N}}",
    r"T_N=h\left[\frac{f(0)+f(1)}{2}+\sum_{j=1}^{N-1} f(jh)\right]",
    r"T_N-I=\frac{h^2}{12}\left[f'(1)-f'(0)\right]-\frac{h^4}{720}\left[f'''(1)-f'''(0)\right]+\cdots",
    r"|\hat{\lambda}+\ln r|<0.003", r"x\in[0,1]", r"N\to\infty", r"h \to 0", r"O(h^2)", r"-\ln r", r"|x|^2",
    r"\lambda_N=\frac{1}{16}\ln\frac{E_P(N)}{E_P(N+16)}", r"\left.f\right|_{x=0}", r"r=0.8 \implies r<1",
    r"\left|\sum_{k\ne 0} c_k\right|\le 2\sum_{m=1}^{\infty} r^{mN}",
]


@pytest.mark.parametrize("source", ACCEPTED)
def test_design_formulas_are_accepted(source):
    assert formulas.check_text(f"We define ${source}$ here.", KNOWN) == ""


@pytest.mark.parametrize("source", [
    r"\lambda=0.2249", r"\lambda \approx 0.2249", r"E=2.25\times 10^{-1}",
    # A registered number still belongs only to its own symbol.
    r"\lambda=0.8", r"E=0.8", r"E\approx 0.003", r"0.8=E", r"r=0.8=E", r"E=r=0.003", r"\mathrm{error}=0.8",
    r"E=16/48", r"E=0", r"E=1", r"p=2", r"E \in \{0.8\}", r"E\propto 0.8", r"f(E=0.8)", r"x_{E=0.8}",
    r"r=0.8 \implies E=0.8", r"r=0.8, E=0.8", r"N=16, 0.8", r"E\to 0.8", r"E=\ln(0.8)",
    # A literal mentioned in the design is not necessarily a registered value.
    "0.003", "720", r"0.8\,\mathrm{s}", r"E=0.8\,s", r"E=16ms", r"\text{rate} 0.8", r"\lambda 0.8", r"\frac{16}{48}", "16, N=32",
    r"E=0{.}22", r"E=0.\,2\,2", r"E=2\,2\,4", r"E=\frac12", "x^12", "x^{16}32", r"E=0:2", r"\mathrm{0.8}", r"\text{0.8}",
    r"E={{rate}}", r"E={{rate}}0", "E=０.８", "E=0.80", "E=.8", "1,000x",
])
def test_formulas_cannot_state_measurements(source):
    assert formulas.check_text(f"The run gave ${source}$ in total.", KNOWN)


def test_only_exact_standalone_design_values_are_allowed():
    known = formulas.registry({**DESIGN, "method": "Use r=1/16 and b=1.", "decision_rule": "none"})
    for constant in ("1/16", r"\frac{1}{16}", r"2^{-4}", r"\frac{1}{2^4}", "0.0625"):
        assert formulas.check_text(f"Reference ${constant}$.", known) == ""
    for invalid in ("1/8", "0.062500000000000001", r"2^{-6}", "E=1/16", r"E=2^{-4}",
                    r"\lim_{n\to\infty} E_n=1/16", "1/16=E", r"1/16\,\mathrm{s}",
                    "1/0", "0/0", "0^{-1}", "2^{99999999}", "7.82/7.82", "7.82^0",
                    r"\frac{1}{1 6}", "0.06 25", r"\input{1/16}"):
        assert formulas.check_text(f"Reference ${invalid}$.", known), invalid


@pytest.mark.parametrize("source", [
    r"\input{secret}", r"\input secret", r"\include{x}", r"\write18{dir}", r"\immediate\write x", r"\openin x",
    r"\read x", r"\def\x{y}", r"\let\x y", r"\newcommand{\x}{y}", r"\csname input\endcsname", r"\catcode x",
    r"\expandafter x", r"\loop x\repeat", r"\href{x}{y}", r"\url{x}", r"\includegraphics{x}", r"\special{x}",
    r"\directlua{x}", r"\usepackage{x}", r"\color{red}x", r"\begin{equation}x\end{equation}", r"\end{document}",
    r"\hbox{x}", r"\mbox{x}", r"\verb|x|", r"^^5cinput{x}", r"x^^5cinput{x}", r"\text{\input{x}}", r"\mathrm{\write x}",
    r"\hat{\input{x}}", r"x\\y", "x%y", "x#y", "x&y", "x~y", "`x`", 'x"y', "x@y", r"x\ ", "\\\x01x", "x\n\ny",
    # Broken TeX would stop the PDF conversion.
    "x}{", "{x}", r"\left(x", r"x\right)", "(x", "x)", "x_a_b", "x^a^b", "x^a'", "^a", r"\frac{x}", r"\hat", "x_",
    r"\sqrt[n]{x}", "", " ", "x" * 601, "(" * 300, r"\sqrt{" * 40 + "x" + "}" * 40,
])
def test_dangerous_or_broken_tex_is_rejected(source):
    assert formulas.check_text(f"See ${source}$ here.", KNOWN)
    if "$" not in source and source.strip():
        # Raw TeX outside a formula never reaches the manuscript as a command either.
        assert "\\" not in source or formulas.check_text(source, KNOWN)


@pytest.mark.parametrize("text", [
    "A price of $ here", "$$x$$", r"Use \input{x}", "The ratio is ²", "Count Ⅳ", "Count ①", "Value ٣",
    "{{rate}} $h$", "$h$ {{rate}}", "{{rate}}$^{2}$",
])
def test_prose_cannot_bypass_the_formula_boundary(text):
    assert formulas.check_text(text, KNOWN)


def pandoc(markdown, target="html"):
    return pypandoc.convert_text(markdown, target, format="markdown",
                                 extra_args=["--citeproc", "--mathml", "--fail-if-warnings", "--wrap=none"])


def test_every_accepted_command_converts():
    symbols = {"\\" + name for group in (formulas.GREEK, formulas.FUNCTIONS, formulas.EQUALITIES, formulas.ARROWS,
                                         formulas.IMPLICATIONS, formulas.INEQUALITIES, formulas.SYMBOLS,
                                         formulas.SPACES, formulas.OPERATORS, formulas.CLOSERS) for name in group}
    sources = [*ACCEPTED, *(f"x {name} y" for name in sorted(symbols)),
               *(rf"\{name}{{x}}" for name in sorted(formulas.ACCENTS | formulas.FONTS)),
               *(rf"\{name}{{x}}{{y}}" for name in sorted(formulas.FRACTIONS)), r"\left\{x\right\}", r"\|x\|"]
    text = "\n\n".join(f"See ${source}$ here." for source in sources)
    assert formulas.check_text(text, KNOWN) == ""
    result = pandoc(formulas.body(text, {}))
    assert result.count("<math") == len(sources) and "$" not in result


def test_paragraphs_stay_paragraphs():
    text = ("First line\r\ncontinues.\r\n\r\n  # Heading\n\n- item\n\n+ item\n\n* item\n\n> quote\n\n| a | b |\n\n: term"
            "\n\n<script>x</script>\n\n~~~\n\n```\n\n---\n\n===\n\na. item\n\n(iv) item\n\n{{n}}. item\n\n{{n}}) item"
            "\n\n`code` @S2 H~x~ x^y^ a_b_ &amp; <b>\n\nLast <!-- note")
    result = formulas.body(text, {"n": 3})
    assert result.startswith("First line continues.\n\n") and result.count("\n\n") == text.count("\n\n") + 1
    document = json.loads(pandoc(result, "json"))
    assert {block["t"] for block in document["blocks"]} == {"Para"} and len(document["blocks"]) == 19
    kinds = {inline["t"] for block in document["blocks"] for inline in block["c"]}
    assert kinds == {"Str", "Space"}
    assert formulas.body("See $a<!--b$ and $a<b>c$.", {}) == "See $a < !--b$ and $a < b > c$."
    assert formulas.body("Keep $<r$ intact.", {}) == "Keep $< r$ intact."
    assert "3. item" in pandoc(result, "plain")


def test_single_line_fields_stay_literal():
    literal = "A $\\input{x}$ title\n\n# not a heading ^^5cinput `x` @S1"
    result = formulas.line(literal)
    assert "\n" not in result and "$" not in result and "`" not in result
    assert pandoc(result, "plain").strip() == " ".join(literal.split())


def test_a_formula_paragraph_is_displayed_with_single_dollar_signs():
    result = formulas.body("We set\n\n$E(N) = r^{N}$.\n\nwhere $a<b$ and $c>d$.", {})
    assert result == "We set\n\n$\\displaystyle E(N) = r^{N}$.\n\nwhere $a < b$ and $c > d$."


@pytest.fixture
def typeset(offline):  # noqa: F811
    project, answers, calls, cli = offline
    answers["design"]["method"] = "Let c be the cutoff year with c=2021 and count years y at or above c in n records."
    article = {**answers["revise"],
               "introduction": "A sample has a composition.\n\nIts coverage affects interpretation.",
               "methods": "We set $c=2021$ and define\n\n$K=\\sum_{i=1}^{n}\\left[y_i \\ge c\\right]$.\n\n- Each record counts once.",
               "related_work": [dict(source_id="S2", discussion="Coverage matters.\n\nIt was discussed earlier.")]}
    answers["draft"], answers["revise"] = article, article
    return project, answers, calls, cli


def test_new_study_keeps_paragraphs_and_formulas(typeset, monkeypatch):
    project, answers, calls, cli = typeset
    seen = {}
    ask = study.model.ask

    def record(key, context, folder):
        seen[key] = context.get("formulas")
        return ask(key, context, folder)

    monkeypatch.setattr(study.model, "ask", record)
    assert cli("run")["status"] == "completed"
    paper = (project / "scholar/paper.md").read_text(encoding="utf-8")
    assert "A sample has a composition.\n\nIts coverage affects interpretation.\n\n**Research question**" in paper
    assert "We set $c=2021$ and define\n\n$\\displaystyle K=" in paper and "\n\n\\- Each record" in paper
    assert "It was discussed earlier. [S2] (abstract)" in paper
    assert seen["design"] and all(seen[k]["values"] == {"c": ["2021"]} for k in ("draft", "review", "revise"))
    assert seen["query"] is seen["experiment"] is seen["replicate"] is None
    document = pandoc(paper)
    assert document.count("<math") == 2 and document.count("<h1") == 1 and "<ul" in document
    monkeypatch.setattr(study.model, "ask", blocked)
    cli("verify")


@pytest.mark.parametrize("change", [
    {"results": "We found {{count}} records, so $K=2021$."}, {"results": "We found {{count}} of $K=3$."},
    {"methods": r"We load $\input{secret}$."}, {"title": "Coverage $K$"}, {"abstract": "We counted 2 records."},
])
def test_study_stops_after_two_corrections_of_an_unsafe_formula(typeset, change):
    project, answers, calls, cli = typeset
    answers["revise"] = {**answers["revise"], **change}
    result = cli("run")
    assert result["status"] == "inconclusive" and calls.count("revise") == 3 and result["codex_requests"] == 9
    assert not (project / "scholar/paper.md").exists()
    cli("verify")


def test_formula_correction_reaches_the_writer(typeset):
    project, answers, calls, cli = typeset
    good = answers["revise"]

    def revise(context):
        if "K=3" in context["draft"]["results"]:
            assert "K=3 is not registered" in context["format_issue"]
            return good
        return {**good, "results": "We found {{count}} records with $K=3$."}

    answers["design"]["method"] += " Use blocks of 3 records."
    answers["revise"] = revise
    assert cli("run")["status"] == "completed" and calls.count("revise") == 2


def test_one_revision_reports_all_formula_issues_across_the_article(typeset):
    _, answers, calls, cli = typeset
    answers["design"]["method"] += " Set r=1/16."
    good = {**answers["revise"], "abstract": "Use $1/16$ and $2^{-4}$."}

    def revise(context):
        if calls.count("revise") == 1:
            return {**good, "methods": "See $K=2021$ or $1/8$.", "discussion": "Compare $2^{-6}$."}
        issue = context["format_issue"]
        assert all(term in issue for term in ("methods:", "$K=2021$", "$1/8$", "discussion:", "$2^{-6}$"))
        assert "abstract" not in issue
        return good

    answers["revise"] = revise
    assert cli("run")["status"] == "completed" and calls.count("revise") == 2
    cli("verify")


def test_prior_formula_rules_replay_only_the_first_rejection(typeset):
    project, answers, _, cli = typeset
    state = cli("start")
    del state["state_sha256"]
    state["code_sha256"].update(study.PRE_CONSTANT_FILES)
    state["code_sha256"].update(study.PRE_FOCUS_FILES)
    study.checkpoint(project, state)
    answers["revise"] = {**answers["revise"], "abstract": "Use $2021$ and $K=2021$."}
    result = cli("run")
    assert result["status"] == "inconclusive"
    assert result["steps"][-1]["summary"].endswith("the number 2021 stands without a symbol.")
    cli("verify")
    state["code_sha256"][study.MATH_SCRIPT] = "0" * 64
    study.checkpoint(project, state)
    assert "code_sha256" in cli("verify", fail=True)


def test_previous_study_keeps_its_rendering_and_rules(typeset, monkeypatch):
    project, answers, calls, cli = typeset
    state = cli("start")
    del state["state_sha256"]
    pin_pre_math(state)
    study.checkpoint(project, state)
    stopped = cli("run")
    assert stopped["status"] == "inconclusive" and calls.count("revise") == 2
    cli("verify")

    # The former renderer joined paragraphs. Its completed studies must reproduce that text exactly.
    for name in ("scholar.json", "scholar/results.json", "scholar/experiment.py", "scholar/replicate.py"):
        (project / name).unlink()
    plain = {**answers["revise"], "methods": "First paragraph.\n\nSecond paragraph with a $ sign."}
    answers.update(draft=plain, revise=plain)
    study.checkpoint(project, state, new=True)
    contexts = []
    ask = study.model.ask
    monkeypatch.setattr(study.model, "ask", lambda key, context, folder:
                        contexts.append(context) or ask(key, context, folder))
    assert cli("run")["status"] == "completed"
    assert "First paragraph. Second paragraph with a $ sign." in (project / "scholar/paper.md").read_text(encoding="utf-8")
    assert all("formulas" not in context for context in contexts)
    assert cli("verify")["code_sha256"] == state["code_sha256"]


def test_removing_the_formula_script_cannot_downgrade_a_new_study(typeset):
    project, _, _, cli = typeset
    state = cli("run")
    del state["state_sha256"]
    del state["code_sha256"][study.MATH_SCRIPT]
    study.checkpoint(project, state)
    assert "code_sha256" in cli("verify", fail=True)


def test_writing_prompts_follow_the_study_version(tmp_path, monkeypatch):
    model, answers, prompts = study.model, responses(), {}
    folder = tmp_path / "study"
    folder.mkdir()
    monkeypatch.setattr(model, "_executable", lambda project: tmp_path / "test-cli")

    def simulate(args, **kwargs):
        if args[1] == "login":
            return subprocess.CompletedProcess(args, 0, b"ChatGPT")
        prompts[stage, new] = kwargs["input"].decode()
        with open(args[args.index("--output-last-message") + 1], "w", encoding="utf-8") as output:
            json.dump(answers[stage], output)
        return subprocess.CompletedProcess(args, 0)

    monkeypatch.setattr(subprocess, "run", simulate)
    for stage in ("design", "draft", "review", "revise"):
        for new in (False, True):
            context = {"schema_version": 2, "question": "q", **({"formulas": {}} if new else {})}
            model.ask(stage, context, folder)
        new = "batched"
        model.ask(stage, {**context, "schema_version": 3}, folder)
        batched = prompts[stage, new]
        assert ("note quote EXACTLY" in batched) == (stage == "design")
        assert ("Paraphrase the selected evidence" in batched) == (stage != "design")
        assert ("dollar signs" in prompts[stage, True] or "symbol=value" in prompts[stage, True])
        assert not any(word in prompts[stage, False] for word in ("dollar signs", "symbol=value", "formulas as"))
    assert model.WRITING in prompts["draft", False] and "plain text, no Markdown," in prompts["draft", False]
    assert model.WRITING not in prompts["draft", True] and "plain text, no Markdown," not in prompts["draft", True]
    # Both examples in the instructions satisfy the checker they describe.
    examples = model.FORMULA_WRITING.split("$")[1::2]
    assert len(examples) == 2 and all(formulas.check_text(f"${e}$", KNOWN) == "" for e in examples)
    assert ALLOW
