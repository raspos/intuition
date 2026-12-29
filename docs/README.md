# INTUITION LAB 4.0 — 문서 및 데이터 파이프라인 안내

- **플랫폼 버전**: `intuition-lab-v4.0.0` (기준 평가 모델: `v3.0.0-720G-8LVL-ADAPT`)
- **라이브 플랫폼**: https://raspos.github.io/intuition/

## 1. 데이터 범위 (시간순 누출 엄격 차단)
- **2026 KBO 정규시즌 전체 (`720경기 · 221,538구`)**: 10개 구단 전 경기 (`2026-03-28 ~ 2026-10-12`, 구종/구속/포수 100.0%, PTS 99.961%)
- **기존 비교 기준 (`272경기 · 84,439구`)**: 삼성·KT 관련 경기 (v1/v2 벤치마크 대조용 보존)
- **2026 KBO 한국시리즈 (`5경기 · 1,592구 · 413 PA`)**: 삼성 vs KT (`2026-11-03 ~ 2026-11-08`, 투구 발생 411 PA + 자동 고의4구 2 PA)

## 2. 문서 목록
- [`RESEARCH_SUMMARY.md`](RESEARCH_SUMMARY.md) — 미팅용 10단계 연구 요약 보고서 (Q1~Q6 실증 결과, 유의·미지지 결과 병기)
- [`CASEBOOK.md`](CASEBOOK.md) — 한국시리즈 대표 사례 12선 (4유형 × 3건) 및 선수 인터뷰 질문
- [`MODEL_VALIDATION_REPORT.md`](MODEL_VALIDATION_REPORT.md) — 272G vs 720G 4종 모델, P1~P4 포수 선택 모델, 부트스트랩(`M=15 vs M=50`) 안정성 검증
- [`METRICS_AND_MODELS.md`](METRICS_AND_MODELS.md) — DATA/INTUITION 조작적 정의, 8계층 모델, 군집 SE 방법론 및 주요 지표 정의서
- [`DATA_QUALITY_REPORT.md`](DATA_QUALITY_REPORT.md) — KS 5G 및 정규시즌 720G 최종 데이터 검증 보고서
- [`DATA_VS_INTUITION_RESULTS.csv`](DATA_VS_INTUITION_RESULTS.csv) — DATA vs INTUITION 및 순위별 전수 비교 결과표
- [`CATCHER_FINGERPRINT.csv`](CATCHER_FINGERPRINT.csv) — 한국시리즈 포수 4명(강민호·김도환·조대현·한승택) 볼배합 지문표
- [`DATA_COLLECTION_REPORT.md`](DATA_COLLECTION_REPORT.md) / [`SOURCE_MANIFEST.md`](SOURCE_MANIFEST.md) — 원천 데이터 수집 경위 및 매니페스트

## 3. 재현 파이프라인
```bash
python scripts/collect_reg720.py         # 2026 정규시즌 전체 720경기 원천 JSON 확보 (기존 캐시·E-WAR 재사용)
python scripts/normalize_reg720.py       # 720G 정규화 및 검증 리포트(reg720_validation.json) 생성
python scripts/intuition_v3_720g_models.py  # 720G 8계층 기대가치 모델 + 4종 벤치마크
python scripts/intuition_v4_research.py  # DATA vs INTUITION 전수 분석, P1~P4 포수 모델, 12선 사례 및 문서 생성
python scripts/export_static_bundle.py   # 정적 JSON 번들 생성 (allow_nan=False 검증)
python scripts/qa_verify.py              # 20개 항목 자동 품질 검증
```
운영 중인 E-WAR 프로젝트(`_Projects/e-war`)와 원천 데이터(`data/raw/`)는 읽기 전용 참조만 수행하며 일체 수정하지 않습니다.
