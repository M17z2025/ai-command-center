"""Single-catalogue browser preview and private moderated community feedback.

Public search is a client-side snapshot of OwnerReferenceCatalog's allowlisted
projection. Feedback uses a separate private operational queue, not a second
knowledge catalogue. This preview server is loopback-only, never a production
deployment or a proxy to the private Sigma runtime.
"""
from __future__ import annotations

import argparse
from contextlib import closing, contextmanager
import hashlib
from http import cookies
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import stat
import time
from urllib.parse import urlsplit

from .owner_reference import OwnerReferenceCatalog

TEMPLATE = Path(__file__).with_name("knowledge_ui.html")
MAX_BODY = 4096
MAX_ACTIONS = 10000
MAX_PENDING = 5000
PER_BROWSER_DAY = 12
APP_ID = 0x534B4E57
ACTION_TYPES = {"submission", "rating", "report"}
REPORT_REASONS = {"broken link", "outdated information", "misleading pricing", "incorrect information",
                  "security or privacy concern", "unsafe content", "duplicate resource"}
SUBMISSION_KINDS = {"repository", "link", "model", "api", "tool", "prompt", "workflow"}
TOKEN_RE = re.compile(r"[a-f0-9]{64}")
KEY_RE = re.compile(r"[a-f0-9]{32}")
SECRET_RE = re.compile(r"(?:-----BEGIN [A-Z ]*PRIVATE KEY-----|\b(?:sk-[a-zA-Z0-9_-]{15,}|gh[pousr]_[a-zA-Z0-9]{15,})\b|\b(?:password|api[_ -]?key|secret|access[_ -]?token)\s*[:=]|[\w.+-]+@[\w.-]+\.[A-Za-z]{2,})", re.I)


def resource_id(row: dict) -> str:
    identity = row["kind"] + "\0" + (row.get("url") or row.get("prompt") or row["name"])
    return hashlib.sha256(identity.encode()).hexdigest()[:32]


class CatalogueView:
    def __init__(self, catalogue=None):
        self.catalogue = catalogue or OwnerReferenceCatalog()
        rows = []
        offset = 0
        while True:
            page = self.catalogue.public_search(limit=100, offset=offset)
            rows.extend(page["results"])
            offset += len(page["results"])
            if offset >= page["total"] or not page["results"]:
                break
        self.rows = [{**row, "key": resource_id(row)} for row in rows]
        self.by_key = {row["key"]: row for row in self.rows}
        if len(self.by_key) != len(self.rows):
            raise ValueError("Duplicate public row keys")
        self.known_urls = set()
        for row in rows:
            if row.get("url"):
                try:
                    self.known_urls.add(self.catalogue.canonical_url(row["url"]))
                except ValueError:
                    pass

    def target(self, key) -> dict:
        if not isinstance(key, str) or not KEY_RE.fullmatch(key) or key not in self.by_key:
            raise ValueError("Choose an existing catalogue resource.")
        return self.by_key[key]

    def public_payload(self) -> dict:
        return {"records": self.rows, "total": len(self.rows),
                "notice": "Catalogue references are not endorsements or current safety, pricing or compatibility certifications."}


def text_field(value, label, maximum, minimum=1):
    if not isinstance(value, str):
        raise ValueError("Invalid " + label + ".")
    value = " ".join(value.strip().split())
    if not minimum <= len(value) <= maximum or SECRET_RE.search(value):
        raise ValueError("Use a short public description without contact details or credentials.")
    return value


