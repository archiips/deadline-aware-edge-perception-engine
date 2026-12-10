"""Verify detection and placement validation without a GPU."""
import unittest

from compare_backends import node_placement, parity


def detection(frame, category, offset=0, confidence=.5):
    return {"type": "detection", "frame_id": str(frame), "class_id": str(category),
            "x1": str(10 + offset), "y1": "20", "x2": str(110 + offset), "y2": "120",
            "confidence": str(confidence)}


class ComparisonTests(unittest.TestCase):
    def test_parity_uses_frame_and_class(self):
        cpu = [detection(0, 2), detection(1, 5)]
        self.assertTrue(parity(cpu, [detection(0, 2, 1, .501), detection(1, 5)])["passed"])
        for wrong in (detection(1, 2), detection(0, 3), detection(0, 2, 20), detection(0, 2, 0, .52)):
            with self.subTest(wrong=wrong):
                self.assertFalse(parity(cpu, [wrong, detection(1, 5)])["passed"])

    def test_placement_uses_only_provider_tagged_node_events(self):
        events = [
            {"cat": "Session", "args": {"provider": "ignored", "op_name": "Conv"}},
            {"cat": "Node", "args": {"provider": "CUDAExecutionProvider", "op_name": "Conv"}},
            {"cat": "Node", "args": {"provider": "CPUExecutionProvider", "op_name": "Shape"}},
            {"cat": "Node", "args": {}},
        ]
        self.assertEqual(node_placement(events),
                         {"CPUExecutionProvider": {"Shape": 1}, "CUDAExecutionProvider": {"Conv": 1}})


if __name__ == "__main__":
    unittest.main()
