from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
import json
import sqlite3
from pathlib import Path
import tempfile
import threading
import unittest

from sigma_runtime.knowledge_web import CatalogueView, CommunityStore, clean_action, make_server, render


class CommunityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.view = CatalogueView()
        self.store = CommunityStore(Path(self.temp.name)/"community.db")
        self.resource = next(r for r in self.view.rows if r["name"] == "Firecrawl")
        self.key = self.resource["key"]
        self.actor = "a"*64
        self.submission = {"action":"submission","name":"Example Reference","kind":"link",
                           "url":"https://example.org/reference", "reason":"Useful documentation example",
                           "confirm_public":True}

    def test_snapshot_single_catalogue_and_safe_projection(self):
        self.assertGreaterEqual(len(self.view.rows),374)
        self.assertEqual(len(self.view.by_key),len(self.view.rows))
        out=render(self.view)
        self.assertIn('"live": false',out)
        for forbidden in ("portfolio_fit","owner_shortlist","M17z2025","PRIVATE_KEY"):
            self.assertNotIn(forbidden,out)
        self.assertIn("Firecrawl",out)

    def test_submission_requires_review_and_no_automatic_publication(self):
        result=self.store.submit(self.view,self.submission,self.actor)
        self.assertEqual(result["status"],"pending")
        self.assertFalse(self.store.public_summary(self.view))
        with self.assertRaises(ValueError):
            self.store.submit(self.view,{**self.submission,"url":"https://EXAMPLE.org/reference/"}, "b"*64)
        self.store.decide(result["id"],"approve")
        self.assertEqual(len(self.store.moderation_list("approved")),1)
        self.assertNotIn(self.submission["url"],CatalogueView().known_urls)
        self.assertFalse(self.store.public_summary(self.view))
        self.store.decide(result["id"],"resolve")
        self.assertEqual(len(self.store.moderation_list("resolved")),1)

    def test_vote_not_public_until_approved_one_per_browser(self):
        vote={"action":"rating","target":self.key,"score":5}
        first=self.store.submit(self.view,vote,self.actor)
        with self.assertRaises(ValueError): self.store.submit(self.view,{**vote,"score":1},self.actor)
        second=self.store.submit(self.view,{**vote,"score":3},"b"*64)
        self.assertEqual(self.store.public_summary(self.view),{})
        self.store.decide(first["id"],"approve")
        self.assertEqual(self.store.public_summary(self.view)[self.key]["rating_average"],5)
        self.store.decide(second["id"],"approve")
        self.assertEqual(self.store.public_summary(self.view)[self.key],{"rating_count":2,"rating_average":4.0})
        with self.assertRaises(ValueError): self.store.decide(second["id"],"approve")

    def test_report_and_source_check_separate_from_vote(self):
        r=self.store.submit(self.view,{"action":"report","target":self.key,"reason":"broken link"},self.actor)
        self.assertFalse(self.store.public_summary(self.view))
        self.store.decide(r["id"],"approve")
        self.assertTrue(self.store.public_summary(self.view)[self.key]["review_requested"])
        self.store.verify_source(self.view,self.key,"https://github.com/firecrawl/firecrawl")
        summary=self.store.public_summary(self.view)[self.key]
        self.assertTrue("source_check" in summary and summary["review_requested"])
        self.assertNotIn("rating_count",summary)
        self.store.decide(r["id"],"resolve")
        self.assertNotIn("review_requested",self.store.public_summary(self.view)[self.key])

    def test_invalid_data_unsafe_urls_credentials_and_target(self):
        for url in ("http://example.org","https://user:pw@example.org","https://example.org/?key=x",
                    "https://foo.local","https://127.0.0.1","https://github.com/firecrawl/firecrawl.git",
                    "https://example.org:invalid","https://example.org/#frag"):
            with self.subTest(url=url),self.assertRaises(ValueError):
                clean_action(self.view,{**self.submission,"url":url})
        for delta in ({"reason":"email user@example.org for help"},{"reason":"password=1234"},
                      {"confirm_public":False},{"extra":"not allowed"},{"kind":[]},{"reason":"x"}):
            with self.subTest(delta=delta),self.assertRaises((ValueError,TypeError)):
                clean_action(self.view,{**self.submission,**delta})
        with self.assertRaises(ValueError):clean_action(self.view,{"action":"rating","target":"0"*32,"score":5})
        with self.assertRaises(ValueError):clean_action(self.view,{"action":"rating","target":self.key,"score":True})
        with self.assertRaises(ValueError):self.store.verify_source(self.view,self.key,"https://example.org")

    def test_refuses_unprivate_database_and_actor_leak(self):
        public=Path(self.temp.name)/"public"
        public.mkdir(mode=0o755)
        with self.assertRaises(ValueError):CommunityStore(public/"db")
        wrong=Path(self.temp.name)/"other.db"
        with sqlite3.connect(wrong) as db:
            db.execute("CREATE TABLE private_missions(secret TEXT)")
            db.execute("PRAGMA user_version=1")
        wrong.chmod(0o600)
        with self.assertRaises(ValueError):CommunityStore(wrong)
        self.store.submit(self.view,{"action":"rating","target":self.key,"score":4},self.actor)
        self.assertNotIn("actor",self.store.moderation_list()[0])
        self.assertEqual(self.store.path.stat().st_mode & 0o777,0o600)

    def test_concurrent_duplicate_ratings(self):
        p={"action":"rating","target":self.key,"score":4}
        def vote(_):
            try:self.store.submit(self.view,p,self.actor);return True
            except ValueError:return False
        with ThreadPoolExecutor(max_workers=6) as pool:results=list(pool.map(vote,range(8)))
        self.assertEqual(sum(results),1)

    def test_retention_and_daily_limit(self):
        for i in range(12):
            self.store.submit(self.view,{"action":"rating","target":self.view.rows[i]["key"],"score":3},self.actor,now=1)
        with self.assertRaises(ValueError):
            self.store.submit(self.view,{"action":"report","target":self.key,"reason":"broken link"},self.actor,now=2)
        self.assertEqual(self.store.purge(90),12)
        self.assertEqual(self.store.moderation_list(),[])

    def test_http_boundary_live_post_and_admin_not_exposed(self):
        server=make_server(self.view,self.store,port=0)
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        self.addCleanup(server.server_close);self.addCleanup(server.shutdown)
        port=server.server_port; origin=f"http://127.0.0.1:{port}"
        def req(method,path,body=None,headers=None):
            conn=HTTPConnection("127.0.0.1",port,timeout=5)
            conn.request(method,path,body=body,headers=headers or {})
            response=conn.getresponse();out=(response.status,dict(response.getheaders()),response.read());conn.close();return out
        status,headers,html=req("GET","/")
        self.assertEqual(status,200);self.assertIn("nonce-",headers["Content-Security-Policy"]);self.assertIn("HttpOnly",headers["Set-Cookie"])
        self.assertIn(b'"live": true',html)
        cookie=headers["Set-Cookie"].split(";")[0]
        vote=json.dumps({"action":"rating","target":self.key,"score":4})
        good={"Origin":origin,"Content-Type":"application/json","Cookie":cookie}
        self.assertEqual(req("POST","/api/community",vote,{**good,"Origin":"https://evil.example"})[0],403)
        self.assertEqual(req("POST","/api/community",vote,{"Origin":origin,"Content-Type":"application/json"})[0],400)
        self.assertEqual(req("POST","/api/community",vote,good)[0],201)
        self.assertEqual(req("POST","/api/community",vote,good)[0],400)
        self.assertEqual(req("GET","/api/community")[2],b'{"community": {}}')
        self.assertEqual(req("GET","/moderation")[0],404)
        self.assertEqual(req("POST","/api/community","z"*5000,good)[0],413)
        self.assertEqual(req("GET","/",headers={"Host":"evil.example"})[0],403)


if __name__ == "__main__": unittest.main()