def clean_action(view: CatalogueView, payload: dict) -> dict:
    if not isinstance(payload, dict) or payload.get("action") not in ACTION_TYPES:
        raise ValueError("Unsupported contribution.")
    action = payload["action"]
    if action == "submission":
        if set(payload) != {"action", "name", "url", "kind", "reason", "confirm_public"} or payload["confirm_public"] is not True:
            raise ValueError("Confirm that the submission contains public information only.")
        if payload["kind"] not in SUBMISSION_KINDS:
            raise ValueError("Choose a resource category.")
        if not isinstance(payload.get("url"), str) or SECRET_RE.search(payload["url"]):
            raise ValueError("Provide a public HTTPS reference without credentials or personal data.")
        try:
            url = view.catalogue.canonical_url(payload["url"])
        except ValueError:
            raise ValueError("Provide a public HTTPS source URL without credentials, query or fragment.") from None
        host = urlsplit(url).hostname
        if host in {"localhost", "127.0.0.1"} or host.endswith((".local", ".internal")):
            raise ValueError("Provide a public HTTPS reference.")
        if url in view.known_urls:
            raise ValueError("Already in the catalogue. Use Report to suggest a correction.")
        if payload["kind"] == "repository" and (host != "github.com" or len(urlsplit(url).path.strip("/").split("/")) != 2):
            raise ValueError("Repository submissions require a GitHub repository root.")
        return {"action": action, "target": "", "url": url, "name": text_field(payload["name"], "name", 100),
                "kind": payload["kind"], "reason": text_field(payload["reason"], "reason", 280, 5), "score": None}
    view.target(payload.get("target"))
    if action == "rating":
        if set(payload) != {"action", "target", "score"} or type(payload["score"]) is not int or not 1 <= payload["score"] <= 5:
            raise ValueError("Choose a rating from 1 to 5.")
        return {"action": action, "target": payload["target"], "score": payload["score"], "url": "", "name": "", "kind": "", "reason": ""}
    if set(payload) != {"action", "target", "reason"} or payload["reason"] not in REPORT_REASONS:
        raise ValueError("Choose a report reason.")
    return {"action": action, "target": payload["target"], "reason": payload["reason"], "score": None, "url": "", "name": "", "kind": ""}


