"""Exercise the public performance harness against an installed real MCP server."""
from importlib.util import find_spec
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

import atlas
from atlas.store import GraphStore

HAS_MCP = find_spec('mcp') is not None and find_spec('tiktoken') is not None
SCRIPT = Path(atlas.__file__).resolve().parent.parent/'scripts/benchmark_mcp.py'


@unittest.skipUnless(HAS_MCP, 'install Atlas MCP extra to validate the performance harness')
class BenchmarkHarnessTests(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.root = self.base/'语料'
        self.root.mkdir()
        (self.root/'首稿📄.txt').write_bytes('第一份'.encode('utf-8'))
        (self.root/'第二稿.txt').write_bytes('第二份'.encode('utf-8'))
        self.index = self.base/'atlas.sqlite'
        store = GraphStore.create(self.index, self.root)
        store.scan()
        self.source, self.target = store.locate('首稿📄.txt'), store.locate('第二稿.txt')
        project='p:00000001'
        store.apply_graph(nodes=[{'id':project,'type':'project','name':'演示项目'}],edges=[
            {'src':node,'rel':'IN_PROJECT','dst':project,'confidence':1.0,
             'evidence':[{'kind':'manual','refs':[node,project],'detail':'confirmed'}]}
            for node in (self.source,self.target)])
        self.cases=self.base/'private-cases.json'
        self.cases.write_text(json.dumps([{'label':'project_pair','tool':'expand',
            'arguments':{'seeds':[self.source],'rel_types':['IN_PROJECT'],'hops':2},
            'expected':{'min_hits':2,'min_two_hop_proofs':1,'file_id':self.target,
                        'via_node':project,'status':['ok','incomplete']}}]),encoding='utf-8')
        self.output=self.base/'metrics.json'
        self.log=self.base/'query.sqlite'

    def run_harness(self, threshold=60000, output=None):
        return subprocess.run([sys.executable,'-I','-B',str(SCRIPT),'--db',str(self.index),
            '--cases',str(self.cases),'--output',str(output or self.output),'--query-log',str(self.log),
            '--repeats','2','--warmups','1','--threshold-ms',str(threshold)],
            cwd=self.base,capture_output=True,timeout=45)

    def test_real_calls_and_all_log_rows_are_reported_with_two_hop_proof(self):
        before=self.index.read_bytes()
        result=self.run_harness()
        self.assertEqual(result.returncode,0,result.stderr.decode(errors='replace'))
        report=json.loads(self.output.read_text(encoding='utf-8'))
        self.assertTrue(report['success'])
        self.assertEqual(report['requests_attempted'],4)
        self.assertEqual(report['requests_planned'],4)
        self.assertTrue(report['query_log']['verified'])
        self.assertEqual(report['query_log']['rows'],4)
        for phase,count in (('first_calls',1),('warmups',1),('measured',2)):
            summary=report[phase]['project_pair']
            self.assertEqual(summary['samples'],count)
            self.assertEqual(summary['requests_with_two_hop_proof'],count)
            self.assertEqual(len(summary['client_roundtrip_ms_samples']),count)
        self.assertNotIn('首稿',self.output.read_text(encoding='utf-8'))
        self.assertNotIn(self.source,self.output.read_text(encoding='utf-8'))
        self.assertEqual(before,self.index.read_bytes())

    def test_threshold_failure_is_not_dropped_or_retried_until_success(self):
        result=self.run_harness(threshold=0.000001)
        self.assertNotEqual(result.returncode,0)
        report=json.loads(self.output.read_text(encoding='utf-8'))
        self.assertFalse(report['success'])
        self.assertEqual(report['requests_attempted'],4)
        self.assertEqual(report['threshold_violations'],4)
        self.assertTrue(report['query_log']['verified'])
        self.assertEqual(report['measured']['project_pair']['samples'],2)
        self.assertEqual(report['measured']['project_pair']['at_or_above_threshold'],2)

    def test_existing_output_and_index_cannot_be_overwritten(self):
        for output in (self.index,self.output):
            if output==self.output:
                output.write_bytes(b'EXISTING_REPORT')
            before=output.read_bytes()
            result=self.run_harness(output=output)
            self.assertNotEqual(result.returncode,0)
            self.assertEqual(before,output.read_bytes())


if __name__=='__main__':
    unittest.main()
