"""Real-archive chronological xG challenger evaluation (research only).

Compares unchanged M100 baseline with fixed non-market challenger formulations
on identical fixtures. All data currently reside in an Understat archive that
was fetched after historical kickoffs; calendar replay alone cannot certify
historical prematch data availability, an untouched holdout, publisher identity
or forward-live reliability. No runner may automatically alter M100 weights.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
from datetime import date, datetime
import hashlib
import json
import math
from pathlib import Path
import random
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from historical_model import DEFAULTS, _estimate_prior_xg
from research_dynamic_xg import estimate_dynamic
from model import score_matrix, from_score_matrix
from m100_score_dependence import research_score_matrix
from m100_goal_tail_stress import shared_tempo_score_matrix
from scripts.m100_p22_goals_candidates import (
    GOALS_ONLY, GOALS_XG_50, prior_goals_proxy,
    estimate_prior_goals_only, blend_equal_goal_means,
)
from m100_handicap_proper_scores import grade_handicap_settlements
from m100_paired_block_uncertainty import METRICS as PAIRED_MARKET_METRICS

TEMPO_VARIANTS = {"shared_tempo_d10": 0.10, "shared_tempo_d20": 0.20}
from m100_multimarket_score_audit import grade_score_matrix, summarize_score_grades, compare_multimarket_scorecards

VARIANTS = ("baseline", "time_decay", "pooled", "time_decay_pooled")
SUPPORTED_VARIANTS = (*VARIANTS, "time_decay_pooled_dc", "time_decay_pooled_goals_94", "time_decay_opponent_pooled", *TEMPO_VARIANTS, GOALS_ONLY, GOALS_XG_50)
OUTCOMES = ("H", "D", "A")
PARAMS = dict(DEFAULTS)


def _date(value):
    if not isinstance(value, str):
        raise ValueError("date_string_required")
    dt = date.fromisoformat(value)
    if dt.isoformat() != value:
        raise ValueError("noncanonical_date")
    return dt


def _row(value):
    if not isinstance(value, dict) or value.get("source") != "Understat":
        raise ValueError("only_original_archive_understat_records")
    for k in ("date", "league", "home_team_key", "away_team_key", "source_match_id", "source_url", "fetched_at_utc"):
        if not isinstance(value.get(k), str) or not value[k].strip():
            raise ValueError("missing_archive_fixture_identity_or_provenance:" + k)
    date_ = _date(value["date"])
    instant = datetime.fromisoformat(value["fetched_at_utc"].replace("Z","+00:00"))
    if instant.tzinfo is None or instant.utcoffset() is None or instant.date() < date_:
        raise ValueError("invalid_archive_retrieval_time")
    for k in ("home_xg","away_xg"):
        v=value.get(k)
        if type(v) not in (int,float) or not math.isfinite(v) or not 0 <= v <= 20:
            raise ValueError("invalid_measured_xg")
    for k in ("home_goals","away_goals"):
        v=value.get(k)
        if type(v) is not int or not 0 <= v <= 50:
            raise ValueError("invalid_final_score")
    home=value["home_team_key"].strip().casefold()
    away=value["away_team_key"].strip().casefold()
    if home==away:
        raise ValueError("duplicate_home_away_team")
    return {
        "match_id": "understat:" + value["source_match_id"],
        "competition": value["league"], "date": value["date"],
        "home_team": home,"away_team":away,
        "home_xg":value["home_xg"],"away_xg":value["away_xg"],
        "home_goals":value["home_goals"],"away_goals":value["away_goals"],
        "completed":True,
    }


def _loss(p, actual):
    if not isinstance(p, dict) or set(p)!=set(OUTCOMES):
        raise ValueError("invalid_model_probability_fields")
    if any(type(p[k]) not in (float,int) or not math.isfinite(p[k]) or p[k]<0 for k in OUTCOMES):
        raise ValueError("invalid_model_probability")
    if abs(math.fsum(p.values())-1)>0.00001:
        raise ValueError("non_normalized_model_probabilities")
    return (-math.log(max(p[actual],1e-15)),
            math.fsum((p[k] - int(actual==k))**2 for k in OUTCOMES),
            int(max(OUTCOMES,key=p.get)==actual))


def _metrics(cases, field):
    if not cases:
        return None
    n=len(cases)
    return {"matches":n,
            "log_loss":round(math.fsum(x[field][0] for x in cases)/n,6),
            "multiclass_brier":round(math.fsum(x[field][1] for x in cases)/n,6),
            "single_choice_accuracy":round(math.fsum(x[field][2] for x in cases)/n,6)}


def _paired_ci(cases, challenger, *, replicates=1000, seed=20261024):
    # Resample calendar days, not fixtures, to preserve same-day dependence.
    dates=defaultdict(list)
    for c in cases:
        dates[c["date"]].append(c[challenger][0]-c["baseline"][0])
    blocks=list(dates.values())
    if len(blocks)<2:
        return None
    rng=random.Random(seed)
    diffs=[]
    for _ in range(replicates):
        sampled=[blocks[rng.randrange(len(blocks))] for _ in blocks]
        diffs.append(math.fsum(map(math.fsum,sampled))/sum(map(len,sampled)))
    diffs.sort()
    return [round(diffs[int(.025*(replicates-1))],6),
            round(diffs[int(.975*(replicates-1))],6)]


def evaluate_archive(rows, *, league="england_premier_league",
                     history_start="2022-08-01", evaluation_start="2025-08-01",
                     evaluation_end="2026-07-31", max_evaluated=450,
                     variants=VARIANTS, shrinkage=8.0,
                     capture_case_probabilities=False,
                     grade_asian_handicap_proper_scores=False,
                     capture_draw_replay_rows=False,
                     capture_case_full_market_scores=False,
                     capture_tail_reliability_rows=False,
                     capture_case_joint_matrix_rates=False):
    if type(capture_case_full_market_scores) is not bool:
        raise ValueError("invalid_market_score_capture_flag")
    if type(capture_tail_reliability_rows) is not bool:
        raise ValueError("invalid_tail_reliability_capture_flag")
    if (type(capture_case_joint_matrix_rates) is not bool or
            (capture_case_joint_matrix_rates and not
             (capture_tail_reliability_rows and
              capture_case_full_market_scores and
              grade_asian_handicap_proper_scores))):
        raise ValueError("p29_prior_means_need_full_original_case_market_export")
    if capture_tail_reliability_rows and not grade_asian_handicap_proper_scores:
        raise ValueError("tail_research_replay_requires_full_market_scoring")
    if capture_case_full_market_scores and not grade_asian_handicap_proper_scores:
        raise ValueError("complete_asian_market_scores_required")
    if type(capture_draw_replay_rows) is not bool:
        raise ValueError("invalid_draw_replay_capture_flag")
    if capture_draw_replay_rows and variants != ("baseline",):
        raise ValueError("draw_replay_requires_unmodified_baseline_only")
    if type(capture_case_probabilities) is not bool:
        raise ValueError("invalid_case_probability_capture_flag")
    if type(grade_asian_handicap_proper_scores) is not bool:
        raise ValueError("invalid_asian_handicap_proper_scoring_flag")
    if (type(shrinkage) not in (int, float) or not math.isfinite(shrinkage)
            or not 0 < shrinkage <= 1000):
        raise ValueError("invalid_challenger_shrinkage")
    effective_params = {**PARAMS, "shrinkage": float(shrinkage)}
    start, split, end = map(_date,(history_start,evaluation_start,evaluation_end))
    if not start < split <= end:
        raise ValueError("invalid_chronological_split")
    if (type(max_evaluated) is not int or not 30 <= max_evaluated <= 2000
            or not isinstance(variants,(tuple,list))
            or not variants or variants[0]!="baseline"
            or len(set(variants)) != len(variants)
            or any(x not in SUPPORTED_VARIANTS for x in variants)):
        raise ValueError("invalid_predeclared_challenger_settings")
    if not isinstance(rows,list) or not rows:
        raise ValueError("nonempty_original_archive_required")
    normalized, ids, fixtures = [],set(),set()
    for obj in rows:
        if not isinstance(obj,dict):
            raise ValueError("archive_record_not_object")
        if obj.get("league") != league:
            continue
        r=_row(obj)
        identity=(r["date"],r["home_team"],r["away_team"])
        if r["match_id"] in ids or identity in fixtures:
            raise ValueError("duplicate_fixture_in_archive")
        ids.add(r["match_id"]);fixtures.add(identity)
        if start<=_date(r["date"])<=end:
            normalized.append(r)
    normalized.sort(key=lambda x:(x["date"],x["match_id"]))
    hist, daily=defaultdict(list),defaultdict(list)
    # A separate prior-GOALS view, updated only after finishing an entire
    # date batch. Never overwrite original measured xG archive records.
    goal_hist=defaultdict(list)
    for r in normalized:
        daily[r["date"]].append(r)
    cases, excluded= [],defaultdict(int)
    eval_count=0
    for day in sorted(daily):
        batch=daily[day]
        date_obj=_date(day)
        # Earlier *calendar* dates only. Current match xG or actual score
        # cannot contaminate any same-day forecast.
        if date_obj>=split:
            for r in batch:
                if eval_count>=max_evaluated:
                    break
                eligible=hist[league]
                xg_target={k:r[k] for k in ("match_id","competition","date","home_team","away_team")}
                pred={}
                for candidate in variants:
                    if candidate=="baseline" or candidate in TEMPO_VARIANTS:
                        # Isolate goal DISTRIBUTION dispersion from attack/defence
                        # estimation: use precisely the same historic xG rates
                        # as unchanged baseline for each matched fixture.
                        res=_estimate_prior_xg(eligible,xg_target,effective_params)
                        if candidate in TEMPO_VARIANTS and res["status"] == "ESTIMATED":
                            try:
                                challenger_matrix = shared_tempo_score_matrix(
                                    res["home"], res["away"],
                                    tempo_dispersion=TEMPO_VARIANTS[candidate])
                                res = {**res,
                                       "structural": from_score_matrix(challenger_matrix),
                                       "_research_score_matrix": challenger_matrix}
                            except ValueError:
                                res = {"status": "BLOCKED",
                                       "issues": ["shared_tempo_distribution_grid_not_conserved"]}
                    elif candidate == GOALS_ONLY:
                        res = estimate_prior_goals_only(
                            goal_hist[league], xg_target, effective_params)
                    elif candidate == GOALS_XG_50:
                        original = pred.get("baseline")
                        # Baseline must be first; the fixed 50/50 candidate
                        # does not fit parameters from the evaluation outcome.
                        goal_result = pred.get(GOALS_ONLY)
                        if goal_result is None:
                            goal_result = estimate_prior_goals_only(
                                goal_hist[league], xg_target, effective_params)
                        res = blend_equal_goal_means(original, goal_result)
                    else:
                        res=estimate_dynamic(
                            eligible,xg_target,effective_params,
                            opponent_adjustment=candidate == "time_decay_opponent_pooled",
                            pooling=candidate in ("pooled","time_decay_pooled","time_decay_pooled_dc","time_decay_pooled_goals_94","time_decay_opponent_pooled"),
                            decay=candidate in ("time_decay","time_decay_pooled","time_decay_pooled_dc","time_decay_pooled_goals_94","time_decay_opponent_pooled"))
                        if candidate == "time_decay_opponent_pooled" and res["status"] == "ESTIMATED":
                            change = res["rates"].get("last_parameter_change")
                            if (type(change) not in (int, float) or not math.isfinite(change)
                                    or change > 0.001
                                    or res["rates"].get("opponent_adjustment") is not True):
                                res = {"status": "BLOCKED", "issues": ["opponent_adjustment_solver_not_converged"]}
                        if candidate == "time_decay_pooled_dc" and res["status"] == "ESTIMATED":
                            res = {**res, "structural": from_score_matrix(
                                research_score_matrix(res["home"], res["away"], variant=candidate))}
                        elif candidate == "time_decay_pooled_goals_94" and res["status"] == "ESTIMATED":
                            h, a = res["home"] * .94, res["away"] * .94
                            res = {**res, "home": h, "away": a,
                                   "structural": from_score_matrix(score_matrix(h, a, max_goals=30))}
                    pred[candidate]=res
                if any(p["status"]!="ESTIMATED" for p in pred.values()):
                    excluded["insufficient_or_blocked_candidate"]+=1
                    continue
                actual="H" if r["home_goals"]>r["away_goals"] else "A" if r["home_goals"]<r["away_goals"] else "D"
                case={"match_id":r["match_id"],"date":day,"actual":actual,
                      "multimarket":{}}
                if capture_draw_replay_rows:
                    case["draw_replay"] = {
                        "match_id": r["match_id"], "competition": league,
                        "date": day, "actual": actual,
                        "model": dict(pred["baseline"]["structural"]["probabilities"]),
                        "home_mean": pred["baseline"]["home"],
                        "away_mean": pred["baseline"]["away"],
                        "home_goals": r["home_goals"], "away_goals": r["away_goals"]}
                if capture_case_joint_matrix_rates:
                    case["joint_rates_by_candidate"] = {}
                if capture_tail_reliability_rows:
                    case["tail_reliability_by_candidate"] = {}
                    case["scored_home_goals"] = r["home_goals"]
                    case["scored_away_goals"] = r["away_goals"]
                if capture_case_probabilities:
                    case["forecast_probabilities_by_candidate"] = {}
                    case["goal_event_probabilities_by_candidate"] = {}
                    case["actual_binary_events"] = {
                        "over_2_5": r["home_goals"] + r["away_goals"] > 2,
                        "over_3_5": r["home_goals"] + r["away_goals"] > 3,
                        "btts_yes": r["home_goals"] > 0 and r["away_goals"] > 0,
                        "total_0_1": r["home_goals"] + r["away_goals"] <= 1,
                        "total_2_3": 2 <= r["home_goals"] + r["away_goals"] <= 3,
                        "total_4_plus": r["home_goals"] + r["away_goals"] >= 4,
                    }
                for candidate, result in pred.items():
                    case[candidate]=_loss(result["structural"]["probabilities"],actual)
                    mat=(result["_research_score_matrix"]
                         if candidate in TEMPO_VARIANTS
                         else research_score_matrix(
                             result["home"],result["away"],variant=candidate))
                    case["multimarket"][candidate]=grade_score_matrix(
                        mat,r["home_goals"],r["away_goals"])
                    if grade_asian_handicap_proper_scores:
                        case["multimarket"][candidate].update(
                            grade_handicap_settlements(
                                mat, r["home_goals"], r["away_goals"]))
                    if capture_case_joint_matrix_rates:
                        home_rate, away_rate = result["home"], result["away"]
                        if any(type(v) not in (int, float) or
                               not math.isfinite(v) or not 0 <= v <= 8
                               for v in (home_rate, away_rate)):
                            raise ValueError("p29_unverifiable_original_prior_goal_rate")
                        case["joint_rates_by_candidate"][candidate] = {
                            "home_mean": home_rate, "away_mean": away_rate}
                    if capture_tail_reliability_rows:
                        from scripts.m100_p23_reliability_tail_audit import (
                            GOAL_BUCKETS, EVENTS, _tail_events_from_buckets)
                        bucket = {label: 0. for label in GOAL_BUCKETS}
                        btts = 0.
                        for home_i, matrix_row in enumerate(mat):
                            for away_i, chance in enumerate(matrix_row):
                                label = (str(home_i + away_i)
                                         if home_i + away_i < 8 else "8+")
                                bucket[label] += chance
                                if home_i > 0 and away_i > 0:
                                    btts += chance
                        if abs(math.fsum(bucket.values()) - 1.) > 1e-6:
                            raise ValueError("tail_reliability_score_matrix_mass_lost")
                        tail = _tail_events_from_buckets(bucket)
                        tail["btts_yes"] = btts
                        probability_1x2 = dict(result["structural"]["probabilities"])
                        case["tail_reliability_by_candidate"][candidate] = {
                            "1x2": probability_1x2,
                            "goal_buckets": bucket,
                            "events": {key: tail[key] for key in EVENTS}}
                    if capture_case_probabilities:
                        case["forecast_probabilities_by_candidate"][candidate] = (
                            dict(result["structural"]["probabilities"]))
                        case["goal_event_probabilities_by_candidate"][candidate] = {
                            "over_2_5": math.fsum(p for i, values in enumerate(mat)
                                                  for j, p in enumerate(values) if i+j > 2),
                            "over_3_5": math.fsum(p for i, values in enumerate(mat)
                                                  for j, p in enumerate(values) if i+j > 3),
                            "btts_yes": math.fsum(p for i, values in enumerate(mat)
                                                 for j, p in enumerate(values) if i and j),
                            "total_0_1": math.fsum(p for i, values in enumerate(mat)
                                                   for j, p in enumerate(values) if i+j <= 1),
                            "total_2_3": math.fsum(p for i, values in enumerate(mat)
                                                   for j, p in enumerate(values) if 2 <= i+j <= 3),
                            "total_4_plus": math.fsum(p for i, values in enumerate(mat)
                                                      for j, p in enumerate(values) if i+j >= 4),
                        }
                cases.append(case)
                eval_count+=1
        # Commit all finished matches from day AFTER all comparisons.
        for r in batch:
            hist[league].append((_date(day),r["match_id"],r))
            goal_hist[league].append(
                (_date(day), r["match_id"], prior_goals_proxy(r)))
        if eval_count>=max_evaluated:
            break
    by_year={}
    for year in sorted(set(c["date"][:4] for c in cases)):
        selection=[x for x in cases if x["date"].startswith(year)]
        by_year[year]={v:_metrics(selection,v) for v in variants}
    summary={v:_metrics(cases,v) for v in variants}
    score_summary={v:summarize_score_grades(cases,v) for v in variants}
    score_tradeoffs=(compare_multimarket_scorecards(score_summary,
                       "time_decay_pooled" if "time_decay_pooled" in score_summary else "baseline")
                     if cases else None)
    deltas={}
    for v in variants:
        if v=="baseline": continue
        deltas[v]={
            "log_loss_candidate_minus_baseline":round(summary[v]["log_loss"]-summary["baseline"]["log_loss"],6) if cases else None,
            "brier_candidate_minus_baseline":round(summary[v]["multiclass_brier"]-summary["baseline"]["multiclass_brier"],6) if cases else None,
            "single_choice_accuracy_candidate_minus_baseline":round(summary[v]["single_choice_accuracy"]-summary["baseline"]["single_choice_accuracy"],6) if cases else None,
            "block_bootstrap_95pct_log_loss_delta":_paired_ci(cases,v),
        }
    report = {
        "status":"DATE_ORDERED_ARCHIVE_CHALLENGER_DIAGNOSTIC_NOT_FORWARD_VALIDATION",
        "league":league, "historical_start":history_start,
        "evaluation_start":evaluation_start, "evaluation_end":evaluation_end,
        "selected_candidates_predeclared":list(variants),
        "candidate_goals_only_uses_actual_prior_90min_goals_not_xg": GOALS_ONLY in variants,
        "fixed_blend_of_two_prior_goal_means_applied": GOALS_XG_50 in variants,
        "outcome_target_today_never_used_as_goal_feature": True,
        "no_assumed_historical_publisher_availability": True,
        "market_free_asian_handicap_proper_score_metrics_computed": grade_asian_handicap_proper_scores,
        "unfitted_shared_tempo_research_variants": {
            name: TEMPO_VARIANTS[name] for name in variants if name in TEMPO_VARIANTS},
        "shared_tempo_uses_exact_baseline_xg_estimates": True,
        "shared_tempo_distribution_changed_not_underlying_xg_rates": True,
        "effective_shrinkage": effective_params["shrinkage"],
        "evaluation_sample_cap":max_evaluated,
        "actual_compared_fixtures":len(cases),
        "evaluated_fixture_id_sha256": hashlib.sha256(json.dumps(
            [(c["date"], c["match_id"]) for c in cases],
            separators=(",", ":"), ensure_ascii=False).encode("utf-8")).hexdigest(),
        "excluded":dict(excluded),
        "same_fixtures_all_candidates":True,
        "same_day_matches_excluded_from_features":True,
        "model_weights_auto_updated":False,
        "current_live_model_unchanged":True,
        "historical_prematch_source_availability_authenticated":False,
        "untouched_holdout_verified":False,
        "dispersion_challengers_fitted_to_historical_outcomes":False,
        "market_source_independent_comparison":False,
        "production_ready":False,
        "comparisons":summary,
        "scoreline_totals_btts_comparisons":score_summary,
        "relative_multimarket_tradeoffs":score_tradeoffs,
        "multi_market_scorers_require_90min_scores":True,
        "exact_score_logloss_uses_probability_floor_1e_minus_15":True,
        "by_year":by_year,
        "delta_candidate_minus_baseline":deltas,
        "interpretation":"Actual historical Understat archive scores with prior-day measured xG; original xG was fetched after earlier matches. This tests model algorithms historically, not what was truly known to a pre-match bettor.",
    }
    if capture_tail_reliability_rows:
        # Original full-time result and candidate probability matrix share
        # one fixture identity; never serialized as a frozen prematch pick.
        report["research_case_reliability_tail_rows"] = [
            {"match_id": case["match_id"], "date": case["date"],
             "competition": league,
             "actual_goals": {"home": case["scored_home_goals"],
                              "away": case["scored_away_goals"]},
             "per_variant": dict(case["tail_reliability_by_candidate"])}
            for case in cases]
        report["tail_probability_export_is_retrospective_not_frozen"] = True
    if capture_case_joint_matrix_rates:
        report["research_case_prior_model_goal_means"] = [
            {"match_id": case["match_id"], "date": case["date"],
             "competition": league,
             "per_variant": dict(case["joint_rates_by_candidate"])}
            for case in cases]
        report["prior_rates_only_export_is_historical_not_live"] = True
    if capture_case_full_market_scores:
        # Opt-in research diagnostics; full 1X2 plus eight same-matrix scores.
        # Do not treat this retrospective case export as a live model freeze.
        report["research_case_full_market_scores"] = [
            {"match_id":case["match_id"], "date":case["date"],
             "per_variant": {
                 variant: {
                     "log_loss": case[variant][0],
                     "multiclass_brier": case[variant][1],
                     "single_choice_accuracy": case[variant][2],
                     **{key: case["multimarket"][variant][key]
                        for key in PAIRED_MARKET_METRICS
                        if key not in ("log_loss", "multiclass_brier",
                                       "single_choice_accuracy")},
                 }
                 for variant in variants}
             }
            for case in cases]
        report["retrospective_market_score_export_is_not_frozen"] = True
    if capture_draw_replay_rows:
        report["draw_replay_rows"] = [dict(case["draw_replay"]) for case in cases]
        report["draw_replay_information_cutoff"] = "PRIOR_CALENDAR_DATES_ONLY"
        report["draw_replay_has_authenticated_original_prematch_availability"] = False
    if capture_case_probabilities:
        # Emit only when explicitly requested for an offline diagnostic.
        # These are retrospective and must not become a prospective freeze.
        report["research_case_probabilities"] = [
            {key: case[key] for key in (
                "match_id", "date", "actual",
                "forecast_probabilities_by_candidate",
                "goal_event_probabilities_by_candidate", "actual_binary_events")}
            for case in cases]
    return report


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input",type=Path,default=Path("data/matches/understat_xg_2018_2026.jsonl"))
    parser.add_argument("--output",type=Path,required=True)
    parser.add_argument("--league",default="england_premier_league")
    parser.add_argument("--history-start",default="2022-08-01")
    parser.add_argument("--evaluation-start",default="2025-08-01")
    parser.add_argument("--evaluation-end",default="2026-07-31")
    parser.add_argument("--max-evaluated",type=int,default=450)
    parser.add_argument("--shrinkage",type=float,default=8.0)
    parser.add_argument("--challenger", choices=tuple(
        v for v in SUPPORTED_VARIANTS if v != "baseline"),
        help="Run baseline plus this single declared challenger, not automatic tuning")
    args=parser.parse_args(argv)
    if args.output.exists():
        print("refusing_to_overwrite_existing_research_comparison",file=sys.stderr)
        return 2
    try:
        source=args.input.read_bytes()
        rows=[json.loads(line) for line in source.splitlines() if line.strip()]
        report=evaluate_archive(rows,league=args.league,history_start=args.history_start,
                                evaluation_start=args.evaluation_start,
                                evaluation_end=args.evaluation_end,max_evaluated=args.max_evaluated,
                                shrinkage=args.shrinkage,
                                variants=("baseline", args.challenger) if args.challenger else VARIANTS)
        report["original_archive_sha256"]=hashlib.sha256(source).hexdigest()
        with args.output.open("x",encoding="utf-8") as f:
            json.dump(report,f,ensure_ascii=False,indent=2,allow_nan=False)
            f.write("\n")
    except (ValueError,TypeError,OSError,KeyError,OverflowError) as exc:
        print("ARCHIVE_MODEL_COMPARISON_BLOCKED: "+str(exc)[:250],file=sys.stderr)
        return 2
    print(json.dumps({k:report[k] for k in ("status","actual_compared_fixtures","comparisons","delta_candidate_minus_baseline")}))
    return 0


if __name__=="__main__":
    raise SystemExit(main())
