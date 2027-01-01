"""Offline fixtures for the hosted startup path."""

import hashlib
import io
import tarfile
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from meridian.service.hosting import restored_workspace, unpack_bundle


def fixture_archive(extra=None):
    output = io.BytesIO()
    with tarfile.open(fileobj=output, mode="w:gz") as archive:
        for name in ("warehouse/CURRENT.json", "service/CURRENT.json", "models/example.json"):
            content = b"{}"
            entry = tarfile.TarInfo(name)
            entry.size = len(content)
            archive.addfile(entry, io.BytesIO(content))
        if extra:
            archive.addfile(extra)
    return output.getvalue()


class HostedStartupTests(TestCase):
    def test_verified_bundle_restores_to_an_isolated_workspace(self):
        source = Path.cwd()
        content = fixture_archive()
        response = io.BytesIO(content)
        response.status = 200
        with patch("meridian.service.hosting.build_opener") as opener:
            opener.return_value.open.return_value = response
            checksum = hashlib.sha256(content).hexdigest()
            with restored_workspace("https://storage.example/bundle.tar.gz", checksum, "fixture"):
                runtime = Path.cwd()
                self.assertNotEqual(runtime, source)
                self.assertEqual(Path("data/models/example.json").read_bytes(), b"{}")
                self.assertTrue(Path("config/series_catalog.yaml").is_file())
                self.assertFalse(Path("bundle.tar.gz").exists())
            self.assertEqual(Path.cwd(), source)
            self.assertFalse(runtime.exists())
            request = opener.return_value.open.call_args.args[0]
            self.assertEqual(request.get_header("Authorization"), "Bearer fixture")

    def test_bad_checksum_leaves_the_original_workspace_untouched(self):
        source = Path.cwd()
        response = io.BytesIO(fixture_archive())
        response.status = 200
        with patch("meridian.service.hosting.build_opener") as opener:
            opener.return_value.open.return_value = response
            with self.assertRaisesRegex(ValueError, "checksum mismatch"):
                with restored_workspace("https://storage.example/bundle.tar.gz", "0" * 64, None):
                    self.fail("Serving must not start after a checksum mismatch")
        self.assertEqual(Path.cwd(), source)

    def test_archive_paths_and_symlinks_cannot_escape_the_data_directory(self):
        traversal = tarfile.TarInfo("warehouse/../../escape")
        symlink = tarfile.TarInfo("models/link")
        symlink.type = tarfile.SYMTYPE
        symlink.linkname = "../../escape"
        for entry in (traversal, symlink):
            with self.subTest(entry=entry.name), TemporaryDirectory() as temporary:
                folder = Path(temporary)
                archive = folder / "test.tar.gz"
                archive.write_bytes(fixture_archive(entry))
                with self.assertRaisesRegex(ValueError, "Unsupported entry"):
                    unpack_bundle(archive, folder / "data")
                self.assertFalse((folder / "escape").exists())

    def test_plain_http_is_rejected_before_sending_the_bundle_token(self):
        with patch("meridian.service.hosting.build_opener") as opener:
            with self.assertRaisesRegex(ValueError, "direct HTTPS URL"):
                with restored_workspace("http://storage.example/bundle.tar.gz", "0" * 64, "fixture"):
                    self.fail("Serving must not start with an insecure bundle URL")
            opener.assert_not_called()
