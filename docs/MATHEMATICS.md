# Mathematics

**Status:** approved with amendments. All figures in examples E1 to E5 are hypothetical.

## 1. Inputs

| Symbol | Meaning | Unit |
|---|---|---|
| A | Stated amount: the figure the sender enters or budgets | AED |
| F | Total transfer fee, including any VAT | AED |
| q | Provider's quoted rate | PKR per AED |
| m | Reference rate at about the same time | PKR per AED |

A, q and m are positive. F is zero or more. A higher rate is better for the recipient.

## 2. Two fee conventions

The same A and F describe two different transactions.

| | Fee **added** | Fee **deducted** |
|---|---|---|
| In words | "Send 2,000, plus a fee" | "I have 2,000 in total" |
| Sender pays, B | A + F | A |
| Amount converted, C | A | A − F |
| Requires | | F < A |

In both cases **B = C + F**. After this step the formulas are identical.

## 3. Cost formulas

| Quantity | Formula | Unit |
|---|---|---|
| Recipient amount | R = C × q | PKR |
| Explicit fee | F | AED |
| Markup rate | μ = (m − q) / m | fraction |
| Markup cost | M = C × μ | AED |
| Total cost | T = F + M | AED |
| Cost to principal | t_C = T / C | fraction |
| Cost to outlay | t_B = T / B | fraction |
| Effective rate | e = R / B | PKR per AED |

**Why T is the right total.** At the reference rate, the recipient's money is worth R / m in AED. The cost is what the sender paid minus what arrived:

B − R/m = (C + F) − C × q/m = F + C × (m − q)/m = T

**The markup can be negative.** If q > m the provider beats the reference rate. This happens in published data (E6), so it is reported as it is and never set to zero.

**There are two cost percentages, and they are never both called "the cost percentage".**

| | Divides by | Meaning |
|---|---|---|
| **Cost to principal**, t_C | The amount converted, C | Cost for each AED actually transferred. t_C = F/C + μ. The World Bank publishes this one (E6) |
| **Cost to outlay**, t_B | Everything the sender pays, B | Share of the sender's money that does not arrive. t_B = 1 − e/m |

Since B is at least C, t_B is never further from zero than t_C. They are equal only when the fee or the total cost is zero.

## 4. Comparing providers

A comparison fixes the dataset, the period and one **comparable amount**, on one of two bases:

| Basis | Question | Observations used | Percentage shown |
|---|---|---|---|
| **Outlay** (default) | "I have AED 2,000 in total" | B is exactly the chosen amount | Cost to outlay |
| **Principal** | "AED 2,000 must be converted" | C is exactly the chosen amount | Cost to principal |

**Nothing is converted from one basis to the other.** A quote for "2,000 plus a fee of 20" is an outlay of 2,020. It is left out of a 2,000 outlay comparison and listed as not comparable. Turning it into a 2,000 outlay would assume that the fee is the same for a principal of 1,980, which was not observed.

**Nothing is scaled between amounts either.** In the World Bank data for the third quarter of 2025, Wise charged AED 36.60 on 735 but AED 78.61 on 1,835 by debit card.

**Ranks need one benchmark.** On the outlay basis every sender pays the same. If all quotes also share one reference rate, the lowest cost is the highest recipient amount. If their reference rates differ, the two orders can differ, because cost is measured against each quote's own reference.

| Hypothetical, no fee, outlay AED 1,000 | Quoted rate | Reference rate | Cost | Recipient gets |
|---|---|---|---|---|
| Quote 1 | 79.20 | 80.00 | 1.00% | 79,200 PKR |
| Quote 2 | 79.20 | 79.60 | 0.50% | 79,200 PKR |

The recipient gets the same, yet one cost is half the other. So when reference rates differ, services are listed **alphabetically and not ranked**, and are described as not strictly like for like. Nothing is recalculated against a common rate: survey costs stay as the World Bank reported them. In the extract, 38 of 74 comparisons (37 quarters at two amounts) have one benchmark, and 36 have several.

**A headline comparison uses only fresh costs.** Stale ones are shown apart, with a warning and without a rank.

## 5. Trends and annual difference

- A point is one service's last usable observation in a period: a day for daily data, a quarter for the survey. Days follow Dubai time.
- A summary is the median of the points whose reference rate is fresh, with counts of points used, stale, excluded and missing.
- Missing periods are gaps, not estimates.

For two cost percentages on the same basis and a monthly amount A on that basis:

**Annual difference = 12 × A × (t₂ − t₁)**

This assumes 12 equal transfers and constant cost percentages. It is arithmetic, not a forecast.

