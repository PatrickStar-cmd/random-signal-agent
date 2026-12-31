"""Check concept links against the lab's live blocks, presets and fault definitions."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src import communications as comm, knowledge_atlas as atlas


class KnowledgeAtlasTests(unittest.TestCase):
    data = atlas.catalog()
    nodes = {n['id']: n for n in data['nodes']}

    def test_graph(self):
        self.assertGreaterEqual(len(self.nodes), 120)
        self.assertEqual(len(self.data['domains']), 10)
        seen, pending = set(), ['qpsk']
        while pending:
            key = pending.pop()
            if key in seen:
                continue
            node = self.nodes[key]
            seen.add(key)
            self.assertTrue(all(node[field] for field in ('formula', 'aliases', 'summary', 'experiment', 'blocks')))
            self.assertNotIn('\u00b7', str(node))
            for term in node['aliases']:
                self.assertEqual(term.count('('), term.count(')'))
            self.assertNotIn(key, node['related'])
            for neighbor in node['related']:
                self.assertIn(key, self.nodes[neighbor]['related'])
                pending.append(neighbor)
        self.assertEqual(seen, self.nodes.keys())

    def test_block_and_preset_links(self):
        kinds = {key for n in self.nodes.values() for key in n['blocks']}
        self.assertEqual(kinds, comm.BLOCKS.keys() - {'sink'})
        self.assertEqual(len(kinds), 254)
        self.assertEqual({p for n in self.nodes.values() for p in n['presets']}, comm.PRESETS.keys())
        for key, node in self.nodes.items():
            self.assertEqual(node['preset'], node['presets'][0])
            for preset in node['presets']:
                actual = {block['kind'] for block in comm.PRESETS[preset]['program']['blocks']}
                self.assertTrue(actual.intersection(node['blocks']), (key, preset))
        self.assertIn('mod_qpsk', self.nodes['qpsk']['blocks'])

    def test_fault_links(self):
        faults = {f for n in self.nodes.values() for f in n['faults']}
        self.assertEqual(faults, self.data['faults'].keys())
        self.assertEqual(len(faults), 15)
        self.assertIn('frequency', self.nodes['qpsk']['faults'])
        self.assertIn('coding', self.nodes['hamming']['faults'])
        for f in faults:
            self.assertTrue(set(self.data['faults'][f]['instruments']) <= self.data['instruments'].keys())


if __name__ == '__main__':
    unittest.main()
