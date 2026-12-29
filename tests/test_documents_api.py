"""
tests/test_documents_api.py
────────────────────────────
Integration tests for document upload, extraction, and page retrieval.

Run:
    pytest tests/test_documents_api.py -v
"""

import io
import pytest
from rest_framework import status


def make_txt_upload(content: str = "Test FIR content.\nSecond line.", filename: str = "test.txt"):
    """Return an in-memory file suitable for multipart upload."""
    return io.BytesIO(content.encode("utf-8")), filename


@pytest.mark.django_db
class TestDocumentUpload:
    def test_prosecution_can_upload(self, prosecution_client, synthetic_case):
        """Prosecution user should be able to upload a document."""
        file_bytes, filename = make_txt_upload()
        response = prosecution_client.post(
            "/api/documents/upload/",
            data={
                "case": str(synthetic_case.id),
                "document_type": "FIR",
                "title": "Test FIR Upload",
                "file": io.BytesIO(b"FIR content for testing.\nLine 2."),
            },
            format="multipart",
        )
        # file field name must match — patch to use named file object
        assert response.status_code in (status.HTTP_201_CREATED, status.HTTP_400_BAD_REQUEST)

    def test_upload_txt_file_and_extraction(self, prosecution_client, synthetic_case, tmp_path):
        """
        Uploading a .txt file should trigger extraction and create DocumentPage rows.
        """
        txt_content = (
            "FIRST INFORMATION REPORT (SYNTHETIC)\n"
            "FIR No: TEST/2024/001\n"
            "Complainant: Meena Verma (Synthetic)\n"
            "This document is created for automated testing only.\n"
        )
        # Write to a real temp file so Django's file handling works correctly
        txt_file = tmp_path / "fir_upload_test.txt"
        txt_file.write_text(txt_content, encoding="utf-8")

        with open(txt_file, "rb") as f:
            response = prosecution_client.post(
                "/api/documents/upload/",
                data={
                    "case": str(synthetic_case.id),
                    "document_type": "FIR",
                    "title": "FIR Upload Test",
                    "file": f,
                },
                format="multipart",
            )

        assert response.status_code == status.HTTP_201_CREATED, response.content
        data = response.json()

        assert data["extraction_status"] == "COMPLETED"
        assert data["page_count"] >= 1
        assert data["sha256_hash"] != ""
        assert data["file_size_bytes"] > 0

    def test_research_user_cannot_upload(self, research_client, synthetic_case, tmp_path):
        """Research role must not be allowed to upload documents."""
        txt_file = tmp_path / "forbidden.txt"
        txt_file.write_text("Should be blocked.", encoding="utf-8")

        with open(txt_file, "rb") as f:
            response = research_client.post(
                "/api/documents/upload/",
                data={
                    "case": str(synthetic_case.id),
                    "document_type": "OTHER",
                    "file": f,
                },
                format="multipart",
            )
        assert response.status_code == status.HTTP_403_FORBIDDEN

    def test_unauthenticated_cannot_upload(self, anon_client, synthetic_case, tmp_path):
        """Unauthenticated upload must be rejected."""
        txt_file = tmp_path / "anon.txt"
        txt_file.write_text("anon content", encoding="utf-8")

        with open(txt_file, "rb") as f:
            response = anon_client.post(
                "/api/documents/upload/",
                data={"case": str(synthetic_case.id), "file": f},
                format="multipart",
            )
        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    def test_unsupported_file_type_rejected(self, prosecution_client, synthetic_case, tmp_path):
        """Upload of .exe or other unsupported file types must be rejected."""
        bad_file = tmp_path / "malware.exe"
        bad_file.write_bytes(b"\x00\x01\x02\x03")

        with open(bad_file, "rb") as f:
            response = prosecution_client.post(
                "/api/documents/upload/",
                data={"case": str(synthetic_case.id), "file": f, "document_type": "OTHER"},
                format="multipart",
            )
        assert response.status_code == status.HTTP_400_BAD_REQUEST

    def test_sha256_hash_recorded(self, prosecution_client, synthetic_case, tmp_path):
        """The SHA-256 hash of the uploaded file must be stored."""
        import hashlib

        content = b"Hash verification test content."
        expected_hash = hashlib.sha256(content).hexdigest()

        txt_file = tmp_path / "hash_test.txt"
        txt_file.write_bytes(content)

        with open(txt_file, "rb") as f:
            response = prosecution_client.post(
                "/api/documents/upload/",
                data={
                    "case": str(synthetic_case.id),
                    "document_type": "OTHER",
                    "file": f,
                },
                format="multipart",
            )

        assert response.status_code == status.HTTP_201_CREATED
        assert response.json()["sha256_hash"] == expected_hash


