# Think Tank

연구 질문을 입력하면 가설과 경쟁 가설을 세우고, 실험으로 두 설명을 대조한 뒤 근거와 한계를 기록합니다. **연구 폴더 하나에 설계, 입력 출처, 코드, 측정값과 검산 기록이 남습니다.** 저장소나 학술지를 정하기 전에도 시작할 수 있습니다.

| 하고 싶은 일 | 시작할 곳 | 결과 |
| --- | --- | --- |
| 연구 계획 등록부터 영문 원고와 보충 자료 검산까지 | [국제 학술지 원고](#국제-학술지-원고) | 측정 기록, 근거 대조, 이전 의견을 가린 검토와 저자용 자료 |
| 여러 집단이나 전후 측정값을 비교하고 재심까지 진행 | [연구 검증](#연구-검증) | 관측 단위와 누락, 재표집, 선행연구 대조, 추가 실험과 재심 |
| 구매 전후 조회와 관찰 기간 비교 | [이벤트 연구](#이벤트-연구) | 원본 로그 집계, 독립 산식 검산, 집단별 영향, 원고와 심사 |
| 2체 양자계의 에너지와 반지름이 수렴했는지 판정 | [거짓 수렴 검증](#2체-양자계의-거짓-수렴-검증) | 물리량별 판정과 근거를 담은 `convergence.json` |
| 3체 바닥상태의 에너지와 거리가 수렴했는지 판정 | [거짓 수렴 검증](#3체-바닥상태의-거짓-수렴-검증) | 물리량별 판정과 근거를 담은 `three-body-convergence.json` |
| 수치 적분, 혼합각 계산, CSV 예측 검증 | [로컬 자동 연구](#자동-연구) | 다음 계산 조건을 바꿔 가며 검증한 `research-report.md` |
| 논문 수십 편과 공개 데이터를 이용한 연구 | [문헌 검색부터 초안까지](#문헌-검색부터-논문-초안까지) | 본문 인용 위치, 두 구현의 검산 결과, 영문 초안과 참고문헌 |
| 직접 쓴 Python 실험 또는 PyTorch 학습 | [Windows CPU·CUDA 실행](#windows에서-python-실험과-gpu-학습-선택하기) | 지표와 해시, CUDA 학습 시 모델 가중치 |
| 여러 GPU에서 장시간 학습 | [학습 설정과 재개](#장시간-학습과-멀티-gpu) | 구현당 최대 168시간, 데이터 병렬 또는 모델 분할, 체크포인트 재개 |
| 한 대 또는 여러 서버에서 DDP 학습 | [DDP 분산 학습](#ddp-분산-학습) | 수치형 분류·회귀 또는 [사용자 PyTorch 모델](#사용자-pytorch-모듈로-학습하기)의 학습과 검산 |
| 로컬 언어 모델을 내 자료로 학습 | [LLM 파인튜닝](#로컬-llm-파인튜닝) | 토큰당 검증 손실, PEFT용 LoRA 어댑터 또는 Transformers 전체 모델 |
| 소프트웨어·컴퓨터교육 연구를 논문으로 정리 | [지원 매체와 출력 범위](#지원-매체와-출력-범위) | 13개 매체별 원고 검사와 투고 준비 자료 |

로컬 수치 연구와 직접 작성한 실험은 모델 계정 없이 실행할 수 있습니다. 문헌 조사와 자동 집필은 로그인된 Codex CLI 또는 Claude Code와 자료 전송 동의가 필요합니다. 생성한 Python 코드를 실행하려면 CPU 또는 CUDA를 명시적으로 선택하세요. 여러 서버에서 DDP를 실행할 때는 사설망 통신에 별도로 동의해야 합니다. 외부 투고는 자동으로 진행하지 않습니다.

## 빠른 시작

**Git, uv, Python, py, pip가 모두 없어도 시작할 수 있습니다.** 인터넷에 연결한 뒤 아래 방법으로 Think Tank를 받고 설치 명령 한 번을 실행하세요. [Codex CLI와 Claude Code](#codex-cli와-claude-code-선택-설치)도 같은 명령으로 준비할 수 있습니다.

- **Git이 없다면** [GitHub의 main 브랜치](https://github.com/andongmin94/think-tank/tree/main)에서 **Code → Download ZIP**을 선택하세요. [ZIP 직접 받기](https://github.com/andongmin94/think-tank/archive/refs/heads/main.zip)도 가능합니다. 새 폴더에 압축을 풀고 `SKILL.md`와 `scripts`가 있는 `think-tank-main` 폴더에서 터미널을 여세요. 업데이트할 때도 새 ZIP을 별도 폴더에 풉니다.
- **Git을 쓰고 있다면** `git clone --branch main https://github.com/andongmin94/think-tank.git`으로 받은 다음 `think-tank` 폴더로 이동하세요. 이 방식으로 받은 설치본은 `main`에서 `git pull --ff-only`로 업데이트할 수 있습니다.

**Windows x64 · PowerShell 5.1 이상**

```powershell
$py = (& .\scripts\bootstrap.ps1 | ConvertFrom-Json).python
```

**Linux · macOS**

```sh
sh scripts/bootstrap.sh
```

설치 명령은 uv와 Python 3.15.3을 준비한 뒤 Git을 확인하고, 전용 가상환경에 [기본 패키지](requirements.txt)를 설치해 호환성을 검사합니다. 설치 결과의 `python` 값은 가상환경 실행 파일의 절대경로입니다. PowerShell에서는 위 명령이 이 경로를 `$py`에 담습니다. 이후 예시의 `python`은 Windows에서 `& $py`, Linux·macOS에서 출력된 경로(새 설치는 `./.venv/bin/python`)로 바꿔 쓰세요. 별도 활성화나 PATH 변경은 필요 없습니다.

- Git과 uv는 각각 `PATH`에서 찾은 도구를 우선 사용하고, 없으면 이 폴더의 `.git-bin/`과 `.uv-bin/`을 확인합니다. 두 위치에 모두 없는 도구만 공식 최신 안정판으로 받아 SHA-256을 대조합니다. 공용 프로그램과 사용자 PATH, 셸 프로필, 레지스트리는 변경하지 않습니다.
- [uv](https://github.com/astral-sh/uv/releases/latest)는 실행 파일만 설치합니다. Git은 Windows x64에서 [MinGit](https://github.com/git-for-windows/git/releases/latest)을, Linux·macOS에서 [GitHub Desktop의 휴대용 Git](https://github.com/desktop/dugite-native/releases/latest)을 사용합니다. GitHub API가 횟수 제한 등으로 응답하지 않을 때만 GitHub Desktop 팀의 공식 배포 목록에서 주소와 SHA-256을 읽으며, 이 목록은 최신판보다 조금 늦을 수 있습니다. 저장소 자료·이력 수집 명령은 전용 Git을 자동으로 찾아 쓰므로 시스템에 등록할 필요가 없습니다.
- Windows x64에서는 기본 PowerShell 기능을 사용합니다. Linux·macOS의 x86_64와 arm64에서 uv를 처음 받을 때는 `curl`, `tar`, `gzip`과 `sha256sum` 또는 `shasum`이 필요합니다.
- 설치 위치는 스크립트가 들어 있는 Think Tank 폴더입니다. Python은 `.uv-python/`에, 패키지는 `.venv/`에 둡니다. 기존 환경이 다른 Python에 연결돼 있으면 보존하고 `.venv-3.15` 또는 `.venv-3.15.3`을 선택합니다.
- 준비된 환경을 오프라인에서 재사용하려면 PowerShell에서는 `$env:UV_OFFLINE = '1'`을 설정한 뒤 같은 명령을 실행하고 Linux·macOS에서는 `UV_OFFLINE=1 sh scripts/bootstrap.sh`를 실행하세요. 다운로드가 필요하거나 해시 검증이 실패하면 원인을 표시하고 멈춥니다. 기존 연구를 검산할 때는 기록된 패치의 실행 파일도 보존하세요.
- 기본 설치에 학습 패키지는 포함되지 않습니다. [Windows 실험](#windows에서-python-실험과-gpu-학습-선택하기)이나 [분산 학습](#ddp-분산-학습)에는 `--device cpu` 또는 `--device cuda`, [언어 모델 학습](#로컬-llm-파인튜닝)에는 `--llm`을 추가하세요.

**1. 연구 질문부터 시작하기** · [스킬로 설치](#설치)했다면 Claude Code·Claude.ai·Codex에서 무엇을 결정하려는지 알려 주세요.

```text
$think-tank 격자 크기를 늘려도 관측량이 거의 변하지 않아. 이산화 오차가 작아진 건지
출력 정밀도 때문인지 구별할 실험과 중단 조건을 정해 줘. 아직 계산은 실행하지 마.
```

연구 폴더는 Think Tank 밖에 둡니다. 다음은 설치 후 PowerShell에서 바로 실행할 수 있는 예입니다. Linux·macOS에서는 각 줄의 `& $py`를 설치 결과의 실행 경로로 바꾸세요.

```powershell
& $py scripts/research.py init "../적분 연구" --question "integrate sin(x) from 0 to pi"
& $py scripts/autoresearch.py run "../적분 연구"
& $py scripts/autoresearch.py verify "../적분 연구"
```

`run` 한 번으로 두 가설의 예측을 비교하고, 관측에 따라 다음 계산 조건을 선택해 `research-report.md`까지 작성합니다. 위 예제에서는 심프슨법으로 8분할부터 64분할까지 늘린 뒤 평가점이 다른 구적법으로 검산합니다. 결과는 2이고 실험 5회에 함수 평가 209회를 사용합니다. 이 로컬 예제는 모델을 호출하지 않습니다. [Codex 자율 연구](#codex-자율-연구-선택)와 [문헌 조사·초안 작성](#문헌-검색부터-논문-초안까지)은 각각 별도 동의가 필요합니다. [자동 연구](#자동-연구)와 [수동 수렴성 분석](#수렴성-분석과-재검증)을 같은 프로젝트에서 사용할 수 있습니다.

**2. AI와 함께 논문 쓰기** — 아래 [설치](#설치)를 마친 뒤 Claude Code에서 저장소 주소를 주면 됩니다.

```text
/think-tank https://github.com/owner/repository
```

AI가 저장소와 관련 문헌을 읽고, 맞는 학술지 후보를 비교해 근거에 맞는 영문 초안과 확인 목록을 만듭니다.

**3. 원고 파일을 직접 검사·출력하기** · 스킬 폴더에서 `think_tank.py`를 실행합니다. 상대 경로를 지원하며 한국어 환경에서는 한국어로 요약합니다. 영어 출력은 `--lang en`을 쓰세요.

```sh
python scripts/think_tank.py doctor                    # 이 PC에서 무엇이 되는지 확인
python scripts/think_tank.py new article.md            # IEEE Software 원고 뼈대 만들기
python scripts/think_tank.py check article.md          # 형식 검사 + 고치는 법과 예시
python scripts/think_tank.py export article.md         # 공식 템플릿 DOCX(+ Word가 있으면 PDF)
```

- `check`는 **고쳐야 할 것**(예시 포함)과 **사람이 확인할 것**(저자 정보, 사진, 최종 승인 등)을 나눠 보여 줍니다. 뼈대의 `<...>` 자리를 비워 두면 검사에서 잡힙니다.
- `export`는 원고 옆에 `article-ieee-software-날짜-시간` 폴더를 새로 만듭니다. Word가 없으면 `--docx-only`를 붙이세요.
- 다른 매체는 `--venue ist`처럼 지정합니다. `check`는 13개 매체의 규칙에 따라 초록·키워드, 참고문헌, 분량, 필수 선언 등을 검사합니다. `--repo`, `--pdf`, `--tex`를 주면 해당 학술지의 라이선스·재현 스크립트·쪽수·LaTeX 형식도 확인합니다. `export`의 출력은 아래 매체별 표에서 확인하세요. 전체 보고서가 필요하면 `--json`을 붙입니다.
- macOS와 Linux에서는 프로젝트 가상환경의 `bin/python` 또는 버전을 확인한 `python3.15`를 사용합니다. 문서 출력용 패키지는 [실행 환경](#실행-환경)을 참고해 프로젝트 가상환경에 설치하세요.

원고 작업의 자세한 흐름은 [빠른 시작 문서](references/quickstart.md)에 있습니다.

## Codex CLI와 Claude Code 선택 설치

기본 설치에서는 두 CLI를 받지 않습니다. 처음부터 필요하면 위 설치 명령에 `--agent codex`, `--agent claude` 또는 `--agent both`를 붙이세요. 기존 환경에도 같은 명령을 쓸 수 있습니다. `--llm`은 로컬 학습 패키지용입니다.

**Windows PowerShell**

```powershell
$tools = & .\scripts\bootstrap.ps1 --agent both | ConvertFrom-Json
$py = $tools.python
& $tools.agents.codex.path --version
& $tools.agents.claude.path --version
```

**Linux · macOS**

```sh
sh scripts/bootstrap.sh --agent both
```

결과 JSON의 `agents.codex`와 `agents.claude`에는 선택한 도구의 절대 경로 `path`와 버전 `version`이 담깁니다. PATH, 공식 설치 위치, 앱 번들, 전용 폴더 순으로 실행 가능한 도구를 찾습니다. 없으면 공급자의 최신 정식 배포 파일을 받아 SHA-256과 `--version`을 확인한 뒤 `.agent-bin/<이름>/bin/`에 둡니다. Node.js, npm, 셸 재시작이 필요 없습니다. `UV_OFFLINE=1`이면 설치된 도구만 사용합니다.

설치 명령은 로그인하거나 모델을 호출하지 않습니다. 처음 사용할 때 필요한 도구만 직접 로그인하세요.

| 도구 | PowerShell | Linux·macOS 전용 폴더에 새로 설치한 경우 |
| --- | --- | --- |
| [Codex CLI](https://developers.openai.com/codex/auth/) | `& $tools.agents.codex.path login` | `./.agent-bin/codex/bin/codex login` |
| [Claude Code](https://code.claude.com/docs/en/cli-reference) | `& $tools.agents.claude.path auth login` | `./.agent-bin/claude/bin/claude auth login` |

기존 설치를 재사용했다면 반환된 `path`를 실행하세요. [스킬을 설치](#설치)한 뒤 Codex에서 `$think-tank`, Claude Code에서 `/think-tank`로 호출합니다.

`--allow-codex` 또는 `--allow-claude`로 승인한 논문 연구와 [자율 연구](#codex-자율-연구-선택)는 모델 요청 직전에 선택한 CLI가 없으면 자동으로 준비합니다. 설치 실패나 미로그인은 요청 횟수에서 제외합니다. 안내된 경로로 ChatGPT 계정(Codex) 또는 claude.ai 구독 계정(Claude Code)에 로그인한 뒤 같은 연구 명령을 다시 실행하세요. 전송 도중 중단된 요청은 횟수에 포함합니다. 로컬 수치 연구와 `verify`는 두 도구를 설치하거나 호출하지 않습니다.

Windows의 한글·공백 경로에서 Git, uv, Python, Node.js와 두 CLI가 PATH에 없는 상태로 `--agent both`를 검증했습니다. Python 3.15.3, Codex CLI 0.179.0, Claude Code 2.1.353을 설치하고 PowerShell 5.1에서 네트워크를 차단한 채 재사용했습니다. 미로그인 상태에서 모델 요청은 0회였습니다. 이 버전은 검증 당시의 설치 결과입니다.

## 국제 학술지 원고

`scripts/journal.py`는 질문을 고정하고 자료·계산·문헌을 대조한 뒤 영문 연구 논문을 만듭니다. [Paper Factory](https://github.com/andongmin94/paper-factory)의 **연구 검증 → 국제 학술지용 원고**에서 같은 단계를 실행할 수 있습니다. 투고지를 지정하지 않을 때의 기본 조판 기준은 [PLOS ONE의 연구 논문 안내](https://journals.plos.org/plosone/s/submission-guidelines)와 [LaTeX 양식](https://journals.plos.org/plosone/s/latex)입니다. 각 연구는 새 폴더에서 시작합니다.

| `kind` | 다루는 질문 | 재현할 때 확인하는 내용 |
| --- | --- | --- |
| `measurements` | 독립 집단 또는 같은 단위의 두 조건에서 평균이 얼마나 다른가 | 단위별 평균, 중복과 누락, 구간 추정과 추가 자료의 ID 중복 |
| `thresholds` | 양성 비율이 달라질 때 어떤 고정 임계값이 F1을 유지하는가 | 분할별 혼동행렬과 끝점, 순위로 따로 센 검증 후보 중 선택값을 이기는 후보가 있는지 |
| `oscillators` | 2체·3체 조화계에서 안정된 에너지가 정확한 거리도 보장하는가 | 해석해, 수치 미분, 선별 규칙과 새 계에서 공통 배율로 교정할 수 있는 오차 |
| `linkage` | 시간순 기록을 연결하는 규칙에 따라 비교 결과가 달라지는가 | 검증된 `study.py` 외부 비교의 대응 집계와 같은 대상에서의 최초 키 선택, 재분류 및 재표집 |

### 입력과 로컬 실행

예를 들어 장비마다 A와 B에서 경과 시간을 측정했다면 `data/observations.csv`에 `device,setting,seconds` 열을 두고 옆에 `plan.json`을 작성합니다. 아래 예에서 데이터 제공 설명은 실제 조건에 맞게 바꿉니다.

```json
{
  "kind": "measurements",
  "hypothesis": "Mean elapsed time is lower in setting B.",
  "alternative": "Mean elapsed time is unchanged or higher in B.",
  "test": "Compare device means with each complete device weighted equally.",
  "limits": "The observed devices share a laboratory.",
  "data": "The source measurements are held by the laboratory.",
  "human_data": false,
  "config": {
    "design": "paired",
    "data": {
      "unit": "device", "group": "setting", "groups": ["A", "B"],
      "value": "seconds", "measure": "seconds",
      "sources": [{"label": "Lab", "files": ["observations.csv"]}],
      "references": []
    }
  }
}
```

```sh
python scripts/research.py init PROJECT --question "Does setting B reduce elapsed time?"
python scripts/journal.py register PROJECT --plan data/plan.json
python scripts/journal.py run PROJECT --plan data/plan.json
python scripts/journal.py replay PROJECT --plan data/plan.json
```

`PROJECT`는 연구 폴더 경로입니다. `register`는 가설과 실패 조건, 원본 해시를 로컬에 기록합니다. 공개 사전등록과 구분하세요. `run`은 한 번 측정하며 `replay`는 같은 입력에서 다시 계산해 저장값과 비교합니다. 계산 방법이 달라졌을 때 일치하기 전까지 집필과 내보내기를 중지합니다.

별도로 계산한 공개 집계표가 있는 측정 연구는 계획에 선택 항목 `exhibits`를 넣을 수 있습니다. [작동 예제](tests/test_journal.py)에서 `test_measurement_exhibits`를 참고하세요. 입력 CSV의 파일별 해시가 일치하는 집계 JSON만 연결합니다. 표와 방법, 그림 설명은 집필과 심사에 전달하므로 개인별 기록을 넣지 마세요. 그림의 표 번호는 1부터, 행과 열은 0부터 셉니다. 원고의 표 인용은 머리글을 제외한 행과 열을 각각 1부터 셉니다. `journal` 폴더에 둔 보충 코드·자료 목록은 해시만 검사합니다. 집계 전의 원자료부터 재현할 때는 검토한 연구별 코드를 별도로 실행하세요.

### 외부 검증과 고정 조건별 비교

대응 측정 연구에서 새 자료를 보기 전에 `python scripts/journal.py plan-validation PROJECT --plan data/validation.json`을 실행합니다. 이미 등록한 연구는 그대로 두고 새 연구에 시작하세요. 검증 설계와 실제 입력 파일을 등록한 시각을 따로 남깁니다. 이 기록만으로 자료를 처음 본 시각을 증명할 수는 없습니다.

1. [설비 예측 예제](tests/test_journal_validation.py)의 `study`와 `test_freeze_recalculate_and_portable_check`처럼 후보 단위, 자료원, 시작일과 종료일, 최소 관측 수, 사건 유형, 방법별 설정 수와 비교 기준을 지정합니다. 외부 자료원은 기존 자료와 출처·단위 ID·기간이 달라야 합니다. 기존 자료원의 다른 기간은 `temporal`로 구분합니다. ID 체계가 다르면 위치나 원자료 이력도 연구자가 대조하세요.
2. 계획 파일 옆에 `validation.json`, `profiles.csv`와 조건별 측정 CSV를 둡니다. 측정 CSV에는 단위·조건·오차와 `day`가 필요합니다. `profiles.csv`는 `source,unit,day,event,stratum,target` 뒤에 방법별 예측값 `Method_1`, `Method_2` 등을 둡니다. 비용을 비교할 때는 `Method_cost`도 넣습니다. 그날의 예측값에서 절대오차를 다시 계산해 한 건씩 측정값과 맞춥니다.
3. 구간을 비교하면 `intervals.csv`에 같은 `source,unit,day,target`과 두 방법 각각의 `_lo`, `_hi`를 넣습니다. 공통 사례에서 구성요소를 바꾼 추정값은 `base,part1,part2,both` 네 열에 넣습니다. 실제 관측과 재구성한 입력은 `observed`, `derived`로 구별합니다. 구간을 벗어난 횟수·중점의 오차·구간 폭을 함께 판정합니다.
4. 측정 계획의 `validation`에 `journal/validation-plan.json`의 `sha256`을 `lock`으로, `design_sha256`을 같은 이름으로 넣습니다. `files`에는 `profiles`와 사용한 경우 `intervals`의 SHA-256을 적고 앞의 `register`, `run`, `replay`를 사용합니다. `prior_work`에 지정한 DOI마다 `sources.json`의 `comparisons`에 `doi, pages, shared, difference`를 넣습니다. 첫 쪽을 제외하고 확인한 서로 다른 두 쪽 이상의 구절과 대조합니다.

각 설정의 평균 절대오차와 큰 오차 횟수를 따로 계산합니다. 설정별 오차를 먼저 평균했을 때와 모든 고정 설정에서 우열이 뒤집히는 방법 쌍을 찾습니다. 같은 비용 상한에서는 가장 유리한 경쟁 방법을 자동으로 고르고, 결과를 본 뒤 고른 단일 최적 설정도 별도로 표시합니다. [시계열 함수](scripts/retained_series.py)는 정수 격자에서 요약 통계로 가능한 횟수를 계산하고 정렬한 차이의 실제 저장 크기를 확인하는 데 쓸 수 있습니다. 비교할 방법의 구현과 비용 측정은 연구별로 준비합니다.

초안 점검 뒤 추가로 찾은 반례는 기존 판정과 분리합니다. `exhibits`가 있는 외부 검증 연구에서 `context`에 기존 설명 목록 대신 `definitions`와 `exploratory`가 있는 JSON을 넘길 수 있습니다. `definitions`는 같은 설명 목록입니다. `exploratory`에는 원래 `profiles`의 SHA-256, 추가 프로그램별 해시인 `artifacts`, 방법 문단 목록 `methods`, 재현 설명 `description`, 집계표 목록 `tables`를 넣습니다. 등록 자료와 프로그램이 같으면 덮어쓸 수 없습니다. 프로그램은 자동으로 실행하지 않습니다.

서로 겹치지 않는 그룹을 하나씩 제외한 집계표는 열을 `Sample, 그룹명 removed, Remaining, Mean first, 기준 방법명`과 고정 설정별 횟수 순으로 지정합니다. 각 그룹을 뺄 때 감소한 횟수의 합을 원래 횟수와 대조합니다. `Sample, Omitted, Groups, Persist, Min, Max` 요약표가 있으면 두 부등식의 차이 중 작은 값으로 순위 역전이 유지된 횟수와 최솟값·최댓값을 검산합니다. [정렬한 차이를 저장하는 다른 방법](scripts/retained_gaps.py)도 같은 바이트 수 안에서 큰 차이를 따로 보관하는 경우를 비교합니다.

측정값과 검증 입력은 재현할 때 필요합니다. `python -I S2_Code.zip S1_File.json --inputs data/inputs.json`으로 집계와 검증 판정을 재계산합니다. 원자료에서 사례별 예측을 만드는 과정과 사후 분석은 연구별 코드로 확인합니다. 심사 지적을 그대로 남긴 원고를 보관하려면 응답을 시작하기 전에 `export`를 실행합니다.

#### 비교 대상과 방향 예측을 검산해 원고 수정

여러 설정을 쓰는 두 방법과 고정 기준을 비교한 연구는 `python scripts/journal.py refine PROJECT --plan rules.json`으로 검산합니다. 검토받은 원고를 수정할 때는 질문이 같은 새 연구 폴더에서 실행하세요. `previous`가 가리키는 기존 연구의 검토 원문, 측정값, 자료 지문과 보충자료를 다시 대조합니다. 원본을 그대로 두고 새 원고에는 해당 연구의 공개 재현 파일만 가져옵니다. 이전 연구는 같은 위치에 두세요. 최초 원고라면 집필과 점검이 끝나고 `correct`나 `review`를 요청하기 전에 `previous`를 빼고 실행합니다.

[설비 예측 테스트](tests/test_journal_validation.py)의 두 번째 방법을 추가한 예입니다.

```json
{
  "previous": "C:/studies/first",
  "inputs": "C:/studies/data/inputs.json",
  "rules": {
    "variant": "Adjusted",
    "anchor": "Expect Fixed minus Starts to be negative on A and B. Check the same signs against Adjusted.",
    "signs": {"A": "-", "B": "-"}
  }
}
```

- `anchor`에는 고정한 `decisions` 중 기준과 두 방법, 사건 유형을 명시한 구절을 그대로 넣습니다. `signs`는 연구자가 읽은 예상 방향입니다. 기준 방법의 오차에서 각 방법의 오차를 뺀 값에 적용하며, 프로그램은 구절과 이름의 일치 및 실제 관측 방향을 검사합니다. 결과를 본 뒤 입력한 부호 자체가 사전등록 근거가 되지는 않습니다.
- 모든 유형이 나타난 단위·층 조합마다 차이를 평균하고 조합에 같은 가중치를 줍니다. 0은 엄격한 부호 예측에 어긋납니다. 짝이 없거나 최소 표본에 못 미치면 판정을 보류합니다. `rules.link`에 `table`(본문 표 제목), `where`(추가 행 선택 조건), `columns`(방법별로 사건 이름을 열 이름에 연결한 객체)를 지정하면 본문 표의 값도 대조합니다. 첫 열은 표본명입니다.
- `correct`에 전달하는 구절 교정 목록에서 `implication`과 `conclusion`에 각각 `{{scope}}`를 한 번 넣습니다. 검산한 결과에 맞춰 표본과 비교 방법을 넣고, 다른 고정 기준에서 결론이 바뀌면 함께 표시합니다. 보충 판정표에는 모든 방향 예측과 실패를 남깁니다. 새 측정 원고의 표 주석은 비교 수에 따른 정규 근사의 개별 명목 수준과 전체 95% 기준, 부트스트랩의 개별 95%를 구분합니다.
- `verify --preview`로 수정된 검토 입력을 확인합니다. 재심을 요청받고 사용을 승인받은 경우에만 `review`를 실행합니다. 이전 판정과 지적은 보내지 않습니다. 집계 검산은 S1만으로 가능하며 원자료에서 다시 계산할 때는 `--inputs`와 해당 연구의 재현 코드를 사용합니다.

### 센서의 임계값 지속시간과 저장 용량 비교

새 연구의 질문과 같은 'question'을 가진 JSON으로 시작합니다. 이 경로는 12개 정수 눈금(−1000~1000)을 48비트에 기록합니다. 관측 간격과 단위, 블록 수, 기준값과 방향, 관측망과 센서 종류는 연구별로 지정합니다. 기기 교정이나 물리량의 측정불확도는 이 계산으로 추정하지 않습니다.

~~~powershell
python scripts/journal.py sensor-plan PROJECT --plan PLAN.json
python scripts/journal.py sensor-run PROJECT --plan PROJECT/matrix/inputs.json
python scripts/journal.py sensor-check PROJECT --plan PROJECT/matrix/inputs.json
python scripts/journal.py sensor-paper PROJECT --plan PROJECT/article.json
~~~

- 계획에 minutes, blocks, block=12, bits=48, cutoffs, assumptions, decision, budget_test, scope와 panels를 둡니다. 각 표본은 name, role(reference 또는 external), network, sensor, unit, sites, min_cases, min_sites, period, grid, screen, side(lt 또는 ge), thresholds가 필요합니다. 첫 경계와 손실 기준이 주 분석입니다. 외부 표본은 관측망과 센서 종류를 모두 바꿉니다. 별도 기간에 비교할 방법은 새 자료를 얻기 전 sensor-reserve로 한 번 더 고정할 수 있습니다.
- 입력 목록의 sources 배열은 계획 순서로 panel, site, file, scheduled, kept, source_sha256을 받습니다. 같은 폴더의 CSV는 머리글 없이 사례 번호, 원래 분 단위 지속시간(없으면 −1), 시간순 눈금으로 구성합니다. 기기와 날짜가 겹치거나 저장 후 재현에 실패하면 중단합니다. 지점별 동일 가중치, 고정 시각별 건수, 순위 기록과 진폭 양자화의 오차 및 허용 구간을 함께 확인합니다.
- article.json은 필자 원고와 출처, 규격을 입력받습니다. sections의 body에는 문단, sub, equation, table, chain, plot을 넣습니다. 문헌은 [@key], 계산값은 예를 들어 <<A.scores.0.mae.Nested:.3f>>로 연결합니다. 선택 항목 transition_bands의 manifest와 limits를 지정하면 주 분석과 일치하는지 검사한 탐색용 구간표를 추가합니다. public_site_codes를 명시하지 않으면 도표의 지점 이름은 일련번호로 표시합니다. 인용 근거와 방법 설명에 개인정보를 넣지 마세요.
- Paper Factory에서 익명 PDF를 만든 뒤 verify --preview로 전송할 원문을 검토합니다. review는 승인된 내용에 한해 한 번만 실행합니다. sensor-prepare는 별도 저자 정보로 로컬 확인용 원고와 입력표를 만듭니다. 내부 심사 결과와 저자 승인 여부는 별개입니다. 합성 입력과 검증 예시는 tests/test_journal_sensors.py에 있습니다.

### 학술지 비교와 추가 문헌 대조

연구 주제와 공개 규정의 출처를 후보별로 기록하면 `venues`가 주제 일치 항목, 투고·게재·페이지·컬러 비용, AI 사용 조건과 분야별 지표를 대조합니다. 규정을 자동 수집하거나 주제 일치 개수를 게재 확률로 환산하지 않습니다. 학술지 결정 전에는 `selected`와 `query`를 생략할 수 있습니다.

```text
python scripts/journal.py venues PROJECT --plan data/venues.json
python scripts/journal.py queries PROJECT --plan data/venues.json
python scripts/journal.py search PROJECT --plan data/venues.json --allow-search TOKEN
python scripts/journal.py target PROJECT --plan data/target.json
```

- `venues.json`의 `topics`와 각 `venues[]`의 `topics`는 비교할 주제어 목록입니다. 후보마다 `name, issn, checked, route, fees, drafting, basis, guidance, metrics`를 적습니다. 확인일은 YYYY-MM-DD, 출판 경로는 `subscription` 또는 `open`, AI 규정은 `disclose, permission, prohibited, unknown` 중 하나입니다. `guidance`에는 `scope, instructions, fees, ai`의 HTTPS 주소가 필요합니다.
- `fees`의 `submission, publication, pages, colour`를 각각 `free, paid, unknown`으로 구분합니다. 자유 양식이나 선택형 공개 출판 안내만으로 투고료를 무료로 표시하지 않습니다. `metrics[]`에는 `system`(JCR, SJR, CiteScore), `year, field, value`(문자열), `quartile`(1~4), `source`(publisher, index, secondary), `url`을 적습니다. 수치나 등급을 모르면 null로 두세요. JCR 순위 `rank, total`을 함께 적으면 분위와 대조합니다.
- 선택한 ISSN을 `selected`, 공개 영문 주제어를 `query`에 넣고 `queries`로 실제 전송 URL을 확인합니다. 승인한 `search`만 Crossref에 요청합니다. `venue-search.json`에 최초 결과를 고정합니다. 같은 저널의 검색 결과를 최대 25건까지 보며, 다른 학술지와 키워드까지 포괄한 검토가 필요한 경우 아래의 기본 검색도 사용하세요.
- `target`은 집필과 근거 점검이 끝나고 `correct`와 `review`를 실행하기 **전**에 연결합니다. 이미 검토한 연구는 기존 기록을 보존하고 새 연구에서 시작합니다. 선택지의 `limits`에 예를 들어 `{"format":"latex","words":5000,"abstract":200,"running":60,"keywords":[2,5],"graphic_words":40,"figure_mm":[50,60],"orcid":false}`를 지정합니다. 자유 양식 LaTeX와 그래픽 초록에 맞는 경로입니다. 보충자료 안내를 참고문헌 뒤에 두려면 `support_before_references`를 false로 지정합니다.
- `target.json`에 `catalog`(venues.json 상대경로), `keywords`, 그래픽 초록 문구 `summary`, 기여와 선행연구 관계 `contribution, relation`, 실제 AI 사용 범위 `ai`를 적습니다. `papers[]`에는 `doi, url, metadata, sections, anchors, overlap, difference, limit`가 필요합니다. `metadata`는 Crossref 개별 논문 응답, `sections`는 `doi, title, url, access, sections`를 담은 파일입니다. 두 경로는 설정 파일 기준입니다. 본문의 서로 다른 절 두 곳 이상에서 허용된 짧은 발췌와 그 안에 한 번만 나오는 구절을 각각 `sections` 객체와 `anchors`에 같은 절 이름으로 넣습니다. 구절 대조와 PDF 전문 확인은 별도로 집계합니다.
- `graphic`은 예를 들어 `{"table":"Delay","by":"Group","rows":{"A":"Batch A"},"fields":["Left","Right"],"labels":["First","Last"],"title":"Delay","unit":"Milliseconds"}`로 둡니다. 한 표에서 중복 없는 행 1~3개와 음수가 아닌 두세 측정값을 선택합니다. 열이 넷이면 마지막 둘은 범위입니다. 선택 사항인 `highlight`의 숫자는 `"The delay was {1:Left} versus {1:Right} ms."`처럼 선택 순번과 열 이름으로 연결합니다. 초록 수치와 그래프가 같은 표에서 생성됩니다.

익명 조판 후 Paper Factory의 `prepare`로 저자 확인용 문서를 만듭니다. 저자 정보와 실제 확인 내역은 로컬 `journal/author.json`에만 입력하며 `author`를 실행하기 전에 미확인 비용, AI 허용 범위, 보충 코드에 포함된 LICENSE와 제3자 제공 권한까지 확인하세요. 확인용 문서는 외부에 전송하지 않습니다. [로컬 합성 예제](tests/test_journal_venue.py)는 센서 지연시간을 사용합니다.

### 문헌과 집필

1. `sources.json`에 `queries`(영문 검색어 최대 3개), `topics`(비교 항목별 관련 단어 목록), `papers`(허용된 원문 1~20편)를 준비합니다. 각 문헌에는 `file, title, authors, year, venue, doi, url, version`을 넣습니다. `doi`가 없으면 `null`로 둡니다. `file`은 같은 폴더의 파일명이나 절대경로입니다. `preferred`로 우선할 단어를 주거나 `anchors`에 `[[2, "원문 구절"], [5, "다른 구절"]]`처럼 서로 다른 본문 쪽의 근거를 지정할 수 있습니다.
2. 공개 검색이 필요하면 `python scripts/journal.py queries PROJECT --plan data/sources.json`으로 실제 검색어를 먼저 확인합니다. 승인받은 경우에만 `search`에 같은 계획과 `--allow-search TOKEN`을 넘깁니다. `evidence`와 `check-texts`도 `--plan data/sources.json`을 받습니다. 원문 식별 정보와 근거가 있는 쪽을 검사합니다. 선택한 전문과의 대조만으로 최초 발견을 단정할 수 없습니다.
3. `python scripts/journal.py verify PROJECT --preview`의 `next_stage`, `preview`와 `token`을 확인합니다. 승인된 단계만 `python scripts/journal.py STAGE PROJECT --allow-codex TOKEN`으로 진행합니다. 공개 가능한 질문, 전처리 설명, 검증된 원문 발췌, 계산과 집계, 원고를 사용합니다. 원본 로그와 단위 ID는 모델 입력에서 제외합니다. 사용자가 작성한 설명에 개인정보가 섞이지 않았는지도 확인하세요.
4. 저널 작업에서 Codex CLI 응답을 최대 15분 기다립니다. 응답 없이 끝난 요청도 기록하고 사용량에 포함합니다. 자동 재시도는 없습니다. 다시 요청할 때는 같은 입력을 `verify PROJECT --preview`로 확인하고 승인 범위 안에서 새 확인값을 사용합니다. 응답을 저장한 단계는 다시 실행할 수 없습니다.

| 순서 | 작업 |
| --- | --- |
| `write → audit → revise → check` | 초안, 계산·인용 점검, 지적에 따른 추가 분석과 수정, 근거 재대조를 진행합니다. `revise` 전에는 `context`로 출처·열·처리 설명 세 칸의 배열을, `check` 전에는 `references`로 논문별 권호·쪽수와 데이터 인용을 보완할 수 있습니다. |
| `polish` | 남은 지적이나 형식 오류가 있을 때 진행합니다. |
| `plan-followup → followup → integrate` | 후속 검증이 필요하면 전체 검토 전에 추가 가설과 판정 규칙을 등록하고 측정합니다. 마지막 단계에서만 계정을 사용합니다. |
| `correct` | 필요한 경우 전체 검토 전에 `field, before, after`를 담은 배열로 한 번만 정확한 구절을 교정합니다. 자료 설명의 둘째 열은 `fields`, 셋째 열은 `processing`으로 지정합니다. 설명에서 수치·해시·URL은 바꿀 수 없습니다. |
| `review` | 이전 지적과 판정을 제외하고 현재 원고와 근거로 한 번만 전체 검토합니다. |
| `respond → resolve` | 필수 수정이 있으면 고친 뒤 해당 부분만 확인합니다. 첫 판정과 검토 당시 원고 해시가 유지됩니다. |

후속 계획은 `kind, hypothesis, criterion, limits, config`로 구성합니다. 측정값 연구의 `config`는 원래 계획의 절대경로 `original`, 새 `sources`와 예상 방향 `direction`(`increase` 또는 `decrease`)입니다. 첫 계획과 다른 파일을 쓰고 원래 단위 ID를 제외합니다. `plan-followup`, `followup`, `replay-followup`에 동일한 `--plan data/followup.json`을 사용합니다. 같은 기록에서 선택법을 바꾼 분석은 독립 표본 검증으로 세지 않습니다.

공개 원본의 위치를 보완하려면 `respond` 전에 `provenance`로 `directory`(로컬 절대경로)와 `archives`(`source, file, url, sha256` 객체의 배열)가 있는 JSON을 지정합니다. `check-archives`에 같은 파일을 주면 해시를 대조합니다. 원본의 공개 URL과 해시만으로 파일의 이용 허가를 보증하지 않습니다.

### 여러 번 측정한 후보 성적표

같은 문제와 같은 반복 번호에서 얻은 후보별 점수를 비교할 때는 `journal_selection.py`로 대응 측정용 CSV를 만듭니다. 높을수록 좋은 0~1 점수에만 사용합니다. 각 후보 CSV는 첫 열이 문제 이름이고 나머지가 동일한 순서의 반복 열입니다. 추가 문제의 이름과 후보별 평균이 있는 공개 표로 두 패널을 나눕니다. 준비 파일은 원자료 옆에 둡니다.

```json
{
  "scores": [
    {"label":"A", "file":"a.csv", "published":"A"},
    {"label":"B", "file":"b.csv", "published":"B"}
  ],
  "membership":"published.csv", "fixed":"A", "omit":"0"
}
```

```sh
python scripts/journal_selection.py selection.json original initial.csv
python scripts/journal_selection.py selection.json additional later.csv
```

출력 파일을 확인할 때는 같은 명령에 `--verify`를 붙입니다. 각 열을 한 번씩 제외해 평가용으로 남깁니다. Single은 다른 열 하나씩에서 고른 후보의 평가값을 평균하고, Pooled는 다른 열 전체 평균으로 고른 후보를 평가합니다. 공동 1위는 같은 비중으로 평균합니다. 과제 이름과 열이 맞지 않거나 점수가 누락됐거나 추가 문제의 공개 평균과 차이가 0.000001을 넘으면 중단합니다. 같은 열에 같은 사례를 썼는지는 원 연구에서 확인하세요.

연구 계획에 `design`은 `paired`, `unit`은 `task`, `group`은 `policy`, `groups`는 `["Single","Pooled"]`, `value`는 `accuracy`, `measure`는 `percentage points`로 씁니다. 첫 자료와 후속 자료에 각각 CSV 한 개를 지정하고, 후속 계획의 `config`에 `"selection":"selection.json"`을 추가하면 원 성적표에서 두 파일을 재생성해 대조합니다. 전체 평균 최고 성적과의 차이도 두 항으로 나눠 검산합니다. 동일한 사례가 여러 열에 들어 있는 평가에서는 열을 제외해도 사례가 분리되지는 않습니다.

### 검산과 저자 확인

```sh
python scripts/journal.py export PROJECT
python scripts/journal.py verify PROJECT
python scripts/journal_verify.py PROJECT/journal/S1_File.json
```

마지막 명령은 표준 라이브러리만 사용합니다. 기록 연결 연구에는 `--resample`을 붙여 대응 집계에서 구간도 확인할 수 있습니다. 원자료 재계산과 보충 자료 검산은 구분합니다. `paper.md`, `paper.tex`, `S1_File.json`, 저자용 `report.md`와 검증 기록은 보존합니다. 선택한 계획과 자료의 위치도 보관하세요.

원 연구 폴더 없이 재현할 때는 로컬 Think Tank에서 `python scripts/journal_reproduce.py S1_File.json --plan inputs.json`을 실행합니다. 공개 성적표와 원자료는 사용 권한을 확인해 별도로 준비합니다. 이 명령은 자료를 내려받거나 모델을 호출하지 않습니다.

- 조화계는 `--plan` 없이 보충자료에 기록된 계산을 다시 합니다.
- 분류 임계값과 기록 연결은 `{"files":["a.zip","b.zip"]}`처럼 보충자료에 해당하는 로컬 파일명을 모두 적습니다. 자료 폴더가 다르면 `directory`에 절대경로를 지정합니다. 원본은 파일 내용으로 구별합니다. 기록 연결은 파일별 출처가 있는 연구에서 월별로 정렬된 UTC 기록과 앞선 비교의 공개 GA4 표를 지원합니다.
- 연속 측정값은 원자료 옆에 `{"sources":[{"label":"Lab","files":["initial.csv"]}],"followup":[{"label":"Other","files":["later.csv"]}]}`처럼 작성합니다. 후속 비교가 없으면 `followup`을 생략합니다. 성적표로부터 비교했다면 `"selection":"selection.json"`도 입력합니다.

연구 폴더가 있으면 `python scripts/journal.py reproduce PROJECT --plan inputs.json`으로 저장된 원고와 검토 기록도 함께 대조합니다. `observations_matched`는 계산값 일치 여부이고 `identical_recorded_code`는 당시 해시를 기록한 분석 파일의 일치 여부입니다. 전송용이 아닌 로컬 파일 목록, 저자 양식, 내부 점검표는 공유 전에 분리합니다.

Paper Factory에서 익명 PDF를 만든 뒤 실제 저자가 `author.json`에 영문 성명과 소속, 교신 이메일, 코드 접근 방법, AI 결과를 직접 검증한 방법, 해당하는 윤리 심의 근거와 커버레터 내용을 작성합니다. `confirmed`는 각 사항을 확인한 뒤에만 `true`로 지정합니다. `author`는 해당 원고의 해시를 대조하고 저자용 TeX를 로컬에서 만듭니다. 이 명령의 출력은 비공개입니다. 저자 양식은 집필·검토 요청에 포함되지 않습니다.

필수 수정 없음과 수정 지점 확인을 별도로 보고합니다. 제품의 내부 검토는 실제 학술지의 동료 심사나 게재 예측을 대신할 수 없습니다. 연구자 본인의 지적 기여, 원본 제공 권한, AI 사용 공개, 저자 전원 동의와 제출 시점의 학술지 요건을 확인하세요. 두 도구 모두 외부로 투고하지 않습니다.

[PLOS의 코드 제공 지침](https://journals.plos.org/plosone/s/materials-software-and-code-sharing)은 출판 시 결과의 근거가 된 분석 코드를 제한 없이 제공하는 것을 원칙으로 합니다. 이 저장소는 사용 허락이 필요합니다. `data_and_code_rights`를 확인하기 전에 어떤 코드를 어떤 조건으로 제공할 수 있는지 검토하세요. [AI 사용 지침](https://journals.plos.org/plosone/s/ethical-publishing-practice)에 맞게 각 도구의 역할과 저자가 결과를 확인한 방법을 기록하세요.

### 기존 논문을 원자료부터 재분석하기

원 연구와 별도로 `research.json`에 새 질문이 있는 프로젝트를 준비합니다. 원 연구는 내보내기를 마친 상태여야 합니다. 모든 경로는 절대경로를 권장합니다. `baseline.json`의 `previous`는 원 프로젝트, `inputs`는 위의 원자료 재현용 JSON 경로입니다. 계산만 하는 연구는 `inputs`에 빈 문자열을 씁니다.

```sh
python scripts/journal.py baseline PROJECT --plan baseline.json
python scripts/journal.py plan-revision PROJECT --plan design.json
python scripts/journal.py reanalyze PROJECT --plan files.json
python scripts/journal.py verify PROJECT --preview
```

`design.json`에는 기존 계획의 `kind`, `hypothesis`, `alternative`, `test`, `limits`, `data`, `human_data`와 함께 `prior_knowledge`에 이미 본 결과, `comparison`에 후보 선정 근거와 비교 방법, `ethics`에 자료 위험과 보호 방법을 적습니다. `config`는 새 분석의 설정으로 바꿉니다. 기존 사람 관련 자료의 보호 설정은 유지합니다. 분석 전에 기존 비교를 재현할 수 있는 설정인지 확인합니다. 로컬 계획 기록은 공개 사전등록을 대신하지 않습니다.

| 연구 유형 | 추가 설정과 적용 범위 |
|---|---|
| `oscillators` | 세 입자 조화계 비교 후 `a`, `couplings`, `masses`, `windows`, `sizes`, `seeds`, `trials`, `tolerances`로 분리 가능한 반발계를 계산합니다. 같은 수를 채택한 선별법끼리 비교합니다. |
| `thresholds` | 기존 실험과 추가 자료의 분할을 사용합니다. `ranges`에 기준 구간을 먼저 적고 `additional`에 추가 자료 설정을, `comparators`에 `["Midpoint","Absolute"]`를 지정합니다. 비율 보존과 절대 손실, 양 끝과 내부 최댓값을 구별합니다. |
| `measurements` | 대응 성적표 연구에 사용합니다. `matrices`는 성적표 설정, `archive`는 공식 훈련·시험 파일이 있는 단변량 .ts ZIP입니다. 후보, 기준 분류기, 예산 및 크기 제한은 `journal_budget.py`의 `inputs`와 `outer`를 따릅니다. 같은 가상환경에 NumPy와 SciPy가 필요합니다. 과제별 기대 성능과 한 번의 선택에서 생기는 손실을 구분합니다. |
| `linkage` | 시간순 UTC 기록에서 `panels`의 자료·기간·파일, `thresholds`와 `gaps`의 기준값 포함 격자, 최소 분모 `minimum`, 별도 방문자 ZIP `external`을 지정합니다. 격자 전체에서 한 ID씩 제외하고, 다른 자료와 겹치는 문자열을 제외한 결과도 계산합니다. 방문자 단위 비교만으로 세션 선택의 독립 재현을 주장할 수 없습니다. |

`files.json`은 `{"input.zip":"C:/data/input.zip"}`처럼 파일명을 같은 이름의 로컬 절대경로에 연결한 객체입니다. 수치 계산만 하는 연구는 `{}`를 씁니다. 원자료나 이 경로 목록은 모델에 보내지 않습니다. 분석 코드가 바뀌면 `replay-revision`에 같은 목록을 지정해 재현합니다.

1. `queries`로 확인한 검색어와 승인값을 `search`에 사용합니다. `evidence`로 허용된 전문과 인용 위치를 고정하고 `references`로 서지를 채웁니다. `check-texts`는 같은 목록으로 원문을 다시 대조합니다.
2. `verify --preview`의 본문과 토큰을 확인하고, 해당 프로젝트에서 안내한 단계만 한 번씩 실행합니다. `redraft`와 `scrutinize`는 집필과 독립 심사입니다. 필수 수정이 있으면 `amend` 전에 `additional-analysis`로 보충 계산을 기록할 수 있습니다. 보충 설정에는 자료 이용 조건 `access`와 과제군 `families`를 지정합니다. 과제군이 없으면 빈 배열을 씁니다. 기록 연결 연구에는 `files`에 대응 원자료 목록과 `ranks`에 대체 순위 수를 넣습니다.
3. `referee`는 수정 원고 전체를 심사합니다. 추가 지적이 있으면 `correct`에서 `field`, `before`, `after`가 있는 JSON 배열로 고친 뒤 `rereview`, 필요한 경우 한 번 더 교정한 뒤 `postcheck`를 실행합니다. 각 심사는 현재 원고와 공개 근거만 봅니다. 중단된 요청도 횟수에 포함하며 다시 실행하려면 새 확인값이 필요합니다. 이전 판정은 보존합니다.
4. 최종 심사와 원고가 일치하면 `export`로 저자 검토용 묶음을 만듭니다. `report.md`에서 필수 수정·자료 공개·저자 확인을 별도로 봅니다. `S3_Inputs.json`은 개별 관측값을 제외한 입력 명세입니다. 희소 집계표와 코드의 공유 조건은 따로 확인하세요.

내보낸 폴더에서 아래 첫 명령은 표와 원고의 일치 여부를, 두 번째는 해당 연구의 원자료를 다시 계산해 확인합니다. S1에 기록한 Python과 수치 패키지 버전을 사용하세요. 검산 프로그램은 저장소·계정·인터넷 연결 없이 실행됩니다.

```sh
python S2_Code.zip S1_File.json
python S2_Code.zip S1_File.json --raw files.json
```

#### 같은 표본에서 결론이 바뀌는지 먼저 검사하기

서로 대응하는 측정값이 있으면 연구 분야와 관계없이 `python scripts/journal.py paired-check PROJECT --plan paired.json`을 쓸 수 있습니다. 계정 호출 없이 결과를 표준 출력으로 보냅니다. 연구 폴더에 원자료, 집단명, 결과 파일을 쓰지 않습니다.

```json
{"csv":"C:/data/paired.csv","minimize":false,"loss":0.5}
```

```csv
reference,candidate,group,weight,controlled_reference,controlled_candidate,secondary_reference,secondary_candidate
6,8,A,1,7,7,10,9
5,7,A,1,6,6,8,8
8,7,B,6,8,6,4,6
```

한 행은 두 방법으로 측정한 같은 대상입니다. 첫 두 열만 필수입니다. `group`은 집단, `weight`는 양의 가중치입니다. `controlled_` 두 열에는 조건을 맞춘 비교를, `secondary_` 두 열에는 다른 결과 지표를 함께 넣을 수 있습니다. 식별 열은 제외하세요. 작을수록 나은 지표면 `minimize`를 켭니다. 모든 지표에 같은 방향을 적용하므로 방향이 다르면 먼저 맞추세요. `loss`는 같은 단위의 손실 기준이고 이를 **초과**한 건수를 셉니다.

결과가 양수면 후보가 유리합니다. 단위별 평균, 가중 평균, 집단별 평균에 같은 비중을 준 결과를 구별합니다. 한 단위와 한 집단을 각각 빼고 가중 평균이 뒤집히는지도 검사합니다. 두 지표가 대립하면 가중 평균의 단순 선형 비용이 같아지는 비율을 보고합니다. 관측 단위가 독립적인지와 비용 모형이 적절한지는 별도로 검토하세요.

두 `controlled_` 열이 있으면 조건을 맞추기 전후로 가중 평균 차이의 절댓값이 얼마나 변했는지도 계산합니다. 원래 조건과 통제 조건에서 **같은 행 또는 같은 집단**을 동시에 제외해 변화량의 범위와 방향이 뒤집힌 건수를 표시합니다. 차이가 줄었다고 정확도가 좋아졌다는 뜻은 아닙니다. 방향 판정에서 0과의 거리가 `1e-10` 이하면 0으로 취급합니다.

설정에 `"tolerances":[0.001,0.01]`을 추가하면 각 허용차에 대해 개선, 범위 안, 악화 건수를 따로 셉니다. 경곗값은 범위 안으로 분류합니다. 이 값은 예시입니다. 두 번째 지표에도 같은 단위를 적용할 수 있는지 확인하세요. 원래 평균이나 손실은 바꾸지 않습니다.

#### 이미 재분석한 연구에 검증 추가하기

이전 `S1_File.json`의 형식이 `Think Tank revision S1`이면 같은 `baseline` 경로에서 시작합니다. 기존 `protocol.config`를 그대로 두고 새 설계의 `challenge`에 비교 조건을 지정합니다. 입력 파일 내용과 같은 출처의 모집 기간이 겹치는지 `reuse`에서 확인하세요. 같은 기간에 대상 선정만 바꾼 결과는 새로운 외부 검증 근거가 되지 않습니다.

| 유형 | `challenge` 설정 | 첫 심사 뒤 보충 계산 |
|---|---|---|
| `thresholds` | `scorers`에 `["Logistic","Forest"]`, `alpha`, `trees`, `leaf`, `seed`, `limit`, `material` | 새 점수와 기존 점수의 동시 손실, 최악 사례, 가중치와 자료별 제외 |
| `measurements` | 추가 `seeds`, 이미 본 개수 `explored`, `material`, `families`, 1부터 최대 예산까지 증가하는 `budgets` | `subset`에 중간 예산을 지정해 동점까지 포함한 선택 손실을 정확히 열거 |
| `oscillators` | `blocks`, `harmonic`, `asymmetry`, `repulsive`, `windows`, `kept`, `meshes`, `derivative_mesh`, `step`, `precision` | 보정 전후 오차, 같은 채택 수와 같은 문턱, 정확한 계산의 누락 |
| `linkage` | `external`에 `name`, `files`, `boundaries`를 넣고 `gap`, `threshold`, `opportunity`, `ranks`, `draws`, `seed` 설정 | `files`에 원자료 경로 객체를 넣어 고정한 최초 집단, 같은 후보 기간, 대체 순위와 결과 정의 비교 |

이 경로에서는 `additional-analysis`의 설정으로 `{"analysis":"paired"}`에 위 표의 추가 필드를 넣습니다. 반복 평가와 수치 계산은 `analysis`를 `decision`으로 지정하면 영향이 큰 과제, 근사 오차 또는 점수의 상대 척도와 비용에 따른 선택까지 분석합니다. 이미 `paired`를 실행했다면 교정 단계에서 `{"analysis":"decision","edits":[...]}`로 한 번 추가할 수 있습니다. 필요한 수치 패키지는 프로젝트 가상환경에 둡니다. 검증에 쓴 버전은 Python 3.15.3, NumPy 2.5.5, SciPy 1.18.1, scikit-learn 1.10.0, threadpoolctl 3.8.0입니다. 해당 연구에 쓴 버전은 S3에 기록됩니다.

사건 기록의 선택 기간을 비교하려면 `additional-analysis`에 `analysis`를 `paired`로 두고 `files`와 `spans`를 함께 넣습니다. 예를 들어 `opportunity`가 7일이면 `spans`를 `[1,3,7]`로 지정할 수 있습니다. 마지막 값은 공통 적격 기간과 같아야 합니다. 기간마다 같은 대상과 최초 집단을 고정하고 측정 기준과 공백을 교차합니다. 한 번에 같은 대상 하나를 모든 조건에서 빼고 두 절댓값의 차이를 다시 구합니다. 이미 기간 없이 계산했다면 수정본 심사 뒤 다음 교정 전에 기간 검사를 한 번 추가할 수 있습니다.

이 검사를 담은 논문은 S1의 상세 집계 없이도 본문 표와 선택 기간별 보충표를 검산할 수 있습니다. S3의 `keyed_files`에 든 파일을 이용 조건에 따라 확보하고 파일명과 절대 경로를 연결하는 로컬 JSON을 준비하세요. `python S2_Code.zip S3_Inputs.json --raw files.json`은 파일 지문과 계산값을 대조하고 표를 출력합니다. 전체 기간의 중복 검사와 다른 관측 단위의 계산까지 재현하려면 S1과 전체 입력이 필요합니다. 경로 목록과 희귀한 집계는 공개하지 마세요.

기간별 비교는 모든 기간에서 값이 정의된 같은 조건만 사용합니다. 격차가 줄어든 횟수와 조건마다 같은 가중치를 적용한 평균 변화량을 함께 확인하세요. 두 기준으로 선호하는 기간이 다를 수 있습니다.

원자료 획득과 독립 재계산 절차를 본문에 넣으려면 교정 파일에 `{"edits":[...],"appendix":["첫 단계 설명","다음 단계 설명"]}`을 사용하세요. 측정 기록의 원본 파일명과 SHA-256을 부록에 추가합니다. 파일명이 공개 가능한지 확인하고 개인 경로를 넣지 마세요. 부록까지 포함한 원고 전체가 다음 심사에 들어갑니다.

기간별 비교에서는 보충 계산 JSON에 `tolerances`를 넣거나 교정 단계에서 `{"edits":[...],"tolerances":[0.00001,0.001,0.01]}`로 한 번 추가할 수 있습니다. 표시된 격차 변화량과 같은 단위로 입력합니다. 허용차를 나중에 정했다면 결과를 본 뒤 선택한 예시임을 원고에 밝히세요. `rate_counts`를 `true`로 지정하면 최초 집단별 분모, 시점별 결과 건수와 순건수의 차이를 추가하고 비율로 구한 값과 대조합니다. 순건수는 개인의 행동 변화를 추적한 수치가 아닙니다.

`agreement`를 `true`로 지정하면 어떤 규칙에서만 결과가 관측됐는지 양방향 건수를 구합니다. 두 건수의 합은 분류가 달라진 대상 수이고 차는 결과 건수의 차이입니다. `fixed_heading`으로 표의 전체 제목을 교정하면 연결된 그림의 출처와 재현 검사의 제목도 함께 갱신됩니다. 측정값은 바뀌지 않습니다.

`postcheck` 뒤 필수 수정이 남으면 `available_checks`에서 아직 적용하지 않은 검사를 확인하세요. 새 수치 검산 또는 독립 재현 부록과 원고 교정이 함께 있을 때만 `evidence-review`로 전체 심사를 진행합니다. 각 근거는 한 번만 추가할 수 있으며 원고와 심사 기록은 순서대로 보존합니다. 전송 전에 변경된 원고와 근거 전체를 확인합니다.

집필 단계에서 표마다 결과 문장에 `{{행,열}}`을 넣습니다. 첫 데이터 행과 첫 열은 각각 1입니다. 숫자와 그림은 측정 표에서 가져오며 `claim_links`로 대조할 수 있습니다. 표 설명과 그림 설명은 `fixed_notes`, `fixed_support_notes`, `fixed_caption`으로 정확한 구절을 지정해 교정합니다. `fixed_history`로 선행 분석 이력의 설명을 바로잡아도 설계 원문과 판정 조건은 유지합니다. 그림 파일은 표시용 PNG와 인쇄용 TIFF입니다. 심사 입력에서 이전 판정, 원자료와 희소한 개인별 조합은 제외합니다. 내부 심사 결과와 저자의 투고·자료 공개 승인은 별도로 확인합니다.

## 연구 검증

독립 집단, 같은 대상의 전후 비교, 시간순 사건을 공통 절차로 분석합니다. Python 3.15에서 실행하세요. 자료와 계획은 연구 폴더 밖에 둘 수 있습니다. 아래는 계측기별로 측정 방법을 바꾼 예입니다. CSV와 계획 JSON을 같은 폴더에 두세요.

```json
{
  "design": "paired",
  "population": "Devices observed in the test lab with complete pairs.",
  "unit_note": "Different device IDs may share a measurement station.",
  "topics": [["calibration"], ["latency"]],
  "data": {
    "unit": "device",
    "group": "condition",
    "groups": ["before", "after"],
    "value": "latency",
    "measure": "milliseconds",
    "sources": [{"label": "Bench", "files": ["measurements.csv"]}],
    "references": []
  },
  "queries": ["instrument latency calibration paired measurements"],
  "concepts": ["calibration", "latency", "measurement"]
}
```

- `paired`는 같은 대상 안에서 B−A를 계산합니다. 양쪽 측정값이 모두 있어야 합니다. `independent`는 집단별로 다른 대상을 사용하며 ID가 양쪽에 나타나면 중단합니다. 변수에 맞는 열 이름을 지정하세요. 각 대상과 조건의 반복 측정은 먼저 평균냅니다. 누락된 ID·측정값과 제외된 단위 수, 행에 같은 가중치를 준 결과도 표시합니다.
- `events`는 [이벤트 연구](#이벤트-연구)의 계획 전체를 `data`에 넣고 바깥에 `"gaps_minutes": [30, 60, 1440]`을 추가합니다. 기간·조회 기준과 달리 이 값은 활동이 끊긴 시간입니다. 첫 기준에서 최초 방문이 끝났다고 볼 때의 결과와 기록상 관측 범위, 전이 위험집단별 비율을 계산합니다. 뒤의 기준은 심사 후 추가 대조에 사용할 수 있습니다.
- 각 자료를 별도로 분석합니다. 같은 자료에 속한 여러 파일의 ID는 공유합니다. 여러 자료 간 ID를 합치지 않습니다. 기초 구간은 독립 단위가 충분하다고 가정한 정규근사이며 자료 수로 보정합니다. 이와 별도로 각 집단 또는 대응 쌍에서 독립 단위를 3,000회 재표집합니다. 희소한 변화에서 재표집 범위는 기술적인 참고치입니다.
- 이벤트 전이율이 양수인데 소수점 넷째 자리까지 반올림하면 0이 되는 경우, 원고 표에 더 많은 자릿수를 표시합니다. 이전 심사본은 원문을 보존하고 Paper Factory에서 PDF를 만들 때만 표의 표시 자릿수를 늘립니다.

```sh
python scripts/research.py init PROJECT --question "How does calibration change mean latency?"
python scripts/study.py prepare PROJECT --plan DATA/plan.json
python scripts/study.py run PROJECT
python scripts/study.py verify PROJECT --plan DATA/plan.json
```

여기까지는 계정이나 네트워크를 사용하지 않습니다. `verify`는 분석과 재표집·추가 실험을 집계 자료로 재계산합니다. `--plan`은 원본 해시도 확인합니다. `--replay`는 이벤트 연구의 무작위 키 선택도 반복합니다. 원본을 다시 집계할 때는 새 연구 폴더를 쓰세요. 원본 ID를 제외한 단위별 측정값이 저장되므로 연구 폴더의 공개 범위를 확인하세요. 집계 프로그램이 달라졌으면 `adapter_current`가 거짓으로 표시되며 이전 집계부터의 오프라인 검산만 할 수 있습니다. 새 단계는 원래 집계 버전이 필요합니다.

모든 설계에서 `population`은 추론할 대상, `unit_note`는 관측 단위의 의미와 한계입니다. 공개해도 되는 설명만 입력하세요. 생략하면 관찰한 단위로 대상을 한정합니다. 서로 다른 ID가 독립인지는 자료 구조만으로 판단할 수 없습니다. 자료별 주 분석의 보정 정규 구간과 점별 재표집 범위, 기록 선택에 따른 차이를 구분합니다.

### 시간순 자료의 관측 이력 비교

`events`에서는 장비 작동과 고장처럼 반복 사건과 결과 사건을 비교할 수도 있습니다. [이벤트 연구](#이벤트-연구)의 열 형식에서 `user_id`는 장비, `user_session`은 작동 묶음을 나타냅니다. `data.view`와 `data.purchase`에 각각 작동과 고장을 나타내는 실제 사건 이름을 넣으세요. 아래는 1월부터 2월 말까지 유입된 장비에 대해 계획 최상위에 추가할 항목의 예입니다.

```json
{
  "gaps_minutes": [30, 1440, 7200, 10080, 20160],
  "history": {
    "boundaries": ["2024-02-01", "2024-02-15", "2024-02-29"],
    "lookback_days": 30,
    "context": "mode"
  }
}
```

두 후속 집단의 길이가 같고 앞선 이력과 마지막 추적일이 자료에 포함돼야 합니다. 후속 시작일부터 ID별 첫 유효 사건의 키를 사용합니다. 직전 지정 일수에 다른 키까지 포함해 활동이 있었던 ID를 제외하기 전후로 같은 비교를 합니다. 시작 경계에 정확히 걸리는 이전 활동도 제외 사유입니다. 관측이 시작되기 전의 이력을 복원하지는 못합니다.

`history`가 있으면 2~12개 공백 기준을 모두 사후 비교로 표시합니다. 최초 키와 해시로 선택한 키 사이의 소속 집단 이동, 기준을 넘기까지 가장 긴 공백 중 다른 키의 활동을 셉니다. 선택 열 `context`가 있으면 공백 양쪽 값이 같은 건수도 셉니다. 값 자체는 저장하지 않습니다. 이 일치만으로 행동의 연속성을 단정할 수 없습니다. 심사는 후속 집단의 두 계산에 같은 단위를 뽑아 차이를 다시 추정하는 실험도 고를 수 있습니다.

분석 후 `python scripts/study.py counts PROJECT --plan DATA/plan.json`으로 원본을 확인하고 유입 구간을 다시 읽어 `study/counts.md`에 검산표를 만듭니다. 같은 집단 안의 키 교체와 집단 간 이동, 이전 활동으로 인한 제외율과 빠진 전이 수를 구분합니다. 공백 기준과 후속 집단별 분자·분모도 함께 제공합니다. 계정 사용은 없으며 원고와 심사 기록은 바꾸지 않습니다.

### 겹치지 않는 자료로 후속 검증

원 연구의 집계, 분석, 문헌 목록과 이력 설계의 검산표를 그대로 둡니다. 새 연구를 `research.py init`으로 만들고, 원본과 후속 파일이 함께 있는 폴더에 아래처럼 계획을 작성합니다. `base`는 원 연구 폴더의 절대 경로입니다. 확인할 방향과 크기 기준을 결과를 보기 전에 정하세요. 계획과 시각은 로컬에만 기록됩니다.

```json
{
  "base": "C:/studies/calibration",
  "prediction": "Mean latency decreases in a new batch of devices.",
  "replication": {"unit_policy": "disjoint"},
  "sources": [{"label": "Batch B", "files": ["next.csv"]}],
  "references": []
}
```

```sh
python scripts/study.py register NEW --plan DATA/followup-plan.json
python scripts/study.py validate NEW --plan DATA/followup-plan.json
python scripts/study.py verify NEW --plan DATA/followup-plan.json
```

독립 집단과 전후 측정에서는 원본이나 앞선 후속 표본과 ID가 겹치면 중단합니다. 시간순 사건에서는 `replication`에 `{"boundaries":["2025-01-01","2025-01-15","2025-01-29"],"gap_minutes":60}`처럼 원자료 종료 후 길이가 같은 두 유입 구간과 공백 기준을 지정합니다. 원본 전체에 나타난 ID와 앞선 후속 표본에 포함된 ID를 제외한 뒤, 원래 관측 기간과 기준으로 계산합니다. 기간이 부족한 자료는 `replication` 안에 `"secondary":{"Bench":{"days":[7,14],"boundaries":["2025-01-01","2025-01-08","2025-01-15"]}}`처럼 자료 이름별로 보조 비교를 지정합니다. ID가 달라도 같은 대상일 수 있고, 관측 기간이 달라지면 원래 결과의 재현 여부를 판단할 수 없습니다.

사건 자료의 후속 분석 후 `python scripts/study.py counts NEW --plan DATA/followup-plan.json`을 실행하면 원본과 후속 파일 해시를 확인하고 `study/counts.md`에 집단별 전체 전이표를 작성합니다. 이력 비교가 있으면 재시작 전체·잔류·제외 표를 함께 출력합니다. 같은 표본에서 선별 전후 차이를 검산할 때는 상태 쌍과 잔류 여부를 묶어 재표집하세요. 후속 연구의 `verify`는 이 표가 있으면 저장된 집계와도 대조합니다.

### 심사 후 다른 진입 집단으로 재검증

시간순 사건 연구에서 후속 검증과 재심이 끝나면 새 프로젝트를 만듭니다. 이미 심사한 원고, 문헌, 판정과 계획은 기존 위치에 유지합니다. 추가 계획의 `previous`는 처음 진행한 후속 연구의 절대 경로입니다. 다음은 장비 작동 기록의 예입니다. 원래 연구와 후속 연구에 같은 자료 이름을 사용하고, 각 파일과 추가 계획을 같은 폴더에 둡니다.

```json
{
  "previous": "C:/studies/device-followup",
  "source": "Bench",
  "mode": "archive",
  "boundaries": ["2025-02-01", "2025-02-08", "2025-02-15"],
  "prior_checks": {"Bench": ["negative", "absolute_at_most"]},
  "checks": ["earlier_higher", "attenuation"],
  "magnitude": 0.05,
  "availability": "Later entrants are observable in the existing archive.",
  "references": []
}
```

- `archive`는 원래 진입 기간과 재시작 기간이 끝난 뒤 기존 파일에서 새로 나타난 ID를 분석합니다. 첫 날짜를 원본 파일 시작일에 맞추고, 원본에 속하는 진입 구간의 길이를 같게 합니다. 과거 파일에 등장한 ID는 키가 없는 경우도 제외합니다. 앞선 별도 후속 분석에서는 원본 파일 전체에 등장한 ID를 이미 제외했습니다. 새 분석과 기존 분석은 관측 시기와 파일을 공유하므로 내부 검증으로 보고합니다.
- `later`는 앞선 후속 파일까지 모두 끝난 뒤의 새 기록입니다. 여기에 `"files": ["next.csv.gz"]`를 추가하세요. 모든 이전 파일의 ID를 제외합니다. 관측 기간, 노출 기준, 공백 기준은 그대로 유지합니다. 두 방식 모두 긴 추적 기간을 채울 수 없거나 중간에 하루가 통째로 빠지면 분석을 중단합니다.
- `prior_checks`는 앞선 기준을 결과가 나온 뒤 다시 명시한 것이고, `checks`는 이번 분석 전에 고정할 예측입니다. `positive`와 `negative`는 C의 부호, `absolute_at_most`는 절댓값이 `magnitude`%p 이하인지 판정합니다. `earlier_higher`는 최초 상태 1 중 상태 4로 이동한 비율이 A에서 더 높은지, `attenuation`은 공백 제한으로 C의 절댓값이 줄었는지 판정합니다. 공백 제한은 노출 사건과 결과 사건을 함께 자릅니다. 분모가 없으면 해당 판정을 보류합니다.

```sh
python scripts/study.py register NEW --plan DATA/entry-check.json
python scripts/study.py validate NEW --plan DATA/entry-check.json
python scripts/study.py counts NEW --plan DATA/entry-check.json
python scripts/study.py verify NEW --plan DATA/entry-check.json
```

등록과 분석은 로컬에서 진행합니다. 원본 전문 검산은 이전 후속 연구의 `texts.json`으로 합니다. 검산한 원고와 이전 수정 지적, 새 집계로 `revise`를 진행한 다음, 수정한 원고와 공개 문헌 근거로 `reassess`를 진행합니다. 각각 사용자 승인이 필요합니다. 원고에는 자료 범위와 각 예측의 판정, 집단별 전체 전이표, 두 규칙의 상태를 연결한 집계표를 포함합니다. 표에 나온 방향만으로 효과 크기가 재현됐다고 판단하지 마세요. 공백 기준을 여러 개 살펴본 결과도 탐색으로 표시합니다.

이 단계의 `counts`는 심사 원고와 별도로 전이율 차이의 보수적 95% 구간도 계산합니다. 각 집단 안에서 독립인 이항 관측을 가정하고 두 집단의 Clopper–Pearson 97.5% 구간을 구해 반대쪽 끝점을 뺍니다. Bonferroni 보정은 이 차이 하나에 적용합니다. 전이 한 건을 바꾸는 경우와 해당 ID를 두 분석에서 함께 빼는 경우를 구분합니다. 0 부근의 절댓값은 변화가 매끄럽지 않아 재표집 구간의 부호만으로 감소를 확정할 수 없습니다.

### 같은 기록에서 연결 규칙 비교

시간순 사건 연구에서 분석이 끝난 원 연구, 후속 검증 또는 후속 진입 집단 연구를 선택합니다. 연구 질문이 바뀌므로 새 프로젝트를 사용합니다. 아래 `SOURCE`는 기존 연구 폴더, `NEW`는 새 프로젝트입니다.

```sh
python scripts/research.py init NEW --question "How sensitive are cohort comparisons to linking device logs across idle periods?"
python scripts/study.py linkage NEW --plan SOURCE/research.json
python scripts/study.py verify NEW
```

관측 대상, 키, 진입 집단과 추적 기간을 고정하고 네 가지 방식으로 C를 계산합니다. C는 추적 기간을 늘릴 때 결과 사건 발생 이후의 노출을 제외하는 규칙이 집단 간 격차 비교에 주는 변화입니다. 장비에서는 노출이 작동 신호, 결과가 고장일 수 있습니다.

| 방식 | 공백 뒤 노출 | 공백 뒤 결과 |
|---|---|---|
| 계속 연결 U | 포함 | 포함 |
| 노출만 중단 E | 제외 | 포함 |
| 결과만 중단 O | 포함 | 제외 |
| 둘 다 중단 G | 제외 | 제외 |

같은 키에서 기준 이상 공백이 생기면 그 직후의 사건부터 해당 기록을 끊습니다. 새 연구에서 D는 같은 시점의 집단 간 차이이고 J는 G에서 U를 뺀 값입니다. 노출과 결과 중 어느 쪽을 먼저 중단하느냐에 따라 차이가 달라질 수 있어 두 순서의 기여분을 평균합니다. 두 기여분의 합과 J를 대조하고, 같은 ID의 두 시점과 두 규칙을 함께 재표집합니다. 이 비교별 범위와 원래 C의 다중 비교 보정 정규구간, 같은 ID의 키만 바꾼 분포는 해석이 다릅니다. 변경 사례가 드물면 절댓값 변화의 범위만으로 모집단의 감소를 판단하지 않습니다.

#### 연결 규칙의 후속 검증

완료한 연결 규칙 연구를 `linkage`에 지정하고 다음 형식으로 계획을 작성합니다. 같은 출처라면 같은 자료 이름을 사용합니다. 새 파일과 모든 이전 파일은 계획 옆에 있어야 합니다.

```json
{
  "linkage": "C:/research/reviewed-linkage",
  "target": "Lab A",
  "source": "Lab B",
  "files": ["new-events.csv.gz"],
  "boundaries": ["2025-01-01", "2025-01-15", "2025-01-29"],
  "direction": "decrease",
  "dominant": "exposure",
  "description": "The new site uses different device codes and the same event definitions.",
  "references": []
}
```

1. 빈 프로젝트에서 `python scripts/study.py register NEW --plan PLAN`을 실행합니다. 원 연구의 추적 기간, 노출 기준, 공백 한도를 유지합니다. 두 진입 기간의 길이는 같아야 하며 앞선 모든 자료의 관측 종료일보다 늦게 시작합니다. J의 방향은 `increase` 또는 `decrease`, 기여분은 `exposure` 또는 `outcome`으로 고정합니다. 두 번째 판정은 첫 번째를 충족하면서 지정한 기여분이 같은 방향이고 변화량 절반을 넘어야 합니다.
2. `python scripts/study.py validate NEW --plan PLAN`으로 새 ID 문자열을 앞선 모든 원본과 대조하고 일치한 ID를 제외합니다. 다른 출처에선 같은 사람인지 확인할 수 없습니다. 공백에 도달한 키가 없으면 두 규칙의 차이가 0으로 고정됩니다.
3. 필요한 경우 집필 전에 `python scripts/study.py pool-keys NEW --plan PLAN`으로 처음 선택한 ID와 진입 시각을 유지한 채 그 시각부터 같은 ID의 모든 키를 함께 셉니다. 이 사후 탐색은 고정 판정에 포함하지 않습니다. `verify NEW --plan PLAN`으로 입력 파일과 결과를 대조합니다.

#### 실제 공백이 있는 다른 출처에서 재검증

앞선 후속 검증까지 심사가 끝난 뒤 위 계획의 `linkage`와 `target`은 유지하고 `reviewed`에 직전 후속 연구의 절대 경로를 추가합니다. 예를 들어 실험실 A에서 확인한 작동 신호와 고장 기록을 실험실 B에서 검증했다면, 세 번째 실험실의 이름과 파일, 새 진입 기간을 `source`, `files`, `boundaries`에 적습니다. 노출과 결과의 정의, 자료 출처와 차이는 `description`과 `references`에 명시합니다. 명령은 위와 같은 `register`, `validate`, `verify` 순서입니다.

- 기준 연구의 관측이 끝난 후부터 새 대상을 받습니다. 직전 외부 비교 자료와 달력이 겹치면 표시합니다. 모든 기존 자료의 ID와 새 출처에서 진입 시작 전에 관측한 ID를 제외합니다. 출처가 다르면 ID 문자열만 대조할 수 있습니다.
- 임의로 키를 합치지 않습니다. 원래 방식으로 선택한 같은 키에서 긴 추적 기간 안에 기준 이상 공백을 한 번이라도 겪은 수를 셉니다. 이 수가 0이면 새 검증을 중단합니다. 공백에 도달하지 않은 대상도 분석에 포함합니다.
- 기존 원본에서 공백을 다시 집계하고 저장된 공동표와 대조합니다. 대용량 기록이면 원본을 다시 읽는 데 시간이 걸립니다. 결과에서 전체 수, 공백을 겪은 수, 실제 분류가 바뀐 수를 함께 확인합니다. 기여분별 범위는 동일 ID의 두 시점과 두 규칙을 유지한 채 같은 표본을 다시 뽑아 계산합니다.

기존 파일은 그대로 두고 `study/linkage.json`에 해당 연구 위치와 입력·계산 결과의 해시를 기록합니다. 이전 분석에 쓴 원본 데이터 계획을 `verify NEW --plan PLAN`에 주면 원본 파일도 확인합니다. 기존 연구에 문헌 근거가 있을 때만 `revise`로 새 논문을 쓰고 `reassess`로 독립 심사를 받습니다. 각각 승인이 필요합니다. 추가 진입 집단 연구에서는 전이율 구간과 한 건 변경·제외 분석을 본문에 통합합니다. 과거 활동으로 대상을 제외하는 비교와 같은 대상을 유지한 기록 중단의 차이를 따로 해석하세요.

### 선행연구 전문 대조

문헌 검색 후 집필 전, 이용할 수 있는 전문 1~8편과 `texts.json`을 같은 폴더에 둡니다. 후속 연구는 원 연구의 문헌 목록을 사용합니다. 목록의 ID, 판본, 공개 주소, 서로 다른 두 쪽 이상의 짧은 검색 구절을 지정합니다. 쪽 번호는 파일의 첫 장을 1로 셉니다. 텍스트 PDF는 선택한 환경의 `pypdfium2`를 사용합니다. UTF-8 텍스트는 폼 피드로 쪽을 구분합니다.

```json
{
  "dimensions": {"measurement": ["latency", "response time"]},
  "papers": [{"id":"S1","url":"https://example.org/paper","version":"accepted manuscript",
              "file":"study.pdf","anchors":[[3,"measurement setup"],[5,"mean latency"]]}]
}
```

```sh
python scripts/study.py evidence PROJECT --plan TEXTS/texts.json
python scripts/study.py check-texts PROJECT --plan TEXTS/texts.json
```

제목·참고문헌·쪽별 텍스트와 구절 위치를 확인합니다. 계정 단계에는 검증한 발췌와 용어가 나온 쪽을 포함합니다. 원문 파일은 로컬에 남습니다. 같은 추정 대상을 다룬 연구, 방법이 비슷한 연구, 관련 주제, 판단 보류를 구분하세요. 용어가 검색되지 않거나 대조한 문헌에서 같은 정의를 찾지 못해도 최초라고 단정할 수 없습니다.

### 집필과 심사

다음은 선택 사항입니다. 각 단계 결과의 `next_stage`와 보낼 내용을 확인하고 승인한 단계에만 그 결과의 `token`을 사용합니다. 파일이나 설정이 달라지면 검산하세요.

| 단계 | 실행 명령 | 사용 범위 |
| --- | --- | --- |
| 선행연구 | `python scripts/study.py search PROJECT --allow-search TOKEN` | 공개 검색어 1~3개만 OpenAlex와 Crossref에 보냅니다. |
| 집필 | `python scripts/study.py author PROJECT --allow-codex TOKEN` | 질문, 방법, 익명 집계, 공개 문헌 메모와 초록, 연결한 전문의 발췌와 위치로 초안을 씁니다. |
| 심사 | `python scripts/study.py review PROJECT --allow-codex TOKEN` | 초안과 근거를 심사하고 허용된 추가 실험을 고릅니다. |
| 단위별 제외 실험 | `python scripts/study.py influence PROJECT` | 선택 사항입니다. 심사 후 재작성 전에 한 번, 관측 단위를 하나씩 빼서 결과 범위를 확인합니다. 계정 사용은 없습니다. |
| 재작성 | `python scripts/study.py revise PROJECT --allow-codex TOKEN` | 첫 원고와 근거, 심사와 추가 계산 결과를 사용합니다. |
| 본문 교정 | `python scripts/study.py correct PROJECT --plan EDIT.json` | 선택 사항입니다. 수정본 PDF를 내보내거나 재심하기 전에 한 번, 본문 한 곳의 서술을 로컬에서 교정합니다. |
| 재심 | `python scripts/study.py reassess PROJECT --allow-codex TOKEN` | 별도 세션에 수정본과 문헌 근거만 전달합니다. |

교정 JSON은 `{"section":"limitations","before":"Precision is unavailable.","after":"The displayed range depends on rounding."}`처럼 작성합니다. `opening`, `takeaway`, `introduction`, `discussion`, `limitations`, `conclusion` 가운데 지정한 곳에서 원문이 한 번만 일치해야 합니다. 계산표·인용·모델 응답은 바꾸지 않습니다. 외부에서 편집한 수정본은 덮어쓰지 않습니다. 교정 후에는 새 원고를 확인하고 새 확인값으로 재심하세요.

공개 문헌은 제목과 초록의 개념 일치도 및 범위로 최대 4편을 고릅니다. 선택 항목 `topics`에는 `concepts`에서 고른 관련 단어를 최대 네 묶음으로 지정합니다. 각 묶음과 일치하는 문헌을 우선 대조하고 놓친 묶음은 표시합니다. 초록 근거가 없으면 자동 집필을 중단합니다. 새 검색은 방법론 관련·인접 연구·근거 부족으로 구분하며 초록만으로 직접 검증이나 최초성을 주장할 수 없습니다. 원고에는 질문, 자료 이름, 열 이름, 검색어, 측정 단위와 공개 출처 메모가 들어갈 수 있습니다. 전송해도 되는 내용만 지정하세요.

심사가 선택한 실험과 반대 근거를 먼저 저장하고 로컬에서 계산합니다. 일반 측정값에는 중앙값·절사평균, 이벤트에는 활동 중단 기준 변경·같은 사용자의 정의 간 차이 재표집·집단별 고정 검사가 있습니다. 심사 안내와 응답 선택지는 같은 목록에서 만듭니다. 단위별 제외 실험은 모든 설계에서 지원합니다. 첫 심사가 이미 선택한 경우에는 중복 실행하지 않습니다. 추가로 실행하면 `influence.json`에 보관하며 기존 재작성 승인값이 바뀝니다. 시간순 사건에서는 같은 집단과 같은 전이 유형에 속한 ID를 하나씩 뺀 결과가 같아 유형별로 한 번 계산합니다.

임의의 명령은 실행하지 않습니다. 각 계정 단계는 한 번만 호출하며 자동 재시도하지 않습니다. `PROJECT/study`에서 `draft.md`, `review.md`, `followup.json`, `paper.md`, `final.md`를 따로 확인할 수 있습니다.

## 이벤트 연구

두 시기에 유입된 사용자를 비교합니다. 관찰 기간을 늘리면 구매 전 조회만 세는 방식이 고조회·저조회 구매율 격차에 미치는 영향이 얼마나 달라지는지 계산합니다. 일반 CSV 분류나 예측 모델 학습은 별도 기능입니다.

Python 3.15 표준 라이브러리를 사용합니다. 새 연구 폴더와 별도로 로그 옆에 아래 형식의 계획 JSON을 둡니다. 각 자료의 파일은 시간순이며, 첫 경계일에 시작해 마지막 경계 직전 유입자의 긴 관찰 기간까지 포함해야 합니다. 따옴표 없는 CSV 또는 CSV.gz에서 첫 두 열은 `event_time,event_type`, 끝 두 열은 `user_id,user_session`입니다. 시간은 `2024-01-01 00:00:00 UTC` 형식입니다.

```json
{
  "boundaries": ["2024-01-01", "2024-02-01", "2024-03-01"],
  "days": [7, 14],
  "thresholds": [10, 5, 15],
  "view": "view",
  "purchase": "purchase",
  "sources": [{"label": "Shop A", "files": ["visits.csv.gz"]}],
  "references": []
}
```

첫 기준값이 주 분석입니다. 나머지는 민감도 분석에 씁니다. 매장별로 `sources`에 항목을 추가하세요. `references`에는 전송을 허용한 공개 문헌 메모와 출처만 넣으세요. 문헌을 새로 검색하거나 출처의 사실 여부를 자동 인증하지 않습니다.

```sh
python scripts/research.py init PROJECT --question "How does the observation window affect purchase gaps?"
python scripts/events.py prepare PROJECT --plan DATA/plan.json
python scripts/events.py run PROJECT
python scripts/events.py verify PROJECT --replay --plan DATA/plan.json
```

`prepare`는 사용자별로 해시가 가장 작은 키 하나를 선택하고, 첫 키·전체 키·선택 가능한 상태의 빈도도 집계합니다. 메모리 사용량은 고유 키 수에 비례합니다. 원본 행과 ID는 저장하지 않습니다. `run`은 두 산식으로 집계표를 검산하고, 모든 상태 변화 유형을 한 종류씩 고정한 결과와 사용자별 무작위 키 선택 5,000회의 분포를 기록합니다. 두 산식은 같은 집계표를 사용합니다. `verify`는 집계표부터 다시 계산하며 원고와 심사 기록도 대조합니다. `--replay`는 무작위 선택도 반복하고 `--plan`은 원본 파일 해시도 확인합니다. 로그 집계 자체를 반복하려면 새 연구 폴더에서 시작하세요.

로컬 결과의 `article`과 전송 범위를 확인한 뒤 집필과 심사를 각각 승인할 수 있습니다. `python scripts/events.py author PROJECT --allow-codex TOKEN`은 직전 결과의 `token`에 해당하는 질문·출처 메모·방법·집계가 들어간 초안을 로그인된 Codex에 한 번 보냅니다. 다음 결과의 새 확인값으로 `python scripts/events.py review PROJECT --allow-codex TOKEN`을 실행하면 새 원고만 별도 세션에서 심사합니다. 각 호출 전에 시도를 기록하며 자동 재요청하지 않습니다. 원고와 심사는 `PROJECT/events/paper.md`, `review.md`에 보존합니다. 원고를 편집할 때는 다른 이름으로 저장하세요.

## 문헌 검색부터 논문 초안까지

`scripts/scholar.py`는 연구 질문 하나로 공개 문헌을 조사하고, 그 질문을 검정할 두 프로그램을 작성해 검산한 뒤 영문 연구 초안을 쓸 수 있습니다. 저장소나 학술지를 고를 필요가 없습니다. 이미 `research.json`이 있는 연구에서는 `init`을 생략하세요. 수동 분석, 수치 연구와 기존 원고는 그대로 유지합니다.

**전송 범위를 먼저 확인하세요.** 신뢰하는 로컬 Think Tank를 선택하고 질문에서 기밀과 개인 정보를 빼세요. 기본 연구(v2)는 전문과 인용 관계 조사까지 포함합니다. [수십 편의 문헌과 대용량 CSV](#수십-편의-문헌과-대용량-csv로-연구하기)는 시작할 때 `--paper-limit`으로 선택합니다. 아래는 기본 모드의 전송 범위입니다.

- `--allow-codex`는 로그인한 ChatGPT 계정의 Codex CLI로 질문, 공개 서지·초록과 이용이 허용된 본문, 이번 설계·코드·결과·초안·검토 내용을 보냅니다. 설계와 검토 단계에는 확보한 본문 전체를 각각 보냅니다. 한 연구에서 모든 논문의 절 텍스트를 합쳐 최대 280,000자입니다. 초안 작성과 교정 단계에는 채택한 본문 인용 구절과 그 주변 문맥만 보냅니다. 기존 원고·CSV·가설 메모는 보내지 않습니다. 계정 사용량이 발생할 수 있으며 API 키나 다른 제공자로 전환하지 않습니다.
- `--allow-search --allow-full-text`는 질문에서 도출한 검색어와 공개 식별자만 사용해 OpenAlex·Crossref에서 문헌과 인용 관계를 조사합니다. CC BY 또는 CC0으로 공개된 본문을 연구당 최대 2편까지 확보하며, 이 중 arXiv는 최대 1편입니다. 본문 전체를 한도 안에 담을 수 없는 논문은 본문 목록에서 제외하고 이유를 기록합니다.
  - Europe PMC에서 찾은 논문은 PMC 공개 클라우드에서 JATS XML 본문을 받습니다.
  - 인용 추적으로 찾은 첫 원논문 후보가 본문 목록에 없으면 정확한 DOI로 Europe PMC를 확인합니다. arXiv 후보는 연구당 한 편 한도에서 공개 판본을 확인합니다. 본문이 검증되면 원논문 후보와 이를 인용한 문헌을 우선 남깁니다.
  - 공학·물리학 등의 arXiv 후보는 OpenAlex의 arXiv DOI로 찾습니다. arXiv에는 공개 메타데이터에서 확인한 arXiv ID만 보내며, 원문 페이지의 식별자와 판본을 대조한 뒤 HTML 본문을 사용합니다.
- `--allow-data`는 실제 관측 자료가 필요한 경우에만 추가합니다. UCI·Zenodo에서 검색어와 공개 식별자로 재사용 가능한 CSV 한 개를 찾습니다. Codex에는 데이터 설명과 열 정보, 결측 집계 및 최대 세 행의 표본만 제공합니다. 공개 데이터가 필요한데 동의·접근·적합성이 부족하면 판단을 유보합니다.

```sh
python scripts/research.py init "../문헌 연구" --question "도시 열섬 완화 관련 검색 표본에서 초록이 있는 문헌 중 나무와 옥상 녹화를 함께 언급한 비율은?"
python scripts/scholar.py run "../문헌 연구" --allow-codex --allow-search --allow-full-text
python scripts/scholar.py verify "../문헌 연구"
```

공개 데이터로 실험하려면 자료와 측정할 값을 질문에 명시하세요. 다음은 실행 방법을 보여 주는 예시입니다.

```sh
python scripts/research.py init "../공개 자료" --question "UCI Iris 실제 데이터에서 품종별 꽃잎 길이 평균은 얼마나 다른가? 결측값 처리와 품종별 표본 수도 확인해 줘."
python scripts/scholar.py run "../공개 자료" --allow-codex --allow-search --allow-full-text --allow-data
python scripts/scholar.py verify "../공개 자료"
```

### Codex 대신 Claude Code로 연구하기

위 명령의 `--allow-codex`를 `--allow-claude`로 바꾸면 Claude Code가 설계·작성·검토를 맡습니다. 전송 범위, 요청 한도, 로컬 검산은 Codex와 같습니다. 이 문서에서 Codex에 보낸다고 적은 자료는 이때 Claude Code에 보냅니다.

```sh
python scripts/scholar.py run "../문헌 연구" --allow-claude --allow-search --allow-full-text
python scripts/autoresearch.py run "../임계점 연구" --mode codex --allow-claude --max-steps 3
```

- **한 연구에 한 AI** · 두 옵션을 함께 주면 거부합니다. 재개할 때 처음과 다른 AI를 지정하면 파일을 바꾸지 않고 맞는 옵션을 안내합니다. `verify`에는 AI 옵션이 필요 없습니다.
- **로그인** · claude.ai 구독 로그인만 사용합니다. API 키, 장기 토큰, 클라우드 제공자 설정은 요청에 쓰지 않습니다. 계정 사용량이 발생할 수 있습니다.
- **격리** · 빈 임시 폴더에서 도구, MCP, 사용자·프로젝트 설정, 훅, 메모리, `CLAUDE.md`, 세션 저장 없이 `claude -p`를 한 번 실행합니다. 조직 관리자가 배포한 설정은 CLI가 계속 적용합니다. CLI는 임시 폴더 경로와 운영체제, 날짜, 모델 이름도 문맥에 넣습니다.
- **계정 정보** · CLI가 계정 이메일을 문맥에 넣을 수 있습니다. 계정·환경 정보를 쓰지 않도록 지시하고, 연구 자료에 없는 이메일 주소가 응답에 있으면 저장하지 않고 중단합니다.
- **요청 횟수** · 실패해도 Think Tank가 다시 요청하지 않으며 CLI의 연결·형식 재시도도 끕니다. 다만 안전 정책에 걸리거나 답이 출력 한도에서 잘리면 CLI가 내부에서 추가 요청을 보낼 수 있습니다.
- **기록** · `scholar.json`과 `autonomy.json`의 `agent`가 `claude`입니다. Codex 연구에는 이 항목이 없습니다. 요청 횟수는 두 AI 모두 `codex_requests`에, 자율 연구의 모드는 `codex`로 남습니다. 원고와 보고서에는 실제로 쓴 AI 이름을 적습니다.

모델은 지정하지 않고 CLI 기본값을 씁니다. 모델 이름은 연구 기록에 남지 않습니다.

Windows에서 두 스크립트를 직접 실행해 Claude Code 연구를 한 건씩 마쳤습니다. 논문 연구는 요청 7회로 약 6분 만에 초안까지, 자율 연구는 요청 4회로 49초 만에 보고서까지 완료했고 둘 다 `verify`를 통과했습니다.

### 연구 진행 단계

1. 일반 검색어 1~3개와 원논문 검색어 1~2개로 문헌 최대 10건과 인용 방향을 조사합니다. 원논문 후보와 근거를 표시하되 최초 발표 여부나 검색의 완전성을 보장할 수 없습니다. 본문이 있는 문헌은 인용 구절의 절과 위치를 대조합니다. `review_sources.body_mode`가 `complete`이면 저장된 각 본문의 모든 절을 설계와 검토에 사용합니다. 본문을 확보하지 못한 논문은 초록·제목으로 근거를 한정합니다. 경쟁 가설과 판정 기준, 지표 1~6개를 등록합니다.
2. 선택한 AI는 서로 분리된 요청에서 실험과 검산 코드를 작성합니다. 검산 요청에는 첫 코드나 계산값을 넣지 않습니다. 로컬 제한 해석기가 각 `experiment(papers)`를 같은 조건에서 두 번 계산합니다. 실증 연구는 `experiment(papers, rows)`에 CSV 전체(최대 5,000행, 50열)를 전달합니다. 부분집합에서도 값이 그대로인 지표는 입력에 의존하는지 확인할 수 없어 유보될 수 있습니다. 정수끼리는 정확히 일치해야 합니다. 그 밖에는 상대 허용차 `1e-9`, 절대 허용차 `1e-10`을 적용합니다. 실패 원인을 보존하고 해당 코드만 한 차례 수정해 대조합니다. 생성 파일은 직접 실행하지 마세요. 해석기는 입출력, 모듈 가져오기, 임의 명령을 허용하지 않습니다.
3. 검산을 통과하면 초안을 쓰고 근거와 해석을 검토한 뒤 교정합니다. 측정값과 문헌 `[S1]`, 데이터 `[D1]` 인용은 로컬 기록에서 채웁니다. 자료 라이선스, DOI가 있는 경우 해당 식별자, 원본 CSV와 정규화한 행의 두 해시, 결측 처리 방침을 남깁니다. 본문과 참고문헌이 연결된 경우에만 `scholar/paper.md`와 `scholar/references.bib`를 만듭니다. 이 초안은 자동 투고되지 않습니다. 확인하지 못한 본문, 주장 타당성, 저자 승인과 학술지 적합성은 별도 검토가 필요합니다.

원고 본문은 문단을 유지하고 수식을 `$h=1/N$`처럼 달러 기호 한 쌍으로 적습니다. 측정값은 수식 밖에서 등록한 지표로만 채웁니다.

- **수식의 숫자** · 기호가 있는 식은 0·1·2와 설계에 적은 숫자를 쓰고, 등식은 등록한 기호와 값을 지켜야 합니다. 숫자만 적은 식은 설계에 등록한 값과 정확히 같아야 합니다. 예를 들어 `r=1/16`을 등록하면 `$1/16$`과 `$2^{-4}$`를 쓸 수 있습니다. `$E=1/16$`은 따로 등록해야 합니다.
- **LaTeX 명령** · 수학 기호와 글꼴 등 허용 목록에 있는 명령만 받습니다. `\input`, `\write`, 매크로, 환경, 링크 등은 거부합니다.
- **교정 한도** · 새 연구는 원고 전체에서 발견한 수식 오류를 한 번에 전달합니다. 요청 한도 안에서 두 번 더 교정하고, 그래도 실패하면 판단을 유보합니다. 기존 연구는 시작 당시의 검사 규칙으로 검산합니다.
- **검사하지 못하는 부분** · 설계 숫자로 만든 식의 수학적 참·거짓, 측정값과 비교한 부등식, 영어 단어로 쓴 숫자는 자동으로 판별하지 못합니다. 원고를 쓸 때 직접 확인하세요.

`run` 대신 `start`를 쓰면 대기 상태를 만들고 `step`은 한 단계만 진행합니다. 재개는 처음과 같은 동의 옵션으로 `run`을 실행합니다. 기존 v1 연구는 `--allow-codex --allow-search`만 사용합니다. `scholar.json`에는 단계, 출처, 본문과 인용 관계, 사용한 데이터 행, 응답과 요청 횟수가 남습니다. 기본 모드의 AI 요청은 최대 10회, 문헌·데이터 검색 단계는 합쳐서 최대 2회입니다. `inconclusive`는 근거·실행·검증의 한계로 판단을 유보한 경우이며, `budget_exhausted`는 요청 한도 소진입니다. 두 경우 모두 논문 초안을 발행하지 않습니다.

`verify`는 저장된 응답과 문헌을 사용해 검산과 원고 조립을 다시 수행합니다. 질문, 도구 코드, 단계 기록, `scholar/experiment.py`, `replicate.py`, `results.json` 및 원고·참고문헌을 해당 진행 상태와 대조합니다. 기본 모드는 외부 호출이나 산출물 변경 없이 검산합니다. 다중 서버 DDP는 검산할 때도 서버끼리 통신합니다. 성공은 기록의 일관성을 뜻합니다. 같은 설계 오류를 공유한 두 구현의 일치, 편향된 검색 표본, 잘못된 해석까지 걸러내지는 못합니다.

### 검산한 초안과 편집본 대조

검산한 `scholar/paper.md`를 보존하고 편집본을 다른 이름으로 저장하세요. 두 UTF-8 파일을 아래처럼 대조합니다. 수치 연구의 Markdown 원고에도 쓸 수 있습니다.

```text
python scripts/revision_check.py "연구/scholar/paper.md" "편집본.md"
```

두 파일을 읽기만 하며 모델이나 네트워크를 사용하지 않습니다. `total`은 바뀐 표시의 수이고 `changes`에는 원본과 편집본의 줄 번호(1부터 시작)와 바뀐 부분을 최대 100건 싣습니다. 한쪽에만 있으면 반대쪽 값은 `null`입니다. `--stdin`은 `original`과 `edited` 문자열을 담은 JSON 객체를 받습니다.

숫자와 일부 단위·연산 기호, 수식, 인용(`[S3]`·`[1]`·`[@key]`·`\cite{key}` 등), URL·DOI, Markdown 표 행을 순서대로 대조합니다. `p < 0.05`에서 부등호가 바뀌거나 `5% 미만`이 `5% 이상`으로 바뀌면 표시합니다. `cm/s` 같은 복합 단위와 `equation`·`align` 등으로 감싼 LaTeX 수식도 살핍니다. 표에서는 수치가 같아도 행 이름이나 단위가 바뀌면 표시합니다.

형식 변경과 순서 이동도 표시될 수 있습니다. 문장의 의미나 수식의 동치 여부, 인용의 타당성은 판단하지 않습니다. 변경 0건도 논문 검증을 뜻하지 않습니다.

### 수십 편의 문헌과 대용량 CSV로 연구하기

새 연구에서 `--paper-limit N`을 명시하면 v3를 사용합니다. N은 읽을 본문 수의 상한(1~50)입니다. **AI 요청 한도는 N+10회, 최대 60회**입니다. 실제 비용은 계정과 사용량에 따라 달라집니다. 다음은 최대 30편, 모델 요청 최대 40회로 실행하는 예입니다.

```sh
python scripts/research.py init "../산림 연구" --question "공개 산림 피복 관측 자료에서 피복 유형별 고도 차이를 계산하고 선행연구의 관찰 범위와 비교해 줘."
python scripts/scholar.py run "../산림 연구" --paper-limit 30 --allow-codex --allow-search --allow-full-text --allow-data
python scripts/scholar.py verify "../산림 연구"
```

- **검색어** · 원논문 제목은 원래 응답에 보존합니다. 121~240자의 공개 제목은 검사를 거친 뒤 120자 안에서 단어 단위로 잘라 검색합니다. 긴 주제에서 보조 검색어를 뽑을 때 여러 검색어에 공통으로 나오는 구절을 우선하고, 동률이면 원논문 검색어와 겹치는 단어가 많은 쪽을 고릅니다.
- **문헌** · Europe PMC 검색 결과를 관련도순으로 여러 페이지에 걸쳐 확인합니다. 검색 목록은 서버가 지원할 때 gzip으로 받고, 압축을 풀기 전후 모두 크기를 제한합니다. PMC와 arXiv의 라이선스·식별자를 확인하고 arXiv는 요청 간격을 지켜 순차 조회합니다. 공개 본문은 편당 최대 280,000자, 합산 최대 1,400만 자입니다. 문헌 목록 50건에 원논문 후보의 서지만 포함될 수도 있어 읽을 수 있는 본문 수는 요청한 한도보다 적을 수 있습니다.
- **검토와 종합** · `read` 단계마다 최대 5편, 합산 280,000자 이내의 본문 전체를 Codex에 보냅니다. 각 요약의 인용을 해당 본문과 대조해 절과 문자 위치를 기록합니다. 한 편의 인용이 맞지 않으면 그 요약과 인용만 제외합니다. 논문 목록·순서가 다르거나 모든 묶음에서 사용할 근거가 없으면 판단을 유보합니다. 이후 설계와 집필에는 확인한 요약과 구절을 사용하고 본문 전체를 다시 보내지 않습니다.
- **자료와 실험** · `--allow-data`를 추가하면 UCI·Zenodo에서 찾은 UTF-8 CSV 한 개(최대 2 GiB, 256열, 별도 행 수 제한 없음)를 `scholar/dataset.csv`에 보존합니다. `scholar.json`에는 자료 정보·해시와 최대 5행만 저장하고 Codex에는 설명·열 정보와 최대 3행만 전달합니다. 기본 설정에서는 독립적인 읽기 전용 SQLite 쿼리 두 개가 전체 자료를 집계합니다. 검산을 통과한 쿼리는 `scholar/experiment.sql`과 `scholar/replicate.sql`에 남습니다. 원본과 임시 SQLite 표를 위한 디스크 여유 공간이 필요합니다. 관측 자료가 필요 없으면 `--allow-data`를 생략합니다.
- **이진 분류 검산** · 새 SQL 연구에서 설계에 이진 혼동행렬을 명시하면 첫 쿼리는 조건별로 직접 세고, 검산 쿼리는 실제 분류와 예측을 묶어서 각 칸의 건수를 먼저 셉니다. 교정할 때도 이 구분을 유지합니다. 전체 행 수는 로컬에서 따로 확인하므로 일부 행만 넣어도 SQL이 작동해야 합니다. 두 쿼리의 분류 건수와 제외·결측·무효 건수가 정확히 같아야 통과합니다. `results.json`의 각 시도에서 `counts`는 건수, `values`는 등록한 지표입니다. 기존 기록은 당시 기준으로 검산합니다.
- **중단과 검산** · `start` 후 `step`으로 한 단계씩 진행할 수 있습니다. 중단하면 마지막 저장 단계와 남은 예산을 유지합니다. 같은 옵션으로 `run`을 재개하세요. `verify`는 모델·검색 요청 없이 본문별 인용 위치, 원본 파일의 해시, 전체 집계, 원고와 참고문헌을 대조합니다. 검산할 때는 원본 CSV를 제자리에 두세요.

Windows에서 [UCI Covertype](https://archive.ics.uci.edu/dataset/31/covertype)로 v3 연구 한 건을 실행했습니다. 공개 본문 30편(1,753,298자)을 7개 묶음으로 검토하고 581,012행·55열 전체를 두 SQL로 분석했습니다. 원고에 쓴 근거는 본문 19편, 초록 3편, 제목 4편입니다. Codex 요청 15회로 교정까지 마쳤고, 오프라인 검산에서 지표 6개가 일치했습니다.

별도 로컬 검사에서 2 GiB(2,147,483,648바이트) 합성 CSV 1천만 행·3열의 전체 행 수, 결측 제외 건수, 식별자 합계, 텍스트 길이 합계를 두 SQL과 미리 계산한 값으로 대조했습니다. Windows, Python 3.15.3, SQLite 3.55.0에서 생성과 열 검사에 167초, 적재와 검산에 227초가 걸렸고 Python 프로세스의 최대 작업 집합은 65.65 MiB였습니다. 네트워크와 모델 호출을 제외한 단일 실행 결과입니다. 열 수는 별도 표로 256번째 열의 집계 성공과 257열의 입력 거절을 확인했습니다.

### 이진 분류 결과가 집단마다 다른지 조사하기

완료된 v3 공개 CSV 연구를 바탕으로 수치 기준에 따라 두 집단의 양성 비율을 비교할 수 있습니다. 이 기능은 기존 연구를 그대로 두고 새 폴더를 만듭니다. Python 실험이나 DDP로 만든 연구는 지원하지 않습니다. 분석과 검산에는 SciPy가 필요합니다.

1. CSV의 전체 행을 Python과 SQLite로 각각 집계합니다. 집단별 건수와 점수 종류 수를 먼저 확인합니다.
2. AI가 잠정 가설을 비판하고 다른 설명, 반증 조건, 첫 추가 실험을 정합니다.
3. 주 기준값과 다른 기준값에서 각각 두 집단의 양성 비율 차이를 구합니다. 기준값과 같은 관측치는 높은 쪽입니다.
4. 각 차이에 Newcombe 95% 구간을 붙이고 전체 격자의 Fisher 검정은 Holm 방식으로 보정합니다. 주 기준에서 집단 간 오즈비의 차이는 별도로 검사합니다.
5. 기존 연구에서 확인한 구절과 새 서지·초록을 대조합니다. 제목만 있는 자료와 검색 실패는 구분합니다.
6. AI가 초안을 검토하고 첫 실험과 다른 추가 실험을 고릅니다. 선택지는 점수 순위 비교, 한 집단씩 제외, 지정한 하위 집단 재분석입니다. 그 결과로 한 차례 수정하고 앞선 판정을 가린 채 수정 원고를 심사합니다.

아래 예의 열 이름과 값은 실제 CSV에 맞춰 바꾸고 UTF-8 `plan.json`으로 저장하세요. 집단은 2~24개, 오름차순 기준값은 2~12개입니다. 분석 열에 결측이나 지정하지 않은 집단·결과가 있으면 중단합니다. 하위 집단이 없으면 `stratum`에 `null`을 사용하세요.

```json
{
  "group": "period", "groups": ["early", "middle", "late"],
  "score": "count", "outcome": "purchased", "positive": "yes", "negative": "no",
  "primary": 10, "thresholds": [5, 10, 15],
  "question": "How does the purchase rate gap vary across observed periods?",
  "hypothesis": "Higher counts accompany a higher purchase rate in each period.",
  "queries": ["online purchase browsing depth conversion"],
  "stratum": {"column": "visitor", "value": "returning"}
}
```

```sh
python scripts/scholar.py classify start PROJECT OUTPUT --plan plan.json --allow-search --max-requests 8 --compare late early middle --other-level new
python scripts/scholar.py classify run PROJECT OUTPUT --allow-codex
python scripts/scholar.py classify verify PROJECT OUTPUT
```

- `start`는 확인한 공개 검색어만 Crossref와 OpenAlex에 보냅니다. 검색어는 최대 3개입니다. 색인별·검색어별로 중복을 제외하고 초록이 있는 문헌을 우선해 최대 4편을 저장합니다. 새로 얻은 문헌이 없으면 중단합니다.
- `run`은 로그인된 Codex CLI에 계획, 자료 설명, 기존 연구의 문헌 근거, 새 공개 서지·초록, 이번 집계·원고·심사를 보냅니다. 원본 행은 보내지 않습니다. 기본 6단계이며 실패를 포함한 총 요청 상한은 시작할 때 6~10회로 정합니다. 원고의 숫자 형식 오류는 해당 단계에서 한 번 자동 교정합니다. 재개하려면 남은 사용 동의를 확인하고 같은 `run` 명령을 쓰세요.
- 선택 사항인 `--compare`는 첫 집단과 나머지 집단의 비율 차이 및 AUC를 직접 비교합니다. `--other-level`을 함께 쓰면 하위 집단 두 종류의 구성비를 동일하게 맞춰 비교합니다. 시작할 때 지정하면 수정과 심사에 반영합니다. 지정하지 않은 연구는 심사가 끝난 뒤 `python scripts/scholar.py classify supplement PROJECT OUTPUT --compare late early middle --other-level new`로 한 번 보완할 수 있습니다. 이때는 별도 `supplement.md`만 추가하고 심사받은 원고와 판정을 유지합니다.
- `verify`는 외부 호출 없이 원본 연구와 CSV, `study.json`의 계산 및 단계 순서, 영문 `paper.md`, 한국어 `review.md`와 추가 표를 대조합니다. 검산 성공은 계산과 저장된 기록의 일치를 뜻합니다. 가설 선택에 사용한 자료를 다시 분석한 결과는 탐색적입니다. 같은 AI의 별도 호출은 사람의 독립 심사를 대체할 수 없습니다.

### Windows에서 Python 실험과 GPU 학습 선택하기

Windows x64의 v3 연구에서 `--python-experiment cpu` 또는 `--python-experiment cuda`로 **생성된 Python 코드의 로컬 실행**을 허용할 수 있습니다. 실험은 네트워크 권한을 주지 않은 AppContainer와 Job Object 안에서 실행합니다.

아래 명령은 Python이 없는 PC에서도 기본 도구와 CPU용 PyTorch를 함께 준비합니다. CUDA로 학습하려면 두 줄에서 모두 `--device cuda`를 사용하세요.

```powershell
$py = (& .\scripts\bootstrap.ps1 --device cpu | ConvertFrom-Json).python
& $py scripts/setup_experiments.py --device cpu --check --python-version 3.15.3
```

- 설치 명령은 패키지 호환성과 실제 격리 실행을 검사합니다. 이후에는 두 번째 줄의 `--check`로 설치나 권한 변경 없이 Python, 가상환경, PyTorch 버전과 장치를 확인할 수 있습니다.
- Windows 3.15용은 PyTorch 2.16.0(CPU 또는 CUDA 13.2)을 설치합니다. 2.14.1은 역전파 뒤 프로세스가 비정상 종료될 수 있어 이 조합을 제외합니다. 해당 버전이 있으면 위 설치 명령을 다시 실행하세요. CPU 설치를 요청해도 기존 CUDA 빌드를 유지합니다.
- 자동 설치 명령은 3.15.3을 고정합니다. 기존 Python에서 직접 쓰는 `setup_experiments.py`와 실험 실행기의 기본 선택 순서는 **3.15.3 → 다른 3.15.x → 3.12.16**입니다. 호환되는 환경을 찾지 못할 때만 다음 버전을 확인합니다. 3.12.16에서는 기존 PyTorch 2.14.1을 사용합니다. 이전 Windows 검사에서 `.venv-3.15`의 3.15.2와 기존 `.venv`의 3.12.16이 함께 있는 상태에서 선택을 확인했습니다.
- `setup_experiments.py`에서 `--python-version 3.15.3`처럼 패치까지 지정하면 해당 버전만 허용합니다. 이전 실험을 위해 `--python-version 3.15.2`도 지정할 수 있습니다. `--python-version 3.15`는 3.15 계열 안에서만 선택하고 `--python-version 3.12`는 기존 전용 환경을 선택합니다.
- `--python-version`은 `setup_experiments.py`, `python_experiment.py`, `ddp_train.py`의 학습·참여·검산, `scholar.py`의 Python 실험에서 지원합니다. 새 논문 연구는 선택한 버전을 `scholar.json`의 `experiment_python`에 기록합니다. 재개·검산 시 기록된 버전을 사용하고, 다른 버전을 명시하면 중단합니다. **실행 중 코드 오류나 학습 실패가 발생하면 다른 버전으로 다시 실행하지 않습니다.**

기존 uv가 Python 3.15.3을 찾지 못하면 선택된 uv 버전을 확인하세요. [uv 0.14.0](https://github.com/astral-sh/uv/releases/tag/0.14.0)에서 기본 다운로드 목록으로 설치를 확인했습니다. 설치 도구는 기존 uv를 자동 교체하지 않습니다.

환경이 준비되면 다음과 같이 논문 연구를 시작할 수 있습니다.

```sh
python scripts/research.py init "../분류 실험" --question "두 개의 반달 모양 합성 표본에서 작은 신경망을 학습하고, 분리한 평가 표본의 정확도를 다수 클래스 기준선과 비교해 줘."
python scripts/scholar.py run "../분류 실험" --paper-limit 10 --python-experiment cuda --allow-codex --allow-search --allow-full-text
python scripts/scholar.py verify "../분류 실험" --python-experiment cuda
```

- CPU 실험은 설치할 때 `--device cpu`, 연구 명령에는 `--python-experiment cpu`를 씁니다. NumPy, pandas, SciPy, scikit-learn, PyTorch 등을 쓸 수 있습니다. 공개 CSV가 필요한 질문에는 별도로 `--allow-data`를 추가하세요. 표본과 전체 자료를 구분하고 합성 실험은 합성으로 보고합니다.
- `start`, `step`, `run`, `verify` 모두 저장한 장치와 같은 옵션이 필요합니다. CUDA를 사용할 수 없으면 중단합니다. **오프라인 검산도 생성된 두 프로그램을 다시 실행하며 CUDA에서는 재학습합니다.** 검산에는 검색·Codex 동의 옵션을 주지 않습니다. 생성 파일을 직접 실행하거나 가져오지 마세요.
- 검산을 통과한 두 구현은 `scholar/experiment.py`와 `scholar/replicate.py`로 남습니다. `experiment(data_path, device)`는 CSV 경로나 `None`을 받아 CPU에서는 지표 딕셔너리, CUDA에서는 지표와 학습한 `torch.nn.Module`을 반환합니다. CUDA는 시드 42, 같은 분할·모델·학습 순서를 지정하고 평가 지표를 서로 다른 방식으로 계산합니다. 같은 시드의 일치만으로 다른 분할에서도 성능이 유지된다고 판단할 수 없습니다.
- `scholar/results.json`의 `attempts`에서 실행 환경과 지표, CUDA 학습의 갱신 횟수·파라미터 수를 확인하세요. CUDA 검산을 통과한 가중치는 `scholar/model.safetensors`로 보관하고 SHA-256으로 대조합니다. 가중치, 로컬 장치 정보와 오류 로그는 Codex에 보내지 않습니다.
- 기본 모드는 한 프로세스에서 프로그램당 10분, 커밋 메모리 12 GiB를 허용합니다. 더 긴 CUDA 실험은 아래 설정을 선택하세요.

#### 장시간 학습과 멀티 GPU

Windows x64 한 대에서 CUDA 학습에 `--training-hours N`을 지정하면 아래 확장 설정을 사용합니다. 실행 시간은 **프로그램 하나를 한 번 실행할 때의 상한**입니다. 논문 연구에서는 실험과 검산을 따로 실행하므로 24시간을 지정하면 한 번의 대조에 최대 48시간이 걸릴 수 있습니다. 코드 교정 후 재시도와 오프라인 재학습에는 별도의 시간이 듭니다.

| 설정 | 기본 CUDA | 확장 CUDA |
| --- | --- | --- |
| 실행 시간 | 10분 | `--training-hours` 1~168시간, 정수 |
| 각 GPU의 PyTorch 메모리 할당 한도 | 40% | `--gpu-memory-percent` 1~100%, 기본 85% |
| GPU 선택 | 첫 장치 | `--gpu-ids` 기본 `0`, 여러 개면 `0,1`처럼 순서대로 지정 |
| 프로세스 커밋 메모리 | 12 GiB | 64 GiB |
| 최종 가중치 | 512 MiB | 32 GiB |
| 재개용 체크포인트 | 지원하지 않음 | 구현별 최신 한 개, 최대 48 GiB |

`--gpu-memory-percent`와 `--gpu-ids`는 `--training-hours`와 함께만 사용합니다. 장치 ID는 0~31의 중복 없는 정수입니다. 요청한 GPU가 없으면 실행을 거부합니다. 할당 한도와 실제 사용량은 다를 수 있습니다. 다른 작업과 CUDA 런타임이 쓸 메모리, 가중치와 체크포인트를 저장할 디스크 공간도 남겨 두세요.

**내 코드로 실행하기** · 위의 CUDA 환경을 설치한 뒤 선택한 장치를 확인하고 [데이터 병렬 예제](examples/cuda_training.py)를 실행합니다. 아래는 GPU 두 장이 있는 PC용 예시입니다. 한 장이면 세 명령 모두 `--gpu-ids 0`으로 바꾸세요.

```powershell
python scripts/setup_experiments.py --check --device cuda --training-hours 24 --gpu-memory-percent 85 --gpu-ids 0,1
python scripts/python_experiment.py run examples/cuda_training.py "../학습 결과" --device cuda --training-hours 24 --gpu-memory-percent 85 --gpu-ids 0,1
python scripts/python_experiment.py verify examples/cuda_training.py "../학습 결과" --device cuda --training-hours 24 --gpu-memory-percent 85 --gpu-ids 0,1
```

**논문 연구에 적용하기** · 새 v3 연구에서 `--python-experiment cuda`에 같은 옵션을 붙입니다. 이 예시는 첫 GPU 한 장을 사용합니다. 실제 공개 데이터가 필요할 때만 `--allow-data`를 추가하세요.

```powershell
python scripts/research.py init "../장기 연구" --question "합성 분류 표본으로 신경망을 훈련하고 분리한 평가 표본에서 선형 기준선과 정확도를 비교해 줘."
python scripts/scholar.py run "../장기 연구" --paper-limit 10 --allow-codex --allow-search --allow-full-text --python-experiment cuda --training-hours 24 --gpu-memory-percent 85 --gpu-ids 0
python scripts/scholar.py verify "../장기 연구" --python-experiment cuda --training-hours 24 --gpu-memory-percent 85 --gpu-ids 0
```

- **병렬 방식** · `model = TRAINING.parallelize(model)`은 PyTorch DataParallel로 배치를 나눕니다. 각 GPU에 모델 복제본이 들어가야 합니다. 배치가 모든 GPU에 분배되도록 장치 수의 배수로 넉넉히 지정하세요. 모델 자체를 나누려면 [모델 분할 예제](examples/cuda_model_parallel.py)처럼 `TRAINING.devices`에 있는 로컬 장치에 계층을 직접 배치하고 중간 텐서를 전달하세요. 이 방식은 한 호스트의 격리 프로세스 하나를 씁니다. 여러 프로세스나 서버를 활용하려면 [DDP 분산 학습](#ddp-분산-학습)을 선택하세요.
- **저장** · `TRAINING.restore(model, optimizer)`로 완료한 갱신 횟수(처음엔 0)를 읽습니다. 학습 중 `TRAINING.save(step, model, optimizer)`를 주기적으로 호출하되 재개 후 최소 한 번은 갱신할 수 있도록 마지막 단계 전까지만 저장합니다. 체크포인트는 모델·옵티마이저·기본 난수 상태를 포함해 최대 48 GiB입니다. 학습률 스케줄러나 GradScaler를 쓰면 두 호출에 `scheduler=`나 `scaler=`를 함께 전달하세요.
- **재개** · Ctrl+C 또는 시간 초과 뒤 코드와 입력을 그대로 두고 **같은 `run` 명령**을 실행하세요. 논문 연구는 `scholar/.training/`, 단독 실행은 결과 폴더 옆 `.<결과 폴더명>.training/`에 구현별 최신 `progress.safetensors` 한 개를 보관하고 완료 후 정리합니다. 저장 이후의 작업은 다시 계산합니다. 저장하지 않은 프로그램은 처음부터 다시 시작합니다. Paper Factory에서는 실행 중 **학습 일시정지**를 누를 수 있습니다.
- **검산** · 시작·재개·검산은 시간, 메모리 비율, 장치 ID와 순서가 모두 일치해야 합니다. 논문 연구는 `scholar.json`의 `training_budget`과 `scholar/results.json`의 실행별 `runtime`, `training`을 대조하세요. `verify`는 처음부터 다시 학습해 지표와 최종 가중치 해시를 확인합니다. 멀티 GPU 명령은 사용 예시입니다. 아래 Wine 연구는 단일 GPU로 실행했습니다.

**실제로 확인한 범위**

Windows x64, RTX 3090 Ti 한 장, PyTorch 2.14.1에서 서로 다른 합성 실험으로 시간과 모델 크기를 각각 검사했습니다.

| 검사 | 측정 결과 |
| --- | --- |
| 연속 학습 | 85% 한도에서 615초 동안 386,800회 갱신했습니다. |
| [10억 파라미터 예제](examples/cuda_billion.py) | 선형층 가중치 1,006,632,960개를 SGD로 3회 갱신했습니다. PyTorch 최대 할당량은 11.32 GiB(장치의 47.2%), 최종 가중치는 3.75 GiB입니다. |
| 중단과 재개 | AdamW·드롭아웃·학습률 스케줄러를 사용해 40회에서 중단하고 120회까지 이어 갔습니다. 처음부터 다시 학습한 지표와 가중치 해시가 일치했습니다. |
| 여러 GPU | 장치 순서, 할당 한도, 장치별 역전파 확인과 없는 장치 거부를 검사했습니다. 물리 GPU 두 장의 동시 실행과 성능은 아직 확인하지 않았습니다. |

<details>
<summary>직접 검사하기</summary>

10억 파라미터 예제는 실행과 저장 용량을 확인하는 소규모 반복 시험입니다. 위 구성에서 시작 시 GPU 여유 메모리가 16 GiB 이상이었습니다. 체크포인트 약 7.5 GiB와 최종 가중치, 임시 출력이 함께 저장될 수 있으니 디스크 여유도 확인하세요.

```powershell
python scripts/python_experiment.py run examples/cuda_billion.py "../모델 크기 검사" --device cuda --training-hours 1 --gpu-memory-percent 55 --gpu-ids 0
```

GPU가 두 장 이상인 PC에서는 CUDA 실행 환경과 개발용 `pytest`를 준비한 뒤 다음 명령으로 데이터 병렬과 모델 분할을 각각 학습하고 처음부터 검산할 수 있습니다. `THINK_TANK_TEST_GPU_IDS`를 설정하지 않으면 이 두 검사는 건너뜁니다.

```powershell
$env:THINK_TANK_TEST_GPU_IDS = "0,1"
python -m pytest -q tests/test_training.py -k real_multiple_gpus
```

</details>

[UCI Wine](https://archive.ics.uci.edu/dataset/109/wine) 연구 한 건에서 공개 본문 5편을 검토하고 Codex 요청 10회로 원고 교정까지 마쳤습니다. Windows 11, RTX 3090 Ti, PyTorch 2.14.1에서 142행으로 신경망을 100단계 학습했습니다. 별도로 둔 36행에서 신경망은 36개, 학습 표본의 최빈 품종을 고른 기준선은 14개를 맞혔습니다. 이 결과는 한 분할과 시드에 한정됩니다. 직접 집계와 혼동행렬의 결과가 같았고 재학습한 가중치의 SHA-256도 일치했습니다.

#### 직접 작성한 실험만 실행하기

위 환경을 준비하면 문헌 검색이나 Codex 호출 없이 UTF-8 Python 파일 한 개(128 KiB 이하)를 지정할 수도 있습니다. 예를 들어 아래 코드를 `area.py`로 저장하면 균등 격자에서 중점법으로 제곱 함수의 적분을 근사합니다.

```python
def experiment(data_path, device):
    import numpy as np
    x = (np.arange(1000) + 0.5) / 1000
    return {"area": float(np.mean(x**2))}
```

```sh
python scripts/python_experiment.py run area.py "../적분 결과" --device cpu
python scripts/python_experiment.py verify area.py "../적분 결과" --device cpu
```

위 예제는 격리된 CPU 실행과 재검산에서 모두 `area ≈ 0.33333325`를 반환합니다.

`run`에는 아직 없는 결과 폴더를 지정하세요. 직접 만든 CSV 분석 함수라면 두 명령 모두에 `--csv FILE`을 붙여 읽기 전용 입력 한 개(최대 2 GiB)를 제공합니다. `verify`는 같은 스크립트와 입력을 다시 지정해 해시와 실행 환경을 확인하고, 재실행 결과를 `results.json`과 대조합니다. `--device cuda`로 학습한 경우에는 `model.safetensors`의 해시도 대조합니다. 이 검사는 같은 프로그램의 재현성을 확인합니다.

### DDP 분산 학습

PyTorch DistributedDataParallel(DDP)로 한 대의 CPU부터 여러 서버의 GPU까지 같은 모델을 학습합니다. 각 작업자가 모델 복제본을 가지므로 장치마다 모델이 들어가야 합니다. 단독 학습과 검산에는 문헌 검색이나 Codex 계정이 필요 없습니다.

- 기본 다층 신경망은 합성 자료나 수치형 CSV로 분류 정확도(`accuracy`) 또는 회귀 평균제곱오차(`mse`)를 측정합니다.
- [사용자 모듈](#사용자-pytorch-모듈로-학습하기)은 모델 구조, 데이터셋과 손실 함수를 직접 정합니다. 실행할 때마다 해당 파일을 신뢰한다는 명시적 동의가 필요합니다.
- [로컬 언어 모델](#로컬-llm-파인튜닝)은 준비한 텍스트나 질문·응답 자료로 LoRA 또는 전체 파인튜닝을 수행합니다.

모든 서버에 같은 Think Tank 판본과 동일한 Python·PyTorch·NumPy 버전을 준비합니다. 각 저장소 루트에서 명령을 실행하세요. Windows에서는 `& .\scripts\bootstrap.ps1 --device cpu`, Linux에서는 `sh scripts/bootstrap.sh --device cpu`로 시작합니다. CUDA를 쓰려면 `cpu`를 `cuda`로 바꾸세요. Linux는 `.venv-3.15.3`, `.venv-3.15`, `.venv`, `.venv-3.12`에서 실제 Python 버전과 PyTorch, NumPy, safetensors, 통신 백엔드를 검사해 호환되는 3.15.3 환경을 우선합니다. 정확히 같은 패치로 학습하려면 주 서버의 `run`이나 `verify`와 참여 서버의 `join`에 모두 `--python-version 3.15.3`을 붙이세요. 3.15.2에서 시작한 학습은 해당 버전을 지정하세요. 아래 Linux GPU 예제는 NCCL 지원 빌드가 필요합니다.

| 필수 옵션 | 선택 기준 |
| --- | --- |
| `--ddp-device`, `--ddp-backend` | CPU는 `cpu`와 `gloo`, Windows GPU는 `cuda`와 `gloo`, Linux GPU는 `cuda`와 `nccl` |
| `--ddp-nodes N`, `--ddp-workers W` | 서버 1~32대, 서버당 작업자 1~32개, 전체 작업자 수(`world_size`)는 N × W로 2~256개 |
| `--training-hours H` | 학습 한 번에 1~168시간. 실험·검산과 재학습에 각각 시간이 듭니다. |

CUDA는 서버마다 작업자 하나당 GPU 한 장을 사용합니다. Windows의 Gloo는 CPU를 거쳐 통신하고 Linux의 NCCL은 GPU에서 직접 통신합니다. `--gpu-ids`에는 중복 없는 0~31번 장치를 작업자 수만큼 순서대로 지정합니다. 기본값은 0부터 W−1까지입니다. `--gpu-memory-percent`는 각 GPU의 PyTorch 할당 한도로 1~100%, 기본 85%입니다. CPU에서는 두 GPU 옵션을 생략하세요.

#### 한 대에서 CPU로 시험하기

[합성 분류 예제](examples/ddp_classification.json)를 이용합니다. 한 대에서는 서버 주소·포트·네트워크 동의 옵션을 받지 않습니다.

```sh
python scripts/ddp_train.py run examples/ddp_classification.json "../DDP CPU" --ddp-device cpu --ddp-backend gloo --ddp-nodes 1 --ddp-workers 2 --training-hours 1
python scripts/ddp_train.py verify examples/ddp_classification.json "../DDP CPU" --ddp-device cpu --ddp-backend gloo --ddp-nodes 1 --ddp-workers 2 --training-hours 1
```

**확인한 결과** · 한 PC에서 CPU·Gloo 합성 분류를 100단계 학습했습니다. 같은 수의 작업자를 단일 서버와 두 루프백 서버에 배치해 비교했습니다.

| 전체 작업자 수 | 단일 서버 | 루프백 주 서버 + 참여 서버 | 평가 정확도 | 두 배치의 모델 SHA-256 |
| --- | --- | --- | --- | --- |
| 2 | 2개 | 1개 + 1개 | 95.61% | 일치 |
| 4 | 4개 | 2개 + 2개 | 95.24% | 일치 |

회귀 CSV에서는 두 서버 역할을 중간에 멈추고 새 포트로 재참여해 700단계를 마쳤습니다. 처음부터 재학습해 같은 결과와 모델 해시를 확인했습니다. 전용 PyTorch 환경과 `pytest`가 있으면 `THINK_TANK_TEST_DDP=1`을 설정하고 `python -m pytest -q tests/test_ddp.py`로 로컬 학습, 루프백 중단·재개, 가중치 변조 검사를 실행할 수 있습니다.

Windows CUDA·Gloo도 루프백 작업자 2개로 100단계 학습과 재검산을 통과했습니다. RTX 3090 Ti 한 장을 공유한 시험입니다. 물리 서버 여러 대, GPU 여러 장, Linux CUDA·NCCL에서의 동작과 속도는 별도 검증이 필요합니다.

<details>
<summary>내 CSV에 맞게 학습 설계 바꾸기</summary>

예제 JSON에서 `features`를 수치형 입력 열 이름 배열로, `target`을 별도 목표 열 이름으로 바꾸고 `run`과 `verify`에 각각 `--csv "경로/데이터.csv"`를 추가합니다. 주 서버에만 파일이 필요합니다. 단독 학습 결과 폴더에는 `results.json`과 `model.safetensors`가 남습니다. 검산에는 원래 설계와 CSV가 필요합니다.

| 설계 항목 | 허용값과 의미 |
| --- | --- |
| `task`, `evaluation` | `classification`은 정확도, `regression`은 평균제곱오차를 계산합니다. 논문 연구에서는 직접 계산(`direct`)과 집계 계산(`aggregate`)을 각각 재학습해 대조합니다. |
| `hidden`, `activation` | 은닉층 1~32개의 너비를 배열로 지정합니다. 각 너비는 1~65,536이고 활성화 함수는 `relu`, `gelu`, `tanh`입니다. |
| `optimizer`, `learning_rate` | `adamw` 또는 `sgd`와 0보다 크고 1 이하인 학습률을 사용합니다. |
| `batch_size`, `steps`, `checkpoint_every` | 작업자당 배치 크기는 1~65,536이며 가장 작은 훈련 분할의 행 수로 제한됩니다. 총 1~10,000,000단계로 설정하고 저장 간격은 1부터 총 단계 수까지 지정합니다. |

UTF-8 CSV의 첫 행에는 열 이름이 있어야 합니다. 선택 열에 빈 값이나 결측 기호가 있는 행을 제외한 뒤 0번째부터 다섯 행마다 한 행씩 평가에 사용합니다. 훈련 행으로만 입력 평균과 표준편차를 구합니다. 작업자마다 겹치지 않는 행을 받아 섞어서 학습합니다. 시간순 데이터나 같은 대상의 반복 측정에는 이 분할이 적합한지 먼저 확인하세요.

주 서버에서 CSV(최대 2 GiB)를 읽어 선택한 열의 수치 표(최대 8 GiB)와 분할을 메모리에 구성합니다. 모델 가중치는 최대 32 GiB, 체크포인트는 최적화 상태를 포함해 최대 48 GiB입니다. 데이터와 모델 크기에 맞는 메모리·디스크 여유가 필요합니다.

</details>

#### 사용자 PyTorch 모듈로 학습하기

**직접 검토하고 신뢰하는 파일에만 `--trust-ddp-module`을 지정하세요.** 각 서버의 작업자가 AppContainer 밖에서 해당 계정 권한으로 Python을 실행합니다. 모듈은 파일이나 네트워크에 접근할 수 있습니다. Think Tank는 모델이 생성한 코드를 서버에 배포하지 않습니다.

[합성 줄무늬를 구분하는 CNN](examples/ddp_cnn.py)과 [학습 설계](examples/ddp_module.json)를 확인한 뒤 실행하세요. 데이터 파일을 생략하면 예제 모듈이 직접 합성 데이터를 만듭니다.

```sh
python scripts/ddp_train.py run examples/ddp_module.json "../DDP CNN" --ddp-module examples/ddp_cnn.py --trust-ddp-module --ddp-device cpu --ddp-backend gloo --ddp-nodes 1 --ddp-workers 2 --training-hours 1
python scripts/ddp_train.py verify examples/ddp_module.json "../DDP CNN" --ddp-module examples/ddp_cnn.py --trust-ddp-module --ddp-device cpu --ddp-backend gloo --ddp-nodes 1 --ddp-workers 2 --training-hours 1
```

자신의 모델은 단일 `.py` 파일에 다음 함수를 정의합니다. 학습기가 장치 배치, 작업자별 데이터 분할, 옵티마이저, 분산 통신과 체크포인트를 관리합니다.

| 함수 | 반환값과 사용법 |
| --- | --- |
| `build_model()` | 학습 가능한 파라미터를 가진 `torch.nn.Module`을 반환합니다. |
| `build_datasets(data_path)` | 길이와 정수 인덱싱을 지원하는 훈련·검증 데이터셋 쌍을 반환합니다. 선택한 `--ddp-data FILE` 한 개의 `pathlib.Path` 또는 `None`을 받습니다. 훈련 예시는 전체 작업자 수 이상, 검증 예시는 한 개 이상 필요합니다. |
| `loss(model, batch)` | 전달받은 `model(...)`로 순전파합니다. 훈련 중에는 DDP로 감싼 모델입니다. 배치 평균을 나타내는 스칼라 텐서 또는 `(손실 합계 텐서, 유효 항목 수)`를 반환합니다. 유효 항목 수는 양의 정수입니다. |
| `collate_fn(samples)` | 선택 사항입니다. 가변 길이 입력처럼 기본 배치 구성이 맞지 않을 때 사용합니다. |

학습 설계의 `task`는 `module`입니다. `optimizer`는 `adamw` 또는 `sgd`이고 학습률, 작업자당 배치 크기, 갱신 횟수, 저장 간격과 평가 방법을 JSON으로 정합니다. 데이터 구성과 검증 손실의 의미는 모듈에서 결정합니다. 실행할 때마다 같은 훈련·검증 분할을 만들고 추가 의존성도 각 서버에 동일하게 준비하세요.

#### 로컬 LLM 파인튜닝

각 서버에서 장치에 맞게 `--device cpu` 또는 `--device cuda`를 지정하고 `--llm`을 추가하세요. 다음은 CUDA 환경을 준비하는 명령입니다.

```powershell
$py = (& .\scripts\bootstrap.ps1 --device cuda --llm | ConvertFrom-Json).python
```

```sh
sh scripts/bootstrap.sh --device cuda --llm
```

`--llm`만 지정하면 CPU용으로 준비합니다. [학습 패키지](requirements-llm.txt)를 설치하고 Transformers와 PEFT를 오프라인에서 불러오는지 확인합니다. 모델과 학습 자료는 사용자가 직접 지정합니다. Windows에서는 설치 중 격리 실행기의 읽기 권한도 설정합니다.

- **기본 모델** · `../base`를 사용 권한이 있는 로컬 모델 폴더로 바꾸세요. Transformers 내장 인과 언어 모델의 비양자화 `config.json`, `tokenizer.json`과 `model.safetensors` 또는 표준 분할 파일 및 인덱스가 필요합니다. 자동 다운로드, 원격 코드, 피클 가중치를 사용하지 않습니다.
- **학습 자료** · UTF-8 텍스트는 한 줄에 한 문서를 넣습니다. `.jsonl`은 행마다 `{"text":"문서"}` 또는 `{"prompt":"질문","completion":"응답"}`을 씁니다. 한 행은 최대 4 MiB입니다. 질문·응답 쌍에서는 질문을 손실 계산에서 제외하고, 배치의 패딩도 제외합니다. 작업자별 유효 토큰 수에 비례해 기울기를 합칩니다. 빈 줄을 뺀 첫 레코드부터 다섯 개마다 한 개를 검증용으로 남깁니다. 검증 지표 `loss`는 평가 대상 토큰당 평균 음의 로그우도입니다.
- **학습 방식** · 기본값 `lora`는 선형층에 LoRA(rank 8, alpha 16)를 적용하고 어댑터 가중치만 저장합니다. `full`은 전체 모델을 갱신합니다. 두 방식 모두 FP32로 계산하며, 작업자마다 기본 모델 한 벌과 학습 상태를 담을 메모리가 필요합니다. [설계 JSON](examples/ddp_lm.json)의 `task`는 `causal_lm`이며 `max_length`는 8~32,768 토큰 범위에서 모델의 문맥 길이에 맞춥니다.

다음은 [예제 지시문과 응답](examples/ddp_sft.jsonl)으로 학습하고 같은 조건으로 처음부터 검산한 뒤 새 폴더로 내보내는 명령입니다.

```sh
python scripts/ddp_train.py run examples/ddp_lm.json "../DDP LoRA" --ddp-model "../base" --ddp-data examples/ddp_sft.jsonl --ddp-finetune lora --ddp-device cpu --ddp-backend gloo --ddp-nodes 1 --ddp-workers 2 --training-hours 1
python scripts/ddp_train.py verify examples/ddp_lm.json "../DDP LoRA" --ddp-model "../base" --ddp-data examples/ddp_sft.jsonl --ddp-finetune lora --ddp-device cpu --ddp-backend gloo --ddp-nodes 1 --ddp-workers 2 --training-hours 1
python scripts/ddp_train.py export "../DDP LoRA" "../PEFT 어댑터" --ddp-model "../base"
```

`export`는 기본 모델과 결과 가중치의 해시를 대조합니다. LoRA 결과는 원래 기본 모델과 함께 쓸 PEFT 어댑터로, 전체 학습 결과는 Transformers 모델 폴더로 내보냅니다. 논문 연구 결과라면 첫 인자에 연구 폴더 아래의 `scholar` 폴더를 지정하세요.

PEFT 어댑터를 불러올 때는 학습에 사용한 기본 모델을 직접 지정합니다. 아래 코드는 로컬 파일만 읽습니다.

```python
import torch
from peft import PeftModel
from transformers import AutoModelForCausalLM

base = AutoModelForCausalLM.from_pretrained(
    "../base", local_files_only=True, use_safetensors=True, trust_remote_code=False,
    use_kernels=False, dtype=torch.float32, attn_implementation="eager",
)
model = PeftModel.from_pretrained(base, "../PEFT 어댑터", local_files_only=True).eval()
```

**실행 검증** · [SmolLM2-135M](https://huggingface.co/HuggingFaceTB/SmolLM2-135M/tree/93efa2f097d58c2a74874c7e644dbc9b0cee75a2)에 예제 20건을 사용했습니다. CPU·Gloo 작업자 2개로 16건을 학습하고 나머지 4건의 응답 토큰당 평균 음의 로그우도(NLL)를 측정했습니다. 학습 전 NLL은 4.755590이었습니다.

| 방식 | 학습 파라미터 수 | 학습 설정 | 내보낸 뒤 다시 읽은 NLL |
| --- | ---: | --- | ---: |
| LoRA | 2,442,240 | AdamW, 학습률 0.0002, 8단계 | 1.721462 |
| 전체 | 134,515,008 | SGD, 학습률 0.00005, 3단계 | 4.236540 |

두 경우 모두 내보낸 텐서가 학습 결과와 일치했습니다. 학습 조건이 다르고 예제가 작아 두 방식의 성능 우열을 판단하기에는 부족합니다. 별도 LoRA 실행은 15단계에서 멈춰 새 포트로 재참여한 뒤 20단계까지 이어서 학습했고, 처음부터 20단계를 실행한 결과와 가중치 해시가 같았습니다. Windows CUDA·Gloo에서도 RTX 3090 Ti 한 장을 두 작업자가 공유해 CNN과 두 파인튜닝 방식의 학습 및 재검산을 확인했습니다.

**Python 3.15.3 연동 검사**에서는 Windows에서 [Paper Factory](https://github.com/andongmin94/paper-factory)가 `uv`로 준비한 CPU 환경에서 시작했습니다. 같은 가상환경에 `bootstrap.ps1 --device cuda --llm`을 실행해 GPU 학습도 확인했습니다. 각 환경에서 소형 모델을 LoRA로 4단계 학습하고 Paper Factory의 Rust 검산 경로로 재학습했습니다. 두 연구 모두 각자의 손실값과 모델 해시가 재현됐고 원본 파일 8개가 유지됐습니다. 문헌과 원고에는 테스트 응답을 사용했습니다.

| 설치한 PyTorch | 학습 환경 | 검증 손실 |
| --- | --- | ---: |
| `2.16.0+cpu` | CPU 작업자 2개 | 3.25803745 |
| `2.16.0+cu132` | RTX 3090 Ti 한 장을 공유한 루프백 작업자 2개 | 3.25803745 |

CPU용에서 CUDA용으로 변경한 뒤 격리 실행기의 GPU 학습과 체크포인트 복원도 확인했습니다. 이전 3.15.2 연구의 재검산에는 기록된 패치를 사용했습니다.

전용 환경에 `pytest`와 선택 패키지를 설치하고 `THINK_TANK_TEST_DDP=1`, `THINK_TANK_TEST_LM=1`을 설정하면 `python -m pytest -q tests/test_ddp_workloads.py`로 사용자 모델과 분할 가중치 로딩, 토큰 마스킹, 학습과 내보내기를 검사할 수 있습니다. 테스트는 작은 모델을 로컬에서 생성합니다.

#### 여러 서버에서 논문 연구하기

**신뢰하는 격리 사설망에서만 사용하세요.** [PyTorch 분산 통신](https://github.com/pytorch/pytorch/blob/main/SECURITY.md#distributed-computing)에는 자체 인증과 암호화가 없습니다. 기본 분류·회귀에서는 주 서버가 설계와 작업자별 수치 데이터를 전송합니다. 로컬 모듈과 LLM에서는 각 서버가 입력을 직접 준비하고 내용 해시를 대조합니다. 서버 간에는 학습 설계와 모델 파라미터·기울기, 재개에 필요한 체크포인트 등이 오갑니다. 지정한 포트는 작업자들이 처음 만날 때 사용하며 이후 각 서버 간 직접 통신도 가능해야 합니다. Think Tank는 원격 배포나 방화벽 변경을 하지 않습니다.

아래는 Linux 서버 두 대에 GPU가 한 장씩 있는 구성의 사용 예입니다. `10.0.0.10`은 주 서버의 사설 IPv4 주소로 바꾸세요. RFC 1918 사설 주소와 같은 호스트에서 모의 실행할 때 쓰는 `127.0.0.1`만 허용합니다. 포트는 1024~65535입니다. 여러 서버를 쓸 때는 `--master-addr`, `--master-port`, `--allow-ddp-network`를 검산을 포함한 매 실행에 명시합니다. 주소와 포트는 연구 기록과 모델 요청에 넣지 않습니다.

**주 서버**에서 연구 폴더를 만들고 실행합니다. 기존 연구 폴더라면 `init`을 생략하세요. 아래 명령의 `LOCAL_BASE`와 `LOCAL_CORPUS.jsonl`을 각 서버에 준비한 모델과 자료의 로컬 경로로 바꾸세요. 서버마다 경로는 달라도 파일 내용과 자료 형식은 같아야 합니다.

질문에는 민감한 내용이나 경로를 쓰지 마세요. Codex에는 질문과 공개 문헌, 선택한 학습 방식과 분산 설정, 생성한 JSON 설계, 검증 손실과 원고를 제공합니다. 로컬 모듈 소스·입력 경로·코퍼스·기본 모델 파일을 Codex나 다른 서버에 배포하지 않습니다. `scholar.json`의 `ddp_config.workload`에는 작업 종류와 입력 SHA-256, LLM의 경우 파인튜닝 방식과 문서 형식도 기록합니다. 같은 내용이라도 `.jsonl`을 다른 확장자로 바꾸면 일반 텍스트가 되므로 재개와 검산에 사용할 수 없습니다. 로컬 입력은 `--allow-data`나 단독 학습의 `--csv`와 함께 사용할 수 없습니다.

```sh
python scripts/research.py init "../DDP 연구" --question "로컬 인과 언어 모델을 LoRA로 파인튜닝한 뒤 유보한 응답 토큰당 평균 음의 로그우도가 3 미만인지 검정하고 평가 계산을 대조해 줘."
python scripts/scholar.py run "../DDP 연구" --paper-limit 5 --allow-codex --allow-search --allow-full-text --python-experiment ddp --ddp-model "LOCAL_BASE" --ddp-data "LOCAL_CORPUS.jsonl" --ddp-finetune lora --ddp-device cuda --ddp-backend nccl --ddp-nodes 2 --ddp-workers 1 --training-hours 2 --master-addr 10.0.0.10 --master-port 29500 --allow-ddp-network
```

**추가 서버**에서는 주 서버가 학습과 검산 단계(`check`)에 도달할 때 아래 명령으로 참여합니다. 참여 대기 시간은 최대 300초입니다. `start` 후 같은 옵션으로 `step`을 호출해 학습 시작 시점을 맞출 수도 있습니다. 추가 서버마다 `--node-rank`를 1부터 N−1까지 서로 다르게 지정하세요. `join`에는 `--python-experiment`를 붙이지 않습니다.

```sh
python scripts/ddp_train.py join --node-rank 1 --ddp-model "LOCAL_BASE" --ddp-data "LOCAL_CORPUS.jsonl" --ddp-finetune lora --ddp-device cuda --ddp-backend nccl --ddp-nodes 2 --ddp-workers 1 --training-hours 2 --master-addr 10.0.0.10 --master-port 29500 --allow-ddp-network
```

**재개와 검산** · 한 번의 `join`은 실험과 검산 한 쌍 또는 단독 학습 한 번을 처리합니다. 재개·재시도·검산마다 추가 서버에서 다시 참여하세요. 아래 주 서버 검산은 저장된 자료를 사용하며 Codex와 문헌 검색을 호출하지 않습니다. 서버 간 통신은 다시 필요합니다.

```sh
python scripts/scholar.py verify "../DDP 연구" --python-experiment ddp --ddp-model "LOCAL_BASE" --ddp-data "LOCAL_CORPUS.jsonl" --ddp-finetune lora --ddp-device cuda --ddp-backend nccl --ddp-nodes 2 --ddp-workers 1 --training-hours 2 --master-addr 10.0.0.10 --master-port 29500 --allow-ddp-network
```

- **사용자 모델로 연구할 때**는 새 질문에 맞춰 모든 명령에서 LLM 옵션 세 개를 `--ddp-module "LOCAL_MODULE.py"`와 필요시 `--ddp-data "LOCAL_DATA"`로 바꿉니다. 각 서버의 사용자가 코드를 검토하고 실행에 동의할 때만 직접 `--trust-ddp-module`을 추가합니다. 두 로컬 모드의 연구 설계는 `kind=local`이며 단일 지표 `loss`를 대조합니다.
- **기본 분류·회귀**는 LLM 옵션 세 개를 생략하고 합성 또는 공개 수치형 자료에 맞는 질문을 입력합니다. 공개 CSV를 검색할 때만 주 서버의 `start`·`step`·`run`에 `--allow-data`를 추가합니다.
- 시작·재개·검산에는 같은 학습 설정과 입력을 지정합니다. `scholar.json`의 `ddp_config`에 저장된 구성을 확인하세요. 실행 중 `scholar/.training/identity`가 있으면 같은 폴더에 빈 `pause.request` 파일을 만들어 모든 작업자에 중단을 요청합니다. `run`으로 마지막 체크포인트에서 재개하고, `verify`로 처음부터 다시 학습합니다.
- 논문 연구는 학습 조건을 맞춘 `scholar/experiment.json`과 `scholar/replicate.json`으로 직접 평가와 집계 평가를 대조합니다. `results.json`에는 작업자 수·지표·학습 기록이 남습니다. 로컬 모드에서는 각 실행의 갱신 횟수와 전체·학습 가능 파라미터 수도 확인할 수 있습니다. CPU와 CUDA 모두 `model.safetensors`의 해시를 검증합니다. 같은 학습기의 두 평가가 일치하더라도 다른 데이터에서의 성능이나 분산 가속 효과는 따로 측정해야 합니다.

### 실습 예시 · 페이지 교체 정책

> 참조열 `1 2 3 4 1 2 5 1 2 3 4 5`의 시작점을 한 칸씩 옮긴 12가지 순환 이동을 비교해 줘. 매번 빈 캐시에서 한 바퀴씩 읽고, FIFO와 LRU 각각에 대해 프레임을 3개에서 4개로 늘리면 페이지 폴트가 증가하는 시작점 수와 최대 차이(4개일 때 − 3개일 때)를 구해 줘. 관련 연구와 이 실험으로 알 수 있는 범위도 설명해 줘.

이 조건을 영어로 질문한 기존 v1 실행에서는 Codex 요청 7회로 9단계를 마쳤습니다. FIFO는 원래 순서에서만 폴트가 9회에서 10회로 늘었고 LRU는 어느 시작점에서도 늘지 않았습니다. 두 구현에서 산출한 최대 차이는 각각 +1과 0이었습니다. 이 결과는 합성 참조열 한 개에 한정됩니다.

v1에서는 초록 4건을 인용했지만 원논문을 놓쳤습니다. v2에서 같은 주제에 원논문 검색어와 인용 추적을 더하자 [Bélády 등의 1969년 논문](https://doi.org/10.1145/363011.363155)이 첫 후보로 나왔습니다. 후속 문헌 4편의 인용을 확인했고 해당 논문은 서지와 초록까지만 확보했습니다. 검색 결과와 모델 응답은 실행마다 달라질 수 있습니다.

### 실습 예시 · 공개 관측 데이터

> UCI Iris에서 setosa와 나머지 두 종을 합친 집단의 평균 길이 차이는 꽃잎과 꽃받침 중 어디에서 더 큰가? 두 길이가 모두 있는 표본으로 계산하고 초기 연구까지 인용을 추적해 줘.

[UCI 원본](https://archive.ics.uci.edu/dataset/53/iris) 150행으로 계산한 평균 차이(나머지 두 종 − setosa)는 꽃잎 3.442 cm, 꽃받침 1.256 cm였습니다. 자동 실행에서 본문 발췌로 작성한 초안과 별도로 JATS 두 편의 전체 본문 209,908자를 검토했습니다. 원본 CSV 750개 셀도 대조했습니다. [Fisher 논문](https://doi.org/10.1111/j.1469-1809.1936.tb02137.x)의 인쇄 참고문헌처럼 식별자가 없는 자료는 조사 메모에 출처와 함께 남기며, 본문을 확인한 근거로 쓰지 않습니다.

### 이전 기록의 검산

Think Tank 루트에서 `python scripts/scholar.py verify PROJECT`에 원래 연구 폴더를 지정하면 재검산할 수 있습니다. Python 실험은 처음 선택한 `--python-experiment`와 학습 옵션이 필요합니다. 예전 `b6c9372`의 Wine 연구는 17개 스크립트 해시 조합을 확인하며 `--python-experiment cuda`만 추가합니다. v1 호환은 `6d0d153`의 정확한 도구 해시 조합과 재계산 결과가 일치할 때만 적용합니다. 이전 v2 발췌 방식은 `d77d6bc`의 14개 도구 해시가 모두 일치하고 `review_sources`에 `body_mode`가 없는 `completed` 기록만 검산할 수 있습니다. 이때는 당시 모델에 제공한 범위로 인용을 대조합니다. 이 호환 경로로 실행하거나 재개할 수 없습니다.

`5d7540e`까지의 도구로 시작한 연구는 당시 원고 규칙을 유지합니다. 문단을 합치고 수식을 쓰지 않는 기존 방식으로 재개·검산하며, 저장된 `paper.md`는 바뀌지 않습니다. 문단과 수식을 쓰려면 새 폴더에서 연구를 시작하세요.

`362bbc3`까지의 도구로 시작한 연구는 Codex 연구로 재개·검산합니다. 기존 `scholar.json`과 `autonomy.json`의 형식은 바뀌지 않습니다.

## 자동 연구

`scripts/autoresearch.py`는 `research.py init`으로 만든 폴더의 질문을 읽습니다. `--mode auto`가 기본이며 수식과 구간을 지정한 적분, 두 준위 혼합각 질문을 인식합니다. 기존 값은 `--input`으로 직접 지정할 때만 사용합니다. 과제를 판별할 수 없으면 필요한 입력 형식을 안내하고 멈춥니다.

| 모드 | 비교하는 가설과 후속 실험 |
| --- | --- |
| `integral` | 유한 구간의 실함수 적분값이 안정되는지, 현재 격자가 진동이나 좁은 봉우리를 놓쳤는지 비교합니다. 합성 심프슨법의 변화가 작아지면 5점 가우스–르장드르법으로 검산합니다. 결과가 어긋나거나 표본이 부족하면 분할 수를 바꿉니다. `0부터 1까지 exp(-x*x) 적분`처럼 질문에 식과 구간을 씁니다. |
| `mixing` | 아래 [두 준위 합성 모형](#두-준위-혼합각-비교)에서 유한 구간 해석값과 무한 구간 기준각을 따로 계산합니다. 격자 오차와 상한 편향 중 큰 쪽을 줄이도록 분할 밀도 또는 상한을 두 배로 바꿉니다. 같은 상한에서 연속 두 격자의 오차 성분 합과 값의 차이가 모두 허용치 이하여야 통과합니다. |
| `csv` | 크기순 마지막 두 관측값을 유보합니다. 앞선 자료로 `L+a/n`, `L+a/n²`, 상수, 선형 추세를 적합하고 방향이 바뀌면 교대 오차 모형도 비교합니다. 첫 예측이 모두 빗나가면 최근 두 점으로 다시 적합해 마지막 점의 오차를 진단합니다. 최초 두 예측이 모두 기준 이내인 모형이 하나일 때만 선택합니다. |

```sh
python scripts/research.py init "../혼합각 연구" --question "두 준위 혼합각의 격자 오차와 적분 상한 편향을 구분할 수 있을까?"
python scripts/autoresearch.py run "../혼합각 연구" --max-steps 16 --atol 1e-5
```

기본 예산은 16단계(1~64), 기본 절대 허용치는 `1e-5`입니다. 혼합각은 도 단위, 적분은 적분값 단위, CSV는 관측값 단위의 예측오차에 적용합니다. 위 조건에서는 상한 4에서 격자 오차가 줄어도 상한 편향이 약 1.323° 남습니다. 상한을 32까지 넓히고 분할 밀도 16과 32를 비교한 뒤 6단계에서 멈춥니다. 이 사례는 수치 실험용 합성 모형입니다.

### 관측 자료와 중단·재개

CSV는 아래의 `size,value` 형식을 따르며 모형 검증에는 서로 다른 크기가 최소 4개 필요합니다. 예를 들어 다음 가상 표를 `../관측 값.csv`로 저장한 뒤 PowerShell에서 실행하면 `L+a/n²` 모형만 두 예측을 통과합니다.

```csv
size,value
1,2
2,1.25
4,1.0625
8,1.015625
16,1.00390625
32,1.0009765625
```

```powershell
python scripts/research.py init "../관측 연구" --question "크기별 차이를 예측하는 모형은?"
python scripts/autoresearch.py start "../관측 연구" --mode csv --input (Resolve-Path "../관측 값.csv").Path
python scripts/autoresearch.py step "../관측 연구"
python scripts/autoresearch.py run "../관측 연구"
python scripts/autoresearch.py verify "../관측 연구"
```

- `start`는 설계만 저장하고 `step`은 실험 하나를 기록합니다. Paper Factory는 이 명령을 반복할 수 있습니다. 로컬 모드는 중간에 멈췄다면 옵션 없이 `run PROJECT`를 실행하거나 `step PROJECT`로 이어갑니다. 처음부터 끝까지 실행하려면 `start` 대신 같은 옵션으로 `run`을 한 번 호출합니다.
- `autonomy.json`에는 연구 설계와 조건, 코드·입력의 SHA-256, 단계별 관측값·판단·후속 조건이 남습니다. 수동 `research.json`의 실행 목록은 유지됩니다. 새 연구나 다른 조건으로 다시 시작할 때는 새 폴더를 사용합니다.
- `running`은 진행 중, `completed`는 해당 모드의 판별 기준 충족, `inconclusive`는 자료·정밀도 부족이나 판별 실패, `budget_exhausted`는 판정 전 예산 소진입니다. 종료 상태마다 비용과 한계를 포함한 `research-report.md`를 작성합니다. 교차 검산이나 예측 성공만으로 참오차를 보장할 수는 없습니다.
- `verify`는 설계와 입력을 확인하고 실험을 처음부터 다시 계산해 단계, 종료 상태, 결론과 보고서를 비교합니다. CSV 원본은 같은 경로에 보관하세요. 해시는 변경을 확인하는 수단입니다. 측정 출처의 진위를 보증하지 않습니다. 최종 기록 직후 중단되어 보고서만 없으면 `run PROJECT`로 같은 내용의 보고서를 복구할 수 있습니다.

### Codex 자율 연구 선택

사용자가 명시적으로 선택하면 [Codex CLI를 준비](#codex-cli와-claude-code-선택-설치)합니다. `auto`에서 자동으로 전환하지 않습니다. ChatGPT 계정으로 로그인한 Codex CLI에 연구 질문과 이 실행의 설계·계산 요약을 전송하며 계정 사용량이 발생할 수 있습니다. 질문에 비공개 정보를 넣지 마세요. 원고, 기존 수동 가설 메모, CSV, 개인 파일은 모델에 제공하지 않습니다. 연결이 실패해도 유료 API나 다른 제공자로 전환하지 않습니다. [Claude Code를 쓰려면](#codex-대신-claude-code로-연구하기) 아래 `--allow-codex`를 `--allow-claude`로 바꾸고 `--mode codex`는 그대로 둡니다.

```sh
python scripts/research.py init "../임계점 연구" --question "0≤x≤1에서 x³+x가 1에 도달하는 지점을 수치적으로 추정하고 다른 방식으로 검증해 줘."
python scripts/autoresearch.py run "../임계점 연구" --mode codex --allow-codex --max-steps 3
python scripts/autoresearch.py verify "../임계점 연구"
```

Codex는 경쟁 가설과 실험을 제안합니다. 로컬 도구는 허용된 수식으로 함수값, 근, 정적분, 유한합 또는 격자 위 최솟값·최댓값을 계산합니다. Codex가 관측을 검토해 다음 조건이나 종료를 선택합니다. 모델이 작성한 코드나 연구 폴더 안의 프로그램은 실행하지 않습니다.

- 실험은 최대 3개, 모델 요청은 계획 1회와 검토 최대 3회입니다. 중단 후 한도를 넘지 않도록 검토 전에 예산을 차감합니다.
- 단계별로 진행하려면 새 프로젝트에 `start PROJECT --mode codex --allow-codex`를 사용합니다. 이어서 `step PROJECT --allow-codex` 또는 `run PROJECT --allow-codex`로 진행합니다. 승인 여부는 연구 파일에 저장하지 않습니다.
- `verify PROJECT`는 저장된 계획과 검토 내용을 사용해 로컬 수치만 다시 계산합니다. Codex 요청이 없고, 해석의 타당성은 별도의 검토가 필요합니다.

### 입자물리 예제 · 중성미자 진동

진공에서 한 종류의 중성미자가 다른 종류로 전환할 확률을 두 맛 근사로 계산합니다. [Particle Data Group의 2024년 리뷰 식 (14.43)](https://pdg.lbl.gov/2024/reviews/rpp2024-rev-neutrino-mixing.pdf#page=10)에 따라 `P = sin²(2θ) sin²(X)`를 사용합니다. 검산을 위해 혼합각을 `θ = π/6`, 위상을 `X = 16πx`로 정하고 `0 ≤ x ≤ 1`에서 균일하게 평균합니다. 이 조건은 계산용으로 정했으며 실제 검출기의 에너지 분포나 측정값을 사용하지 않습니다.

```sh
python scripts/research.py init "../중성미자 진동" --question "0부터 1까지 sin(pi/3)^2*sin(16*pi*x)^2 적분"
python scripts/autoresearch.py run "../중성미자 진동" --atol 1e-7
python scripts/autoresearch.py verify "../중성미자 진동"
```

해석적으로 16주기 동안 `sin²(X)`의 평균은 1/2입니다. 따라서 평균 전환 확률은 `(3/4) × (1/2) = 3/8`입니다. 처음 8분할과 16분할은 모두 진동의 영점에 걸려 0에 가까운 값을 냅니다. 가우스–르장드르 검산과의 차이가 0.375에 이르자 연구 도구가 격자를 바꿉니다. 34분할과 68분할 뒤 다시 검산해 총 6단계, 함수 평가 245회로 0.375를 얻습니다.

### 수치 적분이 멈추는 조건 검증

`integrate cos(32*pi*x) from 0 to 1`의 정확한 적분값은 0입니다. 심프슨법은 8분할과 16분할에서 모두 1을 반환합니다. 두 격자가 같은 위상만 관측한 결과입니다. 다른 평가점을 사용한 검산에서 불일치가 드러나면 34분할과 68분할로 다시 계산합니다.

`python dev/benchmark/quadrature.py`로 해석값을 계산할 수 있는 252개 사례를 비교합니다. 다항식, 진동, 좁은 봉우리, 모서리, 역방향 구간 등을 포함합니다. 절대 허용치는 `1e-5`이고 두 방법 모두 8분할에서 시작해 최대 16단계를 사용합니다. 정답은 종료한 뒤 채점에만 씁니다.

| 종료 방식 | 오차 기준 충족 | 기준 초과 후 완료 | 판단 유보 | 함수 평가 | 내부 식 탐색 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 균일 격자를 두 배씩 늘려 첫 변화량이 허용치 이하면 종료 | 171 | 81 | 0 | 224,929 | 0 |
| 구간 분리, 검산, 불일치 시 격자 변경 | 251 | 0 | 1 | 2,747,931 | 71,474 |

두 번째 방식은 함수 평가를 약 12.2배 사용했습니다. 구간당 최대 분할 수는 같지만 총 계산량은 다릅니다. 이 표는 개발에 사용한 합성 사례의 회귀 검사 결과입니다. 새로운 함수에서의 성공률이나 같은 비용에서의 성능은 알 수 없습니다. 이 비교는 모델 호출과 파일 출력을 하지 않습니다.

### 2체 양자계의 거짓 수렴 검증

폭이 등비수열인 가우스 기저로 2체 S파 상태를 계산하고, 에너지와 제곱평균제곱근 반지름의 수렴을 따로 판정합니다. 쿨롱, 선형, 조화 진동자 퍼텐셜과 그 합을 다룹니다. 단위와 폭을 고르는 방법은 [사용 안내](references/two-body-convergence.md)에 있습니다. 모든 행렬 요소는 해석식이며 추가 패키지가 필요하지 않습니다.

기저의 폭 범위가 부족하면 기저 수를 늘려도 틀린 값에서 멈춥니다. 비슷한 폭이 많아지면 중첩 행렬이 특이 행렬에 가까워지고, 추가한 기저가 새 정보를 주지 못합니다. 에너지는 정확한 산술에서 항상 참값 이상이지만 반지름의 오차는 양쪽으로 모두 생깁니다.

연구 폴더에서는 다음과 같이 실행합니다. 퍼텐셜은 `inverse/r + linear*r + square*r^2`이고 `hbar = 1`입니다. 결과는 `convergence.json`에 저장하며 기존 파일은 덮어쓰지 않습니다. `verify`는 저장된 조건으로 다시 계산해 비교합니다.

```sh
python scripts/research.py init "../쿨롱 연구" --question "쿨롱 바닥상태의 에너지와 반지름은 수렴했나?"
python scripts/convergence.py run "../쿨롱 연구" --mu 1 --inverse=-1 --r-min 0.5 --r-max 5 --energy-tol 1e-4 --radius-tol 1e-3
python scripts/convergence.py verify "../쿨롱 연구"
```

판정은 수렴, 미수렴(허용치를 넘는 변화가 확인됨), 유보(근거가 부족함) 가운데 하나입니다. 아래 벤치마크는 정답이 있는 문제로 판정 방식을 비교합니다.

```sh
python dev/benchmark/two_body.py --split final --output output/two-body/final.json
```

모든 방식의 최대 기저는 24개입니다. 허용치는 각 문제의 자연 단위로 에너지 `1e-4`, 반지름 `1e-3`입니다. 판정 코드 `scripts/_two_body.py`에는 정답이 없고, 정답은 판정이 끝난 뒤 채점에만 씁니다. 문제의 4분의 1은 해석해가 없는 쿨롱+선형 퍼텐셜이며, 정답은 가우스 기저를 쓰지 않는 유한차분 격자로 구했습니다. 이 정답의 추정 오차는 허용치보다 훨씬 작아 채점 결과가 달라질 수 있는 경우는 없었습니다.

아래 두 표는 기본 규칙과 채택 기준을 확정한 뒤 새 난수로 만들어 한 번 채점한 결과입니다. 물리량이 2개이므로 판정 수는 문제 수의 두 배입니다.

**보통 폭에서 시작한 200문제 (`--split final`, 판정 400건)**

| 판정 방식 | 옳은 수렴 | 거짓 수렴 | 수렴이라고 하지 않음 (그중 실제로는 허용치 이내) | 고유값 계산 | 기저 수 세제곱의 합 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 직전 값과의 차이가 허용치 이하면 종료 | 238 | 91 | 71 (13) | 1,614 | 4,616,128 |
| 최대 기저까지 계산한 뒤 마지막 차이로 판정 | 266 | 61 | 73 (14) | 2,200 | 9,732,800 |
| 이전 기본: 기저 수와 양쪽 폭 범위를 바꿔 교차 확인 | 335 | 0 | 65 (56) | 2,834 | 16,367,800 |
| 비교용: 교차 확인 순서를 골라 비용 절감 | 321 | 0 | 79 (64) | 2,883 | 11,400,360 |
| **기본: 교차 확인 + 두 단계 비교 + 폭 좁히기** | 352 | 0 | 48 (44) | 3,862 | 15,497,040 |

**지나치게 넓은 폭에서 시작한 100문제 (`--split final_wide`, 판정 200건)**

| 판정 방식 | 옳은 수렴 | 거짓 수렴 | 수렴이라고 하지 않음 (그중 실제로는 허용치 이내) | 고유값 계산 | 기저 수 세제곱의 합 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 직전 값과의 차이가 허용치 이하면 종료 | 75 | 18 | 107 (20) | 1,042 | 4,220,704 |
| 최대 기저까지 계산한 뒤 마지막 차이로 판정 | 87 | 1 | 112 (23) | 1,100 | 4,866,400 |
| 이전 기본: 기저 수와 양쪽 폭 범위를 바꿔 교차 확인 | 55 | 0 | 145 (60) | 1,372 | 8,379,464 |
| 비교용: 교차 확인 순서를 골라 비용 절감 | 44 | 0 | 156 (51) | 1,645 | 9,094,840 |
| **기본: 교차 확인 + 두 단계 비교 + 폭 좁히기** | 74 | 0 | 126 (58) | 2,539 | 16,587,584 |

- **기본 규칙을 바꾼 이유:** 이전 기본 규칙은 기저 수가 이웃한 두 값만 비교했습니다. 쿨롱의 둘째 들뜬 상태를 폭 0.01~40.96에서 시작하면 22개와 24개의 값이 우연히 비슷해, 허용치의 1.6배 틀린 반지름을 수렴으로 판정합니다. 이제 다른 기저 수와도 비교하며, 이 사례를 회귀 테스트로 남겼습니다.
- **폭 좁히기를 넣은 이유:** 이전 네 묶음에서 허용치 이내인데도 수렴이라고 하지 못한 경우는 모두 최대 기저에서 생겼습니다. 대부분 폭 범위에 비해 기저가 성겼습니다. 이때 같은 기저 수로 에너지 상한이 더 낮아질 때만 폭을 좁히고, 모든 검사를 다시 합니다.
- **얻은 것:** 이전 기본 규칙보다 옳은 수렴이 335건에서 352건, 넓은 폭에서는 55건에서 74건으로 늘었습니다. 물리량별로 보면 이전에는 옳게 수렴했지만 이제 수렴이라고 하지 않는 경우도 각각 14건과 7건 있습니다.
- **비용:** 보통 폭에서 고유값 계산은 36% 늘었지만 작은 기저를 더 써서 세제곱 합은 5% 줄었습니다. 넓은 폭에서는 세제곱 합이 약 2배입니다.
- **거짓 수렴 0건의 뜻:** 기본 규칙이 두 묶음에서 수렴으로 판정한 426건 중 0건입니다. 거짓 수렴이 없다는 보장이 아닙니다. 이전 기본 규칙도 두 묶음에서 0건이었지만 위 사례에서는 틀렸습니다.
- **오차 구간:** 추정이며 에너지의 위쪽 끝만 변분 원리에 근거합니다. 두 묶음에서는 기본 규칙의 구간이 모두 정답을 포함했지만, 벗어나는 경우도 있습니다. 예를 들어 최대 기저를 18개로 줄이고 조화 진동자 바닥상태를 폭 0.0036~0.032, 허용치 3배로 계산하면 에너지 오차는 3.6e-5인데 추정은 2.3e-5입니다.
- **개발에 쓴 묶음:** `dev`, `holdout`, `stress`, `fresh`는 규칙을 고치는 데 썼으므로 성능 근거로 쓰지 않습니다.
- **적용 범위:** 네 가지 퍼텐셜의 낮은 세 준위만 다룹니다. 다른 퍼텐셜, 3체 계산이나 실제 연구에서의 성공률은 알 수 없습니다.

### 3체 바닥상태의 거짓 수렴 검증

세 입자의 전체 각운동량 0 바닥상태를 상관 가우스 기저로 계산하고, 에너지와 세 쌍의 제곱평균제곱근 거리를 따로 판정합니다. 추가 패키지가 필요하지 않습니다. 단위와 폭을 고르는 방법은 [사용 안내](references/three-body-convergence.md)에 있습니다.

반복 계산이 많으면 [선택형 3체 가속 모듈](references/three-body-convergence.md#optional-native-columns)을 직접 빌드할 수 있습니다. 행렬의 한 열을 계산하는 부분만 C로 실행합니다. 가속 연구는 시작부터 재검산까지 같은 모듈을 사용해야 합니다. 아래 기본 명령은 모듈이 있어도 Python으로 계산합니다.

연구 폴더에서는 다음과 같이 실행합니다. 예시는 핵의 질량을 무한대로 둔 헬륨이며 입자 1과 2가 전자, 3이 핵입니다. 결과는 `three-body-convergence.json`에 저장하며 기존 파일은 덮어쓰지 않습니다.

```sh
python scripts/research.py init "../헬륨 연구" --question "헬륨 바닥상태의 에너지와 거리는 수렴했나?"
python scripts/three_body_convergence.py run "../헬륨 연구" --m1 1 --m2 1 --m3 inf --inverse12=1 --inverse13=-2 --inverse23=-2 --r-min 0.05 --r-max 10 --energy-tol 4e-3 --distance-tol 1e-2
python scripts/three_body_convergence.py verify "../헬륨 연구"
```

`verify`는 저장한 조건과 난수 시드로 다시 계산합니다. 같은 환경에서는 모든 값이 정확히 같아야 합니다. Python 버전이나 운영체제가 다르면 반올림으로 설명되는 끝자리 차이만 허용합니다. 다른 기저가 선택되어 비교할 수 없으면 틀렸다고 하지 않고 `확인하지 못함`(종료 코드 3)으로 알립니다.

- **입력.** 질량 세 개와 쌍마다 `inverse/r + linear*r + square*r^2`의 계수를 받습니다. 단위는 `hbar = 1`이고, 한 입자의 질량은 무한대(`inf`)로 둘 수 있습니다.
- **질량중심.** 기저가 입자 사이의 거리에만 의존하므로 질량중심 운동은 정확히 빠집니다.
- **같은 입자.** 질량과 퍼텐셜이 같은 입자를 찾아 공간 파동함수를 대칭으로 만듭니다. 스핀 1/2인 같은 입자 셋에는 맞지 않으므로, 세 입자가 모두 같으면 `--spatially-symmetric`으로 확인해 주어야 계산합니다.
- **기저.** 무작위 후보 50개 가운데 에너지를 가장 많이 낮추는 함수를 하나씩 더합니다. 결과 파일에 난수 시드, 버린 후보 수, 고른 후보의 요약값, 반올림 오차 추정치를 남깁니다. 가우스 폭은 시드로 다시 만들 수 있어 저장하지 않습니다.

아래 표는 정답과의 차이입니다. 에너지는 하트리, 거리는 보어 단위이며 시드 1의 결과입니다. 시간은 개발 PC에서 여러 계산을 동시에 돌리며 잰 값입니다.

| 계 | 기저 120개: 에너지 오차, 전자–핵 거리 오차 | 기저 300개: 에너지 오차, 전자–핵 거리 오차 |
| --- | ---: | ---: |
| 헬륨 (핵 질량 무한대) | 6.4e-5, 4.9e-5 | 1.0e-5, 1.8e-6 |
| H⁻ (핵 질량 무한대) | 4.2e-5, 5.5e-4 | 3.1e-6, 8.4e-5 |
| Ps⁻ | 1.0e-5, 확인한 정답 없음 | 8.9e-7, 확인한 정답 없음 |
| 계산 시간 | 약 1.5초 | 약 14초 |

이 계들에서는 반올림 추정치가 1e-9 이하이므로 남은 오차는 기저가 부족해서 생깁니다. 가우스 함수는 두 전하가 만나는 점의 뾰족한 모양을 천천히 따라갑니다.

아래 540개 물리량을 채점할 때는 다음 문헌의 표와 해석해 등을 사용했습니다. 당시 전자–전자 거리와 질량이 유한한 계의 거리는 채점에서 제외했습니다. 이후에 추가한 문헌 대조는 기존 점수에 반영하지 않았습니다.

- 헬륨, H⁻, Li⁺, Be²⁺의 에너지와 전자–핵 거리: [Frolov, arXiv:1509.05940](https://arxiv.org/abs/1509.05940) 표 I, III
- Ps⁻와 양전하 입자의 질량을 바꾼 계의 에너지: [Frolov, arXiv:1901.10749](https://arxiv.org/abs/1901.10749) 표 I
- 용수철 세 개로 묶인 계: 해석해
- 서로 힘을 주지 않는 두 입자, 조화 퍼텐셜에 함께 갇힌 두 입자: 2체 해석해 또는 가우스 기저를 쓰지 않는 유한차분 격자
- 한 입자가 나머지 둘에게 밀려나 묶이지 않는 계: 에너지는 남은 쌍의 해석해, 떠난 입자까지의 거리는 무한대

기본 규칙 `strict`는 크기가 다른 두 기저, 양쪽으로 넓힌 폭 범위, 다른 난수 시드의 결과가 모두 허용치 안에서 맞아야 수렴으로 판정합니다. 측정한 변화의 합에 안전 계수 2를 곱해 오차를 추정합니다. 규칙과 채택 기준을 확정한 뒤, 새 난수로 만든 50문제를 시작 폭 세 가지로 바꾼 150건을 한 번 채점했습니다.

```sh
python dev/benchmark/three_body.py --split final --output output/three-body/final.json
```

모든 방식의 최대 기저는 120개입니다. 허용치는 각 문제의 자연 단위로 에너지 `1e-3`, 거리 `1e-2`입니다. 물리량 600개 가운데 정답이 없는 60개를 뺀 540개를 채점했습니다.

| 판정 방식 | 물리량 | 옳은 수렴 | 거짓 수렴 | 수렴이라고 하지 않음 (그중 실제로는 허용치 이내) | 행렬 원소 계산 |
| --- | --- | ---: | ---: | ---: | ---: |
| 직전 값과의 차이가 허용치 이하면 종료 | 에너지 | 84 | 37 | 29 (0) | 29,318,750 |
| | 거리 | 272 | 80 | 38 (0) | |
| 최대 기저까지 계산한 뒤 마지막 차이로 판정 | 에너지 | 106 | 9 | 35 (0) | 82,764,000 |
| | 거리 | 317 | 19 | 54 (0) | |
| **기본: `strict`** | 에너지 | 81 | 0 | 69 (38) | 146,116,250 |
| | 거리 | 287 | 0 | 103 (40) | |

`strict`는 거짓 수렴이 없는 대신 최대 기저까지 계산하는 방식보다 옳은 수렴을 13% 적게 인정했고 행렬 원소를 1.8배 계산했습니다. 개발에 쓴 90건과, 허용치를 최대 30배까지 늘려 실패를 찾은 270건에서도 거짓 수렴은 없었습니다.

같은 문제의 세 시작 폭과 네 물리량은 서로 독립이 아니며, 같은 입자가 있으면 두 거리가 항상 같습니다. 따라서 이 표는 다른 문제에서의 성공률을 뜻하지 않습니다. 입자가 흩어지는 여섯 가지 문제를 조건을 바꿔 144번 더 계산했을 때, 무한대여야 하는 거리 336개 가운데 수렴으로 판정된 것은 없었습니다. 문헌값을 쓴 채점 문제는 8개뿐이고, 그 24건에서 `strict`가 에너지를 수렴으로 인정한 것은 7건입니다. 에너지 상한은 정확한 산술에서만 보장되며 거리의 오차 범위는 추정입니다.

### 세 입자가 분리될 때의 에너지와 문헌값 대조

연구 폴더에서 계산을 재현한 다음, 입자 하나가 멀리 떠났을 때 가능한 가장 낮은 에너지인 **해리 문턱**과 비교합니다. 기존 결과는 고치지 않으며 AI를 호출하지 않습니다. 추가 검산에서 채택한 결과를 보려면 두 번째 명령을 사용하세요.

```sh
python scripts/dissociation.py "../헬륨 연구"
python scripts/dissociation.py "../헬륨 연구" --refined
```

세 가지 분리 경로에서 남은 쌍의 에너지를 구합니다. ℏ = 1, 환산질량 μ일 때 인력 −a/r의 바닥 에너지는 −μa²/2, 조화 퍼텐셜 br²는 (3/2)√(2b/μ)입니다. 결합하지 않는 자유 입자나 반발력만 있는 쌍은 0을 씁니다. 멀어지는 입자에 선형·제곱 항이 걸린 경로는 제외합니다.

- `below`와 `upper_only`는 반올림 추정치를 더한 3체 에너지의 변분 상한이 최저 문턱보다 낮아 결합을 지지합니다. `upper_only`는 에너지 수렴 기준을 통과하지 못했습니다. 반올림은 추정이고 마지막 몇 자리의 차이로 결합을 판단하지 않습니다.
- `inconclusive`와 `unresolved`는 결합 판단을 유보합니다. 문턱보다 높은 근삿값만으로 입자가 흩어진다고 결론 낼 수 없습니다.
- `confined`는 모든 분리 경로가 막힌 경우입니다. `unsolved`는 남은 쌍에 선형 항이나 혼합 항이 있어 2체 계산이 따로 필요합니다.

핵 질량을 무한대로 놓은 두 전자 바닥상태 H⁻, He, Li⁺, Be²⁺는 입력 조건과 원자 단위 표기(`Eh` 또는 `Ha`, `a0` 또는 `a₀`)가 맞을 때 에너지와 거리 세 개도 대조합니다. [Frolov 표 I·III](https://arxiv.org/pdf/1509.05940#page=15)와 [Drake 표 11.6](https://users.physics.ox.ac.uk/~palmerc/FQMfiles/DrakeHeliumReview.pdf#page=6)의 거리 제곱 평균에는 제곱근을 취합니다. 절대 차이가 허용치 경계에 너무 가까우면 `within`은 `null`입니다. 문헌값은 폭 선택과 수렴 판정에 쓰지 않습니다.

같은 두 전자 모형 네 가지에 시드 11, 29, 47을 적용해 추가 검산과 기저 수 증가를 비교했습니다. 처음 폭은 0.03–25 보어, 허용치는 에너지 0.001 하트리, 거리 0.02 보어로 고정했습니다. [재현 명령과 지표](dev/benchmark/README.md#width-retries-and-basis-size-in-two-electron-ions)는 별도 실험에 해당하며 위의 540개 판정은 그대로입니다.

| 계산 조건 | 수렴하고 문헌값과도 맞은 물리량 / 48 | 네 값 모두 통과한 계산 / 12 | CPU 시간 합 |
| --- | ---: | ---: | ---: |
| 최대 기저 120개 | 27 | 0 | 21.7초 |
| 120개, 폭을 바꿔 최대 두 번 추가 | 30 | 1 | 67.4초 |
| 최대 기저 160개 | 35 | 5 | 49.4초 |

세 방법 모두 계산값 48개가 문헌 허용치 안이었고, 자체 수렴 검사를 통과한 개수에 차이가 났습니다. 이 조건에서는 기저 160개를 먼저 시도할 만합니다. 같은 네 계를 반복했고 두 전자–핵 거리가 같으므로 48개의 독립 문제로 볼 수 없습니다. 시간은 한 PC에서 잰 한 번의 CPU 시간 합입니다. 기본 기저 수는 120개로 유지했습니다.

### 예비 계산으로 다음 폭 범위 고르기

저장한 2체 또는 3체 연구에서 처음 두 계산을 보고 폭 범위를 바꾸면 어떤 차이가 나는지 비교합니다. 기존 검산과 고정 규칙을 각각 실행합니다. 입력, 허용 오차, 계산 한도와 판정 기준은 같습니다. 폭을 바꿔 예비 계산을 다시 쓸 수 없을 때도 두 번의 계산을 비용에 넣습니다.

```sh
python scripts/basis_selection.py run "../헬륨 연구" --bodies 3
python scripts/basis_selection.py verify "../헬륨 연구" --bodies 3
```

2체 연구에서는 `--bodies 2`를 사용합니다. 결과는 `two-body-selection.json` 또는 `three-body-selection.json`에 한 번만 저장됩니다. 원래 판정은 그대로 남습니다. 비교 방식을 바꾸려면 같은 조건으로 새 연구를 만드세요.

- **기본 실행**은 외부 요청이 없습니다. 기저 폭을 유지하거나, 한쪽 끝을 바꾸거나, 관측 거리로 범위를 다시 잡습니다.
- **Codex까지 비교**하려면 전송에 동의한 뒤 최초 `run`에만 `--allow-codex`를 붙입니다. 로그인한 Codex에 입력 수치, 예비 계산값과 후보만 한 번 보냅니다. 질문·원고·단위명·정답은 제외합니다. Codex가 고른 폭과 변화 예측을 기록하고, 수렴 여부는 계산기가 정합니다.
- **결과 해석**에서 행렬 원소 수, 계산기 CPU 시간, 응답 대기와 전체 시간을 구분하세요. 해석해가 있는 일부 문제만 실제 오차를 표시합니다. `verify`는 저장된 선택으로 수치를 다시 계산합니다. 응답 사유와 실행 시간은 당시 기록을 사용합니다.

[개발용 비교 실험](dev/benchmark/README.md#choosing-the-next-basis-range)은 같은 문제에서 단순 종료, 최대 기저, 기존 검산, 고정 규칙과 선택적으로 Codex를 비교합니다.

#### 실측 계산 시간으로 학습한 폭 선택

같은 계산기를 계속 사용하는 연구실이라면 보유한 검산 자료로 시작 폭을 고르는 회귀 모형을 학습할 수 있습니다. 모형은 계산 순서만 고릅니다. 허용치나 수렴 판정은 바꿀 수 없습니다. 학습한 모형이 없는 경우 위의 고정 규칙을 사용하세요.

```sh
python scripts/basis_policy.py fit training.jsonl --bodies 3 --model widths.json --weight 0.25 --leaf 10
python scripts/basis_policy.py solve input.json --bodies 3 --model widths.json
python scripts/basis_policy.py run PROJECT --bodies 3 --model widths.json
python scripts/basis_policy.py verify PROJECT --bodies 3
```

- `fit`만 scikit-learn이 필요합니다. 학습용 JSONL의 각 줄은 한 문제입니다. `case`는 기존 비교 기록의 계산 조건, `pilot`은 첫 두 계산의 물리량 값, `arms`는 같은 입력에서 실행한 `keep`, `shorter`, `longer`, `balanced`, `wide` 다섯 후보입니다. 후보마다 예비 계산을 포함한 시간 `ns`와 독립 기준해로 채점한 `score`의 정답 수 `correct`, 오판 수 `false`, 경계 수 `uncertain`을 기록하세요. 수렴했다고 자동으로 정답을 주면 안 됩니다. 학습·모형 선택·평가에 서로 다른 입력을 쓰세요.
- 체수별 ExtraTrees가 정답 비율에서 오판·경계 건당 2와 시간 비용을 뺀 상대 점수를 예측합니다. 시간 비용은 `weight × log₂(1 + 후보 시간 / 다섯 시간의 중앙값)`입니다. `--weight 0`으로 훈련하면 비용의 영향을 따로 비교할 수 있습니다. 모형 JSON은 실행 코드가 없는 숫자 트리이며 8 MiB 이하만 읽습니다.
- `solve`는 수렴 기록 또는 `input` 객체만 담은 JSON에서 학습 선택 한 가지를 계산해 표준 출력으로 보냅니다. 계산 단위와 계수는 직접 확인하세요. `run`은 저장된 연구에서 기존 검산·물리 규칙·학습 평균 1위 단일 전략·학습 선택을 모두 계산합니다. 기존 비교 파일이 있으면 중단합니다. 모형은 비교 기록에 포함되므로 공유 범위를 확인하세요. `verify`는 별도 모형 파일 없이 다시 계산합니다. 3체 가속 연구는 `basis_policy.py` 바로 뒤에 `--fast`를 붙이세요.
- 기저 상한과 준위, 무한 질량 위치, 퍼텐셜 항의 유무가 학습에 없으면 선택을 거절합니다. 이 확인만으로 다른 물리계나 단위계에서 성능을 보장할 수 없습니다. 표시 시간은 각 계산 경로의 값입니다. 학습, 파일 읽기, 프로그램 시작, 연구자의 수작업은 포함하지 않습니다.
- 기본 경로는 로컬입니다. **별도 동의 후** `run`에 `--probe-codex`를 붙이면 점수 차가 0.05 미만이고 예비 계산의 변화가 허용치를 넘는 경우에만 로그인된 Codex로 1회 비교합니다. 수치 조건·예비 계산·후보만 전송하며 허용치 대비 가장 크게 변한 물리량 하나만 예측시킵니다. 이전의 추가 검산과 구분해 해석하세요.

#### 여러 입력에 추가 검산 시간 배분

한 폴더에 추가 검산 모형 `model.json`과 `inputs` 폴더를 둡니다. `inputs`에는 같은 체수의 조건 JSON 또는 기존 수렴 기록을 한 파일에 하나씩 넣습니다. 계산 조건은 파일 이름순으로 읽습니다. 각 입력의 단위를 따로 확인하세요. 입력마다 첫 검산 비용이 들고, 예산은 그 뒤의 추가 계산에만 적용합니다.

```sh
python dev/basis_queue_example.py demo --bodies 2
python scripts/basis_queue.py run demo --bodies 2 --budget-seconds 5
python scripts/basis_queue.py verify demo --bodies 2
```

예제의 숫자 트리는 실행 점검용입니다. 실제 연구용 모형을 만드는 방법과 [Docker 실행 절차](references/basis-queue.md)는 별도 문서에 있습니다. 로컬에서만 계산하며, 검산 한 번으로 여러 물리량을 더 얻어도 시간 비용은 한 번만 셉니다. `verify`가 추가 검산 순서·판정·입력·코드를 재현한 뒤에만 원고 표를 냅니다. 실제 시간을 재현하거나 참값을 입증하지는 않습니다.

### 미해결 물리량 추가 검산

이미 저장된 2체 또는 3체 결과에서 다음 검산이 필요한 경우에 사용합니다. 기본 실행은 외부 요청 없이 원래 계산을 재현합니다. 이미 모든 값이 수렴했으면 바로 멈춥니다. 미해결 항목이 있으면 허용치에 비해 가장 큰 변화를 찾고, 시작 폭을 바꿔 같은 기저 수 한도와 허용치로 최대 두 번 더 검산합니다.

```sh
python scripts/refinement.py run "../헬륨 연구" --bodies 3
python scripts/refinement.py verify "../헬륨 연구" --bodies 3
```

- 2체는 `--bodies 2`를 씁니다. 추가 검산을 한 번으로 제한하려면 최초 실행 때 `--rounds 1`을 붙이세요. 원래 결과는 유지하고 `two-body-refinement.json` 또는 `three-body-refinement.json`에 한 번만 저장합니다.
- 이전에 수렴한 항목을 유지하면서 다른 항목도 수렴한 경우에만 새 계산을 채택합니다. 서로 다른 계산의 값을 섞지 않습니다. 두 수렴값의 차이가 두 허용치의 합을 넘거나, 더 낮은 에너지 상한이 수렴 판정과 충돌하면 해당 항목을 보류합니다. 추정 오차가 작아져도 참값과의 일치가 보장되지는 않습니다.
- 선택 사항인 `--allow-codex`는 첫 추가 검산에 8초 이상 걸리고 다음 계산이 필요할 때 로그인한 Codex에 수치·관측 변화와 후보를 최대 한 번 보냅니다. 이 기준은 대기 비용을 고려한 경험값입니다. `verify`는 당시 시간과 선택을 사용해 오프라인에서 수치를 다시 계산합니다. 시간과 AI의 설명은 실험 당시 기록입니다.
- 폭의 양끝 중 한쪽을 바꿨을 때 가장 크게 흔들리고 에너지도 낮아졌다면 그 방향을 먼저 시험합니다. 그 외에는 관측 거리 주변에 기저를 모으거나 더 넓게 배치합니다. 순수 2체 조화계와 세 쌍 모두 상호작용하며 조화항과 역거리 항이 함께 있는 3체는 넓은 쪽부터 시도합니다. 한 입자에 인력도 가두는 항도 없으면 범위 탐색을 멈추고 해리 문턱 확인을 권합니다.

**오프라인 점검**에서 시작 조건 192개로 에너지와 거리 판정 576건을 비교했습니다. 2체 96개와 3체 96개를 사용했고 AI 요청은 없었습니다. 시간은 한 PC에서 계산 프로세스가 사용한 CPU 시간의 합입니다.

| 방법 | 옳은 수렴 | 거짓 수렴 | 미수렴 | 유보 | CPU 시간 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 기존 교차검산 | 469 | 0 | 70 | 37 | 203.3초 |
| 첫 두 계산 뒤 고정 규칙 | 464 | 0 | 64 | 48 | 185.0초 |
| 조건별 추가 검산 최대 1회 | 518 | 0 | 41 | 17 | 270.3초 |
| 동일한 순서로 추가 검산 최대 2회 | 528 | 0 | 33 | 15 | 346.5초 |
| 조건별 추가 검산 최대 2회 | 530 | 0 | 33 | 13 | 314.9초 |

원래 계산을 재현한 비용을 포함했습니다. 고정 순서보다 옳은 수렴이 많았던 입력은 3개, 적었던 입력은 1개였습니다. 이 차이만으로 다른 문제에도 유리하다고 판단하기 어렵습니다. 추가 검산의 목적은 미해결 값을 줄이는 것입니다. [입력 구성과 재현 방법](dev/benchmark/README.md#following-up-unresolved-quantities)을 참고하세요.

**가속 모듈 대조**에서는 위 192문제의 조건별 추가 검산을 최대 2회까지 다시 실행했습니다. 같은 PC에서 3체 96문제를 두 방식으로 번갈아 실행해 계산 시간 합계가 255.5초에서 144.7초로 줄었습니다(43.4%). 3체의 중간 계산값과 기저 선택, 판정이 모두 일치했습니다. 2체는 같은 측정값을 양쪽에 더했습니다. 이때 192문제 합계는 276.5초와 165.6초입니다. 문헌 검색이나 원고 작성 시간은 제외했습니다. [재현 방법](dev/benchmark/README.md#native-column-comparison)

## 수렴성 분석과 재검증

수동 방식에서는 실행할 때마다 하나의 분석을 추가합니다.

```sh
python scripts/research.py init "../중점법 예제" --question "절대오차가 1e-6 이하가 되는 첫 분할 수는?"
python scripts/research.py run "../중점법 예제" --demo
python scripts/research.py verify "../중점법 예제"
```

`init`은 새 폴더나 빈 폴더에 질문을 기록합니다. `--hypothesis`로 가설, `--alternative`로 경쟁 가설, `--plan`으로 통제 조건과 비교 방법, `--stop-when`으로 판정 기준과 예산을 남길 수 있습니다. 이 문구는 연구 설계 기록입니다. 수치 기준은 `run`에 `--atol`로 따로 전달합니다.

**내장 계산**은 `--demo`로 선택합니다. 0부터 1까지 x²를 중점법으로 적분하고 해석값 1/3과 비교합니다. 분할 수를 4부터 두 배씩 늘려 절대오차가 허용치(기본 `1e-6`) 이하가 되거나 4,096에 도달하면 멈춥니다. 이론 오차는 `1/(12×size²)`입니다. 기본값에서는 256분할에서 약 1.27×10⁻⁶, 512분할에서 약 3.18×10⁻⁷로 처음 기준을 충족합니다. 이 결과는 적분 예제에만 해당합니다.

**외부 계산값**은 `--input`으로 읽습니다. 아래는 형식을 보여 주는 가상 데이터입니다. `../계산 값.csv`로 저장한 뒤 명령을 실행하세요.

```csv
size,value
2,1.5
4,1.25
8,1.125
```

```sh
python scripts/research.py init "../격자 연구" --question "크기를 더 늘릴까?" --hypothesis "변화량이 감소한다" --alternative "출력 자릿수가 변화를 가린다"
python scripts/research.py run "../격자 연구" --input "../계산 값.csv" --atol 0.25
python scripts/research.py verify "../격자 연구" --input "../계산 값.csv"
```

- 첫 줄이 `size,value`인 UTF-8 CSV를 사용합니다. `size`는 서로 다른 양의 정수(앱의 64비트 부호 없는 정수 범위), `value`는 유한한 실수입니다. 크기순으로 정렬한 뒤 이웃한 두 값의 차이에 절댓값을 취합니다. 반복 측정은 조건별로 분리하고 크기 간격, 단위, 정밀도와 나머지 조건을 기록하세요.
- 점이 3개 미만이면 추가 측정을 제안합니다. 방향 반전, 변화량이 줄지 않는 구간, 같은 값의 반복은 각각 진동·측정 조건·정밀도를 먼저 점검합니다. 변화량이 계속 줄면 예산 내에서 크기를 두 배로 늘려 다시 비교하도록 제안합니다.
- CSV에는 기본 허용치가 없습니다. `--atol`을 주고 감소하는 마지막 두 변화량이 모두 기준 이하면 크기 증가를 보류하고 독립적인 기준값과 비교하도록 제안합니다. 예시의 변화량은 0.25와 0.125입니다. **인접 변화량만으로 참오차나 수렴 여부를 확정할 수 없습니다.**

### 두 준위 혼합각 비교

격자를 더 잘게 나누면 계산값이 거의 변하지 않아도 적분 구간이 짧으면 오차가 남습니다. [두 준위 모형](https://ocw.mit.edu/courses/5-61-physical-chemistry-fall-2017/ac16fefea96c9cc1f373a9cd60db196c_MIT5_61F17_lec13_lec14.pdf#page=8)의 대각 원소를 1과 −1로 두고, 이 예제에서는 결합 세기 V를 0에서 R까지 x² exp(−x)를 적분한 값의 0.1배로 정합니다. 합성 모형이며 실제 입자 측정값이나 논문 재현 결과를 사용하지 않습니다.

```sh
python scripts/mixing_angle.py "../혼합각 실험"
```

새 폴더에 적분 상한 R이 4와 24인 두 CSV와 `research.json`이 생깁니다. Paper Factory의 **연구 열기**에서 이 폴더를 고르고 두 실행을 비교하세요. `size`는 단위 길이당 분할 수, `value`는 혼합각(도)입니다. 마지막 두 변화량은 두 경우 모두 0.00001° 이하입니다. 상한을 무한대로 보낸 기준각 ½ arctan(0.2) ≈ 5.654966°와 비교하면 R=4에서 약 1.323°의 오차가 남습니다. R=24에서만 목표 오차를 충족합니다. 콘솔의 `within_target`은 이 독립 비교까지 반영합니다.

### 기록과 연동

대화 에이전트와 Paper Factory는 같은 명령을 호출하고 성공(종료 코드 0) 후 UTF-8 `PROJECT/research.json`을 읽습니다. 실패하면 0이 아닌 코드와 표준 오류를 반환합니다. `run`에는 `--demo`와 `--input FILE` 중 하나만 지정합니다. 사용자 파일은 데이터로만 읽으며 외부 계산 코드를 실행하지 않습니다.

- 버전 1은 `schema_version`, `question`, `hypothesis`(생략 시 빈 문자열), `status`, `runs`를 갖습니다. 초기 상태는 `ready`입니다. `completed`는 분석 실행이 끝났다는 뜻이며 자료가 부족할 때도 기록됩니다.
- 성공할 때마다 `runs`에 고유 `id`, `kind`(`demo` 또는 `csv`), `points`, `conditions`, `metrics`, `decision`, `conclusion`, `next_step`을 추가합니다. UTC 시각, Python 버전, 플랫폼, 분석 스크립트 SHA-256과 CSV의 경우 입력 경로·원본 바이트의 SHA-256도 보존합니다. 원본 파일은 직접 보관하세요.
- `verify`는 같은 코드 해시에서 마지막 실행을 다시 계산해 비교합니다. 이전 실행은 `--run-id ID`로 고릅니다. CSV는 저장된 수치로 분석을 검산하고, `--input FILE`도 주면 파일 해시와 수치를 함께 확인합니다. 검산은 기록을 바꾸지 않으며 원래 측정의 타당성은 별도로 판단합니다.

### Docker에서 GUI 없이 실행하기

Linux 컨테이너용 `python:3.15.3-slim` 이미지가 로컬에 있을 때 Think Tank 루트에서 아래 PowerShell 명령을 실행합니다. 소스는 읽기 전용으로 연결하고 결과는 호스트의 `../연구 자료`에 저장합니다. 네트워크와 이미지 다운로드는 끕니다.

```powershell
$data = New-Item -ItemType Directory -Force -Path "../연구 자료"
$research = @("run", "--rm", "--pull=never", "--network", "none",
    "--mount", "type=bind,source=$PWD,target=/tool,readonly",
    "--mount", "type=bind,source=$($data.FullName),target=/data",
    "-w", "/tool", "python:3.15.3-slim", "python", "-B")
docker @research scripts/research.py init "/data/예제" --question "0부터 1까지 exp(-x*x) 적분"
docker @research scripts/autoresearch.py run "/data/예제"
docker @research scripts/autoresearch.py verify "/data/예제"
```

관측 자료용 프로젝트를 따로 만들고 `run`에 `--mode csv --input "/data/계산 값.csv"`를 붙이면 호스트의 `../연구 자료/계산 값.csv`를 분석합니다. 이 로컬 실행에는 GUI, Word, Pandoc, API 키가 필요 없습니다.

## 설치

CLI만 쓰려면 [빠른 시작](#빠른-시작)의 폴더 한 곳에서 실행하면 됩니다. Windows GPU 학습은 로컬 설치가 필요합니다.

**Git 없이 스킬을 설치하려면** [소스 ZIP](https://github.com/andongmin94/think-tank/archive/refs/heads/main.zip)의 `think-tank-main` 폴더 또는 배포 ZIP의 `think-tank` 폴더를 Claude Code는 `~/.claude/skills/think-tank`, Codex는 `~/.codex/skills/think-tank`에 둡니다. `think-tank/SKILL.md`가 바로 보이는지 확인하고 그 폴더에서 [빠른 시작](#빠른-시작)의 명령을 실행하세요. 아래 `git clone`은 Git이 있는 경우에만 필요합니다.

### Claude Code

개인용 스킬 디렉터리에 설치하거나, 아래 Claude.ai용 ZIP의 `think-tank/` 폴더를 `~/.claude/skills/`에 풉니다. 한 프로젝트에서만 쓸 때는 `.claude/skills/`에 넣습니다.

```sh
git clone --branch main https://github.com/andongmin94/think-tank.git "$HOME/.claude/skills/think-tank"
```

Windows PowerShell에서는 `$HOME` 대신 `$env:USERPROFILE`을 사용할 수 있습니다. Claude Code에서 `/think-tank https://github.com/owner/repository`로 호출합니다. 기존 설치본이 있으면 덮어쓰지 말고 변경 상태를 먼저 확인하세요.

### Claude.ai

코드 실행·파일 생성을 활성화한 뒤 **Customize > Skills**의 **Skill 추가(+) > Skill 업로드(Upload a skill)**에서 `think-tank.zip`을 업로드하고 켭니다. [Skill tools CI](https://github.com/andongmin94/think-tank/actions/workflows/skill.yml)의 해당 커밋 실행에서 `think-tank-skill` artifact를 받으면 안에 설치용 ZIP이 있습니다. GitHub의 바깥 artifact ZIP을 한 번 풀고 **안쪽 `think-tank.zip`**을 업로드합니다.

ZIP에는 `think-tank/SKILL.md`, 두 설치 진입점과 공통 스크립트, 의존성 목록, 참고 자료, 에셋과 DDP 예제가 포함됩니다. Git, uv, Python, Codex CLI, Claude Code 실행 파일과 가상환경은 제외합니다. 별도 Claude 전용 프롬프트나 API 키는 필요하지 않습니다. **업로드 형식 지원과 실제 Claude 실행 검증은 별개**이며, Word가 없는 환경에서는 원고 소스·서지·그림·checklist를 전달합니다. IEEE 2개 매체는 Pandoc과 문서 의존성이 있으면 `export --docx-only`로 편집용 DOCX도 만들 수 있습니다. EMSE·JMLR MLOSS는 아래 매체별 안내를 따릅니다. Microsoft Word로 렌더링하지 않았다면 native Word/PDF 검증은 미완료입니다.

### Codex

기존 설치와 호출 방법은 그대로 유지합니다.

```powershell
git clone --branch main https://github.com/andongmin94/think-tank.git "$env:USERPROFILE/.codex/skills/think-tank"
Set-Location "$env:USERPROFILE/.codex/skills/think-tank"
```

Codex에서는 `$think-tank`, Claude Code에서는 `/think-tank`를 사용합니다. Claude.ai에서는 활성화한 뒤 “think-tank 스킬을 사용해”라고 요청하세요. 다음은 Codex 호출 예이며 본문 요청은 공통입니다.

```text
$think-tank https://github.com/owner/repository

저장소와 관련 원문을 읽고, 현재 지원하는 매체 중 정확히 세 후보의 근거 적합성과 article type을 비교해.
추천할 수 있는 곳과 그 조건을 설명하고, 신규 투고 근거가 없으면 비추천으로 남겨. 실제 근거로 뒷받침할 수 있는 영문 초안 한 편을 작성해.
초안 소스, 서지, 짧은 선정·근거·공식 지침 기록과 미확인 항목 checklist를 하나의 묶음으로 제공해.
평가는 단순 투고 적합성보다 원고 그대로 게재를 권고할 수 있는지를 기준으로 해.
프로젝트 코드는 실행하지 말고, 기존 자료와 횟수는 유지해.
```

기존 연구를 이어갈 때는 보존 자료의 위치와 원하는 작업을 함께 알려주면 됩니다. 필요한 명령과 입력 파일은 에이전트가 준비합니다.

## 저장소 URL에서 초안 묶음까지

에이전트가 실제 파일 트리를 확인하고 README·구현·테스트·기존 실험 자료를 읽습니다. `research_workspace.py repository`는 선택한 원본 파일과 저장소 커밋·해시를 새 작업 폴더에 보존합니다. 파일명이나 README의 설명만으로 프로젝트 분야·성능·연구소프트웨어 적격성을 판정하지 않습니다.

먼저 **글의 종류(소프트웨어 소개, 개발 경험, 연구)**를 정하고, 그 종류에 맞춰 **무엇을 무엇과 비교할지 한 쪽으로 설계**합니다. 이어서 별도 에이전트가 문헌을 직접 검색해 그 설계를 반박합니다. 필요한 실험은 허락을 한 번 구한 뒤 진행합니다. 지원하는 열한 매체·트랙 가운데 맞는 곳을 골라 초안 한 편을 쓰고, 독립 심사 한 번과 수정 한 번을 거친 뒤 남은 문장의 사실을 별도 검증자가 확인합니다. 보완하면 투고할 수 있는 경우에는 조건을 적고, 신규 투고를 뒷받침할 근거가 없으면 비추천 결정을 유지합니다. 정적 소스 관찰, 실제 측정, 추론과 미확인 근거를 구분하며 저널의 현재 공식 지침과 article type을 확인합니다. 기존 서지 가져오기·근거 ledger·preflight·export·bundle 경로를 이어 사용합니다. [URL에서 초안까지 실행 절차](references/repository-to-draft.md)에 명령과 최소 결과물을 정리했습니다.

저자 정보나 근거가 부족하면 이를 보완 과제로 남긴 소스 초안을 전달합니다. Word/PDF 또는 JOSS Inara 렌더링을 수행하지 못했으면 미검증으로 기록하며, 형식 검사를 통과시키기 위해 이름·결과·승인을 만들지 않습니다. 사용자 저장소 수정·코드 실행은 별도 허용 범위를 따르고, 한 사례의 초안 묶음을 전달하면 이번 작업을 마칩니다.

## 주요 기능

| 기능 | 제공 내용 |
| --- | --- |
| 연구 설계·계산 | 경쟁 가설과 종료 조건, 적응형 수치 적분, 혼합각 실험, CSV 유보 검증, 단계별 재개와 최종 보고서 검산 |
| 논문 연구·집필 | 저장소 분석, 연구 질문 선정, 1차 문헌 비교, 근거에 맞는 기여와 한계 정리 |
| 원고 출력 | IEEE 공식 템플릿 Word/PDF와 형식·페이지 검사, JOSS 공식 형식의 Markdown·BibTeX·그림 소스 묶음 |
| 문헌·근거 관리 | BibTeX/RIS/CSL-JSON 메타데이터 가져오기, 읽은 범위를 명시한 문헌 카드, 주장별 소스 위치·인용·해시 연결, 변경된 근거의 영향 표시 |
| 연구 이어가기 | 자료와 결정의 포터블 저장, 현재·과거 버전 현황표, 필요한 주장만 재검토, 새 PC 환경 진단 |
| 저자 정보 준비 | 공개 ORCID 조회, 재사용 가능한 공저자 프로필, 저자별 누락 정보, 익명 사본·메타데이터 점검 |
| 검토·투고 준비 | 편집 검사와 답변서, 커버레터를 포함한 파일별 확인 기록, 기존 평가·형식·페이지·저자 기록의 최종 준비 상태 연결 |

## 지원 매체와 출력 범위

컴퓨터교육 원고는 `python scripts/think_tank.py new paper.md --venue kace`로 시작합니다. 같은 명령에서 `new`를 `check`, `export` 순서로 바꾸세요. IEEE TLT를 고르면 세 명령 모두 `--venue ieee-tlt`를 사용합니다. `kace-form review.hwp`는 JAMS 심사용 한글 양식을 내려받아 해시를 검증합니다. 영문 Word와 IEEEtran 출력은 학회 최종 인증본이 아닌 검토용입니다.

기존 `submission_support.py bundle`로 만든 묶음을 `python scripts/think_tank.py portal BUNDLE`로 점검합니다. 영문 Markdown 원고와 변환 기록, 해당 학술지 파일이 필요합니다. `--open`은 검증 후 공식 사이트를 열고 제목·초록·키워드와 파일 경로를 반환합니다. 로그인·업로드·동의·제출은 저자가 합니다. 실제 접수 후 `--receipt "원고번호"`로 묶음 옆에 파일 해시와 저자 입력 기록을 한 번 저장할 수 있습니다. 포털 검증이나 중복 투고 방지 서비스는 제공하지 않습니다.

| 매체 / `bundle-plan.json`의 `venue_id` | 근거에 맞는 선택 기준 | 연결된 출력 |
| --- | --- | --- |
| [컴퓨터교육학회논문지](references/kace.md) / `kace` | 컴퓨터교육 연구, 저자 지정 시에만 사용. 회비·게재료 확인 | 심사용 익명 영문 DOCX와 PDF, 국문 공식 HWP 내려받기 |
| [IEEE Transactions on Learning Technologies](references/ieee-tlt.md) / `ieee-tlt` | 학습기술의 설계 기여와 학습 지원 근거 | IEEEtran 저널 LaTeX와 심사용 PDF |
| [IEEE Software](references/ieee-software.md) / `ieee-software` | 실무자의 엔지니어링 판단·대안·교훈 | 보관된 공식 DOCX → Word PDF |
| [IEEE Security & Privacy](references/ieee-security-privacy.md) / `ieee-security-privacy` | 실질적인 보안·프라이버시 기여 | 보관된 공식 DOCX → Word PDF |
| [JOSS](references/joss.md) / `joss` | 실제 연구 활용과 공개 개발 이력이 있는 연구 소프트웨어 | `paper.md` + `paper.bib` + 로컬 그림 |
| [EMSE](references/emse.md) / `emse` | 사례·자료·분석이 갖춰진 소프트웨어공학 실증 원저 또는 재현 연구 | 전용 Word 양식 없음. 에이전트가 준비한 편집용 DOCX를 묶음에 포함 |
| [JMLR MLOSS](references/jmlr-mloss.md) / `jmlr-mloss` | 실제 사용자 기반이 있는 비자명한 공개 ML 구현 | 공식 LaTeX 스타일로 빌드한 심사용 PDF와 별도 커버레터 준비 |
| [Software: Practice and Experience](references/spe.md) / `spe` | 실제 소프트웨어를 만들고 운영하며 얻은 경험 | 편집용 DOCX(또는 LaTeX PDF), 주제·범위 양식 |
| [SCP Original Software Publication](references/scico-osp.md) / `scico-osp` | 소프트웨어 자체를 논문으로 (오픈 라이선스 도구 + 6쪽 내외 설명) | 공식 OSP Word/LaTeX 템플릿 |
| [Journal of Systems and Software](references/jsys.md) / `jsys` | 근거 있는 SE 연구, In Practice(산업 사례), 새 아이디어 | 편집용 DOCX 또는 LaTeX, highlights |
| [Information and Software Technology](references/ist.md) / `ist` | 개발 실무를 개선하는 연구·경험, 체계적 문헌 연구 | 편집용 DOCX, 구조화 초록 |
| [Automated Software Engineering](references/ase.md) / `ase` | 자동화된 SE 기법·도구와 평가 | Springer Nature LaTeX로 만든 심사용 PDF |
| [Journal of Statistical Software](references/jstatsoft.md) / `jstatsoft` | GPL 호환 통계 소프트웨어 + 재현 스크립트 | JSS 스타일 LaTeX PDF |

EMSE와 MLOSS의 저널별 지침에 따라 원고를 준비하고 `submission_support.py bundle`로 실제 파일을 보존합니다. 변환·검수 직후 `record-conversion`으로 입력과 출력 해시를 기록하면, 묶음을 만들 때 원고·서지·그림이나 DOCX/PDF가 달라진 경우 재생성이 필요하다고 표시합니다. 이는 기록 이후 버전 일치 검사이며 변환 성공이나 내용·레이아웃의 증명은 아닙니다. [입력과 기록 선택 방법](references/tools.md#host-prepared-cs-manuscripts)을 따르세요. 두 곳에는 `export_manuscript.py`의 기존 IEEE/JOSS 변환기를 적용하지 않습니다.

IEEE 2개 매체의 `export`는 정본 Markdown과 Markdown 그림 문법으로 참조한 로컬 파일을 같은 상대경로·원본 바이트로 보존하고 manifest에 해시를 기록합니다. `--resource-dir`은 그림을 읽을 원본 디렉터리를 지정합니다. 출력 폴더를 옮겨 같은 변환기와 필요한 공식 템플릿으로 다시 출력할 수 있으며, Word·글꼴 등 렌더링 환경은 별도로 준비해야 합니다. 지원하는 그림 경로와 제한은 [출력 도구 안내](references/tools.md#manuscript-preflight-and-official-export)를 따릅니다.

JOSS는 2026-11-02에 공식 지침을 확인했습니다. 도구는 확인된 SHA-256과 일치하는 템플릿 파일만 사용합니다. JOSS는 YAML·인용·서지·그림 경로를 검사해 실제 제출 소스를 보존하며, Inara PDF 렌더링은 수행하지 않습니다.

## 결과물과 작업 원칙

- **원고와 근거:** 영문 원고, 소스·문헌의 출처와 해시, 주장과 근거의 연결, 필요한 보충자료를 남깁니다.
- **품질 평가:** 고정 점수 목표 없이 프로젝트와 1차 근거가 뒷받침하는 최선의 원고를 작성하고, **원고 그대로 게재를 권고할 수 있는지** 평가합니다. 내부 게재 권고(`accept`·`minor_revision`·`major_revision`·`reject`)와 기존 투고 적합성 판단을 구분합니다. 엄격한 목표 달성은 내부 `accept` 판단일 때만 기록하며, `minor_revision`은 준비에 가까워도 목표 미달성으로 남기고 필요한 수정을 명시합니다. 큰 수정이 필요한지는 별도 진단으로 보존합니다. 이는 실제 저널의 원패스 통과 보장이나 채택 확률 예측이 아닙니다. 독립 전체 평가는 요청당 최대 한 번이며, 불리한 결과를 바꾸기 위한 자동 반복은 하지 않습니다. 과거의 ‘투고 고려 가능’ 평가를 새 기준 통과로 바꿔 기록하지 않습니다. JOSS에서는 자동 검토를 저자 측 진단으로 제한하고 공식 심사 판정은 사람이 수행합니다. 번역을 제외한 저자–편집자·심사위원 대화의 AI 작성 제한도 따릅니다.
- **기존 연구 보존:** 원자료·원고·평가·실패·횟수를 유지하고 새 작업은 별도 폴더에 저장합니다. 프로젝트 코드 실행은 사용자 요청 범위에 따릅니다.
- **투고 준비:** 내용 평가, 형식 검사, 페이지 확인과 실제 저자 승인을 구분합니다. ORCID에 없는 사실이나 승인 여부는 실제 확인이 필요하며, 업로드·투고는 별도 요청으로 진행합니다.

## 실행 환경

| 작업 | 필요한 환경 |
| --- | --- |
| 로컬 수치 연구 CLI | Python 3.15.3 우선(3.11 이상 호환)과 Think Tank의 `scripts/` 폴더. 표준 라이브러리만 사용 |
| 선택형 AI 자율 연구 | 위 환경과 ChatGPT 계정으로 로그인한 Codex CLI 또는 claude.ai 구독으로 로그인한 Claude Code, 사용자 전송 승인. 검산은 오프라인 |
| 문헌 검색부터 초안 작성까지 | Python 3.15.3 우선(3.11 이상 호환), 로그인한 Codex CLI 또는 Claude Code, 공개 검색·본문 조사 승인과 선택형 데이터 승인. 검산에는 AI·문헌 요청이 없습니다. |
| DDP 분산 학습 | 프로젝트 전용 PyTorch 환경과 Gloo 또는 NCCL. LLM은 `requirements-llm.txt`와 로컬 모델, 다중 서버는 격리된 사설망 필요 |
| 직접 작성하거나 생성한 Python 실험 | Windows x64, `uv`, 프로젝트 전용 Python과 패키지. CUDA 학습은 호환되는 NVIDIA GPU와 드라이버 필요 |
| 대화형 연구·집필 | Claude 또는 Codex와 해당 연구에 필요한 자료에 대한 접근 |
| 저장소 URL 자료 보존 | 공용 또는 전용 Git, 대상 GitHub 저장소 읽기 권한. 저장소 코드 실행 없음 |
| 파일 도구 | 프로젝트 Python 3.15.3 가상환경 우선(3.11 이상 호환). 문서 처리 의존성은 [requirements.txt](requirements.txt) 참조 |
| IEEE 2개 매체 DOCX (`export --docx-only`) | Pandoc, 문서 처리 의존성, 해당 공식 템플릿. Word 불필요; native Word/PDF 검증은 미완료 |
| 공식 Word/PDF 출력 | 설치된 Microsoft Word가 있는 Windows(PowerShell) 또는 macOS(osascript), Pandoc, 문서 처리 의존성. macOS 경로는 Mac+Word 실기 검증 전까지 미검증 |
| JOSS 소스 검사·출력 | Python, Pandoc, 기존 서지 파서. Word 불필요; 공식 PDF는 별도 Inara 환경에서 검증 |
| EMSE·SPE·SCP·JSS·IST / MLOSS·ASE·JStatSoft | 앞의 다섯 곳은 편집용 DOCX, 뒤의 세 곳은 공식 스타일로 컴파일한 PDF를 준비해 `bundle`에 포함 |

[빠른 시작](#빠른-시작)의 기본 명령으로 문서 패키지를 준비합니다. 이미 Python 3.11 이상이 있으면 표준 라이브러리만 쓰는 수치 연구는 별도 설치 없이 실행할 수 있습니다. Claude.ai의 네트워크·설치 권한은 계정 설정에 따라 다릅니다. [호스트별 설치·실행 범위](references/runtime.md)를 확인하세요.

Windows PowerShell 5.1에서 `PATH`를 비우고 한글·공백 경로에 Git 2.56.1.windows.2, uv 0.14.0, Python 3.15.3과 기본 패키지 7개를 설치했습니다. 전용 Git으로 공개 Think Tank의 기본 브랜치와 [고정 커밋](https://github.com/andongmin94/think-tank/commit/8b72816d5c496ed5cc93218742ccc0fb7c1db7cc)에서 HTTPS로 가져온 `requirements.txt`의 SHA-256이 일치했고, 해당 커밋까지 이력 237건도 수집했습니다. 오프라인으로 재실행해 Git·uv·가상환경의 해시가 유지되는지 확인했습니다. 기존에 다른 Python용 `.venv`가 있는 경우에는 원래 파일을 보존하고 `.venv-3.15`를 선택하는 것도 확인했습니다.

Paper Factory의 Rust 통합 테스트에서도 Windows x64의 한글·공백 경로에 새로 받은 Think Tank를 사용했습니다. Python, py, pip가 없는 `PATH`에서 WinGet의 uv 0.14.0으로 CPython 3.15.3을 설치한 뒤 `scripts/bootstrap.py --device cpu --llm`으로 새 `.venv`에 PyTorch 2.16.0+cpu, Transformers 5.27.1, PEFT 0.22.0을 준비했습니다. `uv pip check`가 59개 패키지를 확인했고 `doctor`에서 Pandoc 3.9를 확인했습니다. UI 조작과 외부 AI 호출은 없었습니다.

`pypandoc_binary`가 Pandoc을 제공하며, 기존 실행 파일을 직접 지정할 수도 있습니다. Microsoft Word와 출판사의 전용 글꼴은 별도로 준비해야 합니다. 환경 진단은 설치 상태를 확인하며, 실제 출력과 글꼴 대체 여부는 최종 페이지에서 검수합니다. DOCX 생성·구조 검사만 실행했으면 Word/PDF 렌더링과 시각 검수는 미검증으로 남깁니다.

## 이름과 제품 구분

**Think Tank**는 이 저장소의 연구·집필 스킬입니다. 호출명은 `$think-tank`, 설치 폴더는 `think-tank`입니다. 연구 질문과 실험 설계는 분야에 관계없이 시작할 수 있고, 매체별 원고 지원은 위 소프트웨어·컴퓨터교육 분야 13개 매체에 적용됩니다.

**[Paper Factory](https://github.com/andongmin94/paper-factory)**는 별도 저장소의 데스크톱 앱입니다. 수동 분석은 Think Tank의 `scripts/research.py`, 수치 연구는 `scripts/autoresearch.py`, 문헌 조사와 Python·GPU 연구는 `scripts/scholar.py`가 맡습니다.

기존 스킬 저장소는 [`andongmin94/think-tank`](https://github.com/andongmin94/think-tank)로 개명했으며, 구현과 Git 이력을 유지합니다. 과거 `docs/*verification*` 기록과 기존 연구 산출물은 당시의 기록으로 보존합니다. 이전 호출명을 위한 별칭이나 자동 마이그레이션은 제공하지 않습니다.

## 개발과 상세 문서

```powershell
$env:UV_PYTHON_DOWNLOADS = "manual"
$env:UV_PYTHON_INSTALL_DIR = Join-Path (Get-Location).Path ".uv-python"
$py = (& .\scripts\bootstrap.ps1 | ConvertFrom-Json).python
$uv = (Get-Command uv.exe -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1).Source
if (-not $uv) { $uv = ".\.uv-bin\uv.exe" }
& $uv pip install --python $py --link-mode copy "pytest>=8,<10"
& $py -m pytest -q
```

Windows와 macOS의 CI는 Git·uv·Python을 검색 경로에서 제외하고 설치한 뒤 공개 저장소의 자료 수집을 검사하고, 오프라인에서 같은 명령으로 가상환경을 재사용하는지 확인합니다. Python 3.15.3과 3.11에서 Pandoc 식별과 문서 변환을 검사합니다. Linux는 `sh scripts/bootstrap.sh --device cpu --llm`으로 환경을 준비한 뒤 DDP 재참여, 사용자 모델과 LLM 학습을 검사합니다. Microsoft Word 렌더링은 CI 서버에 Word가 없어 자동 검사 대상이 아닙니다. 현재 변경 사항과 테스트 결과는 [커밋 이력](https://github.com/andongmin94/think-tank/commits/main/)과 [GitHub Actions](https://github.com/andongmin94/think-tank/actions/workflows/skill.yml)에서 확인할 수 있습니다. 누락·손상된 그림의 정상 출력 처리, 확인 도중 바뀐 근거, 과거 출력 파일의 평가 재사용과 저자 검사 누락을 방지합니다. Garak·REA의 기존 질문·기여 선택 기록과 프론트론의 공식 원고·평가·횟수는 유지합니다.

- [빠른 시작: 원고 하나 검사·출력하기](references/quickstart.md) — [IEEE Software 원고 뼈대](assets/examples/ieee-software-skeleton.md)에서 시작
- [스킬 지침](SKILL.md)
- [Claude 설치와 실행 환경](references/runtime.md)
- [연구·평가 기준](references/research-and-review.md)
- [연구 질문과 실험 설계](references/study-design.md)
- [저장소 URL에서 초안 묶음까지](references/repository-to-draft.md)
- [공식 출력·ORCID 도구](references/tools.md)
- [연구자 편의기능과 입력 형식](references/researcher-convenience.md)
- [이전 구현·검증 기록](docs/skill-refinements-verification-20261030.md)

연구 자료·저자 프로필·출력 파일은 스킬 설치 폴더 밖에 보관합니다. 로컬 연구 자료와 생성 결과는 Git에 포함하지 않습니다.

## 라이선스

**허락받은 사람만 사용할 수 있습니다.** 사용, 수정, 배포하려면 저작권자의 사전 서면 허락이 필요합니다. 저장소 공개는 사용 허락이 아닙니다. 커밋 `5d7540e`까지는 MIT License로 공개했으며 그때 부여된 권리는 유지됩니다. 외부 자료의 조건을 포함한 전문은 [LICENSE](LICENSE)에 있습니다.
