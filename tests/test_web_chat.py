from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import app
from src.football_data import Fixture, FootballDataError
from src.math_models import LegResult
from src.scraper import BrowserBlockedError


def test_booking_code_response_attempts_public_scan():
    with (
        patch.object(
            app.SportyBetScraper,
            "load_booking_code",
            side_effect=BrowserBlockedError("public page timed out"),
        ) as load_code,
        patch.object(app.database, "log_screening") as log_screening,
    ):
        response = app.chat_response("Z85EME")

    load_code.assert_called_once_with("Z85EME")
    log_screening.assert_called_once()
    assert "Z85EME: NOT SCANNED" in response
    assert "public page timed out" in response
    assert "py main.py" not in response


def test_removed_tools_are_absent_from_the_web_navigation_and_panels():
    for panel in ("analyzer", "stake", "feedback", "results"):
        assert f'data-panel="{panel}"' not in app.PAGE
        assert f'id="panel-{panel}"' not in app.PAGE
    assert 'class="paper-pill"' not in app.PAGE
    assert '<header class="topbar">' in app.PAGE
    assert 'src="/assets/payfoxxgamer-logo.png"' in app.PAGE
    assert "PayfoxXGamer Bot" in app.PAGE
    assert "Check codes from a public post" not in app.PAGE
    for panel in ("slip", "chat", "finder", "live"):
        assert f'data-panel="{panel}"' in app.PAGE


def test_multiple_codes_are_scanned_individually():
    with (
        patch.object(
            app.SportyBetScraper,
            "load_booking_code",
            side_effect=BrowserBlockedError("scan unavailable"),
        ) as load_code,
        patch.object(app.database, "log_screening"),
    ):
        response = app.chat_response("YKHZWC NCKKYX 4J7H60 J4S2KF")

    assert load_code.call_count == 4
    assert "YKHZWC: NOT SCANNED" in response
    assert "NCKKYX: NOT SCANNED" in response
    assert "4J7H60: NOT SCANNED" in response
    assert "J4S2KF: NOT SCANNED" in response


def test_stake_api_calculates_capped_fractional_kelly():
    status, result = app.dispatch_post(
        "/api/stake",
        {"bankroll": "10000", "probability": "55", "odds": "2.0"},
    )

    assert status == 200
    assert result["stake"] == 200.0
    assert "NGN 200.00" in result["message"]


def test_stake_api_rejects_invalid_probability():
    status, result = app.dispatch_post(
        "/api/stake",
        {"bankroll": "10000", "probability": "100", "odds": "2.0"},
    )

    assert status == 400
    assert result["ok"] is False


def test_analyzer_returns_transparent_probability_and_edge():
    status, result = app.dispatch_post(
        "/api/analyze",
        {
            "home_lambda": "1.4",
            "away_lambda": "1.1",
            "market": "over",
            "line": "2.5",
            "odds": "2.0",
        },
    )

    assert status == 200
    assert 0 < result["probability"] < 1
    assert result["edge"] == result["probability"] - result["implied_probability"]
    assert "scenario" in result["message"]


def test_analyzer_rejects_non_finite_inputs():
    status, result = app.dispatch_post(
        "/api/analyze",
        {
            "home_lambda": "NaN",
            "away_lambda": "1.1",
            "market": "home",
            "odds": "2.0",
        },
    )

    assert status == 400
    assert result["ok"] is False


def test_finder_filters_uploaded_csv_by_requested_hours():
    nigeria_tz = timezone(timedelta(hours=1))
    kickoff = (datetime.now(nigeria_tz) + timedelta(hours=1)).replace(
        microsecond=0
    )
    csv_text = (
        "match,market,pick,odds,status,probability,data_complete,kickoff\n"
        f"Team A v Team B,1X2,Home,1.5,Prematch,0.7,true,{kickoff.isoformat()}\n"
    )

    result = app.finder_response(
        {"window": "hours", "hours": "2", "count": "5", "csv_text": csv_text}
    )

    assert result["ok"] is True
    assert result["picks"][0]["match"] == "Team A v Team B"


