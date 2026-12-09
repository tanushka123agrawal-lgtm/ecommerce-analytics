# Build the report in Power BI Desktop

Start with this repository's `examples/powerbi` files or run `python -m ecommerce run` and use the files in `out/powerbi`. These are four report-ready tables at different grains. No relationship is needed for the page structure below; avoid joining them on unlike keys. This guide is reproducible, but the repository does not include a PBIX.

## Import

1. In Power BI Desktop, use **Get data → Text/CSV** for each CSV. In **Transform Data**, name each query after its filename without the extension.
2. Use whole numbers for counts, IDs, cents and month numbers; decimal numbers for rates, intervals and inventory cover. Use **Date** for `snapshot_date`. Keep the two cohort month fields as text to retain their YYYY-MM grouping, and text for names, categories, channels, statuses and experiment check.
3. Apply and close. Format rates such as `retention_rate` as percentages. Fields named `*_points` already use percentage-point units; do not apply percent formatting to them.

## Page 1: Checkout and experiment

Create measures on `funnel_by_channel`:

```dax
Sessions = SUM(funnel_by_channel[sessions])
Purchase Sessions = SUM(funnel_by_channel[purchased])
Session Conversion = DIVIDE([Purchase Sessions], [Sessions])
Cart To Checkout = DIVIDE(SUM(funnel_by_channel[checkout]), SUM(funnel_by_channel[carted]))
```

Show the four stage counts as cards or funnel values, a channel slicer and a channel table with `Session Conversion`. Add a small A/B table from `ab_experiment` with A rate, B rate, difference, confidence interval, p-value and sample-ratio p-value. The experiment has one row for all observed customers; the channel slicer is not intended to filter that panel.

## Page 2: Repeat purchase

Use a matrix: rows `cohort_month`, columns `month_number`, values below. Display only existing age/cohort cells and disable grand totals unless you define the intended cross-month aggregate. Format the value as a percentage and use background-color formatting to aid scanning.

```dax
Repeat Purchase Retention =
DIVIDE(SUM(cohort_retention[active_customers]), SUM(cohort_retention[cohort_size]))
```

## Page 3: Product operations

Create a category slicer and table by product showing stock, sales, units, inventory cover, inventory status, on-time % and overdue orders. Format cents via a conversion measure and keep the open-overdue orders as a separate KPI:

```dax
Trailing Sales = DIVIDE(SUM(product_operations[sales_cents_30d]), 100)
Open Overdue = SUM(product_operations[open_overdue])
On Time Delivery =
DIVIDE(SUM(product_operations[delivered_on_time]), SUM(product_operations[delivered]))
```

Set currency labels to match the synthetic example and do not sum inventory cover across products. Test category filtering and the visible zero-inventory product, and make sure the on-time measure still uses only delivered orders. Save the report as a local PBIX only once the import and visual checks are complete.
