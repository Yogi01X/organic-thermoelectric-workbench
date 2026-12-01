import hashlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from paperwork import cli
from paperwork import uploads


PDF_BYTES = b"%PDF-1.4\n% synthetic upload-helper test; not a scientific paper\n"


class SourceUploadTests(unittest.TestCase):
    def test_content_addressed_pdf_is_reused(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            first = uploads.save_pdf_upload(io.BytesIO(PDF_BYTES), "paper.pdf", len(PDF_BYTES), root=root)
            second = uploads.save_pdf_upload(io.BytesIO(PDF_BYTES), "paper.pdf", len(PDF_BYTES), root=root)
            self.assertEqual(first, second)
            self.assertEqual(first.parent, root / "data" / "raw" / "uploads")
            self.assertTrue(first.name.startswith(hashlib.sha256(PDF_BYTES).hexdigest()[:16] + "-"))
            self.assertEqual(first.read_bytes(), PDF_BYTES)
            self.assertEqual(len(list(first.parent.glob("*.pdf"))), 1)

    def test_traversal_is_reduced_to_a_safe_pdf_basename(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = uploads.save_pdf_upload(io.BytesIO(PDF_BYTES), "..%2F..%2Fpaper.pdf", len(PDF_BYTES), root=root)
            self.assertTrue(path.name.endswith("-paper.pdf"))
            self.assertEqual(path.parent, root / "data" / "raw" / "uploads")

    def test_non_pdf_extension_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(uploads.UploadError):
                uploads.save_pdf_upload(io.BytesIO(PDF_BYTES), "notes.txt", len(PDF_BYTES), root=Path(directory))

    def test_non_pdf_signature_and_partial_file_leave_no_artifacts(self):
        for content, declared_length in ((b"not a PDF", 9), (PDF_BYTES, len(PDF_BYTES) + 4)):
            with self.subTest(declared_length=declared_length), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                with self.assertRaises(uploads.UploadError):
                    uploads.save_pdf_upload(io.BytesIO(content), "paper.pdf", declared_length, root=root)
                self.assertEqual(list(root.rglob("*.part")), [])
                self.assertEqual(list(root.rglob("*.pdf")), [])

    def test_oversize_upload_is_rejected_before_writing(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with self.assertRaises(uploads.UploadTooLarge):
                uploads.save_pdf_upload(io.BytesIO(PDF_BYTES), "paper.pdf", uploads.MAX_UPLOAD_BYTES + 1, root=root)
            self.assertFalse((root / "data").exists())

    def test_only_loopback_clients_can_register_uploads(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(uploads, "WORKBENCH_ROOT", Path(directory)):
            with patch.object(uploads, "save_pdf_upload") as save:
                with self.assertRaises(uploads.UploadError):
                    uploads.register_pdf_upload(io.BytesIO(PDF_BYTES), "paper.pdf", len(PDF_BYTES), client_address="192.0.2.10")
                save.assert_not_called()

    def test_registration_marks_local_upload_without_copying_twice(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            expected = {"source_id": "src_test", "paper_id": "paper_test", "version_id": "v1"}
            with patch.object(uploads, "WORKBENCH_ROOT", root), patch.object(uploads, "ingest_file", return_value=("registered", expected)) as ingest:
                status, record = uploads.register_pdf_upload(io.BytesIO(PDF_BYTES), "paper.pdf", len(PDF_BYTES), client_address="127.0.0.1")
            self.assertEqual(status, "registered")
            self.assertEqual(record, expected)
            self.assertFalse(ingest.call_args.kwargs["copy"])
            self.assertEqual(ingest.call_args.kwargs["access_status"], "local_upload")
            self.assertTrue(Path(ingest.call_args.args[0]).is_file())

    def test_duplicate_ingest_returns_stored_custom_identity(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "paper.pdf"
            source.write_bytes(PDF_BYTES)
            source_id = "src_" + hashlib.sha256(PDF_BYTES).hexdigest()[:16]
            stored = {"source_id": source_id, "paper_id": "paper_curated", "version_id": "author-v2"}
            manifest = root / "source_manifest.jsonl"
            manifest.write_text(json.dumps(stored) + "\n", encoding="utf-8")
            with patch.object(cli, "REGISTRY_PATH", manifest):
                status, record = cli.ingest_file(str(source))
            self.assertEqual(status, "already_registered")
            self.assertEqual(record, stored)
            self.assertEqual(len(manifest.read_text(encoding="utf-8").splitlines()), 1)


if __name__ == "__main__":
    unittest.main()
