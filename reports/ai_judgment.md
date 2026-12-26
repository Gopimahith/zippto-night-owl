# AI judgment report

## Where AI was used

Claude (Anthropic), working as a coding agent, wrote the code, SQL, dashboard, notebook and reports in this repository, and ran them. It also drafted the recommendation. The numbers come from code run on the supplied dataset, not from the model's memory. The dashboard's "Ask the data" page uses keyword rules and fixed SQL, with no language model.

## One specific error, and how it was corrected

**The error.** After a first look at the experiment, the AI treated the two groups as balanced. It had compared only orders per user before launch: 3.41 in both groups, p = 0.83.

**How it was found.** A fuller check compared every pre-launch trait. Two of them differed more than chance would usually allow:

| Trait before launch | Free delivery | Control | p |
|---|---|---|---|
| Customers with any order | 86.82% | 85.77% | 0.002 |
| Days since signup | 253.6 | 256.6 | 0.009 |

The average had hidden this: the free-delivery group had slightly more active customers, each ordering slightly less.

**The correction.** Both differences are now reported, and every effect was estimated again controlling for prior activity, prior orders, tenure and city. The lift in night orders per user barely moved, from 0.0966 to 0.0969. The day-contribution estimate rose from ₹5.01 to ₹5.37 per user and its p-value fell from 0.11 to 0.03. That weakens our own case slightly, so the CFO memo lists it as a risk.

**The lesson.** One passing check is not proof that a randomisation worked.

## Other mistakes caught

| Mistake | How it was caught | Fix |
|---|---|---|
| The working brief given to the AI described net revenue as GMV minus discount. That would show a **profit of ₹329.00** per night order. | Reading `cost_sheet.json`, which says 22% of (GMV minus discount) plus the delivery fee | Used the cost sheet: a **loss of ₹21.52** |
| The experiment table showed a "+296% lift" in margin per night order, although both groups lose money | Looking at the finished dashboard page | A percentage change from a negative base is now left blank |
| The README showed two plan figures cut off instead of rounded (₹90,943 for ₹90,944, and ₹263,484 for ₹263,485) | A test that compares the README with the results | Corrected both; the test now runs on every change |
| The first run on a new computer crashed: a check read the dataset before its download had finished. The AI's own computer already had the files, which hid it. | The first automatic test run on GitHub, which starts with no data | The download now finishes before anything reads the files |
| Four dashboard pages crashed because a chart helper's argument name clashed | The page tests | Renamed the argument and reran the tests |

## How the output was checked

- **Three versions of each answer.** The 12 answers are calculated in DuckDB SQL, in pandas, and in plain Python using only the standard library. The run stops if they disagree.
- **Raw data tests.** Duplicates stored once in UTC and once in IST match exactly after conversion. No order then falls at night before launch or at a store closed at night.
- **Hand-made cases.** Tests cover the 00:00 and 04:00 boundaries, disguised duplicates, repeated refunds, and a store-night with no orders.
- **Experiment.** The confidence intervals were compared with a bootstrap, and the main result with a permutation test.
- **Visual check.** The dashboard and PDF pages were rendered and inspected, which found clipped labels and the "+296%" figure.

## What these checks cannot prove

The same AI wrote all three versions, so a shared misreading of a definition could pass every check. The definitions most worth a human check are the store-cost rule, dating refunds by the original order, and counting 3,702 duplicates across all row types.