class CommunityStore:
    def __init__(self, path: Path):
        self.path = Path(path)
        parent = self.path.parent
        if not parent.is_dir() or parent.is_symlink() or stat.S_IMODE(parent.stat().st_mode) & 0o077:
            raise ValueError("Use a dedicated private mode-0700 community directory.")
        if self.path.is_symlink():
            raise ValueError("Community database must not be a symlink.")
        if self.path.exists():
            if not self.path.is_file() or stat.S_IMODE(self.path.stat().st_mode) & 0o077:
                raise ValueError("Community database must be a private mode-0600 file.")
        else:
            fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
            os.close(fd)
        with self.connection() as db:
            version = db.execute("PRAGMA user_version").fetchone()[0]
            tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            application = db.execute("PRAGMA application_id").fetchone()[0]
            if (version not in (0,1) or (version == 0 and (tables or application != 0)) or
                (version == 1 and (application != APP_ID or tables != {"community_actions","source_checks"}))):
                raise ValueError("Not a compatible community queue database.")
            db.executescript("""
            CREATE TABLE IF NOT EXISTS community_actions (
              id TEXT PRIMARY KEY, action TEXT NOT NULL CHECK(action IN ('submission','rating','report')),
              target TEXT NOT NULL, url TEXT NOT NULL, name TEXT NOT NULL, kind TEXT NOT NULL,
              reason TEXT NOT NULL, score INTEGER CHECK(score IS NULL OR score BETWEEN 1 AND 5),
              actor TEXT NOT NULL, created INTEGER NOT NULL,
              status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','approved','rejected','resolved')),
              reviewed INTEGER
            );
            CREATE INDEX IF NOT EXISTS actions_actor_time ON community_actions(actor,created);
            CREATE INDEX IF NOT EXISTS actions_public ON community_actions(action,status,target);
            CREATE UNIQUE INDEX IF NOT EXISTS one_vote_per_browser ON community_actions(actor,target) WHERE action='rating';
            CREATE UNIQUE INDEX IF NOT EXISTS one_pending_submission ON community_actions(url) WHERE action='submission' AND status IN ('pending','approved');
            CREATE UNIQUE INDEX IF NOT EXISTS one_pending_report ON community_actions(actor,target,reason) WHERE action='report' AND status IN ('pending','approved');
            CREATE TABLE IF NOT EXISTS source_checks (
                target TEXT PRIMARY KEY, evidence TEXT NOT NULL, checked INTEGER NOT NULL
            );
            PRAGMA user_version=1;
            PRAGMA application_id=1397444183;
            """)

    @contextmanager
    def connection(self):
        with closing(sqlite3.connect(self.path, timeout=5)) as db:
            db.row_factory = sqlite3.Row
            with db:
                yield db

    def submit(self, view: CatalogueView, payload: dict, token: str, now=None):
        if not isinstance(token, str) or not TOKEN_RE.fullmatch(token):
            raise ValueError("Refresh the page to start a browser contribution session.")
        entry = clean_action(view, payload)
        actor = hashlib.sha256(token.encode()).hexdigest()
        now = int(time.time()) if now is None else int(now)
        ident = secrets.token_hex(16)
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT COUNT(*) FROM community_actions WHERE actor=? AND created>=?", (actor, now-86400)).fetchone()[0] >= PER_BROWSER_DAY:
                raise ValueError("Daily contribution limit reached. Try again tomorrow.")
            if (db.execute("SELECT COUNT(*) FROM community_actions").fetchone()[0] >= MAX_ACTIONS or
                db.execute("SELECT COUNT(*) FROM community_actions WHERE status='pending'").fetchone()[0] >= MAX_PENDING):
                raise ValueError("The moderation queue is full. Please try again later.")
            try:
                db.execute("INSERT INTO community_actions(id,action,target,url,name,kind,reason,score,actor,created) VALUES(?,?,?,?,?,?,?,?,?,?)",
                           (ident, entry["action"], entry["target"], entry["url"], entry["name"], entry["kind"], entry["reason"], entry["score"], actor, now))
            except sqlite3.IntegrityError:
                raise ValueError("This contribution is already recorded.") from None
        return {"id": ident, "status": "pending", "message": "Received for moderation. Nothing has been published."}

    def moderation_list(self, status="pending"):
        if status not in ("pending", "approved", "rejected", "resolved"):
            raise ValueError("Invalid moderation status.")
        with self.connection() as db:
            return [dict(row) for row in db.execute("SELECT id,action,target,url,name,kind,reason,score,status,created,reviewed FROM community_actions WHERE status=? ORDER BY created,id LIMIT 500", (status,))]

    def decide(self, entry_id, decision):
        if not isinstance(entry_id, str) or not KEY_RE.fullmatch(entry_id) or decision not in ("approve", "reject", "resolve"):
            raise ValueError("Invalid moderator decision.")
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT action,status FROM community_actions WHERE id=?", (entry_id,)).fetchone()
            if row is None:
                raise ValueError("Contribution not found.")
            if decision == "resolve":
                if row["status"] != "approved" or row["action"] not in ("submission", "report"):
                    raise ValueError("Only approved submissions or reports may be resolved.")
                state = "resolved"
            else:
                if row["status"] != "pending":
                    raise ValueError("Only pending contributions can be reviewed.")
                state = "approved" if decision == "approve" else "rejected"
            db.execute("UPDATE community_actions SET status=?,reviewed=? WHERE id=?", (state,int(time.time()),entry_id))
        return {"id": entry_id, "status": state,
                "publication": "Approved submissions require separate editorial intake; no resource was published." if row["action"]=="submission" else "Only approved aggregate ratings and reviewed-report flags are public."}

    def verify_source(self, view, target, evidence):
        row = view.target(target)
        evidence = view.catalogue.canonical_url(evidence)
        if not row.get("url"):
            raise ValueError("Only resources with a public source URL can receive a source check.")
        source = view.catalogue.canonical_url(row["url"])
        if (urlsplit(source).hostname != urlsplit(evidence).hostname or
                (row["kind"] == "repository" and evidence != source and not evidence.startswith(source+"/"))):
            raise ValueError("Use evidence on the resource's own source host and repository.")
        with self.connection() as db:
            db.execute("INSERT INTO source_checks VALUES(?,?,?) ON CONFLICT(target) DO UPDATE SET evidence=excluded.evidence, checked=excluded.checked",
                       (target,evidence,int(time.time())))
        return {"target": target, "status": "EDITOR_SOURCE_CHECK", "caveat": "Moderator recorded a source check, not installation/security or pricing certification."}

    def public_summary(self, view):
        summaries = {}
        with self.connection() as db:
            for row in db.execute("SELECT target,COUNT(*) AS count,AVG(score) AS average FROM community_actions WHERE action='rating' AND status='approved' GROUP BY target"):
                if row["target"] in view.by_key:
                    summaries.setdefault(row["target"], {}).update({"rating_count":row["count"],"rating_average":round(row["average"],1)})
            for row in db.execute("SELECT DISTINCT target FROM community_actions WHERE action='report' AND status='approved'"):
                if row["target"] in view.by_key:
                    summaries.setdefault(row["target"], {})["review_requested"] = True
            for row in db.execute("SELECT target,evidence,checked FROM source_checks"):
                if row["target"] in view.by_key:
                    summaries.setdefault(row["target"], {})["source_check"] = {"evidence":row["evidence"],"checked_on":time.strftime("%Y-%m-%d",time.gmtime(row["checked"]))}
        return summaries

    def purge(self, days):
        if type(days) is not int or not 30 <= days <= 365:
            raise ValueError("Choose between 30 and 365 days.")
        cutoff = int(time.time()) - days*86400
        with self.connection() as db:
            return db.execute("DELETE FROM community_actions WHERE (status IN ('rejected','resolved') AND reviewed<?) OR (status='pending' AND created<?)", (cutoff,cutoff)).rowcount


