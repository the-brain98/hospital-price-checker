---
name: hospital-price-checker
description: Find what hospitals near you actually charge for a scan, surgery or procedure, and compare the cash price with your insurance company's negotiated rate, using the price files US hospitals are legally required to post. Use when someone asks what a procedure costs, whether paying cash is cheaper than insurance, or wants to compare hospital prices in their city.
---

# Hospital price checker

US hospitals must publish every price they charge in a "machine-readable file" (45 CFR §180): the sticker price, the cash price, and the rate each insurance company negotiated. The files are huge (often hundreds of MB to several GB) so almost nobody reads them. This skill reads them for the user.

## 1. Ask for four things

Ask in one message, plain language:
1. **City or ZIP code**
2. **Procedure or scan** in their own words (e.g. "brain MRI", "knee replacement", "colonoscopy")
3. **Insurance company and plan** if they have one (e.g. "Blue Cross PPO"); "none / paying cash" is a valid answer
4. **How many hospitals** to compare (default 3)

## 2. Turn the procedure into billing codes

- Check `references/common_codes.md` first.
- If it isn't there, web search for the CPT code (outpatient procedures, scans, labs) or MS-DRG (inpatient stays like childbirth). Tell the user which code(s) you picked in plain words and ask them to confirm, because the wrong code means the wrong price.
- Many procedures have a "with contrast" / "without contrast" or similar split. Include both codes when unsure.

## 3. Find the hospitals and their price files

1. Web search for the largest hospitals in or near the user's city. Prefer hospitals, not urgent care.
2. For each hospital's website domain, run:
   `python3 scripts/find_price_files.py <domain> [--match <city or hospital name>]`
   This reads the hospital's `cms-hpt.txt` index (required by law) and lists each location's price file URL.
3. If the script says it **couldn't connect**, that is a network or certificate problem on this machine, not the hospital's fault: fix it (`pip install certifi`) and retry before reporting anything. Only when the site itself says there is no `cms-hpt.txt`, look for a "price transparency" or "standard charges" page on the site. Record the missing index as a finding.
4. Pick the file for the specific hospital location, not the whole health system, when the index lists several.

## 4. Download the files

- Tell the user each file's name and size before downloading, since they can be several GB, and get a yes.
- Download with `curl -L -o <name> "<url>"`. Zip files are fine; the script reads them directly.
- If a download is blocked or the link is dead, say so and move on. A broken link is a finding too.

## 5. Read them

For each file:
```
python3 scripts/price_check.py --file <file> --hospital "<name>" --codes <codes> --payer "<insurer>" --out results
```
- `--payer` is matched case-insensitively against payer and plan names. "blue cross" also matches BCBS and Blue Shield, "united" also matches UHC and UMR, and `|` separates other alternatives ("aetna|cvs"). When reporting, filter to the user's plan type (PPO, HMO, ACA), because one insurer can have very different rates per plan. Leave `--payer` off if the user has no insurance.
- The script streams the file row by row and writes `results/<hospital>.csv` and `results/<hospital>.json`.
- Large JSON files need `pip install ijson` first.

## 6. Report back

Lead with the answer, then the detail. Use a chart (bars per hospital) if you can draw one.

For each hospital and code, show:
- **Sticker price** (gross charge)
- **Cash price** (discounted cash)
- **The user's insurer's negotiated rate(s)**
- **Lowest and highest insurer rate** in the file

Then:
- Which hospital is cheapest for this user (cash, or with their insurer)
- Whether cash beats their insurance rate anywhere, and by how much
- **Flags**: missing cash price, insurer rates listed only as a percentage or formula, rates below the file's own stated minimum, files older than 12 months, missing `cms-hpt.txt`, files too big for Excel

## Rules

- **Never estimate or fill in a number.** If it isn't in the file, say "not in file".
- Compare like with like: same code, same setting (inpatient vs outpatient), same internal billing code when the file lists several line items. Don't compare a Medicaid plan with a commercial plan as if they were the same insurance.
- Say plainly what the numbers do and don't mean:
  - The negotiated rate is what the hospital and insurer agreed. What the user pays depends on their deductible, copay and coinsurance.
  - Cash payments often don't count toward an insurance deductible.
  - These are usually facility prices only. The doctor or radiologist may bill separately.
  - Before booking, ask the hospital for the cash price in writing. Uninsured and self-pay patients can request a Good Faith Estimate under the No Surprises Act.
- This is price information, not medical or financial advice.
