"""Recipient-facing demo, independent of the developer's corpus and index."""
from importlib.util import find_spec
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

import atlas

HAS_MCP = find_spec('mcp') is not None and find_spec('tiktoken') is not None
SOURCE = Path(atlas.__file__).resolve().parent.parent
SCRIPT = SOURCE/'scripts/demo_w4.py'


@unittest.skipUnless(HAS_MCP, 'install Atlas MCP extra to run handoff demo tests')
class HandoffDemoTests(unittest.TestCase):
    def test_fresh_demo_runs_seven_tools_and_generates_usable_benchmark_cases(self):
        with TemporaryDirectory() as name:
            base=Path(name).resolve()
            output=base/'新的演示📄'
            reply=subprocess.run([sys.executable,'-I','-B',str(SCRIPT),'--output',str(output)],
                                 cwd=base,capture_output=True,timeout=45)
            self.assertEqual(reply.returncode,0,reply.stderr.decode(errors='replace'))
            self.assertEqual(json.loads(reply.stdout),{'success':True,'tools':7,'query_log_rows':7,'index_unchanged':True})
            data=json.loads((output/'results.json').read_text(encoding='utf-8'))
            self.assertTrue(data['synthetic'] and data['index_unchanged'])
            self.assertEqual(data['graph_source'],'atlas.relations.rebuild')
            self.assertEqual({c['tool'] for c in data['calls']},
                             {'map','locate','versions','expand','project','why','read'})
            self.assertNotEqual(data['ids']['older'],data['ids']['newer'])
            self.assertTrue(all(0<c['recounted_tokens']<=2000 for c in data['calls']))
            rows=json.loads((output/'query-log-sample.json').read_text(encoding='utf-8'))
            self.assertEqual(len(rows),7)
            self.assertTrue(all(set(row)=={'ts','tool','tokens','ms','encoding','status'} for row in rows))
            published=SOURCE/'examples/w4'
            self.assertEqual(json.loads((published/'tools.json').read_text(encoding='utf-8')),
                             json.loads((output/'tools.json').read_text(encoding='utf-8')))
            # Public examples must remain usable with the advertised contract.
            from jsonschema import Draft202012Validator
            import tiktoken
            enc=tiktoken.get_encoding('o200k_base')
            samples=json.loads((published/'responses.json').read_text(encoding='utf-8'))['calls']
            logged=json.loads((published/'query-log.json').read_text(encoding='utf-8'))
            schemas={s['name']:s['outputSchema'] for s in json.loads((output/'tools.json').read_text(encoding='utf-8'))['tools']}
            self.assertEqual(len(samples),7)
            self.assertEqual(len(logged),7)
            for sample,row in zip(samples,logged):
                Draft202012Validator(schemas[sample['tool']]).validate(sample['result'])
                canonical=json.dumps(sample['result'],ensure_ascii=False,sort_keys=True,separators=(',',':'))
                self.assertEqual(2*len(enc.encode_ordinary(canonical)),row['tokens'])
                self.assertEqual(row['tool'],sample['tool'])
                self.assertEqual(row['ms'],sample['result']['meta']['ms'])
            config=json.loads((output/'mcp-client.json').read_text(encoding='utf-8'))['mcpServers']['atlas']
            self.assertTrue(Path(config['command']).is_absolute())
            self.assertTrue(Path(config['args'][config['args'].index('--db')+1]).is_absolute())
            # The generated cases must work without editing IDs by hand.
            bench=subprocess.run([sys.executable,'-I','-B',str(SOURCE/'scripts/benchmark_mcp.py'),
                '--db',str(output/'atlas.sqlite'),'--cases',str(output/'benchmark-cases.json'),
                '--output',str(base/'bench.json'),'--query-log',str(base/'bench.sqlite'),
                '--repeats','1','--warmups','0','--threshold-ms','60000'],
                cwd=base,capture_output=True,timeout=45)
            self.assertEqual(bench.returncode,0,bench.stderr.decode(errors='replace'))
            self.assertTrue(json.loads((base/'bench.json').read_text())['success'])

    def test_existing_output_is_refused_without_changing_its_contents(self):
        with TemporaryDirectory() as name:
            output=Path(name).resolve()
            marker=output/'keep.txt'
            marker.write_bytes(b'KEEP_EXISTING_DATA')
            reply=subprocess.run([sys.executable,'-I','-B',str(SCRIPT),'--output',str(output)],
                                 cwd=output,capture_output=True,timeout=10)
            self.assertNotEqual(reply.returncode,0)
            self.assertEqual(marker.read_bytes(),b'KEEP_EXISTING_DATA')
            self.assertEqual([p.name for p in output.iterdir()],['keep.txt'])


if __name__=='__main__':
    unittest.main()
