# 09 · MERIDIAN monthly research forecasts

Information cutoff **2026-12-27**. Each issued estimate uses observations through the preceding calendar month. Horizons count forward from the cutoff month. These are MERIDIAN estimates in percent from latest-revised history. See [test performance](09_forecast_evaluation.md) before use.

| Target | Month | h | Validation choice | Estimate | Persistence | 80% | 95% |
|---|---|---:|---|---:|---:|---|---|
| India CPI YoY | 2027-01 | 1 | Elastic Net | 6.38 | 6.17 | [5.32, 7.44] | Withheld |
| India CPI YoY | 2027-03 | 3 | Elastic Net | 6.36 | 6.17 | [4.56, 8.15] | Withheld |
| India CPI YoY | 2027-06 | 6 | Mean | 4.87 | 6.17 | [2.80, 6.93] | Withheld |
| US IP YoY | 2027-01 | 1 | Elastic Net | 2.11 | 1.84 | [-0.88, 5.10] | [-8.61, 12.83] |
| US IP YoY | 2027-03 | 3 | Elastic Net | 1.44 | 1.84 | [-3.04, 5.92] | [-15.43, 18.32] |
| US IP YoY | 2027-06 | 6 | Elastic Net | 0.85 | 1.84 | [-5.35, 7.05] | [-16.66, 18.35] |
| US unemployment | 2027-01 | 1 | Elastic Net | 4.16 | 4.00 | [3.20, 5.13] | [0.00, 12.78] |
| US unemployment | 2027-03 | 3 | LightGBM | 3.88 | 4.00 | [0.03, 7.73] | [0.00, 13.53] |
| US unemployment | 2027-06 | 6 | LightGBM | 4.18 | 4.00 | [0.00, 9.00] | [0.00, 13.87] |

**US CPI YoY withheld** for 1, 3, 6 months. Recent 12-month or seasonal input unavailable: 2026-10

US unemployment estimates are experimental. Persistence had lower test MAE at all horizons. US ranges are unusually wide due to the calibration window. India uses the official CPI link across a basket change. Its 95% ranges lack calibration support. All bands have uncertain future coverage. There are no future external assumptions beyond the reporting convention.

[Reproduction and private record IDs](../docs/MONTHLY_FORECASTS.md)
