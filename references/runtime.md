# Host runtime and Claude installation

One `SKILL.md` and one set of scripts serve Claude Code, Claude.ai and other Agent Skills hosts. The host agent reads and writes the article. Only explicitly authorized Codex or Claude Code studies invoke a model through the signed-in CLI. The scripts require no provider API key. Do not duplicate the workflow in `CLAUDE.md` or add a model controller.

## Locate and use the installed skill

Resolve `scripts/`, `references/`, `assets/` and `requirements.txt` relative to the directory containing the loaded `SKILL.md`, not the user's repository or an assumed Codex/Claude path. Use that actual absolute path in the commands documented in [tools.md](tools.md). Put research inputs and generated outputs outside the installed skill.

Check only what the task needs. The basic CLI supports Python 3.11 and later. Use the project's verified 3.15.3 environment first. When installation is authorized, run the bootstrap command from the trusted skill. The script locates the installation from its own path. You can start without Git, uv, Python, pip or shell activation. Use **Code → Download ZIP** on the [trusted source](https://github.com/andongmin94/think-tank) or unpack the portable skill, then open the directory containing `SKILL.md`. Keep existing installations intact.

- On Windows x64 run `& .\scripts\bootstrap.ps1` in PowerShell 5.1 or later.
- On Linux and macOS run `sh scripts/bootstrap.sh`.

