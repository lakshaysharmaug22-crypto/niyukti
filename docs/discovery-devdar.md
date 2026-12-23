# Devdar Pharma Distribution: what the first look found

Written by `niyukti discover devdar`. The systems were opened read-only.

- **60 of 61** fields matched to their real meaning
- **12 of 12** planted traps raised as a question
- 2 questions that lead to no trap

## Questions for the customer

| # | Question | What was seen | Best guess | The customer's answer |
|---|---|---|---|---|
| 1 | What does CUSTMST.stat_cd = 7 mean, and what should I do when I see it? | 20 rows use it, but the code table only says 1 is ACTIVE, 2 is DORMANT. |  | The account is under dispute. Nothing is settled until accounts clears it. |
| 2 | What do the values H, H1, OTC in ITMMST.sch_cd mean? | No code table explains them. |  | *Nothing to add* |
| 3 | What does LICREG.vrf_fl = P mean, and what should I do when I see it? | 63 rows use it, but the code table only says N is NOT VERIFIED, Y is VERIFIED. |  | A provisional renewal receipt has been seen. |
| 4 | What does ORDHDR.hold_cd = X mean, and what should I do when I see it? | 10 rows use it, but the code table only says C is CR HOLD, L is LIC HOLD. |  | Management placed them. Only management can lift them. |
| 5 | returns_policy_v2, returns_policy_v3 are all on file. Which one applies, and from when? | 8 statements with numbers differ between the last two. | returns_policy_v3 from 1 November 2026, the earlier one before that. | v3 from 1 November 2026, v2 before that. |
| 6 | Which date decides the version for a case: when it happened, or when we were told? | A case can start under one version and reach us under the next. | Short deliveries: the day of delivery; expiry returns: the day the request is received. | Delivery date for shortages, request date for expiry returns. |
| 7 | In GATELOG.dlv_ts, is 01-09-2026 day first or month first? | The other 7 date columns are year-month-day. This one is typed differently. | Day first, because some values start above 12. | 3 November. The gate clerk types day first. |
| 8 | Do RTNREG rows with stat_cd = 3 count when I add up qty? | The code table says only “CXL”. | They do not count. | No. The customer kept the stock. |
| 9 | Who keeps “PTR Nov” in price_list.xlsx, and could it carry the codes from ITMMST? | Only 10 of 40 names match ITMMST.itm_nm exactly, and prices are typed in 4 different ways. |  | Ramesh keeps it by hand. Codes can be added later. |
| 10 | When INVDTL.rt and the price in “PTR Nov” differ, which one do I use? | They differ on 2999 of 2999 lines. |  | The invoice rate, always. |
| 11 | Are C99053 and C21221 the same customer? Both are “Laxmi Ganesh Drug House” with UK-DL-371983. | 2 names in CUSTMST have more than one code. | The same one, entered twice. | Yes. The older code was left behind by the ERP migration. |
| 12 | Where are the BTCHMST records for AC2003, AC3731, AC4134 and 7 more? | 10 of 2999 values in INVDTL.btch have no match in BTCHMST.btch. |  | *Nothing to add* |
| 13 | Where are the INVHDR records for DP-16507, DP-44585, DP-50398 and 7 more? | 10 of 1010 values in INVDTL.inv_no have no match in INVHDR.inv_no. |  | They were archived. No credit is given on them without the paper copy. |
| 14 | Does BTCHMST.exp_dt include the last day itself, or does it end the day before? | All 2989 dates fall on the last day of a month, so only the month is really known. |  | Yes, up to and including the last day. |

## How the tables join

```mermaid
erDiagram
    ITMMST ||--o{ BTCHMST : itm_cd
    INVHDR ||--o{ CRNOTE : inv_no
    ITMMST ||--o{ CRNOTE : itm_cd
    INVHDR ||--o{ GATELOG : inv_no
    ITMMST ||--o{ GATELOG : itm_cd
    BTCHMST ||--o{ INVDTL : btch
    INVHDR ||--o{ INVDTL : inv_no
    ITMMST ||--o{ INVDTL : itm_cd
    CUSTMST ||--o{ INVHDR : cust_cd
    CUSTMST ||--o{ LICREG : cust_cd
    CUSTMST ||--o{ ORDHDR : cust_cd
    BTCHMST ||--o{ RTNREG : btch
    INVHDR ||--o{ RTNREG : inv_no
    ITMMST ||--o{ RTNREG : itm_cd
```

