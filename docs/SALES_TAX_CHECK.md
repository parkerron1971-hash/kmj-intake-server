# Sales tax check (Money desk, 2026-11-30)

The short answer for Kevin. Mission Control → Money → Taxes shows the same
answer next to what Stripe says live. Not tax advice: take it to the
accountant.

## What Stripe said (read 2026-11-30, GETs only)

Mission Control reads this again on every visit and builds its first line
from that read: "couldn't check" when Stripe doesn't answer, the states
when a registration exists. What follows is the 2026-11-30 read.


- **Stripe Tax settings: active.** Head office: Michigan. Default product
  tax code: `txcd_10000000` (electronically supplied services).
- **Registrations: none.** Stripe Tax calculates tax only in states where a
  registration is added.
- **Automatic tax on plan subscriptions: none.** No product carries its
  own tax code.

So today **no sales tax is charged on any plan**, and nothing needs to
change.

## Do we owe it?

- **Michigan** (where the LLC is) does not tax software sold as a
  subscription (remotely accessed software).
- **Every other state** taxes a remote seller only past its "economic
  nexus" line, most often **$100,000 of sales into that state in a year**
  (a few still also count 200 sales). At about $250 a church a month,
  that's roughly 33 churches in one state.
- So: **nothing owed anywhere today.**

## Which states tax a software subscription

As of late 2026, about **24 states and DC** tax software-as-a-service in
some form, among them Texas (80% of the price), New York, Pennsylvania,
Ohio (business buyers), Washington, Tennessee, Massachusetts, Connecticut,
Utah (since July 1, 2026), Iowa, Kentucky, South Dakota, South Carolina,
Rhode Island, West Virginia, Mississippi, Arizona, Hawaii and New Mexico.
**California and Colorado start January 1, 2027.** Alaska, Delaware,
Montana, New Hampshire and Oregon have no statewide sales tax. The list
moves every year; Stripe Tax keeps it current once a state is registered.

## Churches

A church buying for its own use is **often exempt** in the taxing states,
but only with that state's exemption certificate on file for the buyer.
Some states give churches **no general exemption** on purchases
(Washington, Hawaii, New Mexico, Arizona among them).

## What to do

1. **Nothing to switch on now.** Don't add registrations or turn on
   automatic tax yet.
2. Ask the accountant: should the LLC ask a church for its exemption
   certificate at signup (Stripe can store one on the customer as tax
   exempt), and which state to watch first.
3. When a state nears its line, register there first (with the state),
   then add the registration in Stripe Tax and turn on automatic tax for
   new subscriptions.

Sources: Stripe's guide to software sales tax by state
(stripe.com/resources/more/software-sales-tax-for-saas-companies), TaxJar's
SaaS sales tax guide (taxjar.com/sales-tax/saas-sales-tax), and the
California / Colorado 2027 changes (claconnect.com, "Sales Tax Will Apply
to SaaS in California and Colorado in 2027").