def test_public_post_extracts_codes_and_scans_them():
    with patch.object(app, "screen_booking_code", return_value="verified public scan"):
        status, result = app.dispatch_post(
            "/api/public-post",
            {"text": "Public post with code Z85EME"},
        )

    assert status == 200
    assert result["codes"] == ["Z85EME"]
    assert result["reports"] == ["verified public scan"]


def test_chat_endpoint_accepts_general_questions_and_context():
    with patch.object(app, "match_feedback", return_value="Helpful answer") as feedback:
        status, result = app.dispatch_post(
            "/api/chat",
            {"message": "What does this bot do?", "context": "User: hello"},
        )

    assert status == 200
    assert result["response"] == "Helpful answer"
    feedback.assert_called_once()
    assert "Recent conversation:" in feedback.call_args.args[0]
    assert "What does this bot do?" in feedback.call_args.args[0]
    assert feedback.call_args.args[1:] == (None, None)


def test_chat_endpoint_runs_opt_in_web_research_and_redacts_codes():
    with (
        patch.object(app, "match_feedback") as feedback,
        patch.object(
            app,
            "web_research",
            return_value=(
                "The league's official page lists the fixture. [1]",
                [{"label": "Official fixtures", "url": "https://league.example/fixtures"}],
            ),
        ) as research,
    ):
        status, result = app.dispatch_post(
            "/api/chat",
            {
                "message": "Research the current fixture",
                "context": "User: my code is Z85EME",
                "web_research": True,
            },
        )

    assert status == 200
    feedback.assert_not_called()
    prompt = research.call_args.args[0]
    assert "Z85EME" not in prompt
    assert "[booking code]" in prompt
    assert "Cited web research:" in result["response"]
    assert result["sources"] == [
        {"label": "Official fixtures", "url": "https://league.example/fixtures"}
    ]


def test_chat_endpoint_reports_unconfigured_research_provider():
    with patch.object(app, "config") as settings:
        settings.openai_api_key = None
        settings.anthropic_api_key = None
        status, result = app.dispatch_post(
            "/api/chat",
            {"message": "Research current football form", "web_research": True},
        )

    assert status == 200
    assert "Deep web research unavailable" in result["response"]
    assert "Add an OpenAI or Anthropic API key" in result["response"]


def test_chat_endpoint_reads_image_code_and_returns_public_scan_sources():
    with (
        patch.object(
            app.SportyBetScraper,
            "read_screenshot_bytes",
            return_value="Booking code Z85EME",
        ),
        patch.object(
            app,
            "screen_booking_code",
            return_value=(
                "Booking code Z85EME: 1 selections loaded from SportyBet.\n"
                "- Home FC v Away FC | Home | 1X2 | Odds: 2.00 | "
                "Model probability: Unavailable | Prematch | "
                "Decision: NO — INSUFFICIENT DATA | Reason: Missing data"
            ),
        ) as scan,
    ):
        status, result = app.dispatch_post(
            "/api/chat",
            {
                "message": "Research this slip",
                "image": "aGVsbG8=",
                "content_type": "image/png",
            },
        )

    assert status == 200
    scan.assert_called_once_with("Z85EME")
    assert "Z85EME" in result["response"]
    assert result["sources"][0]["label"] == "SportyBet public page"
    assert result["research_games"][0]["match"] == "Home FC v Away FC"
    assert "google.com/search" in result["research_games"][0]["google_search_url"]


def test_chat_endpoint_groups_image_picks_and_labels_google_as_manual():
    ocr_text = (
        "Bet Builder @ 3.38 Bet Builder\n"
        "Over 1.5 Total Goals\n"
        "Betis vs Rayo Vallecano\n"
    )
    with patch.object(
        app.SportyBetScraper,
        "read_screenshot_bytes",
        return_value=ocr_text,
    ):
        status, result = app.dispatch_post(
            "/api/chat",
            {
                "message": "Research these picks",
                "image": "aGVsbG8=",
                "content_type": "image/png",
            },
        )

    assert status == 200
    assert "no 6-character booking code was visible" in result["response"]
    assert "has not searched or verified" in result["response"]
    assert result["research_games"][0]["match"] == "Betis v Rayo Vallecano"
    assert result["research_games"][0]["combined_odds"] == 3.38


