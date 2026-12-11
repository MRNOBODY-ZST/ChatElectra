from collections import Counter
import re
import unittest

from prepare_qwiic_explicit_lands import expand_lands, frozen_input


class QwiicInputTests(unittest.TestCase):
    def test_reversing_only_eight_attributes_recovers_each_frozen_input(self):
        for masked in (False, True):
            with self.subTest(masked=masked):
                raw = frozen_input(masked)
                expanded, changes = expand_lands(raw)
                self.assertEqual(Counter(c["diameterMm"] for c in changes), {0.8636:6, 3.116:2})
                restored, removed = re.subn(rb' diameter="(?:0\.8636|3\.116)"(?=/>)', b"", expanded)
                self.assertEqual(removed, 8)
                self.assertEqual(restored, raw)

    def test_does_not_edit_a_package_shared_with_another_instance(self):
        raw = frozen_input(False)
        j7 = re.search(rb'<element name="J7".*?</element>', raw, re.S).group()
        shared = raw.replace(j7, j7 + j7.replace(b'name="J7"', b'name="OTHER"', 1))
        with self.assertRaisesRegex(ValueError, "additional instances"):
            expand_lands(shared)

    def test_explicit_diameter_or_different_layer_rules_stop_expansion(self):
        raw = frozen_input(False)
        old = b'<pad name="M1" x="-5.55" y="0" drill="2.1" stop="no"/>'
        with self.assertRaisesRegex(ValueError, "automatic round pad"):
            expand_lands(raw.replace(old, old[:-2] + b' diameter="3.0"/>'))
        with self.assertRaisesRegex(ValueError, "different outer-layer"):
            expand_lands(raw.replace(b'rlMinPadBottom" value="7mil"', b'rlMinPadBottom" value="8mil"'))


if __name__ == "__main__":
    unittest.main()
