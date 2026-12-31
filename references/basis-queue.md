# 여러 입력의 추가 검산

같은 체수의 조건을 한 번에 검산할 때 사용한다. 계산 중 외부 요청이 없으며, 실행과 재현에는 Python 표준 라이브러리만 쓴다. 모형 학습에는 scikit-learn이 필요하다.

## 실행

```sh
python dev/basis_queue_example.py demo --bodies 2
python scripts/basis_queue.py run demo --bodies 2 --budget-seconds 5
python scripts/basis_queue.py verify demo --bodies 2
```

첫 명령은 빈 경로에서 확인용 숫자 트리와 조건 두 개를 만든다. 연구용 모형은 별도로 학습해야 한다. 실제로는 아래 두 항목이 있는 폴더를 지정한다.

- `model.json`은 아래에서 만든 검산 모형이다. 모형과 입력은 원래 폴더에 유지한다.
- `inputs/*.json`은 파일마다 `convergence.json`이나 `three-body-convergence.json` 또는 그 안의 `input` 객체다. 같은 체수와 같은 의미의 단위를 사용한다. 파일 이름순으로 처리하며 원고 표에는 번호만 표시한다. 수치와 허용치의 단위는 자동 변환하지 않는다. 3체의 `spatially_symmetric`은 사용자가 해당 문제의 공간 대칭을 확인했을 때만 참으로 지정한다.

`run`은 새 `basis-queue.json`에 측정 결과를 기록한다. 기존 결과가 있으면 실행을 거부한다. `verify`는 당시의 시간 기록을 사용해 선택·계산·중단·판정을 재현한 뒤 JSON 응답의 `markdown`에 원고용 표를 넣는다. 입력·모형·코드가 바뀌거나 결과가 일치하지 않으면 중단한다. 계산 재현은 채택한 값의 정확도를 보증하지 않는다. 별도의 기준해로 정답·오판·보류를 구분한다.

## 배분과 비용

1. 전체 입력에 기존 폭 선택 모형을 적용한다. 각 입력의 첫 검산은 항상 진행한다.
2. 보류한 물리량이 있으면 나머지 폭에 대해 새로 맞힐 물리량 수와 예상 검산 시간을 추정한다. 같은 폭은 다시 시도하지 않는다. 후보마다 물리량별 회수 가능성을 더하고 한 번의 검산 시간으로 나눈다. 가장 높은 비율이 `min_rate`를 넘을 때만 순서에 포함한다.
3. 기본 `--order rate`는 초당 예상 추가 정답 수, `--order change`는 허용치 대비 관측 변화가 큰 순서다. `--order input`은 파일 이름순이다. 같은 후보와 기준을 쓴다.
4. `--budget-seconds`는 묶음 전체의 추가 검산 시간이다. 0이면 첫 계산만 수행한다. 잔여 시간이 양수면 다음 후보를 시작한다. 실행 중인 수치 계산은 끝까지 수행하고 실제 비용을 모두 기록한다. 마지막 작업이 예산을 넘으면 새 채택은 없다. 이 값은 프로세스 실행시간의 상한이 아니다.
5. 3체 재시도는 처음 난수 시드에 2를 더해 기존 주 계산과 독립 검산에 쓴 두 시드를 피한다. 검산기는 원래의 허용치와 기저 상한을 유지한다. 한 계산이 기존 수렴 항목 전부와 새 항목을 함께 만족해야 결과를 바꾼다. 충돌 항목은 시간 초과 여부와 관계없이 보류한다.

`elapsed_ns`는 첫 검산·추론·정렬·실행한 추가 검산의 합이다. 모델 학습, 파일 읽기·저장, 프로그램 시작, 별도 재현과 원고 검토 시간은 포함하지 않는다.

Paper Factory의 **회귀순**·**변화량순**·**입력순**은 각각 `rate`·`change`·`input`이다. 새 계산에만 순서를 지정한다. 기존 기록을 열면 저장 당시의 모드와 시계를 사용한다. 서로 비교할 때는 같은 조건과 모형을 각기 비어 있는 결과 경로에서 실행하고 동일한 추가 예산을 준다.

시간 목표가 있으면 별도 개발 묶음에서 첫 검산 비용을 먼저 측정한다. 목표 총시간에서 이 비용과 마지막 검산이 넘길 수 있는 시간을 뺀 만큼만 추가 계산에 배정한다. 한 건을 마치기에도 빠듯하면 0초가 적합하다. 0초에서도 후보 예측과 정렬은 수행한다. 시간과 수렴 건수, 독립 채점한 정답 수는 각각 보고한다.

## 모형 학습

```sh
python scripts/basis_queue.py fit retries.jsonl --initial widths.json --bodies 3 --method learned --leaf 5 --min-rate 0.1 --output model.json
```

`--initial`은 [첫 폭 선택 모형](../README.md#실측-계산-시간으로-학습한-폭-선택)이다. `--method fixed`는 개발 시 선택한 단일 폭 전략, `--method learned`는 입력별 예측을 적용한다. `--leaf`와 `--min-rate`는 별도 개발 입력에서 정한다. 시험 문제로 조정하지 않는다.

학습 자료 한 줄은 처음에 보류한 항목이 있는 한 문제를 나타낸다. `case`는 비교 기록의 계산 조건, `pilot`은 첫 두 예비 계산의 물리량 값, `first`는 해당 방식의 첫 실행 결과다. `first`에는 `decision`, `choices`, `quantities`가 필요하다. `arms`에는 다른 폭을 모두 한 번씩 같은 방식으로 재검산하고 독립 채점한 결과를 후보 이름별로 넣는다.

- `ns`는 추가 검산 한 번에 쓴 양의 나노초다.
- `resolved`에는 첫 보류 항목 중 새로 채택되어 기준해 대조를 통과한 물리량 이름만 넣는다.
- `bad`는 채택한 오판 수다. 기준값 오차 때문에 확정할 수 없는 채택도 여기에 합산한다. 오판이 있는 시도에는 새 정답 보상을 주지 않는다.

## Linux 컨테이너

저장소 루트에서 아래 명령을 실행한다. 빌드에는 공식 Python 3.15.3 이미지가 필요하다. 컨테이너에는 계산 코드와 3체 가속 모듈만 넣고 실험 입력과 모형은 실행 때 연결한다.

```sh
docker build -f dev/queue.Dockerfile -t think-tank-queue:local .
python dev/basis_queue_example.py batch --bodies 3
docker run --rm --network none --read-only --user "$(id -u):$(id -g)" -v "$PWD/batch:/work" think-tank-queue:local --fast run /work --bodies 3 --budget-seconds 5
docker run --rm --network none --read-only --user "$(id -u):$(id -g)" -v "$PWD/batch:/work:ro" think-tank-queue:local --fast verify /work --bodies 3
```

2체는 `--fast`를 빼고 `--bodies 2`를 사용한다. Windows에서 생성한 가속 결과는 해당 Windows 계산 환경에서 재현한다. Linux에서 검증할 때는 같은 조건과 모형을 결과가 없는 폴더에 두고 컨테이너 안에서 실행과 재현을 모두 진행한다.
