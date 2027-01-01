"""Only the three byte-pinned official releases and cells inspected in Phase 01."""

import re
from datetime import date
from io import BytesIO

from pypdf import PdfReader

from ..base import Adapter
from ..contracts import check
from ..transport import ProviderError


class Release(Adapter):
    def fetch(self):
        name = getattr(self.client, "release", None) or self.mapping["receipt_id"]
        ref = self.catalogue.evidence[name]
        payload = self.client.get(ref["url"], "release")
        if payload.receipt.raw_payload_id != ref["sha256_read"]:
            raise ProviderError("release_changed", "Re-review the official table and fingerprint")
        page = {"india_gdp": 11, "india_nov": 6, "india_iip": 4, "india_cpi": 12}[name]
        text = PdfReader(BytesIO(payload.body)).pages[page - 1].extract_text()
        column = self.mapping["receipt_series"]
        issued = self.reg.release_metadata[:10]
        attrs = {"table": ref["table"], "selection": column}
        if name == "india_cpi":
            check("Provisional" in text and "January" in text)
            issued = "2026-02-12"
            check(self.mapping["additional_receipt"] == name)
            self.metadata(source_url=ref["url"], release_metadata=issued+" provisional")
            pattern = r"(?m)^\s*" + re.escape(column) + r"\s+[^\d]*((?:\d+\.\d+\s+){5}\d+\.\d+)"
            matches = re.findall(pattern, text)
            check(len(matches) == 1)
            if column in ref["combined_weights_pct"]:
                attrs["combined_weight_percent"] = str(ref["combined_weights_pct"][column])
                attrs["weight_source"] = "FAQ 39, page 21"
            self.emit(payload, date(2026,1,1), "January 2026", matches[0].split()[2],
                      status="provisional", native="Provisional", release=f"CPI:{issued}",
                      published=issued, attributes=attrs)
        elif name == "india_gdp":
            check("Constant Prices" in text and "GVA at Basic Prices" in text)
            prefix = {"GVA": "GVA at Basic Prices", "PFCE": "(PFCE)"}.get(column, column)
            pattern = re.escape(prefix) + r"\s+((?:\d[\d,]*\s+){6})"
            rows = re.findall(pattern, text)
            check(rows and len(set(rows)) == 1, "ambiguous NAS row")
            for i, value in enumerate(rows[0].split()):
                year, quarter = 2024 + i // 2, 1 + i % 2
                anchor = date(year, 4 if quarter == 1 else 7, 1)
                label = f"FY{year}-{(year + 1) % 100:02} Q{quarter}"
                self.emit(
                    payload,
                    anchor,
                    label,
                    value,
                    release=f"NAS:{issued}",
                    published=issued,
                    attributes=attrs,
                    flags=("sparse_statement",),
                )
        elif name == "india_nov":
            check("Provisional" in text and "Weights" in text)
            # Each row contains weight, three index levels and three inflation rates.
            pattern = r"(?m)^\s*" + re.escape(column) + r"\s+[^\d]*((?:\d+\.\d+\s+){6}\d+\.\d+)"
            matches = re.findall(pattern, text)
            check(len(matches) == 1, "ambiguous CPI row")
            cells = matches[0].split()
            attrs["weight_rounded"] = cells[0]
            self.emit(
                payload,
                date(2026, 11, 1),
                "November 2026",
                cells[3],
                status="provisional",
                native="Provisional",
                release=f"CPI:{issued}",
                published=issued,
                attributes=attrs,
            )
        else:
            check("2022-23=100" in text and "SECTORAL" in text)
            fields = re.search(r"(?m)^Oct\*\s+(.+)$", text)[1].split()
            check(len(fields) == 10)
            pos = [
                "Mining and quarrying",
                "Manufacturing",
                "Electricity and gas",
                "Water, sewerage and waste",
                "General",
            ].index(column)
            for offset, year in enumerate((2025, 2026)):
                self.emit(
                    payload,
                    date(year, 10, 1),
                    f"Oct {year}-{(year + 1) % 100:02}",
                    fields[pos * 2 + offset],
                    release=f"IIP:{issued}",
                    published=issued,
                    status="provisional" if offset else "published",
                    native="quick estimate" if offset else None,
                    attributes=attrs,
                )
