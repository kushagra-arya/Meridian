"""FRED v1 and its explicit real-time period interface."""

from datetime import date
from urllib.parse import urlencode

from ..base import Adapter
from ..contracts import check


class Fred(Adapter):
    def fetch(self):
        base = "https://api.stlouisfed.org/fred/series"
        params = {"series_id": self.code, "file_type": "json"}
        vintage = self.q.as_of.isoformat() if self.q.as_of else None
        if vintage:
            params.update(realtime_start=vintage, realtime_end=vintage)
        meta = self.client.get(base + "?" + urlencode(params), "series").json()["seriess"]
        check(len(meta) == 1 and meta[0]["id"] == self.code)
        info = meta[0]
        check(
            info["frequency_short"] == self.reg.frequency
            and info["seasonal_adjustment_short"] == self.reg.seasonal_adjustment
            and info["units"] == self.reg.unit_native,
            "review changed FRED units or frequency",
        )
        if vintage:
            dates = self.client.get(
                base
                + "/vintagedates?"
                + urlencode(
                    {
                        "series_id": self.code,
                        "file_type": "json",
                        "limit": 1,
                        "sort_order": "desc",
                        "realtime_end": vintage,
                    }
                ),
                "vintage",
            ).json()["vintage_dates"]
            check(
                len(dates) == 1 and date.fromisoformat(dates[0]) <= self.q.as_of,
                "no vintage at requested cutoff",
            )
        offset, total = 0, None
        for _ in self.pages():
            size = min(getattr(self.client, "page_size", 100), self.q.limit - len(self.rows))
            args = dict(
                params,
                observation_start=self.q.start,
                observation_end=self.q.end,
                offset=offset,
                limit=size,
                sort_order="asc",
            )
            payload = self.client.get(base + "/observations?" + urlencode(args))
            data = payload.json()
            if vintage:
                check(data["realtime_start"] == data["realtime_end"] == vintage)
            if total is None:
                total = int(data["count"])
            batch = data["observations"]
            check(
                int(data["offset"]) == offset
                and int(data["count"]) == total
                and isinstance(batch, list)
                and len(batch) == min(size, total - offset)
            )
            for item in batch:
                label = item["date"]
                anchor = date.fromisoformat(label)
                check(self.q.start <= anchor <= self.q.end)
                if vintage:
                    check(item["realtime_start"] <= vintage <= item["realtime_end"])
                attrs = {
                    "realtime_start": item["realtime_start"],
                    "realtime_end": item["realtime_end"],
                    "last_updated": info.get("last_updated"),
                }
                if vintage:
                    attrs["latest_vintage_on_or_before_cutoff"] = dates[0]
                self.emit(payload, anchor, label, item["value"], release=vintage, attributes=attrs)
            offset += len(batch)
            if offset >= total or self.full:
                self.truncated = offset < total
                return
