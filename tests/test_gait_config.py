import test_support  # isolate settings before importing application modules
import copy
import unittest
import config

class GaitMigration(unittest.TestCase):
    def test_ghosted_builtin_pack_upgrades_but_opt_out_persists(self):
        for path in ('/static/stage-media/gait-v2/manifest.json', '', '/custom.json'):
            old=copy.deepcopy(config.DEFAULTS);old['schema_version']=11;old['stage']['gait_manifest']=path
            new=config.migrate(old)
            self.assertEqual(new['stage']['gait_manifest'],config.DEFAULTS['stage']['gait_manifest'] if 'gait-v2' in path else path)
    def test_existing_builtin_motion_upgrades_without_touching_credentials(self):
        old=copy.deepcopy(config.DEFAULTS);old['schema_version']=10
        old['stage']['gait_manifest']='';old['ai']['openai_key']='keep-private'
        new=config.migrate(old)
        self.assertTrue(new['stage']['gait_manifest'])
        self.assertEqual(new['ai']['openai_key'],'keep-private')
    def test_custom_walks_are_not_overridden(self):
        old=copy.deepcopy(config.DEFAULTS);old['schema_version']=10;old['stage']['gait_manifest']=''
        next(a for a in old['actions'] if a['id']=='dafeiyu_walk_left')['url']='/my-walk.webm'
        self.assertEqual(config.migrate(old)['stage']['gait_manifest'],'')
    def test_explicit_disable_and_custom_manifest_persist(self):
        for path in ('','/my-pack.json'):
            old=copy.deepcopy(config.DEFAULTS);old['stage']['gait_manifest']=path
            self.assertEqual(config.migrate(old)['stage']['gait_manifest'],path)
