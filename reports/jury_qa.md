# Jury questions and answers

Short answers to the questions a judge is most likely to ask. The figures are filled in from the results when the pipeline runs.

## Unit economics

**How did you calculate margin?**

22% of (GMV minus discount), plus the delivery fee, minus the rider cost for that hour, minus ₹7 packaging. Night orders also share ₹2,300 per store per night. Night orders make -₹21.52 and day orders ₹97.17.

**Why not use GMV minus discount as revenue?**

Because the cost sheet says Zippto keeps 22% of it. Using the full amount would show a profit of ₹329.00 per night order and reverse the answer.

**Break-even is 47 orders in one place and 38 in another. Which is right?**

Both. It is 47 today, while about half the customers get free delivery. Once everyone pays ₹25, each order earns more, so it falls to 36 to 38 depending on the city.

## Store costs

**What about store-nights with no orders?**

They would still be charged. We start from all 16 stores and 56 nights, 896 store-nights, before looking at orders. In this data 0 were empty, and a test covers the case.

**Is the ₹2,300 really saved when a store closes?**

The cost sheet treats it as a cost per night-enabled store per night, so we assume it stops. If part of it is a fixed lease, the saving is smaller. The simulator has a slider for this. We would ask Finance to confirm it first.

**Why close stores in Gurugram and Hyderabad but not Mumbai?**

Mumbai has 40 orders per store-night and is near break-even once the fee is charged (-₹6,086, range -₹36,899 to ₹24,728). Halving its stores would mean about 73 orders per store-night, more than the busiest night we have seen (66).

## The experiment

**Could the experiment result be wrong?**

Yes, in four ways. Two traits differed slightly before launch. We know who was offered free delivery, not who noticed. Free delivery never ended, so we did not see what happens after. And both groups share stores and riders.

**Which traits were unbalanced, and does it matter?**

Customers active before launch (86.8% against 85.8%, p = 0.002) and days since signup (254 against 257, p = 0.009). After controlling for both, the lift in night orders goes from 0.0966 to 0.0969 per customer. The conclusion does not change.

**Why count customers who never ordered?**

Because assignment was random, but ordering was a choice. Comparing only people who ordered would compare two groups that chose themselves.

**The lift is significant. Why end free delivery?**

Significant means the effect is probably real, not that it is good. Free delivery added orders, and each extra one lost ₹129.

**You tested 13 outcomes. Is this a lucky find?**

No. The night results survive the Holm correction by a wide margin. The drop in total contribution does not on its own (p = 0.020, corrected 0.102), and we say so.

**Do shared riders spoil the test?**

We found no sign of it. On-time rates were 80.4% for free orders and 80.3% for control. We cannot rule it out.

**Did free delivery create a habit?**

We saw no sign of one. The lift fell from 32% in the first two weeks to 4% in the last two, and night customers do not order more by day. Only the next test can show what happens after free delivery ends.

## Refunds

**Why are refunds not in the headline margin?**

The cost sheet does not say how they affect margin, so we follow it and show the alternatives. Losing the 22% margin gives -₹24.36 per night order. Writing off the goods too gives -₹34.44.

**Does the plan still make money after refunds?**

It makes ₹69,179 if only the margin is lost. If every refunded item is written off, it loses ₹207,340. That is still ₹803,172 better than today.

**Why date refunds by the original order?**

Every refund row is stamped exactly six hours after its order. Using that time would move evening refunds into the night and show 3.71% instead of 2.72%.

## The recommendation

**What is the weakest part of your plan?**

The assumption that customers move when stores close. It is worth ₹515,200 and nobody has tested it. Gurugram must keep 89% of its night orders and Hyderabad 85%. Below 87% overall, closing both cities at night is better.

**Do you have any evidence that they will move?**

Only indirect. Of customers with four or more night orders, 99% in Gurugram and 98% in Hyderabad already got orders from more than one store. We have no addresses, so we cannot check distances.

**Why not just close those two cities at night?**

It is the safer choice: ₹69,344 over the same period without relying on customers moving. We suggest a four-week trial first because it could earn up to ₹77,827 more, with a clear point at which to stop.

**Will charging the fee hurt day orders?**

Possibly. Free-delivery customers brought in slightly more by day. It is not proven (p = 0.11, or 0.03 after adjusting for pre-launch differences), but losing it would cost about ₹105,751. With refund margin as well, the plan would lose ₹36,572, which is still ₹678,321 better than today. The next test measures this.

**What happens to service when stores close?**

Busier store-nights were hardly slower: about 0.8 points less on time for every ten extra orders. That does not include longer trips, which we cannot measure. So on-time delivery is a stop condition.

## The forecast

**Is your model better than a simple average?**

Not clearly. On the 14 nights we held back, the model's total error was 2.89% and a plain 14-night average's was 2.86%. The average was better in 3 of 4 cities. The model's use is that it gives a range.

**What if you charge the fee?**

The main forecast of 13,880 night orders assumes today's policy. With everyone paying we would expect about 13,378 (-3.6%). It does not include closing stores.

## Trust

**AI wrote this. Why should we believe it?**

Because you can check it. A separate program that shares no code with the project recalculates the main numbers from the raw files, and the raw data itself supports the cleaning rules. 35 internal checks also run every time. The remaining risk is a definition the AI misread everywhere, which only a person can catch. outputs/hand_check_sheet.csv is there for that.

**Why 3,702 duplicates?**

That is every repeated order ID in the raw file, including cancelled, refunded and test rows. Counting only delivered orders gives 3,461, and only exact copies gives 1,133. Our clean data is the same either way.

**What would you do with more time or data?**

Run the four-week test (a proposal: 8,400 customers stay on free delivery), get addresses and trip distances, confirm which store costs really stop, and log app visits so that we can measure conversion.
