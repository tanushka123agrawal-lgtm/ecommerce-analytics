"""Accessible, self-contained HTML overview of the generated CSV metrics."""
from html import escape


def percent(value):
    return 'N/A' if value is None else f'{value:.1%}'


def table(columns, rows):
    header = ''.join(f'<th scope="col">{escape(str(col))}</th>' for col in columns)
    body = ''.join('<tr>'+''.join(f'<td>{escape(str(value)) if value is not None else "N/A"}</td>'
                                   for value in row)+'</tr>' for row in rows)
    return f'<div class="overflow"><table><thead><tr>{header}</tr></thead><tbody>{body}</tbody></table></div>'


def dashboard(views):
    funnel = views['funnel_by_channel']
    sessions, viewed, carted, checkout, purchased = (
        sum(row[key] for row in funnel) for key in ('sessions','viewed','carted','checkout','purchased'))
    stages = (('Product view',viewed),('Added to cart',carted),('Checkout',checkout),('Purchase',purchased))
    bars = ''.join(
        f'<div class="bar"><span>{name}</span><meter min="0" max="{max(1,sessions)}" value="{count}" '
        f'aria-label="{name}"></meter><strong>{count:,}</strong></div>' for name,count in stages)
    channel = table(('Channel','Sessions','Purchases','Conversion'),
                    ((r['channel'],r['sessions'],r['purchased'],percent(r['session_conversion_rate'])) for r in funnel))
    cohort = table(('First order month','Active month','Month #','Customers','Retention'),
                   ((r['cohort_month'],r['order_month'],r['month_number'],r['active_customers'],
                     percent(r['retention_rate'])) for r in views['cohort_retention']))
    ops = table(('Product','On hand','Units / 30d','Coverage days','Risk','On time','Open overdue'),
                ((r['name'],r['on_hand'],r['units_30d'],r['days_inventory_cover'],r['inventory_status'],
                  percent(r['delivered_on_time_rate']),r['open_overdue']) for r in views['product_operations']))
    e = views['ab_experiment'][0]
    experiment = table(('Arm','Customers','Converted','First-session rate'),
                       [(v.upper(),e[f'{v}_exposures'],e[f'{v}_converted'],percent(e[f'{v}_rate'])) for v in ('a','b')])
    return f'''<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>E-commerce operations</title>
<style>
:root{{background:#ecf4f1;color:#112a26;font:16px/1.6 system-ui,sans-serif}}
body{{max-width:1120px;margin:auto;padding:24px}}
header{{background:#0b3029;color:#f0faf5;padding:clamp(20px,5vw,60px);border-radius:18px}}
h1{{font-size:clamp(2rem,5vw,3.5rem);line-height:1.1;margin:8px 0}}
h2{{line-height:1.25}} section{{margin-top:24px;padding:24px;background:#fff;border-radius:12px}}
.kicker{{font-size:.9rem;text-transform:uppercase;letter-spacing:.13em;color:#a5ead5}}
.bar{{display:grid;grid-template-columns:minmax(90px,1fr) 2fr minmax(48px,auto);align-items:center;gap:12px}}
meter{{width:100%;height:1.2rem}} .overflow{{overflow-x:auto}}
table{{width:100%;border-collapse:collapse;margin-top:16px;text-align:left}}
th,td{{padding:9px 12px;border-bottom:1px solid #d7e3df}}th{{background:#edf7f3}}
p{{max-width:65ch}}
</style></head><body>
<header><div class="kicker">Synthetic dataset · Demo report</div><h1>E-commerce operations</h1>
<p>{sessions:,} simulated visits contributed {purchased:,} purchases. Follow the checkout funnel, customer retention, and inventory and delivery signals.</p></header>
<main>
<section><h2>Shopping funnel</h2><p>One count per session at each step, in order.</p>{bars}{channel}</section>
<section><h2>Inventory and delivery</h2><p>Trailing 30 days per product. On-time rate uses delivered orders only.</p>{ops}</section>
<section><h2>First-session A/B check</h2><p>Customers contribute one exposure. These results describe synthetic data, not a live experiment.</p>{experiment}</section>
<section><h2>Repeat purchase cohorts</h2><p>First order month defines the cohort. Retention counts buyers active in each calendar month.</p>{cohort}</section>
</main></body></html>'''
