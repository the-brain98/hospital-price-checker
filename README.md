# Hospital Price Checker

A Claude skill that finds what hospitals near you actually charge for a scan, surgery or procedure, and compares the **cash price** with **your insurance company's negotiated rate**.

US hospitals are legally required to post every price they charge (45 CFR §180). They do, in files so big no normal person can open them. Claude reads them for you.

## What it does

You tell Claude:
1. Your city or ZIP
2. The procedure ("brain MRI", "colonoscopy", "knee replacement")
3. Your insurance company (or "paying cash")

Claude then:
1. Finds the billing code for the procedure
2. Finds the biggest hospitals near you and the price files they're required to post (`cms-hpt.txt`)
3. Downloads the files (after you OK the size)
4. Reads every row and pulls the sticker price, cash price and your insurer's rate
5. Shows you which hospital is cheapest, whether cash beats your insurance, and anything in the files that doesn't add up

## Example result (Dallas, brain MRI, Dec 2026)

Brain MRI without contrast (CPT 70551), Blue Cross PPO, ZIP 75201. Prices are the published Blue Cross PPO negotiated rate in each hospital's own price file.

| Hospital | Blue Cross PPO rate | Sticker price |
|---|---|---|
| Texas Health Dallas | **$873.90** (outpatient) | $4,173.75 |
| Methodist Dallas | $1,593.99 | $4,648.00 |
| Parkland Health | $2,451.60 | $3,405.00 |

Gap between the lowest and highest PPO rate: **$1,577.70** for the same MRI code. The hospital with the lowest sticker price (Parkland) had the highest PPO rate.

How the rows were matched: payer names containing "Blue Cross" or "BCBS" with "PPO" in the plan name. Parkland lists CPT 70551 on more than one line item; this table uses its lowest. Other Blue Cross plans (HMO, ACA marketplace) have different rates, some lower. These are published negotiated rates, not what a patient pays after deductible, copay and coinsurance, and the radiologist may bill separately.

## Install

**Claude Code:** copy this folder into `~/.claude/skills/hospital-price-checker/`, then ask: *"What does a brain MRI cost near Dallas with Blue Cross?"*

**Claude.ai:** zip this folder and upload it under Settings → Capabilities → Skills (if your plan supports skills).

Needs Python 3. For hospitals that post JSON instead of CSV, also `pip install ijson`.

## Run the scripts yourself

```bash
# find a hospital's price file (certificate error on a Mac? pip install certifi)
python3 scripts/find_price_files.py parklandhealth.org

# read it for a brain MRI, matching your insurer
python3 scripts/price_check.py --file parkland.zip --hospital "Parkland Health" \
  --codes 70551,70553 --payer "blue cross" --out results
```

## Important

- The negotiated rate is what the hospital and insurer agreed. What you pay depends on your deductible, copay and coinsurance.
- Cash payments often don't count toward your deductible.
- Prices are usually the facility only; the doctor or radiologist may bill separately.
- Always ask the hospital for the price in writing before booking. Self-pay patients can request a Good Faith Estimate under the No Surprises Act.
- This is price information, not medical or financial advice.

Built by [LASTHUMANNODE](https://lasthumannode.com).

## License

MIT