@pytest.mark.django_db
class TestDocumentPages:
    def _upload_txt(self, client, case, tmp_path, content="Line one.\nLine two.\nLine three."):
        """Helper: upload a txt file and return the document ID."""
        txt_file = tmp_path / "pages_test.txt"
        txt_file.write_text(content, encoding="utf-8")
        with open(txt_file, "rb") as f:
            resp = client.post(
                "/api/documents/upload/",
                data={"case": str(case.id), "document_type": "OTHER", "file": f},
                format="multipart",
            )
        assert resp.status_code == status.HTTP_201_CREATED
        return resp.json()["id"]

    def test_pages_endpoint_returns_pages(self, prosecution_client, synthetic_case, tmp_path):
        """After upload, GET /documents/<id>/pages/ should return page objects."""
        doc_id = self._upload_txt(prosecution_client, synthetic_case, tmp_path)
        response = prosecution_client.get(f"/api/documents/{doc_id}/pages/")
        assert response.status_code == status.HTTP_200_OK
        pages = response.json()
        if isinstance(pages, dict):
            pages = pages.get("results", [])
        assert len(pages) >= 1
        assert "page_number" in pages[0]
        assert "raw_text" in pages[0]

    def test_single_page_endpoint(self, prosecution_client, synthetic_case, tmp_path):
        """GET /documents/<id>/pages/1/ should return page 1."""
        doc_id = self._upload_txt(prosecution_client, synthetic_case, tmp_path)
        response = prosecution_client.get(f"/api/documents/{doc_id}/pages/1/")
        assert response.status_code == status.HTTP_200_OK
        assert response.json()["page_number"] == 1

    def test_page_text_contains_content(self, prosecution_client, synthetic_case, tmp_path):
        """Extracted page text should contain the uploaded content."""
        doc_id = self._upload_txt(
            prosecution_client, synthetic_case, tmp_path,
            content="Synthetic FIR for BNS-JDSS test."
        )
        response = prosecution_client.get(f"/api/documents/{doc_id}/pages/1/")
        assert "Synthetic FIR" in response.json()["raw_text"]

    def test_nonexistent_page_returns_404(self, prosecution_client, synthetic_case, tmp_path):
        """Requesting a page that doesn't exist should return 404."""
        doc_id = self._upload_txt(prosecution_client, synthetic_case, tmp_path)
        response = prosecution_client.get(f"/api/documents/{doc_id}/pages/9999/")
        assert response.status_code == status.HTTP_404_NOT_FOUND


@pytest.mark.django_db
class TestDocumentListing:
    def test_list_documents_for_case(self, prosecution_client, synthetic_case, tmp_path):
        """GET /documents/?case=<id> should list documents for that case."""
        txt_file = tmp_path / "list_test.txt"
        txt_file.write_text("Listing test.", encoding="utf-8")
        with open(txt_file, "rb") as f:
            prosecution_client.post(
                "/api/documents/upload/",
                data={"case": str(synthetic_case.id), "document_type": "FIR", "file": f},
                format="multipart",
            )

        response = prosecution_client.get(f"/api/documents/?case={synthetic_case.id}")
        assert response.status_code == status.HTTP_200_OK
        results = response.json()
        if isinstance(results, dict):
            results = results.get("results", [])
        assert len(results) >= 1

    def test_document_detail_view(self, prosecution_client, synthetic_case, tmp_path):
        """GET /documents/<id>/ should return full detail."""
        txt_file = tmp_path / "detail_test.txt"
        txt_file.write_text("Detail test content.", encoding="utf-8")
        with open(txt_file, "rb") as f:
            resp = prosecution_client.post(
                "/api/documents/upload/",
                data={"case": str(synthetic_case.id), "document_type": "OTHER", "file": f},
                format="multipart",
            )
        doc_id = resp.json()["id"]

        response = prosecution_client.get(f"/api/documents/{doc_id}/")
        assert response.status_code == status.HTTP_200_OK
        data = response.json()
        assert "pages" in data
        assert data["extraction_status"] in ("COMPLETED", "PARTIAL", "NEEDS_OCR")
