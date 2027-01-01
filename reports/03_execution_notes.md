## Actual execution

The [restart check](03_restart_check.json) repeated the RBI repo import and all 332 jobs. It made zero new requests. Before and after, every one of the 2,804 files had the same path and content. The archive fingerprint did not change.

The plan estimated 34,573 potential calendar slots. Selected data queries and table cells accounted for 36,110 source rows before country, dimension and overlap filtering. The pilot overlapped the cross-country WDI request. This excludes discovery probes, failed attempts and unused metadata.

Stored raw content has 291 unique hashes (4,591,181 bytes) across 534 bundle-local copies. The six local RBI inputs outside the archive total 3,589 bytes. The run used 569 of 850 HTTP attempts, 9,213,062 of 50,000,000 response bytes and 48,631,797 of 150,000,000 archive bytes.

### Gaps that affect use

- Six ALFRED metadata calls returned HTTP 400 for Dec 27. Dec 26 cutoffs succeeded. The four release-day probes matched actual vintage dates. The 1,426 rows cover 250 distinct series-periods. The other 1,176 rows retain observations of the same periods at different cutoffs.
- MoSPI's annual 2012 Back CPI request failed validation. Smaller monthly queries succeeded. All 12 empty results are Back CPI years 2014-25. General covers Jan 2012-May 2013, consumer food prices Jan 2014-Dec 2025 and mining Apr 2012-Mar 2026. They are separate definitions. Two new-base CPI issues, two IIP months, six fiscal quarters and 24 RBI cells leave major history gaps.
- WDI ends in 2025. All ten countries have OECD CLI through November 2026. The October 2026 IMF edition includes 1,007 provider-classified historical rows. Korea's fiscal series start in 2012, US fiscal series and Brazil's balance in 2001. No prior WEO editions were imported.
- The 456-request estimate was exceeded because of narrower MoSPI monthly queries, format checks and superseded attempts. The final response volume stayed within 1% of the original estimate. All source and global ceilings held.

All 44 offline tests passed, including synthetic interruption, duplicate fetch, throttling, corrupt payload, invalid local input and reconciliation checks. Local checks also verified each manifest, retained hash and observation schema. Real observations were never gap-filled.

Stop at collection. Review the [gap register](03_gaps.csv) and retention rights before broadening Indian history or the vintage panel. No economic transformations, warehouse build or modelling were performed.
