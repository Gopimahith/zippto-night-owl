# Change log

## 27 December 2026: second review

Another AI agent reviewed the project and suggested ten improvements. Each was checked against the code and data first. None of the 12 answers or the headline results changed.

### What changed

| Suggestion | Already there | Added |
|---|---|---|
| 1. Independent validation | Three versions of the 12 answers, inside the project | A standalone audit with no shared code (`checks/independent_check.py`), a [report](reports/independent_validation_report.pdf) that ranks checks by strength, and a sheet for a person to check eight orders by hand |
| 2. Store plan | Simulator and break-even limits | Results for 70% to 100% of orders kept, by city: profit, lost orders, contribution, refunds and on-time delivery. [Report](reports/store_plan_report.pdf), CSV files and separate SQL |
| 3. Experiment | Sample sizes, balance, intention to treat, confidence intervals, Holm correction | [Experiment report](reports/experiment_report.pdf) with shared stores and riders, and statistical against business significance |
| 4. Follow-up test | One sentence in the roadmap | A four-week design with hypotheses, limits, sample sizes and decision rules. **It has not been run** |
| 5. Refunds | Two sensitivities | The plan under six views, including refunds, a possible loss of day orders, and only 70% of orders kept |
| 6. Dashboard | Decision on the first screen | Plan value, key assumption and on-time effect beside it; pages grouped into Decide, Evidence and Check; retention and stricter-accounting sections |
| 7. Forecast | Baselines, holdout and prediction ranges | Errors by city, and the forecast if everyone paid the fee |
| 8. AI judgment | Mistakes and fixes | A human sign-off table, two more mistakes, and what is still uncertain |
| 9. Engineering | Pipeline, tests and GitHub Actions | Two internal checks and six tests. The pipeline now also stops if the standalone audit fails |
| 10. Jury preparation | Three answers in the README | [Five-minute presentation](reports/jury_presentation.pptx) with speaker notes, and [26 questions and answers](reports/jury_qa.md) |

For submission, the CFO memo, business analysis and data quality report are also combined in one PDF: [full report](reports/night_owl_report.pdf).

### What the new work found

- The plan beats closing Gurugram and Hyderabad at night only if they keep at least 87% of their night orders.
- Counting lost refund margin and a possible loss of day orders, the plan would lose ₹36,572. It is still ₹678,321 better than today.
- Busier stores were slightly less punctual: about 0.8 points for every ten extra orders a night.
- A plain 14-night average forecasts about as well as our model.

### What was tested

| Test | Result |
|---|---|
| Full pipeline from the raw files | Passed |
| Internal checks | 35 of 35 passed |
| Standalone audit | 25 of 25 passed |
| Automated tests, including all nine dashboard pages | 48 of 48 passed |
| Presentation opened and exported in PowerPoint | Passed |
| PDF pages, slides and changed dashboard pages inspected by the AI | Problems below fixed |

### What failed along the way, and was fixed

- The first rebuild stopped because the jury Q&A asked for a column that did not exist.
- One new test failed because it searched for text instead of checking imports. The test was wrong, not the audit.
- PowerPoint drew negative bars hollow.
- A slide and the memo each overstated a result. Both are described in the [AI judgment report](reports/ai_judgment.md).

### What remains unverified

- **The official answer key.** We have not seen it.
- **Human checks.** None is recorded. The same AI wrote the project and its audit.
- **Customers moving to other stores.** Nobody has tested it.
- **Trip distance and store-cost savings.** The data does not show either.
- **The effect of ending free delivery.** Only the proposed test can show it.
