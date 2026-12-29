# INTUITION LAB 4.0 — 2026 KBO 한국시리즈 볼배합 연구 플랫폼 (`databrew`)

> **데이터 야구(DATA)와 직관 야구(INTUITION)는 2026 한국시리즈에서 어떤 차이를 보였는가?**

- **라이브 연구 플랫폼**: https://raspos.github.io/intuition/
- **버전**: `intuition-lab-v4.0.0` (기준 평가 모델: `v3.0.0-720G-8LVL-ADAPT`)

## 데이터 규모 (엄격한 시간순 누출 차단)
- **2026 KBO 정규시즌 전체**: **720경기 · 221,538구** (10개 구단, `2026-03-28 ~ 2026-10-12`, 구종/구속/포수 100.0%, PTS 99.961%)
- **2026 KBO 한국시리즈 (삼성 vs KT)**: **5경기 · 1,592구 · 413 PA** (`2026-11-03 ~ 2026-11-08`, DATA 390구 / INTUITION 1,202구)

## 핵심 연구 산출물
- [`docs/RESEARCH_SUMMARY.md`](docs/RESEARCH_SUMMARY.md) — 미팅용 10단계 연구 요약 보고서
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
