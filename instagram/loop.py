"""ENGINEKO Instagram observation and reporting. Standard library, Python 3.10+."""
import argparse
import collections
import datetime as dt
import json
import os
import re
import statistics
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
UTC = dt.timezone.utc
WINDOWS = {24: 2, 72: 3, 168: 6}
METRICS = ("reach", "saved", "shares", "views", "likes", "comments")
LABEL = {"reach": "リーチ", "save": "保存率", "share": "シェア率"}
NEXT = {"reach": "次は最初の画角だけを替え、到達の広がりを再確認。",
        "save": "次は比較写真の並びだけを替え、見返したい構成を確認。",
        "share": "次は贈る相手を想起させる一行と情景描写を比較。"}
FORMATS = ("reel", "carousel", "image")
MODES = ("organic", "trial", "paid", "collab")
KEY = re.compile(r"[a-zA-Z0-9_.-]{1,64}")
HANDLE = re.compile(r"[a-z0-9_.]{1,30}")


def read(file):
    with Path(file).open(encoding="utf-8-sig") as f:
        return [json.loads(s) for s in f if s.strip()]


def append(file, row):
    with file.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def stamp(s):
    t = dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
    require(t.tzinfo is not None, "時刻に +09:00 等のオフセットが必要です")
    return t.astimezone(UTC)


def window(published, observed):
    age = (stamp(observed) - stamp(published)).total_seconds() / 3600
    return next((h for h, width in WINDOWS.items() if h <= age < h + width), None)


def validate(r):
    require(HANDLE.fullmatch(r["account"]) and KEY.fullmatch(r["post"]), "invalid account or post")
    require(r["format"] in FORMATS and r["mode"] in MODES, "invalid format or mode")
    require(r["kpi"] in LABEL and KEY.fullmatch(r["hook"]), "invalid kpi or hook")
    require(r.get("variant") in ("A", "B", "-") and KEY.fullmatch(r["test"]), "invalid trial")
    require(r["variant"] == "-" or r["test"] != "-", "supply test id")
    require(r.get("url") is None or re.fullmatch(
        r"https://www\.instagram\.com/(?:[a-z0-9_.]+/)?(?:p|reel)/[\w-]+/?", r["url"]), "invalid url")
    stamp(r["published"])
    if "observed" in r:
        require(window(r["published"], r["observed"]) is not None, "outside observation window")
        for k in METRICS:
            v = r.get(k)
            require(v is None or type(v) is int and v >= 0, "invalid counter " + k)
    return r


def clean(rows):
    unique, meta = {}, {}
    for r in sorted(rows, key=lambda x: stamp(x["observed"])):
        validate(r)
        base = (r["account"], r["post"])
        fixed = (stamp(r["published"]), *(r[k] for k in ("format", "mode", "kpi", "test", "variant", "hook")))
        require(meta.setdefault(base, fixed) == fixed, "conflicting post metadata")
        key = base + (window(r["published"], r["observed"]),)
        unique.setdefault(key, r)
    return list(unique.values())


def cohort(r):
    return (r["account"], r["format"], r["mode"], window(r["published"], r["observed"]))


def value(r, kpi):
    reach = r.get("reach")
    if not reach:
        return None
    if kpi == "reach":
        return reach
    n = r.get({"save": "saved", "share": "shares"}[kpi])
    return None if n is None else n / reach


def show(v, k):
    if v is None:
        return "未取得"
    return f"{v:,}" if k == "reach" else f"{v:.2%}"


def score(r, history):
    k = r["kpi"]
    v = value(r, k)
    ordered = sorted(history, key=lambda x: stamp(x["published"]), reverse=True)
    base = [value(p, k) for p in ordered if cohort(p) == cohort(r)
            and stamp(p["published"]) < stamp(r["published"])
            and stamp(p["observed"]) < stamp(r["observed"])
            and p["post"] != r["post"] and value(p, k) is not None][:20]
    median = statistics.median(base) if base else None
    ratio = v / median if median and v is not None else None
    count = r.get({"reach": "reach", "save": "saved", "share": "shares"}[k])
    if v is None:
        status = "欠測・分母なし"
    elif len(base) < 8:
        status = "基準を収集中"
    elif not median:
        status = "中央値ゼロ・倍率保留"
    elif r["reach"] < 100 or count < 5:
        status = "少数のため保留"
    elif ratio >= 1.5:
        status = "反響候補"
    else:
        status = "経過観察"
    return dict(n=len(base), baseline=median, actual=v, lift=ratio, status=status)


