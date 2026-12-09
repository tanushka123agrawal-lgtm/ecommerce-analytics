"""SQL metrics, experiment summary, and Power BI-friendly CSV exports."""
import csv
from math import erfc, sqrt
from pathlib import Path

FUNNEL = """
WITH views AS (
 SELECT session_id, min(ordinal) AS at FROM events WHERE event_type='view' GROUP BY session_id
), carts AS (
 SELECT e.session_id,min(e.ordinal) AS at FROM events e JOIN views v USING(session_id)
 WHERE e.event_type='cart' AND e.ordinal>v.at GROUP BY e.session_id
), checkouts AS (
 SELECT e.session_id,min(e.ordinal) AS at FROM events e JOIN carts c USING(session_id)
 WHERE e.event_type='checkout' AND e.ordinal>c.at GROUP BY e.session_id
), purchases AS (
 SELECT e.session_id,min(e.ordinal) AS at FROM events e JOIN checkouts c USING(session_id)
 WHERE e.event_type='purchase' AND e.ordinal>c.at GROUP BY e.session_id
)
SELECT s.channel,count(*) AS sessions,count(v.at) AS viewed,count(c.at) AS carted,
 count(k.at) AS checkout,count(p.at) AS purchased
FROM sessions s LEFT JOIN views v USING(session_id) LEFT JOIN carts c USING(session_id)
LEFT JOIN checkouts k USING(session_id) LEFT JOIN purchases p USING(session_id)
GROUP BY s.channel ORDER BY s.channel
"""

COHORT = """
WITH RECURSIVE customer_months AS (
 SELECT DISTINCT s.customer_id,substr(o.order_date,1,7) AS order_month
 FROM orders o JOIN sessions s USING(session_id)
), first_orders AS (
 SELECT customer_id,min(order_month) AS cohort_month FROM customer_months GROUP BY customer_id
), sizes AS (
 SELECT cohort_month,count(*) AS cohort_size FROM first_orders GROUP BY cohort_month
), calendar(month) AS (
 SELECT min(cohort_month) FROM sizes HAVING count(*) > 0
 UNION ALL SELECT strftime('%Y-%m',date(month||'-01','+1 month')) FROM calendar
 WHERE month < (SELECT substr(max(session_date),1,7) FROM sessions)
), activity AS (
 SELECT cohort_month,order_month,count(*) AS active_customers
 FROM first_orders JOIN customer_months USING(customer_id) GROUP BY cohort_month,order_month
)
SELECT z.cohort_month,c.month AS order_month,
 (cast(substr(c.month,1,4) AS int)-cast(substr(z.cohort_month,1,4) AS int))*12+
 cast(substr(c.month,6,2) AS int)-cast(substr(z.cohort_month,6,2) AS int) AS month_number,
 z.cohort_size,coalesce(a.active_customers,0) AS active_customers
FROM sizes z JOIN calendar c ON c.month>=z.cohort_month
LEFT JOIN activity a ON a.cohort_month=z.cohort_month AND a.order_month=c.month
ORDER BY z.cohort_month,c.month
"""

SUPPLY = """
WITH latest AS (
 SELECT product_id,max(snapshot_date) AS snapshot_date FROM inventory GROUP BY product_id
)
SELECT p.product_id,p.name,p.category,i.snapshot_date,i.on_hand,
 count(o.order_id) AS orders_30d,coalesce(sum(o.quantity),0) AS units_30d,
 coalesce(sum(o.total_cents),0) AS sales_cents_30d,
 sum(CASE WHEN o.delivered_date<i.snapshot_date THEN 1 ELSE 0 END) AS delivered,
 sum(CASE WHEN o.delivered_date<i.snapshot_date AND o.delivered_date<=o.promised_date
          THEN 1 ELSE 0 END) AS delivered_on_time,
 sum(CASE WHEN o.order_id IS NOT NULL AND (o.delivered_date IS NULL OR o.delivered_date>=i.snapshot_date)
               AND o.promised_date<i.snapshot_date THEN 1 ELSE 0 END) AS open_overdue
FROM latest l JOIN inventory i ON i.product_id=l.product_id AND i.snapshot_date=l.snapshot_date
JOIN products p ON p.product_id=i.product_id
LEFT JOIN orders o ON o.product_id=p.product_id
 AND o.order_date>=date(i.snapshot_date,'-30 days') AND o.order_date<i.snapshot_date
GROUP BY p.product_id,p.name,p.category,i.snapshot_date,i.on_hand ORDER BY p.product_id
"""

