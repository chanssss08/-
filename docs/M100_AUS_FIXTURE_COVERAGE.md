# M100 — Australian A-League source discovery

The scheduled prospective ESPN scoreboard capture includes `aus.1`
(Australian A-League Men). This expands **fixture source discovery only**:
match/team identity and kickoff can be independently inspected when
ESPN returns valid original JSON and SHA-verified source receipts.

It does **not** claim that the October 24 Melbourne derby was captured
before kickoff; the change was made after that match's scheduled start.
Historical Australian league xG, bookmaker snapshots, injuries, validated
lineup-independent features, holdout calibration and model forecasts
are not implied by simply including an ESPN league slug. All such
unsupported cases remain `NO_CALL` / insufficient-data research.

The existing ESPN extractor enforces the requested league slug and only
accepts pre-kickoff scheduled events. Outages are explicit and cannot
be replaced by synthetic schedules or model means. Live source coverage
must be checked from the next actual ingestion report, not from tests.
