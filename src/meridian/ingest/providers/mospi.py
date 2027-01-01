"""Scoped MoSPI previews and authenticated pages. Strict match on national dimensions."""

from urllib.parse import parse_qsl, urlencode, urlsplit

from ..base import Adapter
from ..contracts import check, shift_month

MONTHS = [
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
]


class MoSPI(Adapter):
    def fetch(self):
        parsed = urlsplit(self.reg.source_url)
        params = dict(parse_qsl(parsed.query))
        sectoral = self.reg.indicator == "iip_legacy_mining"
        if sectoral:
            check(parsed.path == "/api/iip/getIIPMonthly" and params["type"] == "Sectoral")
        else:
            check(
                parsed.path == "/api/cpi/getCPIIndex"
                and params["state_code"] == "99"
                and params["sector_code"] == "3"
                and params["series"] in ("Current", "Back")
            )
        check(params["base_year"] == self.reg.base_year and params["Format"] == "JSON")
        month = self.q.start.replace(day=1)
        while month <= self.q.end:
            if self.full:
                self.truncated = True
                return
            self.month(month, parsed, params, sectoral)
            month = shift_month(month, 1)

    def month(self, anchor, parsed, params, sectoral):
        total = None
        seen = set()
        for page in self.pages():
            query = urlencode(dict(params, year=anchor.year, month_code=anchor.month, page=page))
            payload = self.client.get(parsed._replace(query=query).geturl())
            response = payload.json()
            check(response["statusCode"] is True and isinstance(response["data"], list))
            rows = response["data"]
            if not rows:
                check(page == 1 and response.get("meta_data", {}).get("totalRecords", 0) == 0)
                return
            meta = response["meta_data"]
            count, pages, size = (int(meta[k]) for k in ("totalRecords", "totalPages", "recordPerPage"))
            if total is None:
                total = count
            check(
                int(meta["page"]) == page
                and count == total
                and size > 0
                and pages == (total + size - 1) // size
                and len(rows) == min(size, total - (page - 1) * size)
            )
            matched = False
            for item in rows:
                check(item["month"] == MONTHS[anchor.month - 1] and int(item["year"]) == anchor.year)
                if sectoral:
                    check(item["type"] == "Sectoral" and item["base_year"] == self.reg.base_year)
                    dims = ["base_year", "type", "category", "sub_category"]
                    wanted = item["category"] == "Mining" and not item["sub_category"]
                else:
                    check(
                        item["baseyear"] == self.reg.base_year
                        and item["state"] == "All India"
                        and item["sector"] == "Combined"
                    )
                    dims = ["baseyear", "state", "sector", "group", "subgroup"]
                    wanted = "/".join(item[k] for k in dims) == self.mapping["receipt_series"]
                key = tuple(item[k] for k in dims)
                check(key not in seen, "repeated MoSPI dimensions")
                seen.add(key)
                if not wanted:
                    continue
                flags = ("legacy_base",)
                native = item.get("status")
                attrs = {k: item[k] for k in dims}
                attrs["series"] = params.get("series")
                self.emit(
                    payload,
                    anchor,
                    f"{item['month']} {item['year']}",
                    item["index"],
                    status="provisional" if native == "P" else "published",
                    native=native,
                    attributes=attrs,
                    flags=flags,
                )
                matched = True
            if matched or page == pages:
                return
