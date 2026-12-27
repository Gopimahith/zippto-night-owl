# AI judgment report

## What AI did

Claude (Anthropic), working as a coding agent, wrote the code, SQL, tests, dashboard, notebook, presentation and reports in this repository, and ran them. It also drafted the recommendation. A second AI agent reviewed the finished project and suggested improvements; Claude checked each one against the code and data before acting on it.

The numbers come from code run on the supplied dataset, not from a model's memory. The dashboard's "Ask the data" page uses keyword rules and fixed SQL, with no language model.

## What a person has checked

**Nothing is recorded here yet.** Every check described below was run by the AI or by code it wrote. The team should complete this table before submitting and leave a row blank if it was not done.

| Check | Where to look | Checked by | Date | Result |
|---|---|---|---|---|
| Work out eight orders by hand | `outputs/hand_check_sheet.csv` | | | |
| Store cost: every open store-night is charged, even with no orders | `cost_sheet.json` and question 6 | | | |
| Refunds are dated by the original order | Question 9 | | | |
| Duplicates are counted across all row types (3,702) | Question 10 | | | |
| Agree with the recommendation and its limits | CFO memo | | | |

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
| A draft slide said the plan beats today "even in the weakest case", but every case it covered assumed that no customers leave | Rereading the finished slide | Added a case that also loses 30% of orders, and changed the wording |
| A draft memo said the fee may cost "up to" ₹105,751 of day contribution. That is the central estimate, not the maximum. | Rereading the finished memo | Now says "about" |

## How the output was checked

The [independent validation report](independent_validation_report.pdf) separates these by strength.

- **Raw data.** Orders stored once in UTC and once in IST match exactly after conversion. No order then falls at night before launch or at a store closed at night.
- **A standalone program.** `checks/independent_check.py` reads the raw files and recalculates the main numbers in exact decimals. It shares no code with the project. A test confirms that it fails when a published number is changed.
- **Three versions of each answer.** The 12 answers are calculated in DuckDB SQL, in pandas and in plain Python. The run stops if they disagree.
- **Hand-made cases.** Tests cover the 00:00 and 04:00 boundaries, disguised duplicates, repeated refunds, and a store-night with no orders.
- **Experiment.** The confidence intervals were compared with a bootstrap, and the main result with a permutation test.
- **Visual check.** The AI rendered and inspected the dashboard, PDF and slide pages.

## What is still uncertain

- **A shared misreading.** The same AI wrote every version, so if it misread a definition, all of them could agree and be wrong. Only a person or the answer key can settle that.
- **Customers moving between stores.** The store plan depends on it, and nobody has tested it.
- **Day orders.** Charging the fee may cost some. The evidence is mixed: p = 0.11, or 0.03 after adjustment.
- **Delivery distance.** The data has no addresses, so the effect of closing a store on trip length is unknown.
- **Store cost.** We assume the full ₹2,300 stops when a store closes at night. Finance should confirm it.
