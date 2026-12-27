# Zippto Night Owl: is midnight delivery making money?

India AI Open, Round 2, Data Analyst (Build).

[![Tests](https://github.com/Gopimahith/zippto-night-owl/actions/workflows/tests.yml/badge.svg)](https://github.com/Gopimahith/zippto-night-owl/actions/workflows/tests.yml)

**No. Night Owl lost ₹631,513 in its first eight weeks, or ₹21.52 on every night order. Day orders make ₹97.17 each.**

**Decision: modify it.** End free night delivery, keep Bengaluru, keep Mumbai on a four-week review, and cut Gurugram and Hyderabad from four night stores to two.

**What that is worth:** about **+₹147,171** over the same eight weeks (95% range from sampling alone ₹90,944 to ₹203,398), or ₹69,179 after lost margin on refunds. This assumes night customers in Gurugram and Hyderabad all move to the stores left open, which is untested.

| Why | Evidence |
|---|---|
| Too few orders per store | A night order earns ₹48.71 before store cost. Each store costs ₹2,300 a night and gets 32.7 orders. Break-even is about 47 as run today, and 36 to 38 by city once everyone pays the ₹25 fee. |
| Free delivery loses money | It raised night orders per user by 14.9% (95% CI 10.1% to 19.5%) but cut night contribution by ₹12.48 per user. Each extra order it produced lost ₹129. |
| No sign of a lasting habit | The lift fell from 32% in the first two weeks to 4% in the last two, while delivery was still free. |

**Live dashboard:** https://gopimahith-zippto-night-owl-dashboardapp-qalmwk.streamlit.app/

![Dashboard overview](docs/dashboard.png)

**Start here:** [Full report](reports/night_owl_report.pdf) (CFO memo, the 12 answers, experiment, forecast and data quality in one PDF) · [CFO memo](reports/cfo_memo.pdf) (one page) · [Business analysis](reports/business_analysis.pdf) · [Five-minute presentation](reports/jury_presentation.pptx) · [Jury Q&A](reports/jury_qa.md)

**The detail:** [Experiment report](reports/experiment_report.pdf) · [Store plan report](reports/store_plan_report.pdf) · [Independent validation](reports/independent_validation_report.pdf) · [Data quality report](reports/data_quality_report.pdf) · [AI judgment](reports/ai_judgment.md) · [Notebook](notebooks/zippto_analysis.ipynb) · [Change log](CHANGELOG.md)

## What the plan is worth

| Step | Night contribution, 8 weeks | How sure are we? |
|---|---|---|
| Today | -₹631,513 | Measured |
| Charge the ₹25 fee everywhere | +₹263,485 | Based on the randomised control group |
| Two night stores instead of four in Gurugram and Hyderabad | +₹515,200 | Assumes customers move to the stores that stay open |
| **Our plan** | **+₹147,171** | |

The store step is the weak point: nobody has tested whether customers would move. So we show the whole range.

| Night orders kept in Gurugram and Hyderabad | 70% | 75% | 80% | 85% | 90% | 95% | 100% |
|---|---|---|---|---|---|---|---|
| Night result, all cities | -₹30,737 | -₹1,086 | ₹28,566 | ₹58,217 | ₹87,868 | ₹117,520 | ₹147,171 |
| After refund margin | -₹101,302 | -₹72,888 | -₹44,475 | -₹16,062 | ₹12,352 | ₹40,765 | ₹69,179 |

Gurugram must keep 89% of its night orders and Hyderabad 85% to break even. Below 87% overall, closing both cities at night is better: that leaves ₹69,344. On-time delivery in those cities may slip from about 80% to 78% as the stores get busier. Longer trips could make it worse, and the data cannot show that.

**Stricter accounting.** The fee may also cost some day orders. That is not proven, but counting it together with lost refund margin gives a loss of ₹36,572. That is still ₹678,321 better than today.

The dashboard's **Decision simulator** lets you change these assumptions.

## The 12 answers

The queries are in [outputs/answer_table.csv](outputs/answer_table.csv) and [sql/business_questions.sql](sql/business_questions.sql).

| # | Question | Answer |
|---|---|---|
| 1 | Delivered orders after cleaning | 316,981 |
| 2 | Net GMV by city since launch | Bengaluru ₹32,123,771.74; Mumbai ₹29,164,027.49; Gurugram ₹17,017,372.66; Hyderabad ₹16,815,852.52 |
| 3 | Night share of orders | 16.89% |
| 4 | Average order value | Night ₹475.08; day ₹575.30 |
| 5 | On time | Night 80.31%; day 66.58% (the promise is 15 minutes at night, 10 by day) |
| 6 | Contribution margin per order | Night -₹21.52; day ₹97.17 |
| 7 | Worst city per night order | Hyderabad, -₹52.14 |
| 8 | Night repeat rate | 85.72% |
| 9 | Refund rate | Night 2.72%; day 1.81% |
| 10 | Duplicate rows removed | 3,702 |
| 11 | Raw rows in UTC | 102,224 |
| 12 | Night orders per assigned user | Free delivery 0.7467; control 0.6501; lift +14.85% |

## Run it

You need Python 3.12. The first run downloads the official dataset (9 MB).

```bash
python -m venv .venv
.venv\Scripts\activate            # macOS or Linux: source .venv/bin/activate
pip install -r requirements.txt

python -m src.pipeline            # rebuilds outputs/ and reports/, and stops if any check fails
pytest -q                         # 48 tests
python checks/independent_check.py # optional: the standalone audit on its own (the pipeline also runs it)
streamlit run dashboard/app.py    # dashboard at http://localhost:8501
```

On Windows, use a short folder path such as `C:\zippto`, because some packages exceed the 260-character path limit.

To rerun the notebook: `jupyter nbconvert --to notebook --execute --inplace notebooks/zippto_analysis.ipynb`

## How it works

```mermaid
flowchart LR
  A[Raw files] --> B[Staging: typed and flagged, nothing removed]
  B --> C[Clean orders: delivered, refunds attached]
  C --> D[Margins and store-nights]
  D --> E[12 answers, experiment, forecast]
  E --> F[Validation: 35 internal checks]
  F --> G[CSV outputs, reports, slides, dashboard]
  A --> H[Standalone audit: 25 checks, no shared code]
  H --> F
```

| Folder | Contents |
|---|---|
| `src/` | Cleaning, unit economics, answers, experiment, forecast, validation, reports |
| `checks/` | A standalone audit that reads the raw files and shares no code with `src/` |
| `sql/` | The same cleaning, margins and answers written separately in DuckDB SQL |
| `dashboard/` | Streamlit app: 9 pages, including a decision simulator, with filters for city, date, week, hour, night/day and group |
| `outputs/` | Every result as CSV |
| `reports/` | The PDFs, the presentation, the jury Q&A and the AI judgment report |
| `tests/` | Logic, real-data and dashboard tests, run by GitHub Actions on every change |
| `data/` | [Data dictionary](data/README.md); the data files themselves are not committed |

## Judge questions

**One cleaning decision.** Refunds are dated by their original order. Each refund row is stamped six hours after its order, so evening refunds would land in the night window and show a night refund rate of 3.71% instead of 2.72%.

**How margin is calculated.** 22% of (GMV minus discount), plus the delivery fee, minus the rider cost for that IST hour, minus ₹7 packaging. Nights also carry ₹2,300 for each of the 896 store-nights, shared across that store-night's orders. The cost sheet's 22% matters: treating GMV minus discount as revenue would turn the loss into a ₹329 profit per order.

**Why the experiment could be wrong.**
1. Two traits were slightly unbalanced before launch. Controlling for them does not change the conclusion.
2. We know who was assigned free delivery, not who noticed it.
3. Free delivery never ended, so behaviour after it stops is unknown.
4. Both groups share stores and riders, so one can affect the other.
5. We tested 13 metrics. The night results survive correction for that. The drop in total contribution (₹7.47 per user, p = 0.020) does not on its own (0.102).

## Known limits

- The cost sheet does not cover refunds, so the headline leaves them out. Counting them makes nights worse: -₹24.36 to -₹34.44 per order.
- Halving stores in Gurugram and Hyderabad assumes customers move to the remaining stores. That is untested, which is why we recommend a four-week trial with a break-even limit.
- The forecast (13,880 night orders in the next 28 nights, 95% range 13,476 to 14,299) assumes free delivery continues. If everyone paid the fee we would expect about 13,378. A plain 14-night average predicts the total about as well.
- The same AI wrote the project and its checks. No human check is recorded yet; [outputs/hand_check_sheet.csv](outputs/hand_check_sheet.csv) is ready for one.
- "Ask the data" recognises set question types by keyword. It says so when it does not understand.

## Bonus work

- **Do night users order more by day?** No: 3.44 day orders each, the same as everyone else (p = 0.96).
- **Four-week forecast** by city, tested on 14 held-out nights (2.9% error on the total).
- **Ask the data** chat page in the dashboard.

## Roadmap

1. Restore the ₹25 fee, and keep a random 20% of customers on free delivery for four weeks to measure what happens when it ends. The [experiment report](reports/experiment_report.pdf) has the full design. This test has not been run.
2. Run Gurugram and Hyderabad on two night stores each for four weeks.
3. Log app opens and offer views, so conversion per visitor can be measured.
4. Add actual costs per store and per refund.

## Publish your own copy of the dashboard

On [Streamlit Community Cloud](https://share.streamlit.io), create an app from this repository with `dashboard/app.py` as the main file and Python 3.12 under advanced settings. It needs no secrets. The first load downloads the dataset and runs the analysis; later visits use the cached result.