def explain(row, history):
    s = score(row, history)
    k = row["kpi"]
    h = cohort(row)[-1]
    ratio = f'{s["lift"]:.2f}倍' if s["lift"] is not None and s["n"] >= 8 else "倍率保留"
    why = {"reach": "届いたアカウント数。再生回数とは別に集計。",
           "save": "届いたアカウント数に対する保存数。見返す意向の手がかり。",
           "share": "届いたアカウント数に対するシェア数。誰かに伝える動きの手がかり。"}[k]
    counts = " ／ ".join(f'{label} {row.get(key) if row.get(key) is not None else "未取得"}'
                       for key, label in [("reach","リーチ"),("saved","保存"),("shares","シェア"),("views","閲覧")])
    action = NEXT[k] if s["status"] == "反響候補" else "同じ形式・観測時点で記録を続ける。"
    return "\n".join([f'ENGINEKO ｜ {s["status"]} ｜ {h}時間時点',
        f'@{row["account"]} ／ {row["format"]} ／ {row["mode"]} ／ {row["test"]} {row["variant"]} ／ {row["hook"]}',
        counts, f'{LABEL[k]} {show(s["actual"], k)}  同アカウント・同形式・同配信区分の過去{s["n"]}件の中央値 {show(s["baseline"],k)}（{ratio}）',
        why, action, row.get("url") or row["post"]])


def trials(history):
    groups = collections.defaultdict(lambda: {"A": [], "B": []})
    for r in history:
        v = value(r, r["kpi"])
        if v is not None and r["variant"] != "-":
            groups[cohort(r) + (r["test"], r["kpi"])][r["variant"]].append(v)
    out = []
    for (account, fmt, mode, hours, test, k), variants in sorted(groups.items()):
        a, b = variants["A"], variants["B"]
        diff = statistics.median(b) - statistics.median(a) if a and b else None
        out.append(dict(account=account, format=fmt, mode=mode, hours=hours, test=test, kpi=k,
                        n_A=len(a), n_B=len(b), median_A=statistics.median(a) if a else None,
                        median_B=statistics.median(b) if b else None, B_minus_A=diff,
                        assessment="再検証用の記述値" if min(len(a),len(b))>=4 else "比較保留"))
    return out


def by_hook(rows):
    groups = collections.defaultdict(list)
    for r in rows:
        v = value(r, r["kpi"])
        if v is not None:
            groups[cohort(r) + (r["kpi"], r["hook"])].append(v)
    return [dict(account=a, format=f, mode=m, hours=h, kpi=k, hook=hook,
                 n=len(v), median=statistics.median(v), caution="探索値")
            for (a,f,m,h,k,hook), v in sorted(groups.items())]


def decisions(rows):
    # One latest decision per draft per reviewer. A revised caption is a new draft.
    latest = {}
    for r in sorted(rows, key=lambda x: stamp(x["time"])):
        require(all(KEY.fullmatch(r[k]) for k in ("draft","reviewer","hook","reason","account","format")),
                "use aliases for reviews")
        require(r["decision"] in ("adopt","revise","reject"), "invalid decision")
        require(r["format"] in FORMATS, "invalid format")
        require(all(type(r[k]) is int and 1 <= r[k] <= 5 for k in ("brand","specific","send")), "score 1..5")
        latest[r["account"], r["draft"], r["reviewer"]] = r
    grouped = collections.defaultdict(list)
    for r in latest.values():
        grouped[r["account"], r["format"], r["reviewer"], r["hook"]].append(r)
    out = []
    for (account, fmt, reviewer, hook), items in grouped.items():
        c = collections.Counter(x["decision"] for x in items)
        n = len(items)
        out.append(dict(account=account, format=fmt, reviewer=reviewer, hook=hook, n=n,
                        counts=dict(c), adoption=c["adopt"]/n, revision=c["revise"]/n, rejection=c["reject"]/n,
                        means={k:round(statistics.mean(x[k] for x in items),2) for k in ("brand","specific","send")},
                        reasons=dict(collections.Counter(x["reason"] for x in items)),
                        caution="少数" if n<5 else "編集判断のみ"))
    return out


