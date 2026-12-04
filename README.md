# Alternative data provenance kit in Python

Check every row of a web data delivery before it enters an investment or risk pipeline: the page it was read from, when it was read, its license, and whether anyone in it has opted out. The checks follow the questions an institutional data buyer asks in a FISD style alternative data due diligence questionnaire, and they run on any CSV or JSON rows, from SpecStream or from any other vendor.

```bash
git clone https://github.com/specstream/fisd-alternative-data-provenance-kit
cd fisd-alternative-data-provenance-kit
python provenance.py demo        # no key, free: checks a live SpecStream sample end to end
```

```
Manufacturers, suppliers and exporters in Germany: 10 rows checked, 9 accepted, 1 rejected {'opt out': 1}
read time from the delivery: 2026-11-18; accepted file SHA256 e1ba3524f019e743...
files: checked/accepted.csv, checked/rejected.csv, checked/manifest.json
```

The demo reads the 10 newest rows of a ready list, puts the first company's website on a suppression list as a hash, and shows that row rejected while the other 9 pass with their source page and read date.

## The checks

| Check | Passes when | Due diligence question it answers |
|---|---|---|
| Source | The row names an http or https page it was read from (`source_url`, `Source`, `Source page`) | Can every value be traced to where it came from? |
| Read time | The row has a read time (`last_verified_utc`, `Read (UTC)`), or the delivery states one with `--as-of`; not in the future and not older than `--max-age-days` | How fresh is the data, and is that stated per record? |
| License | The row names its license (`Licence`), or the delivery does with `--license` | Under what terms was each record collected and can be used? |
| Opt out | No email, website or phone in the row matches a hash on your suppression list | Are people who asked to be left out removed before delivery? |
| Lineage | Each accepted row gets `_row_sha256`, and `manifest.json` holds the SHA256 of the accepted file | Can you prove later that a stored record is the one delivered? |

## Your own opt out list, kept as hashes

```bash
printf "privacy@example.com\nexample.org\n+33 4 68 00 00 00\n" > suppression.txt
python provenance.py hash suppression.txt > optout.sha256
python provenance.py check delivery.csv --optout optout.sha256 --as-of 2026-12-01 --license "Vendor terms 2026"
```

Each value is normalized (lowercase email, host without `www`, phone as digits) and stored as the SHA256 of its kind, a zero byte and the value, so the list never holds a readable email or phone. `check` exits with code 1 when any row is rejected, so it can gate a pipeline step in CI or Airflow.

SpecStream applies the same principle on its side: anyone can ask to be left out on the [opt out page](https://specstream.ai/opt-out) without an account, SpecStream keeps only a one way SHA256 hash of each detail, and the exclusion also applies to results customers have already saved.

## On SpecStream data

Every value SpecStream returns carries its source URL and the time it was read. Rows in the ready datasets carry the official record or page they were built from, and each dataset states the file or release date it was read from. DORA subcontractor rows carry `source_url` and `last_verified_utc` on each row:

```bash
python provenance.py check examples/stripe.com.json --license "SpecStream API terms"
```

## Due diligence documents

* Answers to the alternative data due diligence questionnaire: [specstream.ai/compliance-ddq](https://specstream.ai/compliance-ddq), and the full text as Markdown: [specstream-alternative-data-ddq-2026.md](https://specstream.ai/downloads/specstream-alternative-data-ddq-2026.md)
* Security: [specstream.ai/security](https://specstream.ai/security)
* Data processing agreement: [specstream.ai/dpa](https://specstream.ai/dpa)
* Opt out: [specstream.ai/opt-out](https://specstream.ai/opt-out)

## Data to run it on

* Manufacturers, store locations and private fund managers as ready datasets: [manufacturer data](https://specstream.ai/supply-chain-manufacturer-data), [store location data](https://specstream.ai/retail-store-locations-data) and [investor data](https://specstream.ai/vc-pe-investor-data)
* Python starter for those three datasets: [global-manufacturers-retail-locations-python](https://github.com/specstream/global-manufacturers-retail-locations-python)
* DORA register rows with a source page on every row: [eu-ai-act-nis2-dora-vendor-register](https://github.com/specstream/eu-ai-act-nis2-dora-vendor-register)
* Every request ready to run in Postman: [SpecStream API collection](https://www.postman.com/specstream-9463290/specstream/collection/b1o0cmn/specstream-api)
* Prices: web search $5 per 1,000 ($1 on the fast tier), Extract API $0.80 per 1,000 pages, ready lists from $15 for 100 rows; $2 of credit when you sign up, no card. Monthly plans: Starter $49, Growth $199 and Scale $499, each fee paid back as API credit; Enterprise from $2,500 a month: [specstream.ai/pricing](https://specstream.ai/pricing)

## License

MIT
