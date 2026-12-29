# INTUITION LAB 7.2 — 2026 KBO 한국시리즈 볼배합 연구 플랫폼 (`databrew`)

**무엇을 던져야 하는가. 무엇을 던질 것인가. 실제로 무엇을 던졌는가.**

[SUMMARY](https://raspos.github.io/intuition/) · [GAME LAB](https://raspos.github.io/intuition/?tab=game) · [PLAYER LAB](https://raspos.github.io/intuition/?tab=player) · [METHOD](https://raspos.github.io/intuition/?tab=method)

## 7.2 · 같은 투구를 세 번 비교한다

M5가 추천한 공, X2가 예상한 공, 두 모델 중 하나 이상과 일치한 공을 각각 나머지 공과 비교한다. 2026 정규시즌 720경기 221,538구에서 시간순으로 생성한 예측을 그대로 사용했다. 6~10월 유효 표본은 455경기 138,780구다. 한국시리즈 5경기는 학습과 모델 선정에 쓰지 않았다.

| 실험 | 정규 일치 | KS 출전 투수의 정규 일치 | KS 일치 | KS 불일치 | KS 실제 RV / 100구 · 일치 → 불일치 |
| --- | ---: | ---: | ---: | ---: | ---: |
| OPTIMIZATION | 50,930 | 7,313 | 539 | 1,053 | −1.038 → +0.625 |
| PATTERN | 65,641 | 9,552 | 756 | 836 | +0.651 → −0.470 |
| DATA vs INTUITION | 83,725 | 12,599 | 993 | 599 | +0.050 → +0.082 |

한국시리즈에서 두 모델이 모두 맞힌 302구는 각각의 일치군에 포함된다. 통합 실험에서만 한 번 센다. 실제 RV는 공격팀 기준이며 낮을수록 투수에게 유리하다. 세 실험 모두 KS에서 차이의 경기 군집 95% 구간이 0을 포함했다. INTUITION은 선수의 심리적 직관이나 판단 오류를 측정한 값이 아니다.

[7.2 연구 보고서](docs/V72_RESEARCH_SUMMARY.md) · [통계 검정](docs/V72_STATISTICAL_TESTS.csv) · [KS 투구별 원장](docs/V72_KS_PITCHES.csv) · [추천 쏠림](docs/concentration/README.md) · [재현과 인수인계](docs/HANDOVER.md#handover-v72)

## 이전 연구 · 7.1 중첩 성과와 7.0 구성비

[7.1 중간 연구](docs/overlap/README.md)에서 공통 투구를 두 모델 성과에 모두 반영했다. 아래 표는 공통 일치를 최적화에 먼저 배정했던 7.0 기록이다.

2026년 정규시즌 720경기 221,538구를 시간순으로 사용했다. 6~10월 평가 139,735구 중 사전 후보 외 954구와 구종 미기록 1구는 분류하지 않았다. KS는 학습과 선정에서 제외한 연구 평가셋이다.

| 표본 | OPTIMIZATION · 추천 일치 | PATTERN · 예측만 일치 | INTUITION · 둘 다 불일치 |
| --- | ---: | ---: | ---: |
| 정규 455경기 138,780구 | 50,930 (36.70%) | 32,795 (23.63%) | 55,055 (39.67%) |
| KS 투수의 정규 21,550구 | 7,313 (33.94%) | 5,286 (24.53%) | 8,951 (41.54%) |
| KS 5경기 1,592구 | 539 (33.86%) | 454 (28.52%) | 599 (37.63%) |

모델 추천은 v6 M5의 실행 가능성·불확실성 조정 순위, 패턴 예측은 X2의 구종 선택 확률 1위를 쓴다. 둘 다 맞힌 KS 302구는 추천 일치에 한 번만 포함했다. INTUITION은 연구상 분류이며 선수의 심리나 실제 의도를 확인할 수 없다. KS의 조건 보정 후 성과 차이는 다섯 경기만으로 방향을 정하기 어렵다.

[연구 결과와 한계](docs/triad/RESULTS.md) · [선택 확률 검증](docs/triad/PATTERN_METHOD.md) · [KS 투구별 분류](docs/triad/KS_CLASSIFICATION.csv) · [재현 및 인수인계](docs/HANDOVER.md#handover-triad)

## 이전 연구와 원자료 범위

아래의 이전 버전은 당시 정의와 결과를 보존한다. METHOD에서 날짜별 게시판과 원래 분석 화면을 열 수 있다.

## 데이터 규모 (엄격한 시간순 누출 차단)
- **2026 KBO 정규시즌 전체**: **720경기 · 221,538구** (10개 구단, `2026-03-28 ~ 2026-10-12`, 구종 미기록 1구, PTS 99.961%)
- **2026 KBO 한국시리즈 (삼성 vs KT)**: **5경기 · 1,592구 · 413 PA** (`2026-11-03 ~ 2026-11-08`, v3 DATA 390구 / INTUITION 1,202구)

## v7.0 볼배합 전략 연구

[STRATEGY LAB](https://raspos.github.io/intuition/?dataset=KS2026&tab=strategy)에서 구종별 조합 가치, 2구 트리, 반복 노출과 타자 반응, 혼합 전략, 모델 검증, 정보 대결, 인터뷰 후보를 비교한다. 25명의 정규시즌·한국시리즈 지표를 구분한다.

정규시즌 실제 투구의 RV 예측에서 M6가 M4를 개선하지 못했다. M7은 관측 지지가 부족했고 M8은 후속 한 공을 추가한 이득을 확인하지 못했다. M6~M8은 연구용이며 기존 추천 화면을 유지한다.

[연구 요약](docs/V7_RESEARCH_SUMMARY.md) · [모형과 정규시즌 검증](docs/V7_MODEL_VALIDATION.md) · [KS 사례집](docs/V7_CASEBOOK.md) · [희소 구종 억제 요인](docs/v6_policy/README.md) · [인수인계](docs/HANDOVER.md)

## v6.0 경기 제약과 추천 검증

첫 화면 **DECISION**에서 KS 1,592구의 기존 추천과 M5 추천·대안·위험·실제 결과를 비교한다. M1~M5 검증과 분류 변화는 별도 탭이며, 기존 화면은 과거 연구 정의를 그대로 유지한다.

[미팅 보고서](docs/V6_REPORT.md) · [모형과 재현 절차](docs/V6_METHOD.md) · [검증 지표](docs/V6_METRICS.csv) · [동일 표본 민감도](docs/V6_SENSITIVITY.csv)

마지막 메뉴 [SUMMARY](https://raspos.github.io/intuition/?tab=summary)에는 날짜별 공개 요약과 개인 기록을 모았다. 개인 기록은 브라우저에만 저장하며 JSON 백업과 가져오기를 지원한다.

## v5.0 연구 결과

- [정규시즌과 KS 비교](https://raspos.github.io/intuition/?tab=experiment) · [타자 정보 대결](https://raspos.github.io/intuition/?tab=duel)
- Model C의 1 SE 불일치율은 6~10월 정규 리그 59.71%(131,406구), KS 투수 25명의 정규시즌 63.24%(20,596구), KS 60.55%(1,592구)다. 1순위 여부만 나눈 DATA/INTUITION과 구분한다.
- [시간순 평가 설계](docs/WALK_FORWARD_METHOD.md) · [투수별 표](docs/WALK_FORWARD_PITCHERS.csv) · [정보 대결 가설 검정](docs/INFORMATION_DUEL_REPORT.md) · [QA 결과](data/validation/lab_qa_report.json)

## 핵심 연구 산출물
- [`docs/RESEARCH_SUMMARY.md`](docs/RESEARCH_SUMMARY.md) — 정규시즌·한국시리즈 미팅용 Q1~Q7 보고서
- [`docs/CASEBOOK.md`](docs/CASEBOOK.md) — 4유형 × 3건 한국시리즈 대표 사례 12선 및 인터뷰 질문
- [`docs/MODEL_VALIDATION_REPORT.md`](docs/MODEL_VALIDATION_REPORT.md) — 272G vs 720G, P1~P4 포수 모델, 부트스트랩 안정성 검증
- [`docs/METRICS_AND_MODELS.md`](docs/METRICS_AND_MODELS.md) — 연구 방법론 및 주요 지표 정의서
- [`docs/DATA_QUALITY_REPORT.md`](docs/DATA_QUALITY_REPORT.md) — KS 5G 및 정규시즌 720G 최종 데이터 검증 보고서
- [`docs/DATA_VS_INTUITION_RESULTS.csv`](docs/DATA_VS_INTUITION_RESULTS.csv) — DATA vs INTUITION 전수 비교 결과표
- [`docs/CATCHER_FINGERPRINT.csv`](docs/CATCHER_FINGERPRINT.csv) — 한국시리즈 포수 4명 볼배합 지문표

## 로컬 실행 (전체 223,130구 동적 조회)
```bash
python backend/app.py
# http://127.0.0.1:8070
```


## v5.0 재현

정규시즌 원천 자료와 가공 Parquet는 공개 저장소에서 제외한다. 로컬의 기존 v4 결과를 보존하고 실행 전 data/processed 전체를 저장소 밖으로 백업한 뒤 해시를 대조한다. 아래 절차는 기존 v4 결과가 있는 환경을 기준으로 한다.

```powershell
python scripts/walk_forward.py --fit --compare --audit
python scripts/intuition_v5_batter_duel.py
python scripts/export_static_bundle.py
Push-Location web
npm run build
Pop-Location
python scripts/qa_verify.py
```

[기존 v4 이분류 보고서](docs/RESEARCH_SUMMARY_V4.md)와 복구 태그 `v4.0-stable`, `v4.0-pages`를 유지한다. v3·v4를 다시 실행하면 산출물이 교체되므로 이후 v5 단계도 다시 실행해야 한다.
