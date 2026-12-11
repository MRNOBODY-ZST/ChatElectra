import unittest

from gerber_drawing_signature import drawing_signature


PLOT = b"""G04 EasyEDA Pro v4.1.128, 2026-12-10 08:00:03*
%FSLAX45Y45*%
%MOMM*%
%ADD10C,0.2*%
%ADD11C,0.3*%
G54D10*
G01X010000Y010000D03*
M02*
"""


class DrawingSignatureTests(unittest.TestCase):
    def test_unused_definition_number_and_time(self):
        other = PLOT.replace(b"08:00:03", b"20:10:01").replace(b"D10", b"D21").replace(b"0.3*", b"0.5*")
        self.assertEqual(drawing_signature(PLOT)["sha256"], drawing_signature(other)["sha256"])
        self.assertNotEqual(drawing_signature(PLOT)["unusedDefinitions"], drawing_signature(other)["unusedDefinitions"])

    def test_used_definition_and_drawing_must_match(self):
        for source, target in ((b"0.2*", b"0.4*"), (b"Y010000", b"Y010001"), (b"D03*", b"D01*")):
            with self.subTest(source=source):
                self.assertNotEqual(drawing_signature(PLOT)["sha256"], drawing_signature(PLOT.replace(source,target))["sha256"])

    def test_unrecognized_undefined_or_duplicate_use_is_rejected(self):
        for old, new in ((b"G54D10", b"G54D18"), (b"G54D10", b"G01X10D10"), (b"ADD11",b"ADD10"),
                         (b"G54D10",b"%ABD10*%\nG54D10")):
            with self.subTest(new=new), self.assertRaises(ValueError):
                drawing_signature(PLOT.replace(old,new))
