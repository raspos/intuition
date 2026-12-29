# INTUITION PROJECT — 2026 KBO 한국시리즈 투구 데이터 파이프라인

## 1. 프로젝트 목적
2026년 KBO 한국시리즈(삼성 라이온즈 vs kt wiz, 1~5차전) 전 경기의 투구 단위 원천 데이터와, 동일 선수들의 2026년 정규시즌 비교 참조 데이터(한국시리즈 이전 경기 한정)를 수집·정규화·검증한다.

본 단계는 모델링이나 웹사이트 제작이 아닌 **볼배합 분석을 위한 원천 데이터 수집과 품질 검증**에 집중한다.

## 2. 프로젝트 철학
이 프로젝트는 데이터와 직관의 우열을 가리는 실험이 아니다. 직관 역시 경험과 관찰을 통해 축적된 데이터의 일종이다. 정량 모델의 추천과 다른 구종을 선택했다고 해서 그 선택을 직관, 실수 또는 비합리적 판단으로 분류하지 않는다.

향후 분석에서는 다음 세 유형을 구분한다.
- **A. 정량적 기대값과 일치하는 선택**
- **B. 정량적 기대값과 다른 선택** (당일 구위, 타자의 반응, 배터리 경험, 노림수 등 정량 모델이 포착하지 못한 현장 정보가 반영됐을 수 있음)
- **C. 데이터 부족으로 평가하기 어려운 선택**

실제 선택의 의도는 선수 인터뷰 등 별도 근거 없이 확정하지 않는다.

## 3. 디렉터리 구조
```text
intuition/
├── data/
│   ├── raw/                        # 원천 API JSON (가공 데이터와 분리 보존)
│   │   ├── ks2026/                 # 한국시리즈 5경기 이닝별 relay + record JSON
│   │   └── regular_season_2026/    # 2026 정규시즌 삼성·KT 272경기 relay JSON.gz
│   ├── processed/                  # 가공 Parquet/CSV 사본
│   ├── validation/                 # 박스스코어·볼카운트·포수 교체 감사 결과
│   ├── ks2026_pitches.csv          # 한국시리즈 투구 단위 데이터 (1,592행)
│   ├── ks2026_pitches.parquet      # 한국시리즈 투구 단위 데이터 (Parquet)
│   ├── ks2026_plate_appearances.csv# 타석 단위 레코드 (413행, 자동 고의4구 포함)
│   ├── ks2026_game_metadata.csv    # 5경기 메타데이터 및 박스스코어 대조표
│   ├── regular_season_reference.parquet # 2026 정규시즌 비교 참조 (272경기, 84,439행)
│   ├── player_mapping.csv          # KS 출전 58명 ↔ E-WAR 프로필 ↔ 정규시즌 연결표
│   └── data_dictionary.json        # 컬럼 정의, 좌표계, 결측/누출 방지 정책
├── scripts/
│   ├── collect.py                  # 원천 데이터 수집기 (TLS 1.2 + Origin 헤더)
│   ├── normalize.py                # 정규화 및 물리 무브먼트·포수 추적 파이프라인
│   └── validate.py                 # 공식 박스스코어·카운트·PTS·연결률 전수 검증기
└── docs/
    ├── README.md
    ├── DATA_COLLECTION_REPORT.md
    ├── DATA_QUALITY_REPORT.md
    └── SOURCE_MANIFEST.md
```

## 4. 재현 실행 방법
```bash
python scripts/collect.py     # 원천 JSON 수집 (이미 저장된 정규시즌 경기는 캐시 재사용)
python scripts/normalize.py   # KS + 정규시즌 정규화 및 매핑/사전 생성
python scripts/validate.py    # 전수 교차 검증 및 validation/ 리포트 출력
```
운영 중인 E-WAR 프로젝트(`_Projects/e-war`)와 기존 데이터는 읽기 전용 참조만 수행하며 일체 수정하지 않는다.
