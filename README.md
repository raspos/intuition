# INTUITION LAB 7.0 — 2026 KBO 한국시리즈 볼배합 연구 플랫폼 (`databrew`)

> **데이터 야구(DATA)와 직관 야구(INTUITION)는 2026 한국시리즈에서 어떤 차이를 보였는가?**

- **라이브 연구 플랫폼**: https://raspos.github.io/intuition/
- **버전**: `intuition-lab-v7.0.0` (기준 평가 모델: `v3.0.0-720G-8LVL-ADAPT`)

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
