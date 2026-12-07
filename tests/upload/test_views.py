import io
import json
from pathlib import Path

import pytest
from app.upload import views as upload_views

from tests.conftest import set_config


@pytest.fixture
def store(mocker):
    return mocker.patch("app.upload.views.document_store")


@pytest.fixture
def scan_files_store(mocker):
    return mocker.patch("app.upload.views.scan_files_document_store")


@pytest.mark.parametrize(
    "request_includes_filename, filename, in_api_url, expected_filename, sending_method",
    [
        (True, "custom_filename.pdf", True, "custom_filename.pdf", "attach"),
        (False, "whatever", False, None, "link"),
    ],
)
def test_document_upload_returns_link_to_api(
    client,
    store,
    scan_files_store,
    request_includes_filename,
    filename,
    in_api_url,
    expected_filename,
    sending_method,
):
    store.put.return_value = {
        "id": "ffffffff-ffff-ffff-ffff-ffffffffffff",
        "encryption_key": bytes(32),
    }

    data = {
        "document": (io.BytesIO(b"%PDF-1.4 file contents"), "file.pdf"),
        "sending_method": sending_method,
    }

    api_url_parts = [
        "http://localhost:7000",
        "/d/AAAAAAAAAAAAAAAAAAAAAA",
        "/_____________________w",
        "?key=AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA",
    ]

    expected_extension = None
    if request_includes_filename:
        data["filename"] = filename
        expected_extension = filename.split(".")[-1]

    if in_api_url:
        api_url_parts.append(f"&filename={filename}")

    response = client.post(
        "/services/00000000-0000-0000-0000-000000000000/documents",
        content_type="multipart/form-data",
        data=data,
    )

    assert response.status_code == 201
    assert response.json == {
        "document": {
            "id": "ffffffff-ffff-ffff-ffff-ffffffffffff",
            "url": "".join(api_url_parts),
            "direct_file_url": "".join(
                [
                    "http://document-download.test",
                    "/services/00000000-0000-0000-0000-000000000000",
                    "/documents/ffffffff-ffff-ffff-ffff-ffffffffffff",
                    "?key=AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA",
                    f"&sending_method={sending_method}",
                ]
            ),
            "filename": expected_filename,
            "sending_method": sending_method,
            "mime_type": "application/pdf",
            "file_size": 22,
            "file_extension": expected_extension,
        },
        "status": "ok",
    }


@pytest.mark.parametrize(
    "content, filename, expected_extension, expected_mime, expected_size",
    [
        (b"%PDF-1.4 file contents", "file.pdf", "pdf", "application/pdf", 22),
        (
            b"%PDF-1.4 file contents",
            "Estimation de voyage - John Doe - Ste. Marie Canada - 2026-09-08.pdf",
            "pdf",
            "application/pdf",
            22,
        ),
        (b"Canada", "text.txt", "txt", "text/plain", 6),
        (b"foo,bar", "file.csv", "csv", "text/csv", 7),
        (b"foo,bar", "FILE.CSV", "csv", "text/csv", 7),
    ],
)
def test_document_upload_returns_size_and_mime(
    client,
    store,
    scan_files_store,
    content,
    filename,
    expected_extension,
    expected_mime,
    expected_size,
):
    store.put.return_value = {
        "id": "ffffffff-ffff-ffff-ffff-ffffffffffff",
        "encryption_key": bytes(32),
    }

    response = client.post(
        "/services/00000000-0000-0000-0000-000000000000/documents",
        content_type="multipart/form-data",
        data={
            "document": (io.BytesIO(content), filename or "fake"),
            "sending_method": "link",
            "filename": filename,
        },
    )

    assert response.status_code == 201
    assert response.json["document"]["mime_type"] == expected_mime
    assert response.json["document"]["file_size"] == expected_size
    assert response.json["document"]["file_extension"] == expected_extension