def render(view, *, live=False, nonce=""):
    # Escape HTML-significant characters even though payload is an inert JSON script.
    data = json.dumps({**view.public_payload(),"live":live}, ensure_ascii=True).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    return TEMPLATE.read_text(encoding="utf-8").replace("__SIGMA_NONCE__", nonce).replace("__SIGMA_PUBLIC_PAYLOAD__", data)


def make_server(view, store, *, port=8765):
    # No production binding. An external HTTPS reverse proxy is a separate
    # security-gated deployment; this candidate only serves localhost.
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.0"
        server_version = "SigmaKnowledgePreview"
        sys_version = ""
        def setup(self):
            super().setup()
            self.connection.settimeout(10)
        def log_message(self, format, *args):
            pass  # don't log visitor IPs, paths or search terms
        def valid_host(self):
            return self.headers.get("Host") in (f"127.0.0.1:{self.server.server_port}",f"localhost:{self.server.server_port}")
        def send_data(self, status, body, content_type, nonce="", session=None):
            data = body.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type",content_type)
            self.send_header("Content-Length",str(len(data)))
            self.send_header("Cache-Control","no-store")
            self.send_header("Referrer-Policy","no-referrer")
            self.send_header("X-Content-Type-Options","nosniff")
            self.send_header("X-Frame-Options","DENY")
            self.send_header("Permissions-Policy","camera=(), microphone=(), geolocation=()")
            policy = f"default-src 'none'; script-src 'nonce-{nonce}'; style-src 'nonce-{nonce}'; connect-src 'self'; img-src 'self' data:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'" if nonce else "default-src 'none'; frame-ancestors 'none'"
            self.send_header("Content-Security-Policy",policy)
            if session:
                self.send_header("Set-Cookie",f"sigma_contributor={session}; HttpOnly; SameSite=Strict; Path=/; Max-Age=2592000")
            self.end_headers()
            self.wfile.write(data)
        def reply(self,status,obj):
            self.send_data(status,json.dumps(obj,ensure_ascii=True),"application/json; charset=utf-8")
        def token(self):
            try:
                c=cookies.SimpleCookie(self.headers.get("Cookie",""))
                value=c["sigma_contributor"].value
                return value if TOKEN_RE.fullmatch(value) else None
            except (cookies.CookieError,KeyError):
                return None
        def do_GET(self):
            if not self.valid_host():
                return self.reply(403,{"error":"Local preview host only."})
            if self.path == "/":
                nonce=secrets.token_urlsafe(24)
                token=self.token() or secrets.token_hex(32)
                return self.send_data(200,render(view,live=True,nonce=nonce),"text/html; charset=utf-8",nonce,token)
            if self.path == "/api/community":
                return self.reply(200,{"community":store.public_summary(view)})
            return self.reply(404,{"error":"Not found."})
        def do_POST(self):
            if not self.valid_host() or self.headers.get("Origin") != "http://"+self.headers.get("Host",""):
                return self.reply(403,{"error":"Same-origin preview requests only."})
            if self.path != "/api/community":
                return self.reply(404,{"error":"Not found."})
            if self.headers.get_content_type() != "application/json" or self.headers.get("Transfer-Encoding"):
                return self.reply(415,{"error":"JSON required."})
            try:
                size=int(self.headers.get("Content-Length","0"))
                if not 1<=size<=MAX_BODY:
                    return self.reply(413,{"error":"Contribution too large or empty."})
                data=json.loads(self.rfile.read(size))
                result=store.submit(view,data,self.token())
                return self.reply(201,result)
            except (ValueError,TypeError,UnicodeError,RecursionError) as exc:
                # Only trusted validation messages are reflected; never echo raw JSON or input.
                return self.reply(400,{"error":str(exc) if type(exc) is ValueError else "Invalid contribution."})
            except (sqlite3.Error,OSError):
                return self.reply(503,{"error":"Moderation queue temporarily unavailable."})
        def do_OPTIONS(self):
            return self.reply(405,{"error":"Not supported."})

    return ThreadingHTTPServer(("127.0.0.1",port),Handler)