EXPERIMENT = """
WITH exposure AS (
 SELECT session_id,customer_id,
 row_number() over (PARTITION BY customer_id ORDER BY session_date,session_id) AS recency
 FROM sessions
)
SELECT c.variant,count(*) AS exposures,count(o.order_id) AS converted
FROM exposure e JOIN customers c USING(customer_id)
LEFT JOIN orders o USING(session_id)
WHERE e.recency=1 GROUP BY c.variant ORDER BY c.variant
"""


def ratio(n, d):
    return n/d if d else None


def rounded(value, places=6):
    return round(value, places) if value is not None else None


def get_rows(db, sql):
    return [dict(r) for r in db.execute(sql)]


def funnel(db):
    for row in get_rows(db, FUNNEL):
        for stage, prior in [('viewed','sessions'),('carted','viewed'),
                             ('checkout','carted'),('purchased','checkout')]:
            row[f'{stage}_step_rate'] = rounded(ratio(row[stage], row[prior]))
        row['session_conversion_rate'] = rounded(ratio(row['purchased'], row['sessions']))
        yield row


def cohorts(db):
    for row in get_rows(db, COHORT):
        row['retention_rate'] = rounded(ratio(row['active_customers'], row['cohort_size']))
        yield row


def supply(db):
    for row in get_rows(db, SUPPLY):
        demand = row['units_30d']/30
        row['days_inventory_cover'] = rounded(ratio(row['on_hand'], demand), 2)
        row['inventory_status'] = ('out of stock' if not row['on_hand'] else 'no recent demand' if not demand
                                   else 'low cover' if row['on_hand']/demand < 7 else 'ok')
        row['delivered_on_time_rate'] = rounded(ratio(row['delivered_on_time'], row['delivered']))
        yield row


def experiment(db):
    observed = {r['variant']: r for r in get_rows(db, EXPERIMENT)}
    a, b = (observed.get(x, {'exposures':0,'converted':0}) for x in ('A','B'))
    na, nb = a['exposures'], b['exposures']
    ca, cb = a['converted'], b['converted']
    p_a, p_b = ratio(ca,na), ratio(cb,nb)
    srm_p = None
    if (na+nb)/2 >= 5:
        chi_square = (na-nb)**2/(na+nb)
        srm_p = erfc(sqrt(chi_square/2))
    delta = p_b - p_a if p_a is not None and p_b is not None else None
    ci_low = ci_high = z_p = None
    if min(ca, cb, na-ca, nb-cb) >= 10:
        pooled = (ca+cb)/(na+nb)
        pooled_se = sqrt(pooled*(1-pooled)*(1/na+1/nb))
        z_p = erfc(abs(delta)/pooled_se/sqrt(2))
        se = sqrt(p_a*(1-p_a)/na+p_b*(1-p_b)/nb)
        ci_low, ci_high = delta-1.96*se, delta+1.96*se
    return dict(a_exposures=na,a_converted=ca,a_rate=rounded(p_a),
                b_exposures=nb,b_converted=cb,b_rate=rounded(p_b),
                b_minus_a_percentage_points=rounded(delta*100 if delta is not None else None,3),
                ci95_low_points=rounded(ci_low*100 if ci_low is not None else None,3),
                ci95_high_points=rounded(ci_high*100 if ci_high is not None else None,3),
                p_value=rounded(z_p),srm_p_value=rounded(srm_p),
                experiment_check=('not enough data' if srm_p is None else 'assignment imbalance'
                                  if srm_p < .01 else 'low conversion cell counts' if z_p is None
                                  else 'synthetic demonstration only'))


def export(db, directory):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    views = {
        'funnel_by_channel': list(funnel(db)),
        'cohort_retention': list(cohorts(db)),
        'product_operations': list(supply(db)),
        'ab_experiment': [experiment(db)],
    }
    # Empty cohorts still produce the expected headers for downstream imports.
    for name, rows in views.items():
        fields = list(rows[0]) if rows else ({
            'cohort_retention': ['cohort_month','order_month','month_number','cohort_size',
                                 'active_customers','retention_rate'],
            'funnel_by_channel': ['channel','sessions','viewed','carted','checkout','purchased',
                                  'viewed_step_rate','carted_step_rate','checkout_step_rate',
                                  'purchased_step_rate','session_conversion_rate'],
            'product_operations': ['product_id','name','category','snapshot_date','on_hand','orders_30d',
                                   'units_30d','sales_cents_30d','delivered','delivered_on_time','open_overdue',
                                   'days_inventory_cover','inventory_status','delivered_on_time_rate'],
        }[name])
        with (directory/f'{name}.csv').open('w', newline='', encoding='utf-8') as out:
            writer = csv.DictWriter(out, fieldnames=fields)
            writer.writeheader()
            writer.writerows(rows)
    return views
