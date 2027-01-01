"""Common contract for provider decoders. Adapters never publish files."""

from abc import ABC, abstractmethod
from datetime import date

from .contracts import Observation, Query, check, period, precision
from .registry import Catalogue, revised
from .transport import Client, Payload, ProviderError


class Adapter(ABC):
    def __init__(self, catalogue: Catalogue, query: Query, client: Client):
        self.catalogue = catalogue
        self.q = query
        self.reg = catalogue.resolve(query)
        self.mapping = catalogue.mappings[self.reg.series_id]
        self.code = self.reg.provider_series_id
        self.client = client
        self.rows = {}
        self.duplicates = 0
        self.truncated = False

    @abstractmethod
    def fetch(self):
        """Retrieve and parse at most the configured query window."""

    def metadata(self, **values):
        check(not self.rows, "metadata changed within run")
        self.reg = revised(self.reg, **values)

    @property
    def full(self):
        return len(self.rows) >= self.q.limit

    def pages(self):
        yield from range(1, self.client.policy.max_pages + 1)
        raise ProviderError("page_cap", "Narrow the date range or reduce the limit")

    def emit(
        self,
        payload: Payload,
        anchor: date,
        label,
        value,
        *,
        status="published",
        native=None,
        release=None,
        published=None,
        flags=(),
        attributes=None,
    ):
        if not self.q.start <= anchor <= self.q.end:
            return
        start, end = period(anchor, self.reg.frequency)
        r = payload.receipt
        available = self.q.as_of.isoformat() if self.q.as_of else published or r.retrieved_at.isoformat()
        basis = (
            "verified_historical_vintage"
            if self.q.as_of
            else "documented_release"
            if published
            else "local_first_seen"
        )
        raw = None if value is None else str(value)
        if raw in (None, "", ".", "..", "NA", "N/A", "-", "..."):
            status = "missing"
        row = Observation(
            series_id=self.reg.series_id,
            period_start=start,
            period_end=end,
            period_label_native=label,
            frequency=self.reg.frequency,
            value_native=raw,
            unit_native=self.reg.unit_native,
            status=status,
            status_native=native,
            source_release_id=release,
            source_published_at=published,
            publication_precision=precision(published),
            retrieved_at=r.retrieved_at,
            first_seen_at=r.retrieved_at,
            available_at=available,
            availability_precision=precision(available),
            availability_basis=basis,
            raw_payload_id=r.raw_payload_id,
            quality_flags=flags,
            metadata_version=self.reg.metadata_version,
            attributes=attributes or {},
        )
        prior = self.rows.get(row.slot)
        if prior:
            if prior.version != row.version:
                raise ProviderError("conflict", "Different observations for the same period and release")
            self.duplicates += 1
        elif self.full:
            self.truncated = True
        else:
            self.rows[row.slot] = row