def test_chat_endpoint_rejects_unsupported_attached_image_types():
    status, result = app.dispatch_post(
        "/api/chat",
        {"message": "Read image", "image": "aGVsbG8=", "content_type": "image/gif"},
    )

    assert status == 400
    assert "PNG, JPEG, or WEBP" in result["message"]


def test_chat_page_uses_a_compact_composer_with_upload_and_image_paste():
    assert 'id="chat-image-file"' in app.PAGE
    assert 'id="chat-image-paste"' not in app.PAGE
    assert 'assistantChatInput.addEventListener("paste"' in app.PAGE
    assert 'assistantChatInput.addEventListener("keydown"' in app.PAGE
    assert 'payload.content_type = attachedImage.type' in app.PAGE
    assert 'image.src = imageDataUrl' in app.PAGE
    assert 'id="chat-web-research"' not in app.PAGE
    assert "Message or paste…" in app.PAGE
    assert '.layout.chat-mode .side-panel { display: none; }' in app.PAGE
    assert 'classList.toggle("chat-mode", chatMode)' in app.PAGE
    assert 'aria-current="page"' in app.PAGE


def test_code_scan_does_not_use_odds_as_win_probability_when_stats_are_missing():
    leg = LegResult(
        match="Home FC v Away FC",
        market="1X2",
        pick="Home",
        odds=2.0,
        status="Unknown",
        minute=None,
        probability=None,
        implied_probability=0.5,
        edge=None,
        verdict="NOT ENOUGH DATA",
        reason="Stats are unavailable",
    )
    second_leg = LegResult(
        match="North FC v South FC",
        market="Goals",
        pick="Over 2.5",
        odds=2.5,
        status="Unknown",
        minute=None,
        probability=None,
        implied_probability=0.4,
        edge=None,
        verdict="NOT ENOUGH DATA",
        reason="Stats are unavailable",
    )
    with (
        patch.object(
            app.SportyBetScraper,
            "load_booking_code",
            return_value=[leg, second_leg],
        ),
        patch.object(app.espn_ncaab_stats, "public_stats_for_legs", return_value={}),
        patch.object(app.public_league_stats, "mlb_public_stats_for_legs", return_value={}),
        patch.object(app.public_league_stats, "nhl_public_stats_for_legs", return_value={}),
        patch.object(app.database, "log_screening"),
    ):
        response = app.screen_booking_code("Z85EME")

    assert "Model probability: Unavailable" in response
    assert "Whole-slip model probability: Unavailable" in response
    assert "Market-implied" not in response
    assert "odds-implied" not in response.lower()
    assert "Decision: NO — INSUFFICIENT DATA" in response
    assert "Recommendation: NO — DO NOT INCLUDE" in response


def test_code_scan_shows_model_probability_only_with_complete_verified_data():
    legs = [
        LegResult(
            match="Home FC v Away FC",
            market="1X2",
            pick="Home",
            odds=2.0,
            status="Prematch",
            minute=None,
            probability=0.5,
            implied_probability=0.5,
            edge=0.1,
            verdict="YES",
            reason="Verified match statistics",
            data_complete=True,
        ),
        LegResult(
            match="North FC v South FC",
            market="Goals",
            pick="Over 2.5",
            odds=2.5,
            status="Prematch",
            minute=None,
            probability=0.4,
            implied_probability=0.4,
            edge=0.1,
            verdict="YES",
            reason="Verified match statistics",
            data_complete=True,
        ),
    ]
    with (
        patch.object(app.SportyBetScraper, "load_booking_code", return_value=legs),
        patch.object(app.espn_ncaab_stats, "public_stats_for_legs", return_value={}),
        patch.object(app.public_league_stats, "mlb_public_stats_for_legs", return_value={}),
        patch.object(app.public_league_stats, "nhl_public_stats_for_legs", return_value={}),
        patch.object(app.database, "log_screening"),
    ):
        response = app.screen_booking_code("Z85EME")

    assert "Whole-slip model probability: 20.00%" in response
    assert "Recommendation: YES — PASSES MODEL CHECKS" in response
    assert "Model probability: 50.0%" in response
    assert "Model probability: 40.0%" in response
    assert "implied probability" not in response.lower()


