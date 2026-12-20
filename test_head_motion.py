import unittest

import numpy as np

from head_motion import Motion, direction


class MotionTest(unittest.TestCase):
    def test_landmarks(self):
        for nose, expected in [
            ((20, 10), "front"),
            ((20, 17), "down"),
            ((10, 10), "left"),
            ((30, 10), "right"),
        ]:
            pts = np.array([(10, 0), (30, 0), nose, (12, 20), (28, 20)])
            self.assertEqual(direction(pts), expected)
            self.assertIsNone(direction(pts / 2))

    def test_repeated(self):
        for seq in (
            "left front left",
            "right front right",
            "down front down front down",
        ):
            m = Motion()
            alerts = [m.update(i, "A1", p) for i, p in enumerate(seq.split() * 2)]
            self.assertEqual(
                [i for i, a in enumerate(alerts) if a], [len(seq.split()) - 1]
            )

    def test_no_alert(self):
        for seq in ("down down down down", "down front down", "left front right"):
            m = Motion()
            for i, p in enumerate(seq.split()):
                self.assertIsNone(m.update(i, "A1", p))
        for seat, stamp in [("A2", 2), ("A1", 6)]:
            m = Motion()
            m.update(0, "A1", "left")
            m.update(1, "A1", "front")
            self.assertIsNone(m.update(stamp, seat, "left"))
