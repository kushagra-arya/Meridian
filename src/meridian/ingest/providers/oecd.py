"""Data Explorer's single verified monthly CLI selection."""

from csv import DictReader
from datetime import date
from io import StringIO

from defusedxml.ElementTree import fromstring

from ..base import Adapter
from ..contracts import check


class OECD(Adapter):
    def fetch(self):
        expected = self.catalogue.evidence["oecd_dsd"]
        root = fromstring(self.client.get(expected["url"], "structure").body)
        flow = root.find(".//{*}Dataflow").attrib
        dims = [x.attrib["id"] for x in root.findall(".//{*}Dimension[@id]")]
        check(flow == expected["flow"] and dims == expected["fields"])
        check(self.code == self.q.country + ".M.LI.IX._Z.AA.IX._Z.H")
        countries = getattr(self.client, "countries", [self.q.country])
        key = "+".join(countries) + self.code[3:]
        start, end = self.q.start.strftime("%Y-%m"), self.q.end.strftime("%Y-%m")
        url = (
            "https://sdmx.oecd.org/public/rest/data/OECD.SDD.STES,DSD_STES@DF_CLI,4.1/"
            f"{key}?startPeriod={start}&endPeriod={end}"
            "&dimensionAtObservation=AllDimensions&format=csvfilewithlabels"
        )
        payload = self.client.get(url)
        reader = DictReader(StringIO(payload.body.decode("utf-8-sig")), strict=True)
        required = {*dims, "OBS_STATUS", "OBS_VALUE", "TIME_PERIOD", "STRUCTURE_ID", "UNIT_MULT"}
        check(reader.fieldnames and required <= set(reader.fieldnames))
        for row in reader:
            check(row["REF_AREA"] in countries)
            if row["REF_AREA"] != self.q.country:
                continue
            check(
                row["STRUCTURE_ID"] == "OECD.SDD.STES:DSD_STES@DF_CLI(4.1)"
                and ".".join(row[k] for k in dims) == self.code
                and row["UNIT_MULT"] == "0"
            )
            label = row["TIME_PERIOD"]
            check(start <= label <= end and row["OBS_VALUE"] is not None)
            native = row["OBS_STATUS"]
            self.emit(
                payload,
                date.fromisoformat(label + "-01"),
                label,
                row["OBS_VALUE"],
                status={"P": "provisional", "A": "published", "E": "estimate"}.get(native, "unknown"),
                native=native,
                attributes={k: row[k] for k in dims + ["UNIT_MULT"]},
            )
