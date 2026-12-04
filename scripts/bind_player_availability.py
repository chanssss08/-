"""Bind a reviewed availability annotation to raw article and roster evidence."""
import hashlib
import json
import re
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path

from market_validation.common import _http_url
from scripts.extract_espn_outcome import instant, unique_object
from player_availability import STATES


class ArticleText(HTMLParser):
    """Deterministic text projection, excluding scripts/styles/templates.

    This is not a rendered-visibility or semantic truth verifier.
    """
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.hidden = []
        self.text = []
        self.ld = []
        self.script = None

    def handle_starttag(self, tag, attrs):
        if tag in {'script', 'style', 'template', 'noscript'}:
            self.hidden.append(tag)
        if tag == 'script' and dict(attrs).get('type') == 'application/ld+json':
            self.script = []

    def handle_data(self, data):
        if self.script is not None:
            self.script.append(data)
        if not self.hidden:
            self.text.append(data)

    def handle_endtag(self, tag):
        if tag == 'script' and self.script is not None:
            self.ld.append(json.loads(''.join(self.script), object_pairs_hook=unique_object))
            self.script = None
        if self.hidden and tag == self.hidden[-1]:
            self.hidden.pop()


def read_capture(directory):
    root = Path(directory)
    receipt = json.loads((root / 'receipt.json').read_bytes(), object_pairs_hook=unique_object)
    raw = (root / 'response.bin').read_bytes()
    if (receipt.get('schema_version') != 1 or receipt.get('status') != 'RAW_CAPTURE_ONLY'
            or receipt.get('http_status') != 200 or receipt.get('body_file') != 'response.bin'
            or type(receipt.get('body_bytes')) is not int or receipt['body_bytes'] != len(raw)
            or hashlib.sha256(raw).hexdigest() != receipt.get('body_sha256')
            or len(raw) > 8_000_000
            or receipt.get('response_headers', {}).get('Content-Encoding', 'identity') != 'identity'
            or any(not _http_url(receipt.get(k)) for k in ('request_url', 'response_url'))):
        raise ValueError('invalid raw capture integrity or URL')
    retrieved = instant(receipt['retrieved_at_utc'])
    if not instant(receipt['request_started_at_utc']) <= retrieved <= datetime.now(timezone.utc):
        raise ValueError('invalid capture timestamp order')
    return receipt, raw, retrieved


def bind_report(article_capture, roster_capture, *, target, side, player_id,
                excerpt, availability, league, season, analysis_at_utc):
    """State is a reviewed annotation, not inferred from text or roster status."""
    try:
        return _bind(article_capture, roster_capture, target, side, player_id,
                     excerpt, availability, league, season, analysis_at_utc)
    except (KeyError, TypeError, AttributeError, IndexError, OverflowError) as exc:
        raise ValueError('malformed availability evidence') from exc


def _bind(article_capture, roster_capture, target, side, player_id, excerpt,
          availability, league, season, analysis_at_utc):
    cutoff, kickoff = instant(analysis_at_utc), instant(target['kickoff_utc'])
    if not cutoff < kickoff or cutoff > datetime.now(timezone.utc):
        raise ValueError('actual or earlier prematch cutoff required')
    if side not in {'home', 'away'} or availability not in STATES:
        raise ValueError('explicit side and supported annotation required')
    team_id, team_name = target[side + '_team_id'], target[side + '_team']
    if (not isinstance(target.get('match_id'), str) or not target['match_id']
            or not isinstance(team_id, str) or not team_id.isdigit()
            or not isinstance(team_name, str) or not team_name.strip()
            or not isinstance(player_id, str) or not re.fullmatch('espn:[0-9]+', player_id)
            or not isinstance(league, str) or not re.fullmatch(r'[a-z]+\.[0-9]+', league)
            or type(season) is not int):
        raise ValueError('explicit fixture, ESPN identity and season required')
    article, body, article_time = read_capture(article_capture)
    roster, roster_body, roster_time = read_capture(roster_capture)
    if max(article_time, roster_time) > cutoff:
        raise ValueError('article or identity evidence unavailable at cutoff')
    url = f'https://site.api.espn.com/apis/site/v2/sports/soccer/{league}/teams/{team_id}/roster'
    if any(roster[k] != url for k in ('request_url', 'response_url')):
        raise ValueError('roster request does not match target team')
    data = json.loads(roster_body, object_pairs_hook=unique_object)
    if (data.get('status') != 'success' or data['team']['id'] != team_id
            or data['team']['displayName'] != team_name or data['season']['year'] != season):
        raise ValueError('roster team or season mismatch')
    players = data['athletes']
    ids = [a['id'] for a in players]
    if any(not isinstance(i, str) or not i.isdigit() for i in ids) or len(set(ids)) != len(ids):
        raise ValueError('invalid or duplicate roster player IDs')
    matches = [(i, a) for i, a in enumerate(players) if 'espn:' + a['id'] == player_id]
    if len(matches) != 1:
        raise ValueError('player absent from captured roster')
    index, player = matches[0]
    name = player['displayName']
    if not isinstance(name, str) or not name.strip():
        raise ValueError('player display name required')
    parser = ArticleText(); parser.feed(body.decode('utf-8'))
    projection = ' '.join(' '.join(parser.text).split())
    if (not isinstance(excerpt, str) or not excerpt or excerpt != ' '.join(excerpt.split())
            or excerpt not in projection or not re.search(r'(?<!\w)' + re.escape(name) + r'(?!\w)', excerpt)):
        raise ValueError('exact normalized article excerpt containing roster player name required')
    articles = [(i, a) for i, a in enumerate(parser.ld) if isinstance(a, dict)
                and a.get('@type') in ('Article', 'NewsArticle') and a.get('url') == article['response_url']]
    if len(articles) != 1:
        raise ValueError('one URL-bound article publication record required')
    ld_index, metadata = articles[0]
    published = instant(metadata['datePublished'])
    modified = instant(metadata.get('dateModified', metadata['datePublished']))
    if not published <= modified <= article_time:
        raise ValueError('invalid publisher-declared chronology')
    return dict(match_id=target['match_id'], side=side, team_name=team_name, team_id=team_id,
                player_id=player_id, player_name=name, availability=availability,
                observed_at_utc=modified.isoformat(), retrieved_at_utc=article['retrieved_at_utc'],
                available_at_utc=max(article_time, roster_time).isoformat(),
                source_url=article['response_url'], source_body_sha256=article['body_sha256'],
                source_excerpt=excerpt, excerpt_sha256=hashlib.sha256(excerpt.encode()).hexdigest(),
                source_text_sha256=hashlib.sha256(projection.encode()).hexdigest(),
                source_text_projection='html_text_excluding_script_style_template_noscript_v1',
                source_text_offsets=[projection.index(excerpt), projection.index(excerpt)+len(excerpt)],
                publication_evidence=dict(ld_script_index=ld_index, date_published=metadata['datePublished'],
                    date_modified=metadata.get('dateModified'), timestamp_authenticated=False),
                identity_evidence=dict(player_id=player_id, team_id=team_id, season=season,
                    source_url=roster['response_url'], source_body_sha256=roster['body_sha256'],
                    source_pointer=f'/athletes/{index}', retrieved_at_utc=roster['retrieved_at_utc']),
                raw_excerpt_binding_verified=True, roster_snapshot_binding_verified=True,
                availability_semantics_verified=False, fixture_context_authenticated=False,
                complete_roster_verified=False, source_authenticated=False,
                probability_adjustment_applied=False, production_ready=False)
