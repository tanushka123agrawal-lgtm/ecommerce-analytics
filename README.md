# E-commerce Funnel & Supply Chain Analytics

A local analytics pipeline that turns simulated shopping sessions and fulfilment data into a checkout funnel, repeat-purchase cohorts, a first-session A/B analysis, stock risk, and delivery service-level metrics.

**Dataset:** generated for this project. No private customer data or third-party API is used. The default run loads **53,569 clickstream events and 5,672 orders**, or **59,241 activity records**, across 26,000 sessions and 8 products. These are deterministic for the default seed on the tested Python version.

## Run the project

Python 3.10+ with SQLite window function support (SQLite 3.25+); no dependencies or API keys.

```bash
python -m ecommerce run
python -m unittest discover -s tests -v
```

On Windows, use `py` instead of `python` if needed. Open `out/dashboard.html` in a browser for a self-contained report, or look at the checked-in [sample report](examples/dashboard.html). Import the generated CSVs into Power BI Desktop using the [report-building guide](powerbi/README.md). The repository does not claim a checked-in or verified Power BI report file.

To see the API and ETL separately, use two terminals:

```bash
# Terminal 1
python -m ecommerce serve --port 8000
# Terminal 2
python -m ecommerce ingest --url http://127.0.0.1:8000 --page-size 250
```

The read-only endpoints are `/api/v1/{products,customers,sessions,events,orders,inventory}`. For example, open `http://127.0.0.1:8000/api/v1/events?limit=5&offset=0` in a browser. Rows are batched into separate, related SQLite tables. Loads are transactional and replace the demo snapshot rather than appending duplicate records. Invalid pages and integrity errors fail the load. The demo client accepts loopback HTTP only, ignores system proxy settings and does not follow redirects.

## Files produced

| File | Contents |
| --- | --- |
| `out/commerce.sqlite` | Products, customers, sessions, events, orders and inventory snapshots |
| `out/manifest.json` | Rows loaded and rows exported by report |
| `out/dashboard.html` | Standalone browser dashboard (no third-party scripts or network calls) |
| `out/powerbi/funnel_by_channel.csv` | One count per session and step-specific conversion rates |
| `out/powerbi/cohort_retention.csv` | Cohort and month counts, including zero-activity months |
| `out/powerbi/ab_experiment.csv` | First-session conversion, rate difference, confidence interval and sample-ratio check |
| `out/powerbi/product_operations.csv` | Product inventory, trailing sales, coverage and fulfilment performance |

## How the metrics work

- **Checkout funnel:** a session must reach view, cart, checkout and purchase in that order. Step conversion divides by the previous step. Overall conversion divides by sessions, so channels can be compared without averaging their percentages.
- **Cohort retention:** a customer's first purchase month is their cohort. A customer is active in later months only when they order; visits alone do not count. Retention uses the original cohort size as denominator.
- **A/B:** assignment is sticky by synthetic customer. Use one observation per customer, their earliest session, and count an order on that session as conversion. Report an unpooled normal 95% confidence interval for the rate difference and a two-sided pooled proportions test when each conversion/non-conversion cell has at least ten observations. Separately test the expected 50:50 split at a 1% threshold. Synthetic differences demonstrate the methods, not a real uplift, product recommendation or causal effect in production.
- **Inventory and delivery:** on-hand comes from the latest snapshot per product. Estimate inventory cover by dividing it by trailing 30-day daily sales units; under seven days is labelled low cover and zero on-hand is out of stock. Missing demand makes cover undefined. Delivery rates use delivered orders only; overdue open orders are tracked separately. The lookback covers order dates strictly before the snapshot day. Promises strictly before the snapshot day are considered overdue when still open.
- **Money:** order values are stored as integer cents. The demo assumes a single currency with no discounts, tax, refunds or multi-line orders. Results are not production forecasts.

### Validation

The tests exercise the actual CLI, deterministic data volume, route and pagination handling, repeat-load and rollback integrity, ordered funnels, first-exposure cohorts and output generation. Checked-in sample outputs can be rebuilt with the default command. A Power BI Desktop installation is needed to build and verify the visuals described in the guide.
