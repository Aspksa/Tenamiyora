import base64
import io
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch
import server, composer

class ComposerTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        p=patch.object(server,"DATA",Path(tmp.name));p.start();self.addCleanup(p.stop)
        server.init()
    def upload(self,name,data):
        return composer.upload(server,{"name":name,"data":base64.b64encode(data).decode()})
    def test_text_context(self):
        a=self.upload("note.txt","важный текст".encode())
        opts=composer.options({"attachments":[a["id"]],"skill":"analysis","agent":"reviewer"})
        cfg={"model":"chat","_composer":opts}
        composer.prepare(server,cfg,opts)
        m=composer.apply(server,cfg,[{"role":"system","content":"System"},{"role":"user","content":"Read"}])
        self.assertIn("важный текст",m[-1]["content"])
        self.assertIn("Профиль",m[0]["content"])
    def test_docx(self):
        buffer=io.BytesIO()
        with zipfile.ZipFile(buffer,"w") as z:
            z.writestr("word/document.xml",'<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>Привет</w:t></w:r></w:p></w:body></w:document>')
        self.assertEqual(self.upload("file.docx",buffer.getvalue())["kind"],"document")
    def test_bad_image_and_options(self):
        with self.assertRaises(ValueError):
            self.upload("fake.png",b"not an image")
        with self.assertRaises(ValueError):
            composer.options({"skill":"arbitrary"})
    def test_media_metadata_only(self):
        a=self.upload("sample.mp4",b"sample")
        opts=composer.options({"attachments":[a["id"]]})
        m=composer.apply(server,{"_composer":opts},[{"role":"system","content":"System"},{"role":"user","content":"Read"}])
        self.assertIn("не проанализировано",m[-1]["content"])
    def test_discard(self):
        a=self.upload("note.txt",b"hello")
        composer.discard(server,{"id":a["id"]})
        with self.assertRaises(ValueError):
            composer.prepare(server,{"model":"chat"},composer.options({"attachments":[a["id"]]}))

if __name__=="__main__":
    unittest.main()
