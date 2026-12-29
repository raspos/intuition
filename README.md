# INTUITION LAB — 2026 KBO 한국시리즈 볼배합 연구 플랫폼 (`databrew`)

> **Live Research Workstation (GitHub Pages)**: https://raspos.github.io/intuition/  
> **Target Custom Domain**: `intuition.databrew.co.kr`

2026년 KBO 한국시리즈(삼성 라이온즈 vs kt wiz, 1~5차전 1,592구) 및 2026년 정규시즌(삼성·KT 272경기 84,439구) 투구 단위 데이터를 기반으로, 연구자가 모든 투구를 탐색하고 정량 모델(Model A 정적 / Model B 상황 / Model C 적응형)과 실제 볼배합 선택을 비교할 수 있는 전문 야구 데이터 분석 워크스테이션입니다.

## 주요 메뉴 (01 ~ 08)
- `01. OVERVIEW`: 전체 현황, 경기별·구종별·카운트별 분포, 3×3 존 히트맵, 배터리 조합, 원천 검증 현황
- `02. GAME`: 1~5차전 타석 타임라인, 인터랙티브 스트라이크존(포수↔투수 시점 전환, PTS 9-계수 실제 궤적), 우측 정규시즌/모델 인스펙터, 하단 15열 연동 테이블
- `03. SEQUENCE`: 동일 타석·투수 경계 무결성 기반 구종 전환 행렬, 2구/3구 조합, 초구/결정구, 구속·위치 이동 분석
- `04. PITCHER` / `05. BATTER` / `06. CATCHER`: 정규시즌 vs 한국시리즈 비교 분석(모든 비율 지표 분자/분모 표기, 포수 비인과성 주의 명시)
- `07. MODEL`: Model A/B/C 시간순 검증 성능, 4분류(일치/불확실/불일치/데이터부족), A→B→C 설명 전환, 후속 취재 검토 대상
- `08. DATA`: 원천 데이터 탐색, 조건부 CSV 다운로드(필터 메타 헤더 포함), 데이터 사전, 결측 현황 및 품질 검증 보고서

## 로컬 실행 (전체 86,031구 FastAPI 서버 모드)
```bash
python backend/app.py
# http://127.0.0.1:8070
```

## 문서
- [수집 보고서](docs/DATA_COLLECTION_REPORT.md)
- [품질 검증 보고서](docs/DATA_QUALITY_REPORT.md)
- [원천 매니페스트](docs/SOURCE_MANIFEST.md)
- [지표 및 정량 모델 문서](docs/METRICS_AND_MODELS.md)
- [플랫폼 완료 보고서](docs/LAB_PLATFORM_REPORT.md)
