import copy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from scripts.bind_player_availability import bind_report
from player_availability import audit_availability


class BindingTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
        self.article=self.root/'article';self.roster=self.root/'roster'
        self.article.mkdir();self.roster.mkdir()
        self.url='https://example.com/article'
        self.target=dict(match_id='fixture',home_team='Arsenal',home_team_id='359',
                         away_team='Everton',away_team_id='368',kickoff_utc='2026-10-24T14:00:00Z')
        self.cutoff='2026-10-21T12:00:00Z';self.excerpt='Bukayo Saka is being assessed.'
        self.metadata={'@type':'NewsArticle','url':self.url,'datePublished':'2026-10-21T08:00:00Z'}
        self.data=dict(status='success',team=dict(id='359',displayName='Arsenal'),season=dict(year=2026),
                       athletes=[dict(id='280555',displayName='Bukayo Saka',status=dict(name='Active'),injuries=[])])
        self.save()

    def tearDown(self):self.temp.cleanup()

    def capture(self,path,body,url,stamp):
        path.joinpath('response.bin').write_bytes(body)
        receipt=dict(schema_version=1,status='RAW_CAPTURE_ONLY',http_status=200,body_file='response.bin',
                     body_bytes=len(body),body_sha256=hashlib.sha256(body).hexdigest(),
                     request_url=url,response_url=url,request_started_at_utc=stamp,retrieved_at_utc=stamp)
        path.joinpath('receipt.json').write_text(json.dumps(receipt))

    def save(self,text=None):
        html='<script type="application/ld+json">'+json.dumps(self.metadata)+'</script>'+(text or '<p>'+self.excerpt+'</p>')
        self.capture(self.article,html.encode(),self.url,'2026-10-21T09:00:00Z')
        self.capture(self.roster,json.dumps(self.data).encode(),
                     'https://site.api.espn.com/apis/site/v2/sports/soccer/eng.1/teams/359/roster','2026-10-21T10:00:00Z')

    def bind(self,**changes):
        args=dict(target=self.target,side='home',player_id='espn:280555',excerpt=self.excerpt,
                  availability='unknown',league='eng.1',season=2026,analysis_at_utc=self.cutoff)
        args.update(changes)
        return bind_report(self.article,self.roster,**args)

    def test_raw_article_and_roster_identity_bind_without_inventing_health(self):
        row=self.bind()
        self.assertTrue(row['raw_excerpt_binding_verified'])
        self.assertTrue(row['roster_snapshot_binding_verified'])
        self.assertEqual(row['availability'],'unknown')
        self.assertEqual(row['identity_evidence']['source_pointer'],'/athletes/0')
        self.assertEqual(row['available_at_utc'],'2026-10-21T10:00:00+00:00')
        self.assertFalse(row['availability_semantics_verified'])
        report=audit_availability([row],self.target,self.cutoff)
        self.assertEqual(len(report['accepted']),1)
        self.assertIsNone(report['absence_count_for_model'])

    def test_corruption_script_only_text_and_missing_name_are_rejected(self):
        with self.article.joinpath('response.bin').open('ab') as f:f.write(b' ')
        with self.assertRaises(ValueError):self.bind()
        self.save('<script>'+self.excerpt+'</script>')
        with self.assertRaises(ValueError):self.bind()
        self.save('<p>Another player is being assessed.</p>')
        with self.assertRaises(ValueError):self.bind(excerpt='Another player is being assessed.')

    def test_wrong_or_ambiguous_roster_and_missing_publication_rejected(self):
        self.data['team']['id']='368';self.save()
        with self.assertRaises(ValueError):self.bind()
        self.data['team']['id']='359';self.data['athletes'].append(copy.deepcopy(self.data['athletes'][0]));self.save()
        with self.assertRaises(ValueError):self.bind()
        self.data['athletes'].pop();self.metadata.pop('datePublished');self.save()
        with self.assertRaises(ValueError):self.bind()

    def test_identity_and_article_must_both_be_available_at_cutoff(self):
        with self.assertRaisesRegex(ValueError,'unavailable'):self.bind(analysis_at_utc='2026-10-21T09:30:00Z')
        row=self.bind();row['identity_evidence']['retrieved_at_utc']='2026-10-21T13:00:00Z'
        self.assertFalse(audit_availability([row],self.target,self.cutoff)['accepted'])
        self.metadata['dateModified']='2026-10-21T11:00:00Z';self.save()
        with self.assertRaises(ValueError):self.bind()

    def test_malformed_target_and_empty_player_namespace_do_not_pass(self):
        self.assertEqual(audit_availability([],None,self.cutoff)['status'],'INVALID_INPUT')
        row=self.bind();row['player_id']='espn:'
        self.assertFalse(audit_availability([row],self.target,self.cutoff)['accepted'])


if __name__=='__main__':unittest.main()
