import tempfile
from pathlib import Path
from unittest.mock import patch

from odoo.tests.common import TransactionCase


class TestHasPdf(TransactionCase):
    def setUp(self):
        super().setUp()
        dependence = self.env["tmc.dependence"].create(
            {"name": "PDF dependence", "abbreviation": "PDF"}
        )
        document_type = self.env["tmc.document_type"].search(
            [("abbreviation", "=", "DEC")], limit=1
        )
        self.with_file, self.without_file = self.env["tmc.document"].create(
            [
                {
                    "dependence_id": dependence.id,
                    "document_type_id": document_type.id,
                    "number": number,
                    "period": "2020",
                }
                for number in (1, 2)
            ]
        )
        self.without_file.has_pdf = True

    def _refresh(self, path):
        self.env["ir.config_parameter"].set_param("tmc.document.repository_path", path)
        cron = type(self.env["ir.cron"])
        # Tests cannot commit
        with patch.object(cron, "_commit_progress", lambda *args, **kwargs: 0):
            self.env["tmc.document"]._cron_refresh_has_pdf()

    def test_flags_follow_the_folder(self):
        with tempfile.TemporaryDirectory() as base:
            folder = Path(base, "2020")
            folder.mkdir()
            (folder / (self.with_file.name.replace("/", "-") + ".pdf")).touch()
            self._refresh(f"{base}/")
        self.assertTrue(self.with_file.has_pdf)
        self.assertFalse(self.without_file.has_pdf)

    def test_missing_repository_keeps_the_flags(self):
        self._refresh("/nonexistent/repository/")
        self.assertTrue(self.without_file.has_pdf)
