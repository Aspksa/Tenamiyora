import base64
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import chatflow
import composer
import server


class ReliabilityTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        data=patch.object(server,"DATA",Path(tmp.name))
        data.start()
        self.addCleanup(data.stop)
        server.init()

    def test_context_filters_both_sides(self):
        with server.db() as c:
            for status in ("error","interrupted","stopped","running","done"):
                uid=c.execute("INSERT INTO messages(role,content) VALUES('user',?)",("ask "+status,)).lastrowid
                aid=c.execute("INSERT INTO messages(role,content) VALUES('assistant',?)",("reply "+status,)).lastrowid
                c.execute("INSERT INTO chat_jobs(request_id,user_id,answer_id,status) VALUES(?,?,?,?)",(status,uid,aid,status))
            c.execute("INSERT INTO messages(role,content) VALUES('assistant','legacy')")
            self.assertEqual(len(chatflow.page(c)),11)
        messages=chatflow.context(server,"Calculate 42",{},12)
        self.assertEqual([m["content"] for m in messages[1:]],["ask done","reply done","legacy","Calculate 42"])

    def test_refresh_preserves_new_selection(self):
        server.save_config({"api_key":"dummy","model":"old"})
        def fetch(*args,**kwargs):
            server.save_config({"model":"new"})
            return {"data":[{"id":"old"},{"id":"new"}]}
        with patch.object(server,"cloud",side_effect=fetch),patch("freefirst.read_public",return_value=[]):
            self.assertEqual(server.connect_cloud({})["model"],"new")
        self.assertEqual(server.config()["model"],"new")

    def test_cleanup_protects_recent_and_current_drafts(self):
        used,old,current,recent=[composer.upload(server,{"name":"test.txt","data":base64.b64encode(b"hello").decode()})["id"] for _ in range(4)]
        with server.db() as c:
            c.execute("UPDATE composer_files SET created=datetime('now','-2 days') WHERE id IN (?,?)",(old,current))
            c.execute("INSERT INTO composer_requests VALUES('sent',?)",(json.dumps({"attachments":[used]}),))
        with self.assertRaises(ValueError):
            composer.cleanup(server,{})
        body={"confirm":True,"attachments":[current]}
        with server.CHAT_LOCK,self.assertRaises(ValueError):
            composer.cleanup(server,body)
        self.assertEqual(composer.cleanup(server,body)["removed"],2)
        with server.db() as c:
            self.assertEqual({r[0] for r in c.execute("SELECT id FROM composer_files")},{current,recent})

    def test_quality_failure_cannot_rollback_final_chunk(self):
        server.save_config({"api_key":"dummy","model":"test"})
        body={"request_id":"0123456789abcdef","content":"Calculate 42","allow_cloud":True}
        with patch("chatflow.stream",return_value=iter(["first"," last"])), \
             patch("chatflow.royal_voice.record_quality",side_effect=RuntimeError("test")) as quality, \
             patch("chatflow.threading.Thread.start",lambda thread:thread.run()), \
             self.assertLogs(level="ERROR"):
            chatflow.start(server,body)
        quality.assert_called_once()
        with server.db() as c:
            answer=chatflow.page(c)[-1]
        self.assertEqual((answer["status"],answer["content"]),("done","first last"))