def api(url, token, payload=None):
    body = json.dumps(payload, ensure_ascii=False).encode() if payload is not None else None
    req = urllib.request.Request(url, data=body, headers={"Authorization": "Bearer " + token,
                                                       "Content-Type": "application/json; charset=utf-8"})
    try:
        with urllib.request.urlopen(req, timeout=15) as res:
            data = json.load(res)
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"HTTP {e.code}。接続権限・項目名を確認") from None
    except (OSError, ValueError):
        raise RuntimeError("応答不明。送信結果の確認後に再試行") from None
    if "error" in data or data.get("ok") is False:
        raise RuntimeError("API refused request")
    return data


def pull(plan, past, now, output):
    # Request only registered professional media, never search personal accounts.
    ids = {(r["account"], r["post"], cohort(r)[-1]) for r in past}
    failures = 0
    for item in plan:
        validate(item)
        h = window(item["published"], now)
        key = (item["account"], item["post"], h)
        if not h or key in ids:
            continue
        version = os.environ["IG_VERSION"]
        require(re.fullmatch(r'v[0-9]+\.[0-9]+',version), "invalid API version")
        require(item["post"].isdigit() and re.fullmatch(r"IG_TOKEN_[A-Z0-9_]+",item["token_env"]), "invalid media id or env")
        root = "https://graph.instagram.com/" + version + "/" + item["post"]
        token = os.environ[item["token_env"]]
        try:
            meta = api(root+"?fields=username,timestamp", token)
            require(meta["username"].lower()==item["account"] and
                    abs((stamp(meta["timestamp"])-stamp(item["published"])).total_seconds())<60,
                    "API account or time mismatch")
            metrics = api(root + "/insights?metric=" + ",".join(METRICS), token)
            counts = {}
            for m in metrics["data"]:
                if m.get("name") in METRICS:
                    values = m.get("values") or [{}]
                    counts[m["name"]] = values[-1].get("value", m.get("total_value",{}).get("value"))
            require(counts.get("reach") is not None, "no reach, retry within window")
            row = {k:v for k,v in item.items() if k in
                   ("post","account","test","variant","format","mode","kpi","published","url","hook")}
            row.update(counts, observed=now)
            append(output, validate(row))
            ids.add(key)
        except (RuntimeError, ValueError, KeyError) as e:
            print("取得保留", key, str(e), file=sys.stderr)
            failures += 1
    return failures

def notify(row, history, state):
    # Send only a fresh hit. A pending marker protects against duplicate delivery after timeout.
    if score(row,history)["status"] != "反響候補":
        return False
    target=os.environ["SLACK_RECIPIENT"]
    require(re.fullmatch("[UW][A-Z0-9]{7,}", target), "set exactly one Slack member ID")
    state.mkdir(parents=True,exist_ok=True)
    flag=state / f'{target}--{row["account"]}--{row["post"]}--{cohort(row)[-1]}.json'
    if flag.exists():
        return False
    token=os.environ["SLACK_BOT_TOKEN"]
    dm=api("https://slack.com/api/conversations.open", token, {"users":target})["channel"]["id"]
    require(re.fullmatch("D[A-Z0-9]+",dm), "DM only")
    try:
        with flag.open("x") as f:
            json.dump({"pending":True},f)
    except FileExistsError:
        return False
    sent=api("https://slack.com/api/chat.postMessage", token,
             {"channel":dm,"text":explain(row,history),"unfurl_links":False,"unfurl_media":False,"mrkdwn":False})
    require(sent.get("ok") and sent.get("ts"), "check DM before retrying")
    flag.write_text(json.dumps({"ts":sent["ts"]}))
    return True