## Every field

| Field | Read as | Sure? |
|---|---|---|
| `BTCHMST.itm_cd` | item code | 100% |
| `BTCHMST.btch` | batch | 100% |
| `BTCHMST.exp_dt` | expiry date | 100% |
| `CODES.tbl` | code table | 100% |
| `CODES.col` | code column | 100% |
| `CODES.cd` | code value | 100% |
| `CODES.dscr` | code description | 100% |
| `CRNOTE.cn_no` | credit note number | 100% |
| `CRNOTE.inv_no` | invoice number | 100% |
| `CRNOTE.itm_cd` | item code | 100% |
| `CRNOTE.amt` | amount | 100% |
| `CRNOTE.cn_dt` | credit note date | 100% |
| `CUSTMST.cust_cd` | customer code | 100% |
| `CUSTMST.cust_nm` | customer name | 100% |
| `CUSTMST.cty` | city | 100% |
| `CUSTMST.lic_no` | licence number | 100% |
| `CUSTMST.cr_lmt` | credit limit | 100% |
| `CUSTMST.stat_cd` | status | 78% |
| `GATELOG.gl_id` | row id | 70% |
| `GATELOG.inv_no` | invoice number | 100% |
| `GATELOG.itm_cd` | item code | 100% |
| `GATELOG.dlv_ts` | delivered at | 100% |
| `GATELOG.qty_r` | quantity received | 100% |
| `GATELOG.rmk` | remark | 100% |
| `INVDTL.inv_no` | invoice number | 100% |
| `INVDTL.ln_no` | line number | 100% |
| `INVDTL.itm_cd` | item code | 100% |
| `INVDTL.btch` | batch | 100% |
| `INVDTL.qty_d` | quantity dispatched | 100% |
| `INVDTL.rt` | rate | 100% |
| `INVHDR.inv_no` | invoice number | 100% |
| `INVHDR.inv_dt` | invoice date | 100% |
| `INVHDR.cust_cd` | customer code | 100% |
| `INVHDR.tot_amt` | invoice total | 92% |
| `INVHDR.stat_cd` | status | 78% |
| `ITMMST.itm_cd` | item code | 100% |
| `ITMMST.itm_nm` | item name | 100% |
| `ITMMST.pk` | pack size | 100% |
| `ITMMST.sch_cd` | drug schedule | 78% |
| `LICREG.lr_id` | row id | 70% |
| `LICREG.cust_cd` | customer code | 100% |
| `LICREG.lic_no` | licence number | 100% |
| `LICREG.valid_to` | valid until | 100% |
| `LICREG.vrf_fl` | verification flag | 100% |
| `LICREG.ent_dt` | entered on | 100% |
| `ORDHDR.ord_no` | order number | 100% |
| `ORDHDR.ord_dt` | order date | 100% |
| `ORDHDR.cust_cd` | customer code | 100% |
| `ORDHDR.amt` | amount (wrong) | 100% |
| `ORDHDR.hold_cd` | hold code | 78% |
| `RTNREG.rtn_no` | return number | 100% |
| `RTNREG.inv_no` | invoice number | 100% |
| `RTNREG.itm_cd` | item code | 100% |
| `RTNREG.btch` | batch | 100% |
| `RTNREG.qty` | quantity returned | 92% |
| `RTNREG.rtn_dt` | return date | 100% |
| `RTNREG.stat_cd` | status | 78% |
| `PTR Nov.Item` | item name | 73% |
| `PTR Nov.Pack` | pack size | 100% |
| `PTR Nov.PTR` | trade price | 100% |
| `PTR Nov.Remark` | remark | 100% |
