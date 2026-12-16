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