def test_document_upload_accepts_small_and_large_geojson(client, store, scan_files_store):
    store.put.return_value = {
        "id": "ffffffff-ffff-ffff-ffff-ffffffffffff",
        "encryption_key": bytes(32),
    }

    geojson = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {"padding": ""},
                "geometry": {"type": "Point", "coordinates": [0, 0]},
            }
        ],
    }

    for size, expected_mime in ((1024, "application/json"), (92 * 1024, "text/plain")):
        geojson["features"][0]["properties"]["padding"] = ""
        initial_content = json.dumps(geojson, separators=(",", ":")).encode()
        geojson["features"][0]["properties"]["padding"] = "x" * (size - len(initial_content))
        content = json.dumps(geojson, separators=(",", ":")).encode()
        assert len(content) == size

        filename = "feature.geojson"
        response = client.post(
            "/services/12345678-1111-1111-1111-123456789012/documents",
            content_type="multipart/form-data",
            data={
                "document": (io.BytesIO(content), filename),
                "filename": filename,
                "sending_method": "attach",
            },
        )

        assert response.status_code == 201
        assert response.json["document"]["mime_type"] == expected_mime
        assert response.json["document"]["file_size"] == size
        assert store.put.call_args.kwargs["mimetype"] == expected_mime


@pytest.mark.parametrize("fixture_name", ["doc_sample.doc", "xls_sample.xls"])
def test_document_upload_rejects_legacy_office_files(client, fixture_name):
    fixture_path = Path(__file__).parents[1] / "fixtures" / "mime" / fixture_name
    filename = fixture_name

    response = client.post(
        "/services/00000000-0000-0000-0000-000000000000/documents",
        content_type="multipart/form-data",
        data={
            "document": (io.BytesIO(fixture_path.read_bytes()), filename),
            "filename": filename,
        },
    )

    assert response.status_code == 400


def test_document_upload_rejects_text_plain_without_filename(client):
    response = client.post(
        "/services/12345678-1111-1111-1111-123456789012/documents",
        content_type="multipart/form-data",
        data={"document": (io.BytesIO(b"Canada"), "")},
    )

    assert response.status_code == 400
    assert response.json == {
        "error": "A filename with a supported extension is required for MIME type 'text/plain'. Expected extensions: ['.txt']"
    }


def test_document_upload_unknown_type(client):
    response = client.post(
        "/services/12345678-1111-1111-1111-123456789012/documents",
        content_type="multipart/form-data",
        data={"document": (io.BytesIO(b"\x00pdf file contents\n"), "file.pdf")},
    )

    assert response.status_code == 400
    assert response.json == {
        "error": "Unsupported document type 'application/octet-stream'. Supported types are: ['application/pdf', 'text/csv', 'text/plain', 'application/vnd.openxmlformats-officedocument.wordprocessingml.document', 'image/jpeg', 'image/png', 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', 'application/geo+json']"  # noqa
    }


@pytest.mark.parametrize(
    "extra_mime_types,expected_status_code",
    [
        ("12345678-1111-1111-1111-123456789012:application/octet-stream:.pdf", 201),
        (
            "12345678-1111-1111-1111-123456789012:application/octet-stream:.pdf,foo:application/json:.json",
            201,
        ),
        (
            "foo:application/json:.json,12345678-1111-1111-1111-123456789012:application/octet-stream:.pdf",
            201,
        ),
        ("12345678-1111-1111-1111-123456789012:application/octet-stream:.custom", 400),
        ("12345678-1111-1111-1111-123456789012:application/json:.json", 400),
        ("", 400),
    ],
)
def test_document_upload_extra_mime_type(app, client, mocker, store, scan_files_store, extra_mime_types, expected_status_code):
    # Even if uploading "a PDF", make sure it's detected as "application/octet-stream"
    mocker.patch("app.upload.views.get_mime_type", return_value="application/octet-stream")

    store.put.return_value = {
        "id": "ffffffff-ffff-ffff-ffff-ffffffffffff",
        "encryption_key": bytes(32),
    }

    with set_config(app, EXTRA_MIME_TYPES=extra_mime_types):
        response = client.post(
            "/services/12345678-1111-1111-1111-123456789012/documents",
            content_type="multipart/form-data",
            data={
                "document": (
                    io.BytesIO(b"%PDF-1.5 " + b"a" * (10 * 1024 * 1024 - 8)),
                    "file.pdf",
                )
            },
        )
        assert response.status_code == expected_status_code


def test_document_upload_extra_mime_type_rejects_unsupported_filename(app, client, mocker):
    mocker.patch("app.upload.views.get_mime_type", return_value="application/octet-stream")

    with set_config(
        app,
        EXTRA_MIME_TYPES="12345678-1111-1111-1111-123456789012:application/octet-stream:.pdf",
    ):
        response = client.post(
            "/services/12345678-1111-1111-1111-123456789012/documents",
            content_type="multipart/form-data",
            data={
                "document": (io.BytesIO(b"file contents"), "file.txt"),
                "filename": "file.txt",
            },
        )

    assert response.status_code == 400


