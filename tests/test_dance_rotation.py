import test_support  # isolate settings before importing application modules
import copy
import unittest
import config
from action_library import ActionLibrary

class DanceRotationTests(unittest.TestCase):
    def setUp(self):
        self.base=copy.deepcopy(next(a for a in config.DEFAULTS['actions'] if a['id']=='dafeiyu_dance'))
        self.rules=[self.base]+[dict(self.base,id='dafeiyu_dance_'+k,url='/static/stage-media/dance-'+k+'.webm',keywords='') for k in ('step','wave')]

    def test_generic_dance_cycles_and_preview_does_not_consume_turn(self):
        lib=ActionLibrary();lib.match(self.rules,'跳舞',commit=False)
        chosen=[lib.choose(self.rules,'跳舞','',cooldowns=False)['id'] for _ in range(4)]
        self.assertEqual(chosen,['dafeiyu_dance','dafeiyu_dance_step','dafeiyu_dance_wave','dafeiyu_dance'])

    def test_disabled_and_custom_actions_are_preserved(self):
        lib=ActionLibrary();self.rules[1]['enabled']=False
        self.assertEqual([lib.rotate_dance(self.rules,self.base)['id'] for _ in range(3)],['dafeiyu_dance','dafeiyu_dance_wave','dafeiyu_dance'])
        custom=dict(self.base,url='/media/actions/'+'a'*32+'.webm')
        self.assertEqual(lib.rotate_dance(self.rules,custom),custom)
        self.assertEqual(lib.rotate_dance(self.rules,self.rules[2]),self.rules[2])

    def test_cooldown_still_applies_to_generic_trigger(self):
        lib=ActionLibrary();self.assertIsNotNone(lib.choose(self.rules,'跳舞',''))
        self.assertIsNone(lib.choose(self.rules,'跳舞',''))
