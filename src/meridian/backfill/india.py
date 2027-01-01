"""Bounded national CPI and IIP only. Keep official 2012 Back separate from Current."""

from datetime import date
from urllib.parse import parse_qsl, urlencode, urlsplit

from meridian.ingest.contracts import check
from meridian.ingest.providers.mospi import MONTHS, MoSPI


class National(MoSPI):
    def fetch(self):
        if self.reg.indicator == "iip_legacy_mining":
            # One national month at a time. Stop at the first matching Mining total.
            return super().fetch()
        if self.reg.indicator == "cpi_legacy_general" and self.q.start.year == 2012:
            # Annual 2012 Back failed the cross-section guard. Use the approved
            # monthly query and stop at the General total instead of widening it.
            return super().fetch()
        parsed = urlsplit(self.reg.source_url)
        params = dict(parse_qsl(parsed.query))
        check(
            parsed.path == "/api/cpi/getCPIIndex"
            and params["state_code"] == "99"
            and params["sector_code"] == "3"
            and params["base_year"] == "2012"
        )
        params.pop("month_code")
        params["year"] = self.q.start.year
        check(self.q.start.year == self.q.end.year)
        if self.reg.indicator == "cpi_legacy_cfpi":
            check(params["series"] == "Current")
            # Confirmed against sheet Group_code of the Phase 01 CPI metadata workbook.
            params["group_code"] = "7"
        else:
            check(self.reg.indicator == "cpi_legacy_general" and params["series"] == "Back")
            # Workbook group 8 returned no data even for known observations. Match labels.
        seen = set()
        total = None
        for page in self.pages():
            params["page"] = page
            payload = self.client.get(parsed._replace(query=urlencode(params)).geturl())
            response = payload.json()
            check(response["statusCode"] is True and isinstance(response["data"], list))
            rows = response["data"]
            if not rows:
                check(page == 1 and (response.get("meta_data") or {}).get("totalRecords", 0) == 0)
                return
            meta = response["meta_data"]
            count, pages, size = (int(meta[k]) for k in ("totalRecords", "totalPages", "recordPerPage"))
            if total is None:
                total = count
            check(
                total == count
                and 0 < count <= 36
                and size > 0
                and page == int(meta["page"])
                and pages == (count + size - 1) // size
                and len(rows) == min(size, count - (page - 1) * size)
            )
            for item in rows:
                check(
                    item["state"] == "All India"
                    and item["sector"] == "Combined"
                    and item["baseyear"] == self.reg.base_year
                    and int(item["year"]) == self.q.start.year
                )
                dims = {k: item[k] for k in ("baseyear", "state", "sector", "group", "subgroup")}
                label = "/".join(dims.values())
                anchor = date(int(item["year"]), MONTHS.index(item["month"]) + 1, 1)
                check((label, anchor) not in seen)
                seen.add((label, anchor))
                if label != self.mapping["receipt_series"]:
                    continue
                native = item.get("status")
                self.emit(
                    payload,
                    anchor,
                    f"{item['month']} {item['year']}",
                    item["index"],
                    status="provisional" if native == "P" else "published",
                    native=native,
                    attributes={**dims, "series": params["series"]},
                    flags=("legacy_base",),
                )
            if page == pages:
                return
