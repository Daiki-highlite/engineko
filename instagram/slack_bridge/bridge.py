"""Durable orchestration for ENGINEKO's Slack -> Instagram workflow.

The core has no network dependencies. Network adapters are supplied by app.py.
A publishing attempt is never automatically replayed after an ambiguous result.
"""
from __future__ import annotations

import dataclasses
import json
import re
import sqlite3
import time
from pathlib import Path
from typing import Protocol

IDENT = re.compile(r"^[A-Z][A-Z0-9]+$")
WINDOWS = {24: 2, 72: 3, 168: 6}


@dataclasses.dataclass(frozen=True)
class Rules:
    team: str
    channel: str
    users: frozenset[str]
    mode: str = "dry_run"
    direct: bool = False

    def __post_init__(self):
        if self.mode not in {"dry_run", "live"} or not self.users:
            raise ValueError("mode and user allowlist must be configured")
        if not all(IDENT.fullmatch(x) for x in (self.team, self.channel, *self.users)):
            raise ValueError("configure real Slack IDs privately")


def message_payload(rules: Rules, team: str, event: dict, *, explicit=False):
    """Accept only original top-level, caption + hosted file messages."""
    if (team != rules.team or event.get("channel") != rules.channel
            or event.get("user") not in rules.users or event.get("bot_id")
            or event.get("app_id") or event.get("thread_ts") or event.get("hidden")
            or event.get("subtype") not in (None, "file_share")):
        return None
    text = event.get("text", "")
    if not isinstance(text, str):
        return None
    if text.startswith("!ig\n"):
        # Only the explicit routing instruction is removed.
        text = text[len("!ig\n"):]
    elif not explicit and not rules.direct:
        return None
    files = event.get("files", [])
    if not isinstance(files, list) or not (1 <= len(files) <= 10):
        raise ValueError("写真1〜10枚を、完成文と同じメッセージで送ってください")
    ids = [f.get("id", "") for f in files]
    if len(set(ids)) != len(ids) or not all(IDENT.fullmatch(x) for x in ids):
        raise ValueError("SlackのファイルIDを確認できません")
    if not text.strip() or len(text) > 2200:
        raise ValueError("完成文は空欄を避け、2200文字以内にしてください")
    # Reject Slack-specific markup that cannot be reproduced literally as IG text.
    if re.search(r"<(?:[@#!]|https?://[^>]*\|)", text):
        raise ValueError("Slack固有のメンション・リンク表記は通常の文章に直してください")
    # Slack encodes these three characters in message events.
    text = re.sub(r"<(https?://[^<>|]+)>", r"\1", text)
    text = text.replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&")
    ts = event.get("ts", "")
    if not re.fullmatch(r"\d+\.\d+", ts):
        raise ValueError("invalid source message timestamp")
    return {"team": team, "channel": rules.channel, "ts": ts, "user": event["user"],
            "caption": text, "files": ids, "requested_mode": rules.mode}


class Ports(Protocol):
    def prepare(self, p: dict) -> None: ...
    def container(self, p: dict) -> str: ...
    def publish(self, creation_id: str) -> str: ...
    def announce(self, p: dict, text: str) -> None: ...
    def release(self) -> None: ...
    def link(self, media_id: str) -> str | None: ...
    def previous(self, media_id: str) -> list[dict]: ...
    def observe(self, media_id: str) -> dict: ...
    def advise(self, context: dict) -> str: ...
    def caption(self, p: dict) -> str: ...


