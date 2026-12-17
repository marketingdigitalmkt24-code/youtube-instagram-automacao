import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'affiliate'))
from demo_scenes import board
from shorts_native import timed_segments


class DemoTest(unittest.TestCase):
    def test_steps_and_visuals(self):
        shots = set()
        for key in ['editar-mensagem-direct', 'link-na-bio', 'historico-pesquisa', 'agendar-post']:
            topic = {'id':'real-'+key}
            for platform in ['instagram','youtube','facebook']:
                segments = timed_segments(topic, platform)
                self.assertEqual([s['kind'] for s in segments], ['hook','step','step','step','cta'])
            for j,seg in enumerate(segments[1:-1]):
                self.assertIn(seg['show'],seg['say'])
                before,after=[board(topic,seg['show'],j,p).resize((84,64)).tobytes() for p in (.1,.95)]
                self.assertNotEqual(before,after)
                shots.add(after)
        self.assertEqual(len(shots),12)
