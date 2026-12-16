import io
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch
import updater

class UpdateTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)/"project"
        self.data=Path(temp.name)/"data"
        self.root.mkdir()
        self.data.mkdir()

    def test_protected_paths(self):
        for name in ("../outside", "C:/file", ".git/config", "data/memory.sqlite3", "nested/.env", "NUL.txt", "folder\\file"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                updater.safe_path(name)

    def test_branch_endpoint_fallback(self):
        commit={"sha":"a"*40,"commit":{"tree":{"sha":"b"*40},"message":"test"}}
        with patch.object(updater,"api",side_effect=[updater.GitHubHTTPError(422,"main"),commit]) as api:
            self.assertEqual(updater.main_commit(),commit)
            self.assertEqual([x.args[0] for x in api.call_args_list],["/branches/main","/commits/main"])

    def test_recursive_tree_422_fallback(self):
        root="b"*40
        sub="c"*40
        def api(path):
            if path=="/git/trees/"+root+"?recursive=1":
                raise updater.GitHubHTTPError(422,"tree")
            if path=="/git/trees/"+root:
                return {"tree":[{"path":"web","type":"tree","sha":sub}],"truncated":False}
            if path=="/git/trees/"+sub:
                return {"tree":[{"path":"app.ts","type":"blob","mode":"100644","sha":"d"*40}],"truncated":False}
            raise AssertionError(path)
        with patch.object(updater,"api",side_effect=api):
            self.assertEqual(updater.tree_entries(root)[0]["path"],"web/app.ts")

    def test_rate_limit_is_not_bypassed(self):
        with patch.object(updater,"api",side_effect=updater.GitHubHTTPError(403,"main")) as api:
            with self.assertRaises(updater.GitHubHTTPError):
                updater.main_commit()
            self.assertEqual(api.call_count,1)

    def branch_zip(self,unsafe=None,comment=b"a"*40):
        names=("server.py","updater.py","build.mjs","Tenamiyora.bat","web/app.ts","web/index.html","web/style.css")
        buf=io.BytesIO()
        with zipfile.ZipFile(buf,"w") as archive:
            archive.comment=comment
            for name in names:archive.writestr("Tenamiyora-main/"+name,b"file")
            if unsafe:archive.writestr("Tenamiyora-main/"+unsafe,b"bad")
        return buf.getvalue()

    def test_rate_limit_archive_fallback_and_cooldown(self):
        with patch.object(updater,"API_PAUSED_UNTIL",0),patch.object(updater,"remote_api",side_effect=updater.GitHubHTTPError(403,"main","API rate limit exceeded")) as api,patch.object(updater,"download",return_value=self.branch_zip()) as download:
            sha,entries,_=updater.remote()
            self.assertEqual(sha,"a"*40)
            self.assertEqual(entries["server.py"],updater.blob_sha(b"file"))
            self.assertEqual(updater.remote()[0],sha)
            self.assertEqual(api.call_count,1)
            self.assertEqual(download.call_args.args[0],updater.ARCHIVE+"refs/heads/main")

    def test_archive_rejects_protected_paths_and_missing_commit(self):
        for raw in (self.branch_zip("../outside"),self.branch_zip("data/private.db"),self.branch_zip(comment=b"")):
            with patch.object(updater,"download",return_value=raw),self.assertRaises(ValueError):
                updater.remote_archive()

    def test_non_rate_limit_403_is_not_hidden(self):
        with patch.object(updater,"API_PAUSED_UNTIL",0),patch.object(updater,"remote_api",side_effect=updater.GitHubHTTPError(403,"main","Forbidden")),patch.object(updater,"remote_archive") as archive:
            with self.assertRaises(updater.GitHubHTTPError):updater.remote()
            archive.assert_not_called()

    def test_check_files(self):
        (self.root/"server.py").write_bytes(b"old")
        entries={"server.py":updater.blob_sha(b"new")}
        with patch.object(updater,"remote",return_value=("a"*40,entries,"test")):
            self.assertTrue(updater.check(self.root,self.data)["available"])
            (self.root/"server.py").write_bytes(b"new")
            self.assertFalse(updater.check(self.root,self.data)["available"])

    def test_archive_rejects_bad_hash(self):
        sha="a"*40
        entries={"server.py":updater.blob_sha(b"expected")}
        buf=io.BytesIO()
        with zipfile.ZipFile(buf,"w") as archive:
            archive.writestr("Tenamiyora-"+sha+"/server.py",b"incorrect")
        with patch.object(updater,"remote",return_value=(sha,entries,"test")), patch.object(updater,"download",return_value=buf.getvalue()):
            with self.assertRaisesRegex(ValueError,"Контрольная сумма"):
                updater.prepare(self.root,self.data,sha)

    def prepared(self):
        stage=self.root.parent/"stage"
        stage.mkdir()
        (stage/"web").mkdir()
        (stage/"server.py").write_bytes(b"new")
        (stage/"web/app.js").write_bytes(b"new js")
        return stage,"a"*40,["server.py"]

    def test_backup_and_data_preserved(self):
        (self.root/"server.py").write_bytes(b"old")
        (self.data/"memory.sqlite3").write_bytes(b"private")
        backup=updater.apply(self.root,self.data,self.prepared())
        self.assertEqual((self.root/"server.py").read_bytes(),b"new")
        self.assertEqual((backup/"files/server.py").read_bytes(),b"old")
        self.assertEqual((self.data/"memory.sqlite3").read_bytes(),b"private")

    def test_rollback(self):
        (self.root/"server.py").write_bytes(b"old")
        original=updater.replace_file
        def fail_second(source,target):
            if target.name=="app.js":
                raise OSError("test failure")
            original(source,target)
        with patch.object(updater,"replace_file",side_effect=fail_second):
            with self.assertRaises(OSError):
                updater.apply(self.root,self.data,self.prepared())
        self.assertEqual((self.root/"server.py").read_bytes(),b"old")
        self.assertFalse((self.root/"web/app.js").exists())

if __name__=="__main__":
    unittest.main()