The launchers use the uv executable on PATH first, then `.uv-bin/uv.exe` or `.uv-bin/uv` under the trusted installation. When both are missing, they fetch the [latest stable release](https://github.com/astral-sh/uv/releases/latest) for this platform over HTTPS, check the archive against its published SHA-256 and install only the uv executable. Windows uses PowerShell. Linux and macOS on x86_64 or arm64 need curl, tar, gzip and either sha256sum or shasum. Set `UV_OFFLINE=1` to reuse a prepared environment without downloads.

The scripts disable automatic Python downloads and explicitly install 3.15.3 inside the project's `.uv-python` without changing PATH or the registry. The managed interpreter checks for Git on PATH, then under `.git-bin`. If missing, it installs the latest stable [MinGit](https://github.com/git-for-windows/git/releases/latest) on Windows x64 or [dugite-native](https://github.com/desktop/dugite-native/releases/latest) on Linux and macOS. Only when the GitHub API gives no answer, for example at its hourly limit per address, does it read the address and SHA-256 from the lists GitHub Desktop maintains in [dugite-native](https://github.com/desktop/dugite-native/blob/main/dependencies.json) and [dugite](https://github.com/desktop/dugite/blob/main/script/embedded-git.json). These may name a slightly older version. A mismatch stops setup without trying another source, and no token is used. Setup checks the release URL and SHA-256, extracts into a new temporary directory and tests Git before publishing it. Conflicting files are preserved.

The scripts validate the managed interpreter, create or reuse `.venv`, `.venv-3.15` or `.venv-3.15.3`, install `requirements.txt` and check imports and package compatibility. On failure, report the diagnostic and keep the selected version.

Read the absolute `python` executable from the one JSON object on stdout. Diagnostics go to stderr. Hosts with uv on PATH or in the project's `.uv-bin` that already verified the managed base interpreter can invoke it with `-E -s -B -X utf8 <skill>/scripts/bootstrap.py` and the same options. Keep the base runtime and the returned virtual environment inside this installation. Never use an interpreter from an untrusted input repository.

Add `--device cpu` or `--device cuda` for PyTorch. On Windows this also configures and checks the AppContainer runtime. On Linux these packages support native DDP. macOS uses CPU. Add `--llm` for local fine-tuning dependencies and an offline import check (CPU by default). No model is fetched. Use matching versions across DDP hosts. To inspect an existing Windows runtime without installing, use the selected executable with `scripts/setup_experiments.py --device cpu --check` or choose CUDA. Keep the original interpreter for earlier studies.

| Task | Prerequisite / boundary |
| --- | --- |
| Read sources, select a contribution and write prose | Host file/repository and literature access; no Python or LLM SDK is needed for reasoning |
| `research_workspace.py evidence`, `submission_support.py bundle` | Python 3.11+; these paths use the standard library |
| `research_workspace.py repository` and `history` | Python 3.11+, Git and permitted GitHub access. Both use the existing Git or the private `.git-bin/cmd/git.exe` (Windows) or `.git-bin/bin/git` (Unix) by absolute path. They do not install Git or execute input code. |
| Bibliography import | Python; `pyparsing` is used for BibTeX parsing; missing literature facts are not filled in |
| Preflight, document conversion, JOSS source export | Relevant dependencies in `requirements.txt`; JOSS also needs Pandoc and genuine YAML/BibTeX metadata |
| `export_manuscript.py export --docx-only` | Pandoc and document dependencies. No Word/PDF or page verification is performed |
| Native Word/PDF export | An already installed/licensed Microsoft Word on Windows (PowerShell automation) or macOS (osascript automation; quit Word first), plus the document dependencies. The macOS route is unverified until run on a Mac with Word (`dev/verify_mac_word.py`) |

For a document-environment problem, the existing diagnostic is:

```sh
python /absolute/skill/path/scripts/environment_check.py --output-dir /absolute/new/environment-report
```

Exit 1 here means native Word export prerequisites are incomplete. It does not mean prose writing, evidence checks or source bundling are unusable. Do not make this diagnostic a mandatory gate for every task.

## Optional native CLIs

Append `--agent codex`, `--agent claude` or `--agent both` to the bootstrap command. The default setup and `--llm` leave both CLIs alone. Setup reuses working native executables on PATH, in official installation locations, in app bundles or under `.agent-bin/<name>/bin/`. Missing tools come from the vendor's latest release. Setup verifies SHA-256 and the executable's version before publishing the package. No Node.js, npm, shell restart or automatic sign-in is required.

The JSON result adds `agents.<name>.path` and `agents.<name>.version` for each requested tool. Use the returned absolute path. For manual sign-in, the user runs [Codex login](https://developers.openai.com/codex/auth/) with `login` or [Claude Code](https://code.claude.com/docs/en/cli-reference) with `auth login`. Installing the CLI and enabling the skill are separate actions.

With `--allow-codex`, a model step checks for Codex CLI, prepares it if missing and requires a ChatGPT login. `--allow-claude` does the same for Claude Code and requires a claude.ai subscription login. A setup or sign-in failure leaves the request budget available. An interrupted model request still counts. `UV_OFFLINE=1` blocks new downloads. To replay without model calls, use `verify`.

## Claude Code

If you have Git, you can clone as shown below. Otherwise unpack the source ZIP and name the folder containing `SKILL.md` `think-tank`, or use `think-tank/` from the portable ZIP. Install it into either `~/.claude/skills/` (personal) or `.claude/skills/` (one project). Preserve its internal paths. Invoke `/think-tank` with the repository URL or the specific revision/preparation request. A normal installation does not need `agents/openai.yaml`, a plugin manifest, custom hooks, tool pre-approval, an API key or a duplicated prompt.

```sh
git clone https://github.com/andongmin94/think-tank.git "$HOME/.claude/skills/think-tank"
```

On Windows PowerShell, replace `$HOME` with `$env:USERPROFILE`. Do not overwrite an existing skill installation or its uncommitted work.

## Claude.ai

Enable code execution and file creation, then open **Customize > Skills**, use **Add skill (+) > Upload a skill**, and upload `think-tank.zip`. It contains a single top-level `think-tank/` folder with uppercase `SKILL.md`. Enable the skill and ask, for example: "Use think-tank to analyze this repository and prepare an evidence-grounded incomplete draft when required evidence is missing."

Network access depends on the account/admin configuration. Do not assume Git, publisher access, installed packages or Microsoft Word are available. When native Word export is unavailable, `export --docx-only` can prepare editable DOCX with conversion records if Pandoc and document dependencies are present. Include it alongside the authored Markdown, bibliography, necessary figures and existing bundle checklist; otherwise deliver those source files. Word/PDF verification stays pending. A generic built-in document renderer is not verification of this skill's native Word/PDF route. Do not install Word or switch journals merely to make export pass.

If Git or a publisher is inaccessible, report the exact blocked step and actual reading scope. Authorized connectors or supplied files can support explicitly identified source reading, but do not call that a successful repository-capture CLI run. Keep incomplete evidence/guidance conditional; do not invent missing metadata or claim an export that was not produced.

## Upload archive

The repository's existing CI makes an installable archive after its tests pass. It includes the installation scripts, both requirements files and DDP examples under `think-tank/`. Runtimes, environments and downloaded packages stay local. It excludes `.git`, tests, CI configuration, historical work logs, the human-facing README and Codex UI metadata. It does not package manuscripts or account data. The same archive can be unpacked for Claude Code.

From a checked-out revision, the equivalent command is:

```sh
git archive --format=zip --prefix=think-tank/ --output=../think-tank.zip HEAD SKILL.md LICENSE requirements.txt requirements-llm.txt scripts references assets examples/ddp_classification.json examples/ddp_module.json examples/ddp_cnn.py examples/ddp_lm.json examples/ddp_sft.jsonl
```

GitHub wraps a downloaded Actions artifact in another ZIP: extract that wrapper and upload the contained `think-tank.zip`, not the outer artifact ZIP. Check the artifact's source commit before installing. Publisher assets keep the provenance in `assets/templates/provenance.json`; the repository MIT license does not relicense third-party templates. No new publisher templates or fonts are fetched during packaging.

## Verification scope

Archive structure and Python tests do not prove that Claude selected the skill, that its prose is scientifically adequate, or that a real repository-to-draft case completed. Confirm actual invocation in the target host separately. The hosted Claude API has additional no-network/no-runtime-install constraints and requires a separate integration; this change does not implement or verify one.

Official host documentation checked **2026-11-05** (not a journal-guideline verification). The direct **Add skill > Upload a skill** menu was also observed in Claude.ai on **2026-11-06**; observing this UI does not verify a successful upload or invocation.

- https://code.claude.com/docs/en/skills — discovery paths, `/skill-name`, and portable frontmatter.
- https://support.claude.com/en/articles/12512198-how-to-create-custom-skills — ZIP structure and metadata. The description is kept below the help page's stricter 200-character limit.
- https://support.claude.com/en/articles/12512180-use-skills-in-claude — code execution prerequisite and upload UI.
- https://platform.claude.com/docs/en/agents-and-tools/agent-skills/overview — different host network/dependency constraints.
