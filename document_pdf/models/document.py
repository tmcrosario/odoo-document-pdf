import logging
import os

from odoo import api, fields, models

_logger = logging.getLogger(__name__)


class Document(models.Model):
    _inherit = "tmc.document"

    pdf_url = fields.Char(compute="_compute_pdf_path_and_url", readonly=True)

    # Off-request flag (see _cron_refresh_has_pdf); keeps list render FS-free
    has_pdf = fields.Boolean(default=False)

    def get_path_and_url(self):
        repository_path = (
            self.env["ir.config_parameter"]
            .sudo()
            .get_param("tmc.document.repository_path")
        )
        repository_url = (
            self.env["ir.config_parameter"]
            .sudo()
            .get_param("tmc.document.repository_url")
        )
        # Params are unset on fresh/dev DBs; degrade to no URL instead of TypeError
        if not (repository_path and repository_url and self.name and self.period):
            return None
        file_name = self.name.replace("/", "-") + ".pdf"
        return {
            "path": repository_path + str(self.period) + "/" + file_name,
            "url": repository_url + str(self.period) + "/" + file_name,
        }

    @api.depends("document_type_id", "dependence_id", "number", "period")
    def _compute_pdf_path_and_url(self):
        for document in self:
            document.pdf_url = None
            res = document.get_path_and_url()
            if res and os.path.isfile(res["path"]):
                document.pdf_url = res["url"]

    @api.model
    def _cron_refresh_has_pdf(self):
        base_path = (
            self.env["ir.config_parameter"]
            .sudo()
            .get_param("tmc.document.repository_path")
        )
        # An unmounted share must not clear every flag
        if not (base_path and os.path.isdir(base_path)):
            _logger.warning("PDF repository not available: %s", base_path)
            return
        self.flush_model(["name", "period", "has_pdf"])
        self.env.cr.execute(
            "SELECT DISTINCT period FROM tmc_document WHERE period IS NOT NULL"
        )
        periods = [period for (period,) in self.env.cr.fetchall()]
        for period in periods:
            folder = base_path + str(period) + "/"
            # One readdir per period off-request instead of a stat per row
            try:
                names = set(os.listdir(folder))
            except FileNotFoundError:
                # Period folder not created yet: no PDFs for it
                names = set()
            except OSError:
                _logger.warning("Cannot read %s, period skipped", folder)
                continue
            self._update_has_pdf(period, names)
            # Keeps the finished periods if the cron runs out of time
            self.env["ir.cron"]._commit_progress(1)

    def _update_has_pdf(self, period, names):
        """Flag the documents of one period, without loading them as records."""
        self.env.cr.execute(
            "SELECT id, name, has_pdf FROM tmc_document WHERE period = %s",
            [period],
        )
        changed = {True: [], False: []}
        for document_id, name, has_pdf in self.env.cr.fetchall():
            want = (name or "").replace("/", "-") + ".pdf" in names
            if want != bool(has_pdf):
                changed[want].append(document_id)
        # SQL keeps write_date and the audit log for real user changes
        for value, ids in changed.items():
            if ids:
                self.env.cr.execute(
                    "UPDATE tmc_document SET has_pdf = %s WHERE id = ANY(%s)",
                    [value, ids],
                )
                self.invalidate_model(["has_pdf"])

    def open_pdf(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_url",
            "url": self.pdf_url,
            "target": "new",
        }
