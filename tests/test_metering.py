"""Metering behavior at the same boundary used by the stdio server."""
from importlib.util import find_spec
from contextlib import closing
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from atlas.store import GraphStore
from atlas.tools import UnknownToolError
from atlas.query_log import QueryLog, QueryLogError
from atlas.metering import MeteredRegistry

HAS_TOKENIZER = find_spec('tiktoken') is not None
if HAS_TOKENIZER:
    from atlas.budget import TokenBudget
    import tiktoken


@unittest.skipUnless(HAS_TOKENIZER, 'install Atlas MCP extra for token metering tests')
class MeteringTests(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.root = self.base / 'corpus'
        self.root.mkdir()
        self.text = '中文📄及特殊标记<|endoftext|>与换行\n' * 2000
        (self.root / '讲义.md').write_bytes(self.text.encode('utf-8'))
        self.db = self.base / 'atlas.sqlite'
        self.store = GraphStore.create(self.db, self.root)
        self.store.scan()
        self.log_path = self.base / 'query.sqlite'
        self.log = QueryLog(self.log_path, index_path=self.db, corpus_root=self.root)
        self.registry = MeteredRegistry(self.store, TokenBudget(), self.log)

    def check_reply(self, reply):
        payload = reply['structuredContent']
        canonical = json.dumps(payload, ensure_ascii=False, allow_nan=False,
                               sort_keys=True, separators=(',', ':'))
        self.assertEqual(reply['content'], [{'type': 'text', 'text': canonical}])
        enc = tiktoken.get_encoding(payload['meta']['token_encoding'])
        tokens = sum(len(enc.encode_ordinary(part['text'])) for part in reply['content'])
        tokens += len(enc.encode_ordinary(canonical))
        self.assertEqual(tokens, payload['meta']['tokens'])
        self.assertLessEqual(tokens, 2000)
        return payload

    def test_success_error_and_empty_results_have_matching_persisted_metrics(self):
        before = self.db.read_bytes()
        replies = [self.check_reply(self.registry.call(name, args)) for name, args in (
            ('locate', {'query': '讲义'}), ('locate', {'query': 'absent_sentinel'}),
            ('read', {'path': '../PRIVATE_SENTINEL'}))]
        with closing(sqlite3.connect(self.log_path)) as conn:
            rows = conn.execute('SELECT tool,tokens,ms,encoding,status FROM query_log ORDER BY rowid').fetchall()
        self.assertEqual(rows, [(p['meta']['tool'], p['meta']['tokens'], p['meta']['ms'],
                                p['meta']['token_encoding'], p['meta']['status']) for p in replies])
        self.assertEqual(before, self.db.read_bytes())
        self.assertNotIn(b'PRIVATE_SENTINEL', self.log_path.read_bytes())
        self.assertNotIn(b'absent_sentinel', self.log_path.read_bytes())

    def test_long_read_keeps_identity_and_reports_the_returned_prefix(self):
        reply = self.check_reply(self.registry.call('read', {'path': '讲义.md', 'max_chars': 16000, 'max_bytes': 65536}))
        hit, = reply['hits']
        self.assertEqual(hit['path'], '讲义.md')
        self.assertEqual(hit['file_id'], self.store.locate('讲义.md'))
        self.assertTrue(self.text.startswith(hit['text']))
        self.assertGreater(len(hit['text']), 0)
        self.assertEqual(reply['meta']['characters_returned'], len(hit['text']))
        self.assertEqual(reply['meta']['bytes_returned'], len(hit['text'].encode('utf-8')))
        self.assertEqual(reply['meta']['status'], 'incomplete')
        self.assertIn('token_budget', reply['meta']['stop_reasons'])

    def test_failed_log_returns_bounded_explicit_error_and_can_recover(self):
        with patch.object(self.log, 'append', side_effect=QueryLogError('blocked')):
            reply = self.registry.call('locate', {'query': '讲义'})
        body = self.check_reply(reply)
        self.assertTrue(reply['isError'])
        self.assertEqual(body['error']['code'], 'query_log_unavailable')
        self.assertEqual(body['meta']['query_log'], 'failed')
        self.assertEqual(body['hits'], [])
        self.assertFalse(self.registry.call('locate', {'query': '讲义'})['isError'])
        with closing(sqlite3.connect(self.log_path)) as conn:
            self.assertEqual(conn.execute('SELECT count(*) FROM query_log').fetchone()[0], 1)

    def test_unknown_tool_remains_protocol_error_without_a_query_record(self):
        with self.assertRaises(UnknownToolError):
            self.registry.call('secret_unregistered_name')
        with closing(sqlite3.connect(self.log_path)) as conn:
            self.assertEqual(conn.execute('SELECT count(*) FROM query_log').fetchone()[0], 0)


if __name__ == '__main__':
    unittest.main()