def test_code_scan_ui_labels_model_probability_and_not_odds_as_probability():
    assert "Model-estimated chance of all selections winning" in app.PAGE
    assert "odds alone are not used as a probability" in app.PAGE
    assert "Public stats:" in app.PAGE
    assert "Read a public slip screenshot" not in app.PAGE
    assert "ocr-paste-target" not in app.PAGE
    assert "Combined Bet Builder odds" in app.PAGE
    assert "Odds-implied chance (rough estimate)" not in app.PAGE
    assert "recommendation-banner" in app.PAGE
    assert "Decision:" in app.PAGE


def test_code_scan_displays_public_stats_without_turning_them_into_probability():
    leg = LegResult(
        match="Home Hawks v Away Bears",
        market="1st Half - Over/Under",
        pick="Over 71.5",
        odds=1.8,
        status="Finished",
        minute=None,
        probability=None,
        implied_probability=1 / 1.8,
        edge=None,
        verdict="NOT ENOUGH DATA",
        reason="Stats-tab data is required before probability and edge can be calculated",
    )
    with (
        patch.object(app.SportyBetScraper, "load_booking_code", return_value=[leg]),
        patch.object(
            app.espn_ncaab_stats,
            "public_stats_for_legs",
            return_value={
                leg.match: "ESPN men's NCAA basketball, 2026-11-27, Final; final score 71–83"
            },
        ),
        patch.object(app.public_league_stats, "mlb_public_stats_for_legs", return_value={}),
        patch.object(app.public_league_stats, "nhl_public_stats_for_legs", return_value={}),
        patch.object(app.database, "log_screening"),
    ):
        response = app.screen_booking_code("Z85EME")

    assert "Public stats: ESPN men's NCAA basketball, 2026-11-27, Final; final score 71–83" in response
    assert "Model probability: Unavailable" in response
    assert "Whole-slip model probability: Unavailable" in response
    assert "Finished (public stats) | Decision: NO — EVENT FINISHED" in response
    assert "Recommendation: NO — DO NOT INCLUDE (EVENTS ALREADY FINISHED)" in response


def test_code_scan_treats_final_mlb_score_as_evidence_not_a_model_probability():
    leg = LegResult(
        match="New York Yankees v Boston Red Sox",
        market="Total Runs",
        pick="Over 8.5",
        odds=1.8,
        status="Finished",
        minute=None,
        probability=None,
        implied_probability=1 / 1.8,
        edge=None,
        verdict="NOT ENOUGH DATA",
        reason="Market-specific model data is unavailable",
    )
    with (
        patch.object(app.SportyBetScraper, "load_booking_code", return_value=[leg]),
        patch.object(app.espn_ncaab_stats, "public_stats_for_legs", return_value={}),
        patch.object(
            app.public_league_stats,
            "mlb_public_stats_for_legs",
            return_value={
                leg.match: "MLB Stats API, 2026-06-01, Final; final score "
                "New York Yankees 6–4 Boston Red Sox"
            },
        ),
        patch.object(app.public_league_stats, "nhl_public_stats_for_legs", return_value={}),
        patch.object(app.database, "log_screening"),
    ):
        response = app.screen_booking_code("Z85EME")

    assert "Public stats: MLB Stats API" in response
    assert "Model probability: Unavailable" in response
    assert "Whole-slip model probability: Unavailable" in response
    assert "NO — EVENT FINISHED" in response


def test_live_csv_only_returns_candidate_when_picked_team_is_leading():
    csv_text = (
        "match,market,pick,odds,status,probability,data_complete,minute,score\n"
        "Home FC v Away FC,Match Winner,Home,1.8,Live,0.7,true,65,1-0\n"
    )

    status, result = app.dispatch_post("/api/live", {"count": "5", "csv_text": csv_text})

    assert status == 200
    assert result["picks"][0]["score"] == "1-0"


def test_live_csv_does_not_return_pick_without_verified_lead():
    csv_text = (
        "match,market,pick,odds,status,probability,data_complete,minute,score\n"
        "Home FC v Away FC,Match Winner,Home,1.8,Live,0.7,true,65,0-0\n"
    )

    status, result = app.dispatch_post("/api/live", {"count": "5", "csv_text": csv_text})

    assert status == 200
    assert result["picks"] == []


