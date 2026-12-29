# SOURCE MANIFEST — INTUITION PROJECT (2026 KS)

## 1. 원천 API 출처 (Primary Sources)
| 구분 | 엔드포인트 / 경로 | 용도 | 수집 시각 (KST) | 보존 위치 |
|---|---|---|---|---|
| 네이버 스포츠 일정 API | `https://api-gw.sports.naver.com/schedule/games?fields=basic,schedule,baseball&upperCategoryId=kbaseball&fromDate=2026-11-01&toDate=2026-11-10` | 2026 한국시리즈 경기 ID 및 기본 메타 확인 | 2026-12-29 17:34 | `data/raw/ks2026_schedule.json` |
| 네이버 스포츠 경기 기록 API | `https://api-gw.sports.naver.com/schedule/games/{game_id}/record` (5경기) | 공식 박스스코어(투수별 투구수 `bf`, 타자 기록, 스코어보드, `ptsFlag`) | 2026-12-29 17:34 | `data/raw/ks2026/{game_id}_record.json` |
| 네이버 스포츠 문자중계 + PTS API (KS) | `https://api-gw.sports.naver.com/schedule/games/{game_id}/relay?inning={1..N}` (5경기 48이닝) | 투구별 구종·구속·PTS 9-param·카운트·라인업·포수 교체 이벤트 | 2026-12-29 17:34 | `data/raw/ks2026/{game_id}_relay_inn{NN}.json` |
| 네이버 스포츠 문자중계 + PTS API (정규시즌) | `https://api-gw.sports.naver.com/schedule/games/{game_id}/relay?inning={1..N}` (272경기) | 2026 정규시즌 삼성·KT 전 경기 투구 단위 비교 데이터 | 2026-12-29 17:35~17:38 | `data/raw/regular_season_2026/{game_id}.json.gz` |

## 2. 로컬 기존 자산 참조 (Read-Only)
| 자산 경로 | 용도 | 수정 여부 |
|---|---|---|
| `C:\Users\kimwo\OneDrive\바탕 화면\_Projects\e-war\data\raw\review\2026_games.csv` | 2026 정규시즌 삼성·KT 종료 경기 목록(`SR_ID=0`, `G_DT < 20261103`) | 미수정 (읽기 전용) |
| `C:\Users\kimwo\OneDrive\바탕 화면\_Projects\e-war\data\raw\profiles.csv` | KBO 선수 ID(`playerId`) 및 생년월일/포지션 교차 확인 | 미수정 (읽기 전용) |
| `C:\Users\kimwo\kbo_scraper\scrape_range.py` | TLS 1.2 어댑터 및 네이버 릴레이 파싱 로직 참고 | 미수정 (읽기 전용) |
| `C:\Users\kimwo\OneDrive\바탕 화면\INTUITION_2026_KS_pitch_relay_partial.zip` | 1차 수집 초기 대조 기준(1,592구) 확인 | 미수정 (읽기 전용) |

## 3. 데이터 누출 방지(Anti-Leakage) 보증
- `regular_season_reference.parquet`에 포함된 모든 경기는 `game_date` 기준 `2026-03-28` ~ `2026-10-12` 범위로, 2026 한국시리즈 1차전(`2026-11-03`) 이후의 어떠한 경기 데이터도 포함하지 않는다 (`strict_leak_free_before_ks = true`).