## 6. Precision

- AED is stored as whole fils (0.01) and rates as whole millionths of a PKR. Input with more decimals is rejected, not rounded.
- Calculations use ordinary floating point without intermediate rounding. Tests use a tolerance of 1e-9 relative.
- Rounding happens only on display: AED and PKR to 2 decimals, percentages to 2, rates to 4.
- Providers may round the PKR payout differently, so recipient amounts are hypothetical.

## 7. Worked examples

Each can be checked by hand.

### E1. Fee added

A = 1,000, F = 20, q = 79.20, m = 80.00.

- B = 1,020 and C = 1,000
- R = 1,000 × 79.20 = **79,200 PKR**
- μ = 0.80 / 80 = 1%, so M = 10
- T = 20 + 10 = **30 AED**
- t_C = 30 / 1,000 = **3.00%** and t_B = 30 / 1,020 = **2.94%**
- e = 79,200 / 1,020 = 77.6471
- Check: 1,020 − 79,200/80 = 1,020 − 990 = 30

### E2. Same quote, fee deducted

- B = 1,000 and C = 980
- R = 980 × 79.20 = **77,616 PKR**
- M = 980 × 1% = 9.80
- T = **29.80 AED**
- t_C = 29.80 / 980 = **3.04%** and t_B = 29.80 / 1,000 = **2.98%**
- e = 77.616
- Check: 1,000 − 77,616/80 = 1,000 − 970.20 = 29.80

E1 and E2 are different transactions. The fee of 20 is given in each; neither result is derived from the other.

### E3. Better than the reference rate

A = 1,000, F = 0, q = 80.40, m = 80.00.

- R = 80,400 PKR, μ = −0.5%, T = **−5 AED**, t_C = t_B = **−0.50%**

### E4. The cheapest provider depends on the amount

m = 80.00, fee deducted. P has no fee and q = 79.20. Q has a fee of 15 and q = 80.00.

Costs to outlay. Each fee is assumed to be observed at each amount.

| Outlay | P | Q | Cheaper |
|---|---|---|---|
| AED 200 | 2 AED, 1.00% | 15 AED, 7.50% | P |
| AED 2,000 | 20 AED, 1.00% | 15 AED, 0.75% | Q |

### E5. Why 1.1% against 4.7% is about AED 860 a year

**Hypothetical figures.** Outlay of AED 2,000 each month, m = 80.00, fee deducted.

| | Low cost | High cost ("zero fee") |
|---|---|---|
| Fee, F | 22 | 0 |
| Quoted rate, q | 80.00 | 76.24 |
| Markup, M | 0 | 2,000 × 3.76/80 = 94 |
| Total cost, T | 22 AED | 94 AED |
| Cost to outlay, t_B | **1.1%** | **4.7%** |
| Recipient gets, R | 158,240 PKR | 152,480 PKR |

- Each month: 94 − 22 = AED 72, or 5,760 PKR
- Each year: 12 × 72 = **AED 864**, approximately AED 860

The transfer advertised without a fee costs over four times as much. These are percentages of total expenditure. As a percentage of principal the low-cost column is 22 / 1,978 = 1.11%.

If 1.1% and 4.7% are themselves rounded, the exact yearly figure could lie between AED 840 and AED 888.

### E6. Independent check against published data

World Bank Remittance Prices Worldwide, UAE to Pakistan, third quarter of 2025, AED 735. The first three figures are the survey's inputs. The published columns were not calculated by this project.

| Service | Fee | Quoted rate | Interbank rate | Our μ | Published | Our t_C | Published |
|---|---|---|---|---|---|---|---|
| Al Ansari, cash | 0 | 77.62 | 77.244449 | −0.486% | −0.49% | −0.486% | −0.49% |
| MoneyGram, cash | 15.75 | 77.37 | 77.255030 | −0.149% | −0.15% | 1.994% | 1.99% |
| Wise, debit card | 36.60 | 77.1461 | 77.255030 | 0.141% | 0.14% | 5.121% | 5.12% |
| Western Union, cash | 24.26 | 74.92482 | 77.255030 | 3.016% | 3.02% | 6.317% | 6.32% |
| Dubai Islamic Bank, cash | 63.00 | 74.63 | 77.201198 | 3.331% | 3.33% | 11.902% | 11.90% |

The test suite repeats this for every row of the extract. These are historical survey results, not current prices.

Source: The World Bank, Remittance Prices Worldwide, available at http://remittanceprices.worldbank.org. See [DATA_PROVENANCE.md](DATA_PROVENANCE.md).