def test_finder_reports_public_scan_unavailable_without_inventing_picks():
    with patch.object(
        app.football_data,
        "fixtures_between",
        side_effect=FootballDataError("provider token is not configured"),
    ):
        status, result = app.dispatch_post(
            "/api/finder",
            {"window": "today", "count": "5"},
        )

    assert status == 503
    assert result["ok"] is False
    assert "provider token is not configured" in result["message"]


def test_finder_displays_free_provider_fixtures_without_recommending_picks():
    kickoff = datetime.now(app.NIGERIA_TIMEZONE).replace(
        hour=12, minute=0, second=0, microsecond=0
    )
    fixture = Fixture(
        competition="Premier League",
        home_team="Home FC",
        away_team="Away FC",
        kickoff=kickoff,
        status="SCHEDULED",
        score=None,
        minute=None,
        source_updated_at=None,
    )
    with patch.object(app.football_data, "fixtures_between", return_value=[fixture]):
        status, result = app.dispatch_post(
            "/api/finder",
            {"window": "today", "count": "5"},
        )

    assert status == 200
    assert result["events"][0]["home"] == "Home FC"
    assert result["picks"] == []
    assert "delayed" in result["message"]


def test_live_feed_lists_scores_but_does_not_invent_live_picks():
    fixture = Fixture(
        competition="Premier League",
        home_team="Home FC",
        away_team="Away FC",
        kickoff=datetime.now(app.NIGERIA_TIMEZONE),
        status="IN_PLAY",
        score="1-0",
        minute=65,
        source_updated_at="2026-11-27T12:00:00Z",
    )
    with patch.object(app.football_data, "live_matches", return_value=[fixture]):
        status, result = app.dispatch_post("/api/live", {"count": "5"})

    assert status == 200
    assert result["events"][0]["score"] == "1-0"
    assert result["picks"] == []
    assert "delayed" in result["message"]


def test_result_api_records_valid_local_outcome():
    with patch.object(app.database, "record_result") as record_result:
        status, result = app.dispatch_post(
            "/api/results",
            {
                "match": "Team A v Team B",
                "market": "1X2",
                "pick": "Home",
                "initial_odds": "1.8",
                "closing_odds": "1.75",
                "outcome": "win",
            },
        )

    assert status == 200
    assert result["ok"] is True
    record_result.assert_called_once_with(
        None, "Team A v Team B", "1X2", "Home", 1.8, 1.75, "win"
    )


def test_screenshot_api_returns_unverified_selections_without_creating_a_code():
    ocr_text = (
        "10+ @ 1.44 Match Shots Outside Box\n"
        "Toulouse vs Rennes\n"
    )
    with patch.object(
        app.SportyBetScraper,
        "read_screenshot_bytes",
        return_value=ocr_text,
    ):
        status, result = app.dispatch_post(
            "/api/ocr",
            {
                "image": "aGVsbG8=",
                "content_type": "image/png",
            },
        )

    assert status == 200
    assert result["codes"] == []
    assert result["selections"] == [
        {
            "match": "Toulouse v Rennes",
            "pick": "10+",
            "market": "Match Shots Outside Box",
            "odds": 1.44,
        }
    ]
    assert "does not verify odds or create a SportyBet booking code" in result["message"]


def test_screenshot_api_returns_grouped_bet_builder_picks_without_probabilities():
    ocr_text = (
        "Bet Builder @ 3.38 Bet Builder\n"
        "Over 1.5 Total Goals\n"
        "Under 12.5 Total corners\n"
        "Betis vs Rayo Vallecano\n"
    )
    with patch.object(
        app.SportyBetScraper,
        "read_screenshot_bytes",
        return_value=ocr_text,
    ):
        status, result = app.dispatch_post(
            "/api/ocr",
            {
                "image": "aGVsbG8=",
                "content_type": "image/png",
            },
        )

    assert status == 200
    assert result["bet_builders"] == [
        {
            "match": "Betis v Rayo Vallecano",
            "combined_odds": 3.38,
            "selections": ["Over 1.5 Total Goals", "Under 12.5 Total corners"],
        }
    ]
    assert "calculate probabilities" in result["message"]