class Queue:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        with self.db() as db:
            db.executescript("""
            PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS job(
                id INTEGER PRIMARY KEY, key TEXT NOT NULL UNIQUE, kind TEXT NOT NULL,
                payload TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'queued',
                due REAL NOT NULL, creation_id TEXT, media_id TEXT, error TEXT);
            CREATE TABLE IF NOT EXISTS observation(
                media_id TEXT NOT NULL, window INTEGER NOT NULL, data TEXT NOT NULL,
                PRIMARY KEY(media_id, window));
            """)
        path.chmod(0o600)

    def db(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        return db

    @staticmethod
    def _insert(db, key, kind, payload, due):
        return db.execute("INSERT OR IGNORE INTO job(key,kind,payload,due) VALUES(?,?,?,?)",
                          (key, kind, json.dumps(payload, ensure_ascii=False), due)).rowcount == 1

    def enqueue(self, key, kind, payload, due=None):
        with self.db() as db:
            return self._insert(db, key, kind, payload, time.time() if due is None else due)

    def post(self, p):
        return self.enqueue(f"publish:{p['team']}:{p['channel']}:{p['ts']}", "publish", p)

    def claim(self, now):
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            r = db.execute("SELECT * FROM job WHERE state='queued' AND due<=? ORDER BY due,id LIMIT 1",
                           (now,)).fetchone()
            if not r:
                return None
            db.execute("UPDATE job SET state='running' WHERE id=?", (r["id"],))
            return dict(r)

    def state(self, job_id, state, *, creation_id=None, media_id=None, error=None):
        with self.db() as db:
            db.execute("""UPDATE job SET state=?,creation_id=COALESCE(?,creation_id),
                          media_id=COALESCE(?,media_id),error=? WHERE id=?""",
                       (state, creation_id, media_id, error, job_id))

    def success(self, row, p, media_id, now):
        """Persist the media ID and schedule reading jobs atomically."""
        info = dict(p, media_id=media_id, published_at=now)
        with self.db() as db:
            db.execute("UPDATE job SET state='published',media_id=? WHERE id=?", (media_id, row["id"]))
            self._insert(db, row["key"] + ":receipt", "receipt", info, now)
            self._insert(db, row["key"] + ":previous", "previous", info, now)
            for h in WINDOWS:
                self._insert(db, row["key"] + f":{h}", "observe", dict(info, window=h), now + h*3600)

    def record(self, media_id, window, data):
        with self.db() as db:
            db.execute("INSERT OR IGNORE INTO observation VALUES(?,?,?)",
                       (media_id, window, json.dumps(data, ensure_ascii=False)))

    def history(self, media_id, window, format_):
        with self.db() as db:
            values = [json.loads(r["data"]) for r in db.execute(
                "SELECT data FROM observation WHERE window=? AND media_id<>? ORDER BY rowid", (window, media_id))]
        return [x for x in values if x.get("format") == format_ and x.get("mode") == "organic"][-20:]

    def caption_context(self):
        """Recent actual 72-hour examples; omit Slack IDs and unposted private drafts."""
        with self.db() as db:
            rows=db.execute("""SELECT job.payload,observation.data FROM job JOIN observation
              ON job.media_id=observation.media_id WHERE job.kind='publish' AND job.state='published'
              AND observation.window=72 ORDER BY observation.rowid DESC LIMIT 12""").fetchall()
        output=[]
        for row in rows:
            data=json.loads(row["data"])
            if data.get("mode")!="organic":
                continue
            output.append({"caption":json.loads(row["payload"])["caption"],
                           **{k:data.get(k) for k in ("format","reach","saved","shares","follows")}})
        return output

    def recover(self):
        """Run once at startup, only when no other worker is active."""
        with self.db() as db:
            db.execute("UPDATE job SET state='uncertain' WHERE state='publishing'")
            db.execute("UPDATE job SET state='review' WHERE state='running'")

    def rows(self):
        with self.db() as db:
            return [dict(r) for r in db.execute("SELECT * FROM job ORDER BY id")]


class Worker:
    def __init__(self, rules: Rules, queue: Queue, ports: Ports, clock=time.time):
        self.rules, self.queue, self.ports, self.clock = rules, queue, ports, clock

    def _notify(self, p, text):
        self.ports.announce(p, text)

    def run_one(self):
        row = self.queue.claim(self.clock())
        if row is None:
            return False
        p = json.loads(row["payload"])
        kind, jid = row["kind"], row["id"]
        crossing_publish = False
        try:
            # Re-check the current permission set before every publication.
            if p.get("team") != self.rules.team or p.get("channel") != self.rules.channel or p.get("user") not in self.rules.users:
                raise ValueError("scope changed")
            if kind == "publish":
                if p.get("requested_mode") != self.rules.mode or self.clock()-row["due"] > 24*3600:
                    raise ValueError("mode changed or stale submission")
                self.ports.prepare(p)
                if self.rules.mode == "dry_run":
                    self.queue.state(jid, "dry_run")
                    self._notify(p, "【テスト受付】写真・完成文を確認。Instagramには公開していません。")
                    return True
                creation = self.ports.container(p)
                if not creation:
                    raise ValueError("missing container")
                self.queue.state(jid, "publishing", creation_id=creation)
                crossing_publish = True
                media_id = self.ports.publish(creation)
                if not media_id:
                    raise ValueError("missing media id")
                self.queue.success(row, p, media_id, self.clock())
                crossing_publish = False
                try:
                    self.ports.release()
                except Exception:
                    pass  # Private staging bucket also has lifecycle expiration.
                return True
            if kind == "receipt":
                link = None
                try:
                    link = self.ports.link(p["media_id"])
                except Exception:
                    pass
                self._notify(p, f"✅ Instagramの公開に成功（media ID {p['media_id']}）" + (f"\n{link}" if link else "") + "\n直前投稿の分析を続けます。")
            elif kind == "previous":
                prior = self.ports.previous(p["media_id"])
                context = {"reason": "previous", "previous": prior, "new_caption": p["caption"],
                           "note": "直前の投稿は現在の累計値。投稿経過時間の違いを明記し、同条件と見なさない。"}
                self._notify(p, self.ports.advise(context))
            elif kind == "observe":
                h = p["window"]
                age = (self.clock()-p["published_at"])/3600
                if not h <= age < h + WINDOWS[h]:
                    self.queue.state(jid, "missed")
                    return True
                data = dict(self.ports.observe(p["media_id"]), window=h,
                            media_id=p["media_id"], observed_at=self.clock(),
                            mode="organic")
                self.queue.record(p["media_id"], h, data)
                base = self.queue.history(p["media_id"], h, data.get("format"))
                # Paid/collaborative/manual changes are excluded by operator before comparison.
                self._notify(p, self.ports.advise({"reason": "observation", "current": data,
                            "history": base, "note": "同形式・同経過窓の参考値。広告・共同投稿の混入は管理台帳で除外。8件未満は倍率判定保留。"}))
            elif kind == "caption":
                self._notify(p, self.ports.caption(dict(p, own_72h_examples=self.queue.caption_context())))
            else:
                raise ValueError("unknown job type")
            self.queue.state(jid, "done")
        except Exception as e:
            # Exception strings can leak a URL, token, caption, or response body. Store type only.
            state = "uncertain" if crossing_publish else "review"
            self.queue.state(jid, state, error=type(e).__name__)
            try:
                self._notify(p, "⚠️ 公開結果を要確認。自動再投稿は停止しました。" if crossing_publish
                             else "⚠️ 処理を保留しました。投稿の自動再実行はしません。担当者が履歴を確認してください。")
            except Exception:
                pass
        return True
