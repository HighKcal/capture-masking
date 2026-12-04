"""LABEL03 source erasure, defaults and presentation integrity; no model/UI IO."""
import copy
import importlib.util
from pathlib import Path
import unittest
import numpy as np
from fixtures import core, four_types


class Pixels(unittest.TestCase):
    def test_default_label_erases_source_and_preserves_outside(self):
        doc=four_types(); ids=[c['id'] for c in doc.candidates]
        plan=core.build_plan(doc,ids,1,0)
        actual=core.render(doc,plan)
        explicit=core.render(doc,plan,core.type_labels.settings('type_label'))
        np.testing.assert_array_equal(actual,explicit)
        np.testing.assert_array_equal(actual[~plan.union],doc.rgb[~plan.union])
        changed=copy.deepcopy(doc); changed.rgb=doc.rgb.copy()
        changed.rgb[plan.union]=[123,45,67]
        changed.analysis['identity']['rgb_sha256']=core.rgb_hash(changed.rgb)
        changed.binding=changed.fingerprint()
        other=core.build_plan(changed,ids,1,0)
        np.testing.assert_array_equal(plan.union,other.union)
        np.testing.assert_array_equal(actual[plan.union],core.render(changed,other)[other.union])
        for y,x in [(0,0),tuple(np.argwhere(plan.union)[0])]:
            bad=actual.copy(); bad[y,x,0]^=1
            with self.assertRaises(core.BoundaryError):core.validate_pixels(doc,plan,bad)

    def test_black_comparison_renderer_is_not_current_user_output(self):
        s=core.Session(); s.begin_input(); s.accept_document(1,four_types())
        p=core.build_plan(s.doc,s.selected,1,s.revision); s.accept_plan(p)
        s.bind_presentation(); token=s.output_token()
        black=core.render(s.doc,p,core.type_labels.settings('black'))
        expected=s.doc.rgb.copy(); expected[p.union]=0
        np.testing.assert_array_equal(black,expected)
        with self.assertRaises(core.BoundaryError):s.accept_result(token,black)
        result=core.render(s.doc,p); s.accept_result(token,result)
        self.assertIs(s.result,result)
        with self.assertRaises(core.BoundaryError):s.accept_result(p.token,result)

    def test_old_version_and_changed_policy_cannot_validate_current_output(self):
        doc=four_types(); plan=core.build_plan(doc,[c['id'] for c in doc.candidates],1,0)
        current=core.type_labels.settings('type_label')
        for key,value in [('max_font_size',20),('preservation_font_cap',32),
                          ('reservation','none'),('padding',0),('layout_version','type-label-layout-v2')]:
            with self.subTest(key=key), self.assertRaises(core.type_labels.LabelError):
                core.render(doc,plan,dict(current,**{key:value}))
        spec=importlib.util.spec_from_file_location('previous_labels',Path(__file__).parent/'baseline/type_labels.py')
        previous=importlib.util.module_from_spec(spec); spec.loader.exec_module(previous)
        with self.assertRaises(core.type_labels.LabelError):core.render(doc,plan,previous.settings('type_label'))


if __name__=='__main__':unittest.main()
