# Observed player appearance features

`scripts.extract_player_match_history.extract(capture_directory, player_id="7322", analysis_at_utc=..., season=2026)` reads an immutable raw capture of the public Understat `getPlayerData/{id}` response. The endpoint is used by the site's player JavaScript. Acquisition uses the normal public AJAX request headers; no authentication is inferred.

The adapter checks raw byte hash/size, request and response player URLs, payload identity, timestamp order, bounded gzip decoding, duplicate JSON keys and match IDs, and finite consistent metrics. Only dates strictly before the UTC analysis date contribute to season-filtered minutes, goals, shots, xG, npxG, xA and per-90 features. Empty exposure returns null per-90 values. Receipt time must be at or before analysis, which must not be in the future. Current receipts cannot establish historical pre-match availability.

The player endpoint gives fixture sides but no explicit player's team side. The adapter deliberately does not assign historic team membership, infer an injury from a missing appearance, or apply absence weights. Separate identity, dated roster/lineup evidence, replacement features and effect fitting are still required. This feature is not wired into live probabilities.

Real acquisition on 2026-10-23 UTC: Saka's 233 observations include seven 2026 season appearances, totaling 602 minutes, three goals, 17 shots, 4.5943187773 xG, 3.8331499994 npxG and 0.4498882629 xA. These agree with the previously captured same-provider season aggregate. This is reconciliation, not independent authentication or predictive validation.

Validation: `python -m unittest discover -s tests -p test_player_match_history.py -v` covers known rates, same-day/future exclusions, capture backdating, corruption, duplicate/invalid metrics, empty coverage and URL identity mismatch.