def test_document_upload_extra_mime_type_without_extension_accepts_any_safe_extension(
    app, client, mocker, store, scan_files_store
):
    mocker.patch("app.upload.views.get_mime_type", return_value="application/octet-stream")
    store.put.return_value = {
        "id": "ffffffff-ffff-ffff-ffff-ffffffffffff",
        "encryption_key": bytes(32),
    }

    with set_config(
        app,
        EXTRA_MIME_TYPES="12345678-1111-1111-1111-123456789012:application/octet-stream",
    ):
        response = client.post(
            "/services/12345678-1111-1111-1111-123456789012/documents",
            content_type="multipart/form-data",
            data={
                "document": (io.BytesIO(b"custom file contents"), "file.custom"),
                "filename": "file.custom",
            },
        )

    assert response.status_code == 201
    assert response.json["document"]["mime_type"] == "application/octet-stream"


def test_document_upload_extra_mime_type_accepts_configured_extension(app, client, mocker, store, scan_files_store):
    mocker.patch("app.upload.views.get_mime_type", return_value="application/octet-stream")
    store.put.return_value = {
        "id": "ffffffff-ffff-ffff-ffff-ffffffffffff",
        "encryption_key": bytes(32),
    }

    with set_config(
        app,
        EXTRA_MIME_TYPES="12345678-1111-1111-1111-123456789012:application/octet-stream:.custom",
    ):
        response = client.post(
            "/services/12345678-1111-1111-1111-123456789012/documents",
            content_type="multipart/form-data",
            data={
                "document": (io.BytesIO(b"custom file contents"), "file.custom"),
                "filename": "file.custom",
            },
        )

    assert response.status_code == 201
    assert response.json["document"]["mime_type"] == "application/octet-stream"


@pytest.mark.parametrize("filename, expected_status_code", [("file.pdf", 201), ("file.custom", 201), ("file.exe", 400)])
def test_document_upload_extra_mime_type_accepts_multiple_configured_extensions(
    app, client, mocker, store, scan_files_store, filename, expected_status_code
):
    mocker.patch("app.upload.views.get_mime_type", return_value="application/octet-stream")
    store.put.return_value = {
        "id": "ffffffff-ffff-ffff-ffff-ffffffffffff",
        "encryption_key": bytes(32),
    }

    with set_config(
        app,
        EXTRA_MIME_TYPES=(
            "12345678-1111-1111-1111-123456789012:application/octet-stream:.pdf,"
            "12345678-1111-1111-1111-123456789012:application/octet-stream:.custom"
        ),
    ):
        response = client.post(
            "/services/12345678-1111-1111-1111-123456789012/documents",
            content_type="multipart/form-data",
            data={
                "document": (io.BytesIO(b"custom file contents"), filename),
                "filename": filename,
            },
        )

    assert response.status_code == expected_status_code


def test_document_upload_extra_mime_type_rejects_unsupported_multipart_filename(app, client, mocker):
    mocker.patch("app.upload.views.get_mime_type", return_value="application/octet-stream")

    with set_config(
        app,
        EXTRA_MIME_TYPES="12345678-1111-1111-1111-123456789012:application/octet-stream:.pdf",
    ):
        response = client.post(
            "/services/12345678-1111-1111-1111-123456789012/documents",
            content_type="multipart/form-data",
            data={"document": (io.BytesIO(b"file contents"), "file.txt")},
        )

    assert response.status_code == 400


def test_document_upload_rejects_unapproved_builtin_mime_and_extension(client, mocker):
    mocker.patch("app.upload.views.get_mime_type", return_value="application/pdf")
    warning = mocker.patch("app.upload.views.current_app.logger.warning")

    response = client.post(
        "/services/12345678-1111-1111-1111-123456789012/documents",
        content_type="multipart/form-data",
        data={"document": (io.BytesIO(b"PDF contents"), "file.csv")},
    )

    assert response.status_code == 400
    assert response.json == {
        "error": "Filename extension '.csv' is not supported for MIME type 'application/pdf'. Expected extensions: ['.pdf']"
    }
    warning.assert_called_once_with(
        "Rejecting upload with unsupported filename extension %s for MIME type %s, filename: %s",
        ".csv",
        "application/pdf",
        "file.csv",
        extra={"service_id": "12345678-1111-1111-1111-123456789012"},
    )


