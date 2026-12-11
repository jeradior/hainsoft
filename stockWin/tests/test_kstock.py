import datetime as dt
import os
import sys
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
import kstock as k  # noqa: E402

NAVER = """
 [['날짜', '시가', '고가', '저가', '종가', '거래량', '외국인소진율'],
["20261209", 53500, 54000, 52900, 53800, 12345678, 50.5],
["20261210", 53900, 55100, 53700, 54900, 15000000, 50.6]
]
"""
FCHART = """<?xml version="1.0" encoding="EUC-KR" ?>
<protocol><chartdata symbol="005930" name="삼성전자" count="2" timeframe="day" precision="0" origintime="19900103">
<item data="20261209|53500|54000|52900|53800|12345678" />
<item data="20261210|53900|55100|53700|54900|15000000" />
</chartdata></protocol>"""
DAUM = {"data": [
    {"date": "2026-12-09 00:00:00", "openingPrice": 53500.0, "highPrice": 54000.0, "lowPrice": 52900.0,
     "tradePrice": 53800.0, "candleAccTradeVolume": 12345678},
    {"tradeDate": "20261210", "openingPrice": 53900, "highPrice": 55100, "lowPrice": 53700,
     "tradePrice": 54900, "candleAccTradeVolume": 15000000}]}
KIS = {"rt_cd": "0", "output2": [
    {"stck_bsop_date": "20261210", "stck_oprc": "53900", "stck_hgpr": "55100", "stck_lwpr": "53700",
     "stck_clpr": "54900", "acml_vol": "15000000"}]}
KIWOOM = {"return_code": 0, "stk_dt_pole_chart_qry": [
    {"dt": "20261210", "open_pric": "+53900", "high_pric": "+55100", "low_pric": "-53700",
     "cur_prc": "+54900", "trde_qty": "15000000"}]}
EXPECT_1210 = k.Bar("2026-12-10", 53900, 55100, 53700, 54900, 15000000)


class Parsers(unittest.TestCase):
    def test_naver(self):
        b = k.parse_naver_sise(NAVER)
        self.assertEqual(len(b), 2)
        self.assertEqual(b[1], EXPECT_1210)

    def test_fchart(self):
        self.assertEqual(k.parse_naver_fchart(FCHART)[1], EXPECT_1210)

    def test_daum(self):
        b = k.parse_daum(DAUM)
        self.assertEqual(b[0].date, "2026-12-09")
        self.assertEqual(b[1], EXPECT_1210)

    def test_kis(self):
        self.assertEqual(k.parse_kis(KIS), [EXPECT_1210])
        with self.assertRaises(k.SourceError):
            k.parse_kis({"rt_cd": "1", "msg_cd": "EGW00123", "msg1": "token expired"})

    def test_kiwoom_signs(self):
        self.assertEqual(k.parse_kiwoom(KIWOOM), [EXPECT_1210])


class RaceCompare(unittest.TestCase):
    def setUp(self):
        self.saved = dict(k.SOURCES)
        bars = k.parse_naver_sise(NAVER)

        def slow(*_):
            time.sleep(0.5)
            return bars

        def fast(*_):
            time.sleep(0.02)
            return bars

        def boom(*_):
            raise k.SourceError("down")

        def off(*_):
            b = list(bars)
            b[1] = k.Bar("2026-12-10", 53900, 55100, 53700, 54800, 1)
            return b

        k.SOURCES.update(slow=slow, fast=fast, boom=boom, off=off)
        self.s, self.e = dt.date(2026, 12, 1), dt.date(2026, 12, 10)

    def tearDown(self):
        k.SOURCES.clear()
        k.SOURCES.update(self.saved)

    def test_fastest_wins(self):
        t0 = time.perf_counter()
        src, bars, _, errs = k.race("005930", self.s, self.e, ["boom", "slow", "fast"])
        self.assertEqual(src, "fast")
        self.assertLess(time.perf_counter() - t0, 0.4)
        self.assertIn("boom", errs)
        self.assertEqual(bars[-1], EXPECT_1210)

    def test_all_fail(self):
        src, bars, _, errs = k.race("005930", self.s, self.e, ["boom"])
        self.assertIsNone(src)
        self.assertEqual(bars, [])

    def test_clip_range(self):
        _, bars, _, _ = k.race("005930", dt.date(2026, 12, 10), self.e, ["fast"])
        self.assertEqual([b.date for b in bars], ["2026-12-10"])

    def test_compare_detects_mismatch(self):
        _, _, errs, diffs = k.compare("005930", self.s, self.e, ["fast", "off", "boom"])
        self.assertIn("boom", errs)
        self.assertEqual(diffs, [{"date": "2026-12-10", "field": "close", "fast": 54900, "off": 54800}])


class Misc(unittest.TestCase):
    def test_num(self):
        self.assertEqual(k._num("+53,800"), 53800)
        self.assertEqual(k._num("-1200"), 1200)
        self.assertEqual(k._num(""), 0)

    def test_code_passthrough(self):
        orig = k._http
        self.addCleanup(setattr, k, "_http", orig)
        k._http = lambda *a, **kw: (_ for _ in ()).throw(OSError("offline"))
        self.assertEqual(k.resolve_code("005930")[0], "005930")
        self.assertEqual(k.resolve_code("0088M0")[0], "0088M0")

    def test_keyed_sources_skipped_without_env(self):
        for v in ("KIS_APP_KEY", "KIS_APP_SECRET", "KIWOOM_APP_KEY", "KIWOOM_SECRET_KEY"):
            os.environ.pop(v, None)
        self.assertEqual(k.available_sources(), ["naver", "daum", "naverx"])
        self.assertEqual(k.available_sources(raw=True), ["daum"])


if __name__ == "__main__":
    unittest.main()
