"""Controlled local table extracts only. Never call DBIE."""

import csv
from datetime import date
from io import BytesIO, StringIO
from pathlib import Path
from zipfile import ZipFile

from openpyxl import load_workbook

from ..base import Adapter
from ..contracts import check
from ..transport import ProviderError

HEADER = ("source_url", "issue_date", "table", "series", "period", "unit", "value", "status")


def table_rows(body: bytes, suffix: str):
    if suffix == ".csv":
        check(not body.startswith(b"PK"))
        yield from csv.reader(StringIO(body.decode("utf-8-sig")), strict=True)
        return
    check(suffix == ".xlsx" and body.startswith(b"PK"))
    with ZipFile(BytesIO(body)) as archive:
        check(
            len(archive.infolist()) <= 100
            and sum(f.file_size for f in archive.infolist()) <= 8_000_000
            and not any(
                "vbaproject" in f.lower() or "externallinks" in f.lower() for f in archive.namelist()
            ),
            "unsafe workbook",
        )
    book = load_workbook(BytesIO(body), read_only=True, data_only=False, keep_links=False)
    try:
        check(book.sheetnames == ["RBI"])
        sheet = book["RBI"]
        check(sheet.max_column == len(HEADER) and sheet.max_row <= 501)
        for row in sheet.iter_rows():
            check(all(c.data_type not in ("f", "e") for c in row), "formula or error cell")
            yield ["" if c.value is None else str(c.value) for c in row]
    finally:
        book.close()


class RBI(Adapter):
    file: Path | None = None

    def fetch(self):
        if not self.file:
            raise ProviderError("manual_only", "Supply a reviewed RBI CSV or XLSX via import-rbi")
        cap = self.client.policy.max_bytes
        with self.file.open("rb") as handle:
            body = handle.read(cap + 1)
        check(0 < len(body) <= cap and not body.lstrip().startswith(b"<"))
        ref = self.catalogue.evidence[self.mapping["receipt_id"]]
        payload = self.client.record(
            "local_extract", ref["url"], body, status=None, media=self.file.suffix.lower()[1:]
        )
        rows = table_rows(body, self.file.suffix.lower())
        check(tuple(next(rows, ())) == HEADER, "invalid RBI header")
        for count, row in enumerate(rows, 1):
            check(count <= 500 and len(row) == len(HEADER))
            url, issued, table, code, label, unit, value, status = row
            check(
                url == ref["url"]
                and issued == self.reg.release_metadata
                and table == self.reg.provider_dataset
                and code == self.reg.indicator
                and unit == self.reg.unit_native,
                "unreviewed RBI issue, table or units",
            )
            check(status in {"published", "provisional", "missing"})
            check(label in ref["coverage"][self.mapping["receipt_series"]])
            anchor = date.fromisoformat(label + "-01" if self.reg.frequency == "M" else label)
            check(anchor <= date.fromisoformat(issued))
            check((value in ("", "-", "..", "NA")) == (status == "missing"))
            self.emit(
                payload,
                anchor,
                label,
                value,
                status=status,
                release=f"{table}:{issued}",
                published=issued,
                flags=("manual_extract",),
                attributes={"table": table},
            )
        check(self.rows, "no rows in selected RBI period")