@pytest.mark.parametrize("extension", ["jpg", "jpeg", "jfif"])
def test_document_upload_accepts_jpeg_extensions_for_jpeg_mime(client, mocker, store, scan_files_store, extension):
    mocker.patch("app.upload.views.get_mime_type", return_value="image/jpeg")
    store.put.return_value = {
        "id": "ffffffff-ffff-ffff-ffff-ffffffffffff",
        "encryption_key": bytes(32),
    }

    response = client.post(
        "/services/12345678-1111-1111-1111-123456789012/documents",
        content_type="multipart/form-data",
        data={"document": (io.BytesIO(b"jpeg contents"), f"file.{extension}")},
    )

    assert response.status_code == 201


@pytest.mark.parametrize(
    "fixture_name, filename, expected_mime",
    [
        ("docx_zip_header_sample.docx", "resume.docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
        ("xlsx_zip_header_sample.xlsx", "budget.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
    ],
)
def test_document_upload_accepts_ooxml_detected_as_zip(client, store, scan_files_store, fixture_name, filename, expected_mime):
    store.put.return_value = {
        "id": "ffffffff-ffff-ffff-ffff-ffffffffffff",
        "encryption_key": bytes(32),
    }
    content = (Path(__file__).parents[1] / "fixtures" / "mime" / fixture_name).read_bytes()

    response = client.post(
        "/services/12345678-1111-1111-1111-123456789012/documents",
        content_type="multipart/form-data",
        data={"document": (io.BytesIO(content), filename)},
    )

    assert response.status_code == 201
    assert response.json["document"]["mime_type"] == expected_mime
    assert store.put.call_args.kwargs["mimetype"] == expected_mime


@pytest.mark.parametrize(
    "mimetype, filename",
    [
        ("text/plain", "file.json"),
        ("text/plain", "file.log"),
        ("text/csv", "file.log"),
        ("image/jpeg", "file.png"),
    ],
)
def test_document_upload_accepts_configured_mime_compatibility(client, mocker, store, scan_files_store, mimetype, filename):
    mocker.patch("app.upload.views.get_mime_type", return_value=mimetype)
    warning = mocker.patch("app.upload.views.current_app.logger.warning")
    store.put.return_value = {
        "id": "ffffffff-ffff-ffff-ffff-ffffffffffff",
        "encryption_key": bytes(32),
    }

    response = client.post(
        "/services/12345678-1111-1111-1111-123456789012/documents",
        content_type="multipart/form-data",
        data={"document": (io.BytesIO(b"file contents"), filename)},
    )

    assert response.status_code == 201
    warning.assert_called_once_with(
        "Allowing known MIME type mismatch: %s with filename extension %s, filename: %s",
        mimetype,
        filename[4:],
        filename,
        extra={"service_id": "12345678-1111-1111-1111-123456789012"},
    )


def test_document_file_size_just_right(client, store, scan_files_store):
    store.put.return_value = {
        "id": "ffffffff-ffff-ffff-ffff-ffffffffffff",
        "encryption_key": bytes(32),
    }

    response = client.post(
        "/services/12345678-1111-1111-1111-123456789012/documents",
        content_type="multipart/form-data",
        data={
            "document": (
                io.BytesIO(b"%PDF-1.5 " + b"a" * (10 * 1024 * 1024 - 8)),
                "file.pdf",
            )
        },
    )

    assert response.status_code == 201


def test_document_file_size_too_large(client):
    response = client.post(
        "/services/12345678-1111-1111-1111-123456789012/documents",
        content_type="multipart/form-data",
        data={"document": (io.BytesIO(b"%PDF-1.5 " + b"a" * 11 * 1024 * 1024), "file.pdf")},
    )

    assert response.status_code == 413
    assert response.json == {"error": "Uploaded document exceeds file size limit"}


def test_document_upload_no_document(client):
    response = client.post(
        "/services/12345678-1111-1111-1111-123456789012/documents",
        content_type="multipart/form-data",
        data={"file": (io.BytesIO(b"%PDF-1.4 file contents"), "file.pdf")},
    )

    assert response.status_code == 400


def test_unauthorized_document_upload(client):
    response = client.post(
        "/services/12345678-1111-1111-1111-123456789012/documents",
        content_type="multipart/form-data",
        data={"document": (io.BytesIO(b"%PDF-1.4 file contents"), "file.pdf")},
        headers={
            "Authorization": None,
        },
    )

    assert response.status_code == 401


@pytest.mark.parametrize(
    "filename, expected_error",
    [
        ("file\r\n.pdf", "Unsupported or unsafe filename"),
        ("file\t.pdf", "Unsupported or unsafe filename"),
        ("file\x7f.pdf", "Unsupported or unsafe filename"),
        ("file\u202e.pdf", "Unsupported or unsafe filename"),
        ("file\u2028.pdf", "Unsupported or unsafe filename"),
    ],
)
def test_document_upload_rejects_unsupported_or_unsafe_filename(client, filename, expected_error):
    response = client.post(
        "/services/12345678-1111-1111-1111-123456789012/documents",
        content_type="multipart/form-data",
        data={"document": (io.BytesIO(b"%PDF-1.4 file contents"), "file.pdf"), "filename": filename},
    )

    assert response.status_code == 400
    assert response.json["error"].startswith(expected_error)


@pytest.mark.parametrize(
    "filename, expected_filename",
    [
        ("Screenshot 2026-10-01 at 7.43.13\u202fPM.pdf", "Screenshot 2026-10-01 at 7.43.13 PM.pdf"),
        ("Shared hallway where package was left\u2060.pdf", "Shared hallway where package was left.pdf"),
        ("\ufeffreport\u200b.pdf", "report.pdf"),
        ("file\u00a0name.pdf", "file name.pdf"),
    ],
)
def test_document_upload_normalizes_unicode_spaces_and_zero_width_characters(
    client, store, scan_files_store, filename, expected_filename
):
    store.put.return_value = {
        "id": "ffffffff-ffff-ffff-ffff-ffffffffffff",
        "encryption_key": bytes(32),
    }

    response = client.post(
        "/services/12345678-1111-1111-1111-123456789012/documents",
        content_type="multipart/form-data",
        data={"document": (io.BytesIO(b"%PDF-1.4 file contents"), "file.pdf"), "filename": filename},
    )

    assert response.status_code == 201
    assert response.json["document"]["filename"] == expected_filename
    assert response.json["document"]["file_extension"] == "pdf"


def test_document_upload_normalizes_multipart_filename_without_api_filename(client, mocker, store, scan_files_store):
    get_mime_type = mocker.spy(upload_views, "get_mime_type")
    store.put.return_value = {
        "id": "ffffffff-ffff-ffff-ffff-ffffffffffff",
        "encryption_key": bytes(32),
    }

    response = client.post(
        "/services/12345678-1111-1111-1111-123456789012/documents",
        content_type="multipart/form-data",
        data={"document": (io.BytesIO(b"%PDF-1.4 file contents"), "Screenshot 7.43.13\u202fPM.pdf")},
    )

    assert response.status_code == 201
    assert response.json["document"]["filename"] is None
    assert get_mime_type.call_args.args[1] == "Screenshot 7.43.13 PM.pdf"


@pytest.mark.parametrize("filename", ["FILE.PDF", "invoice 01/02/2026.pdf", "C:\\docs\\file.pdf", "../file.pdf"])
def test_document_upload_accepts_allowlisted_filename(client, store, scan_files_store, filename):
    store.put.return_value = {
        "id": "ffffffff-ffff-ffff-ffff-ffffffffffff",
        "encryption_key": bytes(32),
    }

    response = client.post(
        "/services/12345678-1111-1111-1111-123456789012/documents",
        content_type="multipart/form-data",
        data={
            "document": (io.BytesIO(b"%PDF-1.4 file contents"), "file.pdf"),
            "filename": filename,
        },
    )

    assert response.status_code == 201
    assert response.json["document"]["filename"] == filename
    assert response.json["document"]["file_extension"] == "pdf"


@pytest.mark.parametrize(
    "content, filename",
    [
        (b"%PDF-1.4 file contents", "file.pdf"),
        (b"foo,bar", "file.csv"),
        (b"foo,bar", "FILE.CSV"),
    ],
)
def test_upload_document_adds_file_to_scan_files_bucket(
    client,
    store,
    scan_files_store,
    content,
    filename,
):
    doc_id = "ffffffff-ffff-ffff-ffff-ffffffffffff"
    store.put.return_value = {
        "id": doc_id,
        "encryption_key": bytes(32),
    }

    response = client.post(
        "/services/00000000-0000-0000-0000-000000000000/documents",
        content_type="multipart/form-data",
        data={
            "document": (io.BytesIO(content), filename or "fake"),
            "sending_method": "link",
            "filename": filename,
        },
    )

    assert response.status_code == 201
    scan_files_store.put.assert_called_once()
