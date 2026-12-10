"""Known-accounting fixture for the benchmark reducer."""
import unittest

from benchmark import analyze_trace, offset_ns, workload_matrix


class BenchmarkTests(unittest.TestCase):
    workload = {"fps": 100, "frames": 4, "deadline_ms": 15, "capacity": 1}
    trace = """frame_id,release_ms,deadline_ms,admission_ms,dispatch_ms,terminal_ms,outcome,detections
0,0,15,0,0,15,on_time,0
1,10,25,10,15,27,late,1
2,20,35,,,30,source_miss,
3,30,45,30,,30,queue_full,
"""
    logs = "frames=4 queue_peak=1 slot_peak=3 peak_rss_bytes=1024\n"

    def test_reducer(self):
        stats = analyze_trace(self.trace, self.logs, self.workload, "fifo")
        self.assertEqual(stats["on_time_per_s"], 25)
        self.assertEqual(stats["coverage"], 0.25)
        self.assertEqual(stats["counts"], {"late": 1, "on_time": 1, "queue_full": 1, "source_miss": 1})
        self.assertEqual(stats["p99_ms"], 17)
        self.assertEqual(stats["peak_rss_bytes"], 1024)

    def test_rejects_invalid_trace(self):
        for old, new in (("1,10,25", "0,10,25"), ("15,on_time", "15,late"), ("frames=4", "frames=3"),
                         ("30,queue_full", "30,pending"), ("15,on_time", "nan,on_time")):
            with self.subTest(old=old), self.assertRaises(ValueError):
                analyze_trace(self.trace.replace(old, new), self.logs.replace(old, new), self.workload, "fifo")

    def test_burst_window(self):
        workload = {"fps": 20, "burst": {"start": 2, "count": 3, "fps": 100}}
        self.assertEqual([offset_ns(n, workload) for n in (0, 2, 3, 5, 6)],
                         [0, 100_000_000, 110_000_000, 130_000_000, 180_000_000])

    def test_workload_matrix(self):
        config = {"frames": 84, "deadline_ms": 70, "capacity": 4,
                  "load_factors": {"below": .6, "near": 1., "above": 1.65},
                  "burst": {"start": 24, "count": 36}, "sensitivity": {"deadline_ms": 45, "capacity": 1}}
        matrix = workload_matrix(config, 40)
        self.assertEqual([item["fps"] for item in matrix[:3]], [24, 40, 66])
        self.assertEqual(matrix[3]["burst"]["fps"], 66)
        self.assertEqual([item["deadline_ms"] for item in matrix[-2:]], [45, 70])
        self.assertEqual([item["capacity"] for item in matrix[-2:]], [4, 1])


if __name__ == "__main__":
    unittest.main()
