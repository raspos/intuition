"""
INTUITION LAB — FastAPI Research Workstation Server (backend/app.py)
Serves unified filter-aware analytics APIs, streaming CSV exports with filter metadata,
and the built Vite/React frontend bundle from web/dist.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, Path as ApiPath, Query, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from analytics import FilterParams, IntuitionDataEngine

app = FastAPI(title="INTUITION LAB API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

ENGINE: IntuitionDataEngine | None = None


def get_engine() -> IntuitionDataEngine:
    global ENGINE
    if ENGINE is None:
        ENGINE = IntuitionDataEngine()
    return ENGINE


def _parse_csv_list(val: Optional[str]) -> list[str]:
    if not val:
        return []
    return [x.strip() for x in val.split(",") if x.strip()]


def _parse_int_list(val: Optional[str]) -> list[int]:
    out = []
    for x in _parse_csv_list(val):
        try:
            out.append(int(x))
        except ValueError:
            pass
    return out


def build_filter_params(
    dataset: str = Query("KS2026"),
    series_games: Optional[str] = Query(None),
    innings: Optional[str] = Query(None),
    top_bot: Optional[str] = Query(None),
    pitcher_id: Optional[str] = Query(None),
    batter_id: Optional[str] = Query(None),
    catcher_id: Optional[str] = Query(None),
    pitcher_throws: Optional[str] = Query(None),
    batter_bats: Optional[str] = Query(None),
    pitch_types: Optional[str] = Query(None),
    speed_min: Optional[float] = Query(None),
    speed_max: Optional[float] = Query(None),
    zone_filter: Optional[str] = Query(None),
    counts: Optional[str] = Query(None),
    base_state_filter: Optional[str] = Query(None),
    outs: Optional[str] = Query(None),
    score_diff_filter: Optional[str] = Query(None),
    prev_pitch_types: Optional[str] = Query(None),
    pitch_seq_filter: Optional[str] = Query(None),
    pitch_results: Optional[str] = Query(None),
    pa_outcomes: Optional[str] = Query(None),
    model_key: str = Query("c"),
    model_category: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
) -> FilterParams:
    return FilterParams(
        dataset=dataset,
        series_games=_parse_int_list(series_games),
        innings=_parse_int_list(innings),
        top_bot=top_bot or None,
        pitcher_id=pitcher_id or None,
        batter_id=batter_id or None,
        catcher_id=catcher_id or None,
        pitcher_throws=pitcher_throws or None,
        batter_bats=batter_bats or None,
        pitch_types=_parse_csv_list(pitch_types),
        speed_min=speed_min,
        speed_max=speed_max,
        zone_filter=zone_filter or None,
        counts=_parse_csv_list(counts),
        base_state_filter=base_state_filter or None,
        outs=_parse_int_list(outs),
        score_diff_filter=score_diff_filter or None,
        prev_pitch_types=_parse_csv_list(prev_pitch_types),
        pitch_seq_filter=pitch_seq_filter or None,
        pitch_results=_parse_csv_list(pitch_results),
        pa_outcomes=_parse_csv_list(pa_outcomes),
        model_key=model_key if model_key in ("a", "b", "c") else "c",
        model_category=model_category or None,
        search=search or None,
    )


@app.get("/api/health")
def health():
    eng = get_engine()
    return {
        "status": "ok",
        "ks_pitches": len(eng.df_ks),
        "reg_pitches": len(eng.df_reg),
        "total_pitches": len(eng.df_all),
        "model_version": eng.model_metrics.get("model_version"),
    }


@app.get("/api/filters/options")
def filter_options():
    return get_engine().filter_options


@app.get("/api/overview")
def overview(
    dataset: str = Query("KS2026"),
    series_games: Optional[str] = Query(None),
    innings: Optional[str] = Query(None),
    top_bot: Optional[str] = Query(None),
    pitcher_id: Optional[str] = Query(None),
    batter_id: Optional[str] = Query(None),
    catcher_id: Optional[str] = Query(None),
    pitcher_throws: Optional[str] = Query(None),
    batter_bats: Optional[str] = Query(None),
    pitch_types: Optional[str] = Query(None),
    speed_min: Optional[float] = Query(None),
    speed_max: Optional[float] = Query(None),
    zone_filter: Optional[str] = Query(None),
    counts: Optional[str] = Query(None),
    base_state_filter: Optional[str] = Query(None),
    outs: Optional[str] = Query(None),
    score_diff_filter: Optional[str] = Query(None),
    prev_pitch_types: Optional[str] = Query(None),
    pitch_seq_filter: Optional[str] = Query(None),
    pitch_results: Optional[str] = Query(None),
    pa_outcomes: Optional[str] = Query(None),
    model_key: str = Query("c"),
    model_category: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
):
    fp = build_filter_params(
        dataset, series_games, innings, top_bot, pitcher_id, batter_id, catcher_id,
        pitcher_throws, batter_bats, pitch_types, speed_min, speed_max, zone_filter,
        counts, base_state_filter, outs, score_diff_filter, prev_pitch_types,
        pitch_seq_filter, pitch_results, pa_outcomes, model_key, model_category, search,
    )
    return get_engine().get_overview(fp)


@app.get("/api/game/{series_game}")
def game_view(
    series_game: int,
    innings: Optional[str] = Query(None),
    top_bot: Optional[str] = Query(None),
    pitcher_id: Optional[str] = Query(None),
    batter_id: Optional[str] = Query(None),
    catcher_id: Optional[str] = Query(None),
    pitcher_throws: Optional[str] = Query(None),
    batter_bats: Optional[str] = Query(None),
    pitch_types: Optional[str] = Query(None),
    speed_min: Optional[float] = Query(None),
    speed_max: Optional[float] = Query(None),
    zone_filter: Optional[str] = Query(None),
    counts: Optional[str] = Query(None),
    base_state_filter: Optional[str] = Query(None),
    outs: Optional[str] = Query(None),
    score_diff_filter: Optional[str] = Query(None),
    prev_pitch_types: Optional[str] = Query(None),
    pitch_seq_filter: Optional[str] = Query(None),
    pitch_results: Optional[str] = Query(None),
    pa_outcomes: Optional[str] = Query(None),
    model_key: str = Query("c"),
    model_category: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
):
    fp = build_filter_params(
        "KS2026", str(series_game), innings, top_bot, pitcher_id, batter_id, catcher_id,
        pitcher_throws, batter_bats, pitch_types, speed_min, speed_max, zone_filter,
        counts, base_state_filter, outs, score_diff_filter, prev_pitch_types,
        pitch_seq_filter, pitch_results, pa_outcomes, model_key, model_category, search,
    )
    return get_engine().get_game_data(series_game, fp)


@app.get("/api/pitch/{raw_record_id:path}")
def pitch_detail(raw_record_id: str):
    return get_engine().get_pitch_detail(raw_record_id)


@app.get("/api/sequence")
def sequence_view(
    dataset: str = Query("KS2026"),
    series_games: Optional[str] = Query(None),
    innings: Optional[str] = Query(None),
    top_bot: Optional[str] = Query(None),
    pitcher_id: Optional[str] = Query(None),
    batter_id: Optional[str] = Query(None),
    catcher_id: Optional[str] = Query(None),
    pitcher_throws: Optional[str] = Query(None),
    batter_bats: Optional[str] = Query(None),
    pitch_types: Optional[str] = Query(None),
    speed_min: Optional[float] = Query(None),
    speed_max: Optional[float] = Query(None),
    zone_filter: Optional[str] = Query(None),
    counts: Optional[str] = Query(None),
    base_state_filter: Optional[str] = Query(None),
    outs: Optional[str] = Query(None),
    score_diff_filter: Optional[str] = Query(None),
    prev_pitch_types: Optional[str] = Query(None),
    pitch_seq_filter: Optional[str] = Query(None),
    pitch_results: Optional[str] = Query(None),
    pa_outcomes: Optional[str] = Query(None),
    model_key: str = Query("c"),
    model_category: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
):
    fp = build_filter_params(
        dataset, series_games, innings, top_bot, pitcher_id, batter_id, catcher_id,
        pitcher_throws, batter_bats, pitch_types, speed_min, speed_max, zone_filter,
        counts, base_state_filter, outs, score_diff_filter, prev_pitch_types,
        pitch_seq_filter, pitch_results, pa_outcomes, model_key, model_category, search,
    )
    return get_engine().get_sequence_analysis(fp)


@app.get("/api/pitcher/{pitcher_id}")
def pitcher_view(
    pitcher_id: str,
    series_games: Optional[str] = Query(None),
    innings: Optional[str] = Query(None),
    top_bot: Optional[str] = Query(None),
    batter_id: Optional[str] = Query(None),
    catcher_id: Optional[str] = Query(None),
    batter_bats: Optional[str] = Query(None),
    pitch_types: Optional[str] = Query(None),
    counts: Optional[str] = Query(None),
    base_state_filter: Optional[str] = Query(None),
    outs: Optional[str] = Query(None),
    score_diff_filter: Optional[str] = Query(None),
    zone_filter: Optional[str] = Query(None),
    model_key: str = Query("c"),
):
    fp = build_filter_params(
        "KS2026", series_games, innings, top_bot, pitcher_id, batter_id, catcher_id,
        None, batter_bats, pitch_types, None, None, zone_filter,
        counts, base_state_filter, outs, score_diff_filter, None, None, None, None, model_key, None, None,
    )
    return get_engine().get_pitcher_analysis(pitcher_id, fp)


@app.get("/api/batter/{batter_id}")
def batter_view(
    batter_id: str,
    series_games: Optional[str] = Query(None),
    innings: Optional[str] = Query(None),
    pitcher_id: Optional[str] = Query(None),
    pitcher_throws: Optional[str] = Query(None),
    pitch_types: Optional[str] = Query(None),
    counts: Optional[str] = Query(None),
    base_state_filter: Optional[str] = Query(None),
    outs: Optional[str] = Query(None),
    zone_filter: Optional[str] = Query(None),
):
    fp = build_filter_params(
        "KS2026", series_games, innings, None, pitcher_id, batter_id, None,
        pitcher_throws, None, pitch_types, None, None, zone_filter,
        counts, base_state_filter, outs, None, None, None, None, None, "c", None, None,
    )
    return get_engine().get_batter_analysis(batter_id, fp)


@app.get("/api/catcher")
def catcher_view(
    catcher_id: Optional[str] = Query(None),
    series_games: Optional[str] = Query(None),
    pitcher_id: Optional[str] = Query(None),
    counts: Optional[str] = Query(None),
    base_state_filter: Optional[str] = Query(None),
    model_key: str = Query("c"),
):
    fp = build_filter_params(
        "KS2026", series_games, None, None, pitcher_id, None, catcher_id,
        None, None, None, None, None, None,
        counts, base_state_filter, None, None, None, None, None, None, model_key, None, None,
    )
    return get_engine().get_catcher_analysis(catcher_id, fp)


@app.get("/api/model")
def model_view(
    series_games: Optional[str] = Query(None),
    innings: Optional[str] = Query(None),
    pitcher_id: Optional[str] = Query(None),
    batter_id: Optional[str] = Query(None),
    catcher_id: Optional[str] = Query(None),
    pitch_types: Optional[str] = Query(None),
    counts: Optional[str] = Query(None),
    base_state_filter: Optional[str] = Query(None),
    outs: Optional[str] = Query(None),
    score_diff_filter: Optional[str] = Query(None),
    model_key: str = Query("c"),
    model_category: Optional[str] = Query(None),
):
    fp = build_filter_params(
        "KS2026", series_games, innings, None, pitcher_id, batter_id, catcher_id,
        None, None, pitch_types, None, None, None,
        counts, base_state_filter, outs, score_diff_filter, None, None, None, None, model_key, model_category, None,
    )
    return get_engine().get_model_comparison(fp)


@app.get("/api/pitches")
def pitches_table(
    dataset: str = Query("KS2026"),
    series_games: Optional[str] = Query(None),
    innings: Optional[str] = Query(None),
    top_bot: Optional[str] = Query(None),
    pitcher_id: Optional[str] = Query(None),
    batter_id: Optional[str] = Query(None),
    catcher_id: Optional[str] = Query(None),
    pitcher_throws: Optional[str] = Query(None),
    batter_bats: Optional[str] = Query(None),
    pitch_types: Optional[str] = Query(None),
    speed_min: Optional[float] = Query(None),
    speed_max: Optional[float] = Query(None),
    zone_filter: Optional[str] = Query(None),
    counts: Optional[str] = Query(None),
    base_state_filter: Optional[str] = Query(None),
    outs: Optional[str] = Query(None),
    score_diff_filter: Optional[str] = Query(None),
    prev_pitch_types: Optional[str] = Query(None),
    pitch_seq_filter: Optional[str] = Query(None),
    pitch_results: Optional[str] = Query(None),
    pa_outcomes: Optional[str] = Query(None),
    model_key: str = Query("c"),
    model_category: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=10, le=500),
    sort_by: str = Query("game_pitch_seq"),
    sort_dir: str = Query("asc"),
):
    fp = build_filter_params(
        dataset, series_games, innings, top_bot, pitcher_id, batter_id, catcher_id,
        pitcher_throws, batter_bats, pitch_types, speed_min, speed_max, zone_filter,
        counts, base_state_filter, outs, score_diff_filter, prev_pitch_types,
        pitch_seq_filter, pitch_results, pa_outcomes, model_key, model_category, search,
    )
    return get_engine().query_pitches_page(fp, page=page, page_size=page_size, sort_by=sort_by, sort_dir=sort_dir)


@app.get("/api/export/csv")
def export_csv(
    dataset: str = Query("KS2026"),
    series_games: Optional[str] = Query(None),
    innings: Optional[str] = Query(None),
    top_bot: Optional[str] = Query(None),
    pitcher_id: Optional[str] = Query(None),
    batter_id: Optional[str] = Query(None),
    catcher_id: Optional[str] = Query(None),
    pitcher_throws: Optional[str] = Query(None),
    batter_bats: Optional[str] = Query(None),
    pitch_types: Optional[str] = Query(None),
    speed_min: Optional[float] = Query(None),
    speed_max: Optional[float] = Query(None),
    zone_filter: Optional[str] = Query(None),
    counts: Optional[str] = Query(None),
    base_state_filter: Optional[str] = Query(None),
    outs: Optional[str] = Query(None),
    score_diff_filter: Optional[str] = Query(None),
    prev_pitch_types: Optional[str] = Query(None),
    pitch_seq_filter: Optional[str] = Query(None),
    pitch_results: Optional[str] = Query(None),
    pa_outcomes: Optional[str] = Query(None),
    model_key: str = Query("c"),
    model_category: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
    columns: Optional[str] = Query(None),
):
    fp = build_filter_params(
        dataset, series_games, innings, top_bot, pitcher_id, batter_id, catcher_id,
        pitcher_throws, batter_bats, pitch_types, speed_min, speed_max, zone_filter,
        counts, base_state_filter, outs, score_diff_filter, prev_pitch_types,
        pitch_seq_filter, pitch_results, pa_outcomes, model_key, model_category, search,
    )
    cols = _parse_csv_list(columns) if columns else None
    data = get_engine().export_csv_bytes(fp, columns=cols)
    fname = f"intuition_lab_{dataset.lower()}_filtered.csv"
    return Response(
        content=data,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


@app.get("/api/data/meta")
def data_meta():
    return get_engine().get_data_meta_bundle()


@app.get("/api/perspective/pitch/{raw_record_id:path}")
def perspective_pitch(raw_record_id: str):
    return get_engine().get_perspective_analysis(raw_record_id)


@app.get("/api/experiment")
def experiment_view(
    series_games: Optional[str] = Query(None),
    innings: Optional[str] = Query(None),
    pitcher_id: Optional[str] = Query(None),
    batter_id: Optional[str] = Query(None),
    catcher_id: Optional[str] = Query(None),
    pitch_types: Optional[str] = Query(None),
    counts: Optional[str] = Query(None),
    base_state_filter: Optional[str] = Query(None),
    outs: Optional[str] = Query(None),
    model_key: str = Query("c"),
    model_category: Optional[str] = Query(None),
):
    fp = build_filter_params(
        "KS2026", series_games, innings, None, pitcher_id, batter_id, catcher_id,
        None, None, pitch_types, None, None, None,
        counts, base_state_filter, outs, None, None, None, None, None, model_key, model_category, None,
    )
    return get_engine().get_experiment_data(fp)


@app.get("/api/casebook/auto")
def casebook_auto():
    return get_engine().get_casebook_auto()


@app.get("/api/research/v4")
def research_v4():
    return get_engine().get_v4_research()


@app.get("/api/research/v5")
def research_v5():
    return get_engine().get_v5_research()


@app.get("/api/research/v6")
def research_v6():
    return IntuitionDataEngine.get_v6_research()


@app.get("/api/research/v6/game/{game}")
def research_v6_game(game: int = ApiPath(..., ge=1, le=5)):
    return IntuitionDataEngine.get_v6_game(game)


@app.get("/api/research/v7")
def research_v7():
    return IntuitionDataEngine.get_v7_research()


@app.get("/api/research/v7/game/{game}")
def research_v7_game(game: int = ApiPath(..., ge=1, le=5)):
    return IntuitionDataEngine.get_v7_game(game)


@app.get("/api/research/wf")
def research_wf():
    return get_engine().get_wf_research()


# Serve built frontend bundle if present
WEB_DIST = ROOT / "web" / "dist"
if WEB_DIST.exists():
    assets_dir = WEB_DIST / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/{full_path:path}")
    def serve_spa(full_path: str):
        if full_path.startswith("api/"):
            return JSONResponse({"error": "not_found"}, status_code=404)
        file_path = WEB_DIST / full_path
        if full_path and file_path.is_file():
            return FileResponse(str(file_path))
        return FileResponse(str(WEB_DIST / "index.html"))


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8070)