def analyze():
    posts=read(ROOT/"posts.jsonl")
    ideas=read(ROOT/"briefs.jsonl")
    sources=json.loads((ROOT/"search.json").read_text(encoding="utf-8"))
    ids={x["id"] for x in posts}
    require(len(ids)==len(posts),"duplicate observation")
    links=[x.get("instagram") or x.get("original_candidate") for x in posts]
    require(len(set(links)-{None})==sum(bool(u) for u in links),"duplicate media")
    require(len(set(b["id"] for b in ideas))==len(ideas),"duplicate brief")
    for b in ideas:
        require(set(b["source_ids"])<=ids and b["kpi"] in LABEL and b["format"] in FORMATS,"bad brief")
    for p in posts:
        require(p["category"] in {"place","cat","toy","craft","folk","object"} and p["summary"],"bad post")
        require(p["source"].startswith("https://"),"bad source")
        require(all(x is None for x in (p["saves"],p["shares"],p["reach"])),"private stats")
        require(all(q < len(sources["archive_queries"]) for q in p.get("query_ids",[])),"missing query")
    def stats(group):
        return dict(n=len(group), accounts=len({x["account"] for x in group}),
                    direct=sum(bool(x["instagram"]) for x in group),
                    with_metric=sum(x["views"] is not None or x["likes"] is not None for x in group),
                    dated_2026=sum((x["published"] or "").startswith("2026") for x in group))
    cats={}
    for c in sorted({x["category"] for x in posts}):
        group=[x for x in posts if x["category"]==c]
        archive=[x["text_features"] for x in group if x["source_type"]=="archive"]
        cats[c]={**stats(group),"archive_n":len(archive),
                 "questions":sum(t["question"] for t in archive),"reposts":sum(t["repost"] for t in archive),
                 "tag_median":statistics.median(t["hashtags"] for t in archive)}
    tags={}
    for tag in sources["tags"]:
        group=[x for x in posts if x.get("tag")==tag]
        tags[tag]={"selected":len(group),"median_views":statistics.median(x["views"] for x in group),
                   "min":min(x["views"] for x in group),"max":max(x["views"] for x in group)}
    return {**stats(posts),"briefs":len(ideas),"types":dict(collections.Counter(x["source_type"] for x in posts)),
            "categories":cats,"tag_samples":tags}


def demo():
    t=dt.datetime(2026,12,1,9,tzinfo=UTC)
    rows=[]
    for i in range(9):
        day=t+dt.timedelta(days=i)
        rows.append(dict(account="example",post=str(900+i),published=day.isoformat(),
                         observed=(day+dt.timedelta(hours=24)).isoformat(),format="carousel",mode="organic",
                         hook="detail",test="T01",variant="AB"[i%2],kpi="save",reach=500,
                         saved=18 if i==8 else 8,shares=4,views=720))
    return clean(rows)


def main():
    args=argparse.ArgumentParser()
    args.add_argument("command",choices=["audit","find","demo","report","poll","judgments"])
    args.add_argument("--dir",type=Path,default=Path.home()/".engineko-ig")
    args.add_argument("--send",action="store_true")
    args.add_argument("--category")
    args.add_argument("--term")
    args.add_argument("--brief")
    a=args.parse_args()
    os.umask(0o077)
    def dump(x):
        print(json.dumps(x,ensure_ascii=False,indent=2))
    require(not a.send or a.command=="poll","--send only with poll")
    if a.command=="audit":
        dump(analyze())
        return
    if a.command=="find":
        posts=read(ROOT/"posts.jsonl")
        if a.brief:
            b=next((x for x in read(ROOT/"briefs.jsonl") if x["id"]==a.brief),None)
            require(b, "unknown brief")
            dump(b)
            posts=[x for x in posts if x["id"] in b["source_ids"]]
        dump([x for x in posts if (not a.category or x["category"]==a.category)
              and (not a.term or a.term in x["summary"] or a.term==x["account"])])
        return
    if a.command=="demo":
        rows=demo()
        print("架空例・送信なし\n"+explain(rows[-1],rows))
        return
    base=a.dir.resolve()
    require(not base.is_relative_to(ROOT.parent), "private data must be outside the repository")
    if a.command=="judgments":
        dump(decisions(read(base/"reviews.jsonl")))
        return
    base.mkdir(parents=True,exist_ok=True)
    file=base/"observations.jsonl"
    rows=clean(read(file)) if file.exists() else []
    now=dt.datetime.now(UTC)
    if a.command=="poll":
        errors=pull(read(base/"plan.jsonl"),rows,now.isoformat(),file)
        rows=clean(read(file)) if file.exists() else []
        for r in rows:
            if 0 <= (now-stamp(r["observed"])).total_seconds() < 7200:
                print(explain(r,rows))
                if a.send and notify(r,rows,base/"delivery"):
                    print("DM sent")
        if errors:
            raise SystemExit(1)
    else:
        dump({"comparisons":trials(rows),"by_hook":by_hook(rows),"observations":[
            dict(account=r["account"],post=r["post"],hours=cohort(r)[-1],hook=r["hook"],kpi=r["kpi"],
                 explanation=explain(r,rows), **score(r,rows)) for r in rows]})


if __name__=="__main__":
    try:
        main()
    except (ValueError, KeyError, RuntimeError, OSError, TypeError) as err:
        sys.exit(f"処理を保留しました。{err}")
