import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from bridge import Queue, Rules, Worker, message_payload
from app import numeric_counter, rates, observations_text


def rules(mode="dry_run", direct=False):
    return Rules("TEXAMPLE","CEXAMPLE",frozenset({"UEXAMPLE","UEDITOR"}),mode,direct)


def event(**kw):
    return dict({"channel":"CEXAMPLE","user":"UEXAMPLE","ts":"1700000000.000100",
                 "text":"!ig\nSame mold.\n三つの表情。","files":[{"id":"FEXAMPLE"}]},**kw)


class Fake:
    def __init__(self):
        self.calls=[]
        self.fail_publish=False
        self.fail_advice=False
    def prepare(self,p): self.calls.append(("prepare",p))
    def container(self,p): self.calls.append(("container",p)); return "123"
    def publish(self,id):
        self.calls.append(("publish",id))
        if self.fail_publish: raise TimeoutError("test")
        return "456"
    def release(self): self.calls.append(("release",))
    def link(self,id): return "https://www.instagram.com/p/example/"
    def announce(self,p,text): self.calls.append(("announce",text))
    def previous(self,id): return [{"reach":100,"age_hours":30,"media_id":"234"}]
    def observe(self,id): return {"reach":500,"saved":12,"shares":2,"format":"image"}
    def advise(self,context):
        self.calls.append(("advice",context))
        if self.fail_advice: raise RuntimeError("test")
        return "次は写真の並びを変える"
    def caption(self,p):
        self.calls.append(("caption",p))
        return "未公開の文案A/B/C"


class Test(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.q=Queue(Path(self.tmp.name)/"queue.sqlite")
        self.fake=Fake()
        self.now=1700000000
    def enqueue(self,mode="dry_run"):
        p=message_payload(rules(mode),"TEXAMPLE",event())
        with patch("bridge.time.time",return_value=self.now):
            return p,self.q.post(p)
    def worker(self,mode):
        return Worker(rules(mode),self.q,self.fake,clock=lambda:self.now)
    def test_ignores_other_team_channel_user_bot_thread_and_edit(self):
        for e in [event(channel="COTHER"),event(user="UOTHER"),event(bot_id="BEXAMPLE"),
                  event(app_id="AEXAMPLE"),event(thread_ts="123.45"),event(subtype="message_changed")]:
            self.assertIsNone(message_payload(rules(),"TEXAMPLE",e))
        self.assertIsNone(message_payload(rules(),"TOTHER",event()))
    def test_marked_exact_and_explicit(self):
        self.assertEqual(message_payload(rules(),"TEXAMPLE",event())["caption"],"Same mold.\n三つの表情。")
        unmarked=event(text="Photo caption")
        self.assertIsNone(message_payload(rules(),"TEXAMPLE",unmarked))
        self.assertEqual(message_payload(rules(),"TEXAMPLE",unmarked,explicit=True)["caption"],"Photo caption")
        self.assertEqual(message_payload(rules(direct=True),"TEXAMPLE",unmarked)["caption"],"Photo caption")
    def test_plain_slack_escaping(self):
        p=message_payload(rules(),"TEXAMPLE",event(text="!ig\nA &amp; B <https://engineko.com/>"))
        self.assertEqual(p["caption"],"A & B https://engineko.com/")
    def test_reject_invalid_files_and_markup(self):
        for e in [event(files=[]),event(files=[{"id":"FEXAMPLE"}]*2),
                  event(text="!ig\n<@UEXAMPLE>"),event(text="!ig\n")]:
            with self.assertRaises(ValueError): message_payload(rules(),"TEXAMPLE",e)
    def test_dedup_source(self):
        p,new=self.enqueue()
        self.assertTrue(new)
        self.assertFalse(self.q.post(p))
        self.assertEqual(len(self.q.rows()),1)
    def test_dry_run_does_not_publish(self):
        self.enqueue()
        self.assertTrue(self.worker("dry_run").run_one())
        self.assertEqual(self.q.rows()[0]["state"],"dry_run")
        self.assertFalse(any(x[0] in ("publish","container") for x in self.fake.calls))
    def test_config_transition_does_not_publish_old_draft(self):
        self.enqueue()
        self.worker("live").run_one()
        self.assertEqual(self.q.rows()[0]["state"],"review")
        self.assertFalse(any(x[0]=="publish" for x in self.fake.calls))
    def test_publish_then_receipt_prior_and_timed_insight(self):
        self.enqueue("live")
        w=self.worker("live")
        w.run_one()
        self.assertEqual(self.q.rows()[0]["state"],"published")
        self.assertEqual(self.q.rows()[0]["media_id"],"456")
        self.assertEqual(len(self.q.rows()),6)
        w.run_one(); w.run_one()
        self.assertEqual([r["state"] for r in self.q.rows()[:3]],["published","done","done"])
        ctx=[x[1] for x in self.fake.calls if x[0]=="advice"][0]
        self.assertEqual(ctx["previous"][0]["age_hours"],30)
        self.now+=24*3600
        w.run_one()
        self.assertEqual(self.q.rows()[3]["state"],"done")
        self.assertEqual(len([x for x in self.fake.calls if x[0]=="publish"]),1)
    def test_timeout_never_retries(self):
        self.enqueue("live");self.fake.fail_publish=True
        w=self.worker("live")
        w.run_one()
        self.assertEqual(self.q.rows()[0]["state"],"uncertain")
        self.assertFalse(w.run_one())
        self.assertEqual(len([x for x in self.fake.calls if x[0]=="publish"]),1)
    def test_advice_failure_does_not_republish(self):
        self.enqueue("live")
        w=self.worker("live")
        w.run_one(); w.run_one()
        self.fake.fail_advice=True
        w.run_one()
        self.assertEqual(self.q.rows()[0]["state"],"published")
        self.assertEqual(self.q.rows()[2]["state"],"review")
        self.assertEqual(len([x for x in self.fake.calls if x[0]=="publish"]),1)
    def test_missed_window_never_backfills(self):
        self.enqueue("live")
        w=self.worker("live"); w.run_one();w.run_one();w.run_one()
        self.now+=30*3600
        w.run_one()
        self.assertEqual(self.q.rows()[3]["state"],"missed")
    def test_caption_never_publishes(self):
        self.q.enqueue("draft:1","caption",{"team":"TEXAMPLE","channel":"CEXAMPLE","user":"UEXAMPLE","files":["FEXAMPLE"],"facts":"白"},self.now)
        self.worker("dry_run").run_one()
        self.assertEqual(self.q.rows()[0]["state"],"done")
        self.assertFalse(any(x[0]=="publish" for x in self.fake.calls))
    def test_restart_in_publish_preserves_uncertainty(self):
        self.enqueue("live");self.q.state(1,"publishing",creation_id="123")
        self.q.recover()
        self.assertEqual(self.q.rows()[0]["state"],"uncertain")
        self.assertFalse(self.worker("live").run_one())
    def test_counters_missing_and_zero(self):
        self.assertEqual(numeric_counter({"data":[{"name":"reach","values":[{"value":0}]}]},"reach"),0)
        self.assertEqual(numeric_counter({"data":[{"name":"reach","total_value":{"value":10}}]},"reach"),10)
        self.assertIsNone(numeric_counter({"data":[]},"reach"))
        self.assertIsNone(rates({"reach":0,"saved":10})["saved"])
        self.assertIn("フォロー 未取得",observations_text({"reach":100}))


if __name__=="__main__":
    unittest.main()
