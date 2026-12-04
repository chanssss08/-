import unittest
from scripts.m100_forward_injury_capture import describe_payload


class InjuryCoverageTests(unittest.TestCase):
    def test_empty_http_success_is_missing_content_not_healthy_team(self):
        for obj in ({}, []):
            result = describe_payload(obj)
            self.assertEqual(result['payload_state'], 'EMPTY_RESPONSE')
            self.assertTrue(result['additional_source_required'])
            self.assertFalse(result['absence_of_injuries_established'])

    def test_empty_injury_list_is_unverified_even_with_active_metadata(self):
        result = describe_payload({'team': 'Arsenal', 'injuries': [], 'status': 'Active'})
        self.assertEqual(result['payload_state'], 'DECLARED_EMPTY_INJURIES_UNVERIFIED')
        self.assertFalse(result['absence_of_injuries_established'])

    def test_nonempty_payload_does_not_establish_a_player_injury(self):
        for obj in ({'error': 'unavailable'}, {'injuries': [{'status': 'Out'}]}, [1]):
            result = describe_payload(obj)
            self.assertEqual(result['payload_state'], 'NONEMPTY_UNREVIEWED_PAYLOAD')
            self.assertEqual(result['verified_player_injury_records'], 0)
            self.assertTrue(result['additional_source_required'])

    def test_scalar_json_is_rejected(self):
        for obj in (None, False, 3, 'no injuries'):
            with self.assertRaises(ValueError):
                describe_payload(obj)