def main():
    parser=argparse.ArgumentParser(description="Sigma Knowledge public-safe preview")
    sub=parser.add_subparsers(dest="command",required=True)
    exp=sub.add_parser("export-preview");exp.add_argument("--output",type=Path,required=True)
    serve=sub.add_parser("serve");serve.add_argument("--db",type=Path,required=True);serve.add_argument("--port",type=int,default=8765)
    ls=sub.add_parser("moderation-list");ls.add_argument("--db",type=Path,required=True);ls.add_argument("--status",default="pending",choices=["pending","approved","rejected","resolved"])
    dec=sub.add_parser("moderate");dec.add_argument("--db",type=Path,required=True);dec.add_argument("--id",required=True);dec.add_argument("--decision",choices=["approve","reject","resolve"],required=True)
    check=sub.add_parser("verify-source");check.add_argument("--db",type=Path,required=True);check.add_argument("--target",required=True);check.add_argument("--evidence",required=True);check.add_argument("--confirm-source-reviewed",action="store_true")
    purge=sub.add_parser("purge-expired");purge.add_argument("--db",type=Path,required=True);purge.add_argument("--days",type=int,default=90);purge.add_argument("--confirm",action="store_true")
    args=parser.parse_args()
    view=CatalogueView()
    if args.command=="export-preview":
        with args.output.open("x",encoding="utf-8") as handle:handle.write(render(view))
        print(f"Exported {len(view.rows)} catalogue references; offline feedback remains in browser.")
        return
    store=CommunityStore(args.db)
    if args.command=="serve":
        with make_server(view,store,port=args.port) as server:
            print(f"Private loopback preview: http://127.0.0.1:{server.server_port}",flush=True)
            server.serve_forever()
        return
    if args.command=="moderation-list": result=store.moderation_list(args.status)
    elif args.command=="moderate": result=store.decide(args.id,args.decision)
    elif args.command=="verify-source":
        if not args.confirm_source_reviewed: parser.error("Confirm that you personally reviewed the evidence.")
        result=store.verify_source(view,args.target,args.evidence)
    elif args.command=="purge-expired":
        if not args.confirm: parser.error("Confirm retention purge of expired pending/rejected/resolved feedback.")
        result={"deleted":store.purge(args.days)}
    print(json.dumps(result,indent=2,ensure_ascii=False))


if __name__=="__main__":
    main()
