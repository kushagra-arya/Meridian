"""World Bank source 2 only. Keep empty cells and the original numerical spelling."""

from datetime import date
from urllib.parse import urlencode

from ..base import Adapter
from ..contracts import check


def unpack(payload):
    data = payload.json()
    check(isinstance(data, list) and len(data) == 2 and "message" not in data[0])
    header, records = data
    if records is None and int(header["total"]) == 0:
        records = []
    check(isinstance(records, list))
    return header, records


class WDI(Adapter):
    def fetch(self):
        root = "https://api.worldbank.org/v2"
        _, items = unpack(
            self.client.get(f"{root}/indicator/{self.code}?format=json&source=2", "definition")
        )
        check(len(items) == 1)
        meta = items[0]
        title = self.catalogue.evidence["wb_" + self.code]["title"]
        check(
            meta["source"]["id"] == "2"
            and meta["id"] == self.code
            and meta["name"] == title
            and meta["sourceNote"]
            and meta["sourceOrganization"]
        )
        self.metadata(attribution=f"World Bank WDI / {meta['sourceOrganization']}")
        countries = getattr(self.client, "countries", [self.q.country])
        path = f"{root}/country/{';'.join(countries)}/indicator/{self.code}"
        size = min(getattr(self.client, "page_size", 4), self.q.limit)
        snapshot = None
        for number in self.pages():
            args = {
                "source": 2,
                "format": "json",
                "date": f"{self.q.start.year}:{self.q.end.year}",
                "per_page": size,
                "page": number,
            }
            payload = self.client.get(path + "?" + urlencode(args))
            header, rows = unpack(payload)
            count, pages = int(header["total"]), int(header["pages"])
            check(
                int(header["page"]) == number
                and int(header["per_page"]) == size
                and str(header.get("sourceid")) == "2"
                and len(rows) <= size
            )
            if count == 0:
                check(number == 1 and not rows)
                return
            marker = count, pages, header["lastupdated"]
            snapshot = snapshot or marker
            check(
                snapshot == marker
                and pages == (count + size - 1) // size
                and len(rows) == min(size, count - (number - 1) * size)
            )
            for row in rows:
                check(row["indicator"]["id"] == self.code and row["indicator"]["value"] == title)
                if row["countryiso3code"] != self.q.country:
                    continue
                year = int(row["date"])
                check(self.q.start.year <= year <= self.q.end.year)
                status = (
                    "estimate" if self.mapping["observation_kind"].endswith("estimate") else "published"
                )
                native = row["obs_status"]
                self.emit(
                    payload,
                    date(year, 1, 1),
                    row["date"],
                    row["value"],
                    native=native,
                    status="unknown" if native else status,
                    flags=("wdi_year_label",),
                    attributes={
                        "dataset_updated": header["lastupdated"],
                        "display_decimals": str(row["decimal"]),
                    },
                )
            if number == pages or self.full:
                self.truncated |= number < pages
                return
