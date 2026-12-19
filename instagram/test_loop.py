"""Offline regression tests. All numbers and IDs here are fictitious."""
import datetime as dt
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import loop


class TestLoop(unittest.TestCase):
    def setUp(self):
        self.rows=loop.demo()
        self.p=self.rows[-1]

    def test_corpus(self):
        summary=loop.analyze()
        self.assertEqual(summary["n"],544)
        self.assertEqual(summary["direct"],90)
        self.assertEqual(summary["with_metric"],172)
        self.assertEqual(summary["briefs"],30)

    def test_windows(self):
        pub=self.p["published"]
        for hour,expected in [(23,None),(24,24),(26,None),(74,72),(168,168),(174,None)]:
            obs=(loop.stamp(pub)+dt.timedelta(hours=hour)).isoformat()
            self.assertEqual(loop.window(pub,obs),expected)

    def test_notice(self):
        s=loop.score(self.p,self.rows)
        self.assertEqual(s["n"],8)
        self.assertAlmostEqual(s["lift"],2.25)
        msg=loop.explain(self.p,self.rows)
        for token in ["リーチ 500","保存 18","シェア 4","閲覧 720","3.60%","1.60%","2.25倍"]:
            self.assertIn(token,msg)

    def test_dedupe(self):
        self.assertEqual(len(loop.clean(self.rows*2)),9)
        with self.assertRaises(ValueError):
            loop.clean(self.rows+[dict(self.p,format="image")])

    def test_cohort(self):
        for changes in [dict(mode="paid"),dict(format="image"),dict(account="another"),dict(mode="trial"),
                        dict(observed="2026-12-12T09:00:00+00:00")]:
            self.assertEqual(loop.score(dict(self.p,**changes),self.rows)["n"],0)
        self.assertEqual(loop.score(self.p,self.rows[1:])["status"],"基準を収集中")

    def test_missing(self):
        self.assertIsNone(loop.value(dict(self.p,reach=0),"save"))
        self.assertIsNone(loop.value(dict(self.p,shares=None),"share"))
        self.assertEqual(loop.value(dict(self.p,saved=0),"save"),0)
        self.assertIsNone(loop.score(self.p,[dict(p,saved=0) for p in self.rows])["lift"])
        self.assertNotEqual(loop.score(dict(self.p,reach=85),self.rows)["status"],"反響候補")
        with self.assertRaises(ValueError):
            loop.validate(dict(self.p,shares=-1))

    def test_reviews(self):
        item=dict(draft="d1",reviewer="r1",account="example",format="image",hook="pair",brand=4,
                  specific=5,send=2,reason="proof",decision="revise",time="2026-12-01T18:00:00+09:00")
        b=dict(item,decision="adopt",time="2026-12-01T19:00:00+09:00")
        out=loop.decisions([item,b,dict(item,draft="d2",decision="reject")])
        self.assertEqual((out[0]["n"],out[0]["adoption"]),(2,0.5))
        self.assertEqual(loop.trials(self.rows)[0]["n_B"],4)
        self.assertEqual(loop.by_hook(self.rows)[0]["n"],9)

    @patch.dict(os.environ,IG_VERSION="v1.0",IG_TOKEN_EXAMPLE="demo")
    def test_collection(self):
        plan={k:v for k,v in self.p.items() if k not in loop.METRICS and k!="observed"}
        plan["token_env"]="IG_TOKEN_EXAMPLE"
        resp=[{"username":"example","timestamp":plan["published"]},
              {"data":[{"name":"reach","values":[{"value":500}]},{"name":"saved","total_value":{"value":18}}]}]
        with TemporaryDirectory() as base,patch("loop.api",side_effect=resp) as api:
            dst=Path(base)/"samples"
            self.assertEqual(loop.pull([plan,plan],[],self.p["observed"],dst),0)
            result=loop.read(dst)
            self.assertEqual(len(result),1)
            self.assertEqual(result[0]["saved"],18)
            self.assertNotIn("token_env",result[0])
            self.assertEqual(loop.pull([plan],result,self.p["observed"],dst),0)
            self.assertEqual(api.call_count,2)

    @patch.dict(os.environ,SLACK_RECIPIENT="U12345678",SLACK_BOT_TOKEN="example")
    def test_delivery(self):
        responses=[{"channel":{"id":"D12345678"}},{"ok":True,"ts":"1.11"}]
        with TemporaryDirectory() as base,patch("loop.api",side_effect=responses) as api:
            root=Path(base)
            self.assertFalse(loop.notify(self.rows[0],self.rows,root))
            self.assertTrue(loop.notify(self.p,self.rows,root))
            self.assertFalse(loop.notify(self.p,self.rows,root))
            self.assertEqual(api.call_count,2)

    @patch.dict(os.environ,SLACK_RECIPIENT="U12345678",SLACK_BOT_TOKEN="example")
    def test_unknown_result(self):
        responses=[{"channel":{"id":"D12345678"}},RuntimeError("timeout")]
        with TemporaryDirectory() as base,patch("loop.api",side_effect=responses) as api:
            with self.assertRaises(RuntimeError):
                loop.notify(self.p,self.rows,Path(base))
            self.assertFalse(loop.notify(self.p,self.rows,Path(base)))
            self.assertEqual(api.call_count,2)


if __name__=="__main__":
    unittest.main()
