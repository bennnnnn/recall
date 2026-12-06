# Money: loans, cards, savings and live rates

"What is my mortgage for a $300k house at 1%?" gets a worked answer, a card with sliders for
the amount, the rate and the term, and a note that compares the rate with today's average:

> **Note:** 1% is not a realistic 30-year fixed mortgage rate. As of Oct 16, 2026, the average
> in the United States is 6.27% ([Mortgage Rates - Freddie Mac](https://www.freddiemac.com/pmms)).

The reply's numbers are the server's, never the model's arithmetic. The phone redraws the card
as a slider moves by **evaluating** the formula the server sent; it never solves anything.

## Where it lives

| Part | Path |
|------|------|
| Products, formulas, defaults, slider ranges (data, not code paths) | `apps/api/app/modules/money/catalog.py` |
| Reading a request (product, amount, rate, term, payment, currency, country) | `apps/api/app/modules/money/read.py`; the kind (a used car), `kinds.py`; the term, `terms.py` |
| A science's problem is no request: a line the subject order reads as physics or chemistry ("a screw jack ... lift a car weighing 9000 N ... efficiency is 40%") gets no card and no rate note; maths keeps its money lines (a card payoff) | `MoneyPeer.yields_to` (`apps/api/app/modules/money/subject.py`), asked by routing (`reads`) and by turn prep with the turn's own subject reading |
| How often the rate, the payments and the deposits run ("2% per month", "48 monthly payments") | `apps/api/app/modules/money/periods.py` (the one period vocabulary); what each period word belongs to and the loan's own schedule ("8 quarterly payments", never "HOA dues paid quarterly"), `schedule.py`; whose payments a phrase names (the loan's own, never "our insurance's"), `ownership.py` |
| Whether a reading is one the product is worked at (term on its slider, two payments, a rate it is quoted at, "borrowed" from a lender at a rate, a stated payment, one loan named, the level shape: no first payment timed otherwise, no balloon) | `apps/api/app/modules/money/fits.py` |
| A what-if that changes the chat's last request ("what if i only do 3 years instead") | `apps/api/app/modules/money/follow_up.py`, its grammar `change_line.py` |
| A loan told over two lines ("I am planning to buy a car", then "20k with 6 percent") | `apps/api/app/modules/money/purchase.py`; what each loan buys, `Product.goods` |
| The turn's money requests read once in the SymPy pool, beside the message's other readings (the user's earlier lines, one window for turn load and the money turn: `chat/turn_prep/reading.earlier_user_lines`) | `apps/api/app/modules/money/reading.py` (`request_of`, `standing_of`), asked through `MoneyPeer.read_requests` |
| A request told over many lines, or in words no rule reads, on a turn the read calls money | `apps/api/app/modules/money/model_read.py` (the model's reading), `read_check.py` (each value held to the chat); chat side `modules/chat/turn_prep/money.py` |
| The card's currency and the country a rate search names | `apps/api/app/modules/money/currencies.py` |
| Numbers for the asked values, the prompt block and the note | `apps/api/app/modules/money/solve.py`, `block.py`, `note.py` |
| Today's average rate: one web search, one checked structured read, cached | `apps/api/app/modules/money/rates.py` |
| The calculator fence and its self-check | `apps/api/app/modules/money/fence.py`, `schemas.py` |
| The turn: prepare beside the prompt, finish after the stream | `apps/api/app/modules/money/service.py` (chat asks it through `money/subject.py`, the registry's `MONEY`), `apps/api/app/modules/chat/turn_prep/money.py`, `apps/api/app/modules/chat/finalize/finalize_money.py` |
| Settings (`money_enabled`, `money_rate_cache_seconds`, `money_unrealistic_ratio`) | `apps/api/app/core/settings/money.py` |
| The checked formula tree (shared with physics) | `apps/api/app/services/law_binding/expression.py` (`to_tree`) |
| The card | `apps/mobile/components/rich/CalculatorBlock.tsx` |
| The evaluator twin | `apps/mobile/lib/money/formulaTree.ts` |
| The slider | `apps/mobile/ui/controls/Slider.tsx` |

## Products are data

A product is one catalog row: its inputs (each with a unit, a default and a range rule), its
outputs (each a formula over the inputs), the words that name it, and how to look up its
average rate today (`RateLookup`: what the rate is called, the terms averages are published for,
the plausible range and how recent a figure must be). Adding a product is one row; nothing else
branches on its name. A kind of a product priced apart is a `Variant` on its row, with its own
words and `RateLookup`: "a used car for 14000" (also pre-owned, certified pre-owned,
second-hand) is a car loan looked up at the used-car average, cached apart from the new-car one
and named in the reply ("used car loan rate"; used-car averages are published for every term at
once, so that lookup names none). The kind counts only in two fixed phrases about the vehicle
being bought: "buying a used car" (also buy, financing, finance, getting, get, purchasing,
purchase, thinking of buying, looking at; pre-owned, second-hand, certified pre-owned; car,
truck, SUV, vehicle) and "a loan for a used car", and never after "or", "vs", "instead of",
"than", "rather", "not", "sold", "selling" or "paid off" anywhere earlier in the message (that
used car is the alternative or another one). Missing a used car is the safe direction: the
reply then uses the new-car average and says so. New or no kind said is the row's own lookup.

The row's own lookup starts beside a variant's. When the variant's finds nothing in time, the
row's own average stands in and says so: the reply and the note name it ("today's average
60-month new car loan rate") and add the variant's `stand_in` words ("No used-car average was
found; used-car loans usually cost more."), the model is told never to call it a used-car rate,
and a rate the user gave is not called unrealistic beside it. The first live used-car ask found
no used-car average and got no numbers at all, where the new-car average had worked it. Version
1 rows:

- **Loan** (mortgage, car, personal, student, any other amortised loan): amount, annual rate,
  term → payment, total interest, total paid. A rate of 0% pays amount ÷ payments. It is
  paid monthly unless the request says otherwise ("8 equal quarterly payments", "5 annual
  payments", "weekly payments", "payments made each quarter", "12 payments a year"): a
  setting of the row (`payments`), written into the card's trees as a number like savings'
  compounding, and the card's payment readout says per what ("Quarterly payment",
  `Output.labels`). It compounds by the period it is paid; one compounded or charged by
  another ("12% compounded monthly, quarterly payments", "1% per month repaid quarterly")
  is left to the model. Every two weeks, twice a month and daily are no frequency it pays.
  Every period word is read in one vocabulary (`periods.py`: "quarterly", "each quarter",
  "twice a year", "four times a year", "every 3 months", "every six months", "p.a.", "pm"),
  which compounding, sums, payments and the reply check share, and is given what it belongs
  to (`schedule.py`): the rate's own period beside its percent, a compounding's, a sum's
  ("$200 a month"), the payments', an amount asked ("how much a month"), another noun's
  ("annual income", "quarterly taxes"), or nothing. Two reviews (2026-11-14) found another
  thing's frequency setting the schedule ("how much do I pay annually?" worked as one payment
  a year; "My salary is $4,000, paid weekly", "HOA dues paid quarterly" and a car lease's
  "the payments are quarterly" made a mortgage weekly or quarterly), so the default changed:
  a frequency sets the schedule only in the loan's own sentence (one naming it or its rate),
  in a message naming one loan, in one form: its payments' noun phrase with only a count, a
  sum, "equal" or the loan's name in it, opened by a word such as "with", "in" or "the",
  with nothing after it but a sum, a term, a rate or the clause's end ("in 8 equal
  quarterly payments", "payments made each quarter", "12 payments a year", "twelve
  payments a year"); or the loan repaid or paid, as its own participle or with the loan as
  object ("a loan of $10,000 at 6%, payable quarterly", "paid back yearly", "repay it
  monthly"). A non-monthly frequency of payments said any other way there, or in a sentence
  about payments or "it", works no numbers ("I can make extra payments annually", "I'm paying
  it weekly", "What is my quarterly payment?", "monthly or quarterly payments"); one in a
  sentence about something else is ignored and the loan stays monthly ("My salary is $4,000,
  paid weekly. What's my payment …"). A question about a period's total ("how much do I pay
  annually?") changes nothing. Payments of another kind or payee in the loan's own sentence
  ("plus 2 balloon payments", "12 late payments", "my HOA payments") mean no level loan the
  card works. "The yearly payment" asked with no schedule, compounding or rate period beside
  it works none ("what is my yearly mortgage payment?" may be twelve monthly ones).
  A loan paid other than monthly runs over a whole number of its payments: 30 months paid
  yearly (2.5 payments) is not worked, and its card's term slider steps by whole payments
  (a car loan paid yearly by 12 months). The reply's payment is checked against the card's
  in the loan's own period ("$916.80 a quarter", `agreement.py`).
- **Card payoff**: balance, APR, monthly payment → months to pay off, total interest. A payment
  at or below the first month's interest never pays it off, and the card says so.
- **Savings**: starting amount, monthly deposit, annual rate, years → final balance, total
  deposited, interest earned. Interest compounds as often as the request says ("compounded
  quarterly", "with semi-annual compounding", "compounded daily"): a setting of the row
  (`Product.settings`, `per_year`), not a slider, written into the card's trees as a number
  (`Product.outputs_at`), monthly when it says none, and the block names it so the reply
  does. A start grows (1 + rate/n)^(n·years); a deposit made each month grows by the month's
  share of that. Each compounding word is read with what follows it ("compounded per
  quarter", "on a quarterly basis") or the one word before it ("semi annual compounding");
  spaces and hyphens are one. Any compounding word whose frequency isn't read so
  ("continuously", "compounded and paid quarterly", a bare "compounded"), two that disagree,
  or a loan compounded other than monthly is left to the model, never worked as monthly; a
  card's APR is charged by the month however it compounds (`compounding.py`; live
  2026-10-31, "compounded quarterly" was worked monthly).
- **Investing** (invest, investing, investment, retirement): the same inputs and results as
  savings, with no average looked up: a market's return has no bank average to judge it by.
- **What an income can afford** (`afford`): yearly gross income, monthly payments on other
  debts (0 unless said), annual rate, years → the most monthly payment for the home and the
  most the income can borrow, by the common 28/36 rule lenders use as a guide: the home's
  payment at most 28% of the gross monthly income, every debt's payments with it at most 36%
  (`Product.basis`, said in the block, with what it leaves out: tax, insurance, the down
  payment). Its rate is today's mortgage average when none is given. No word names it: only
  the model's reading of the chat does ("what mortgage can I afford?", "can I afford a $1
  million home?", whose price the block sets beside the result).
- **Savings goal** (`goal`): the sum to have, what is already put aside (0 unless said), a
  yearly rate (0 unless said: money put aside earns nothing unless the user says where) and
  the months to save it in → the monthly deposit needed, the total put in and the interest
  earned. No average is looked up. No word names it: only the model's reading of the chat
  does ("2000 saved by august, how much a month", "20k in 2 years"; saving up for a car or a
  trip is a goal, never a loan). A deadline said as a month ("by August", "by June 2027") is
  the months from this month to that one, which the server counts and holds the reading to.
- **Time to a savings goal** (`goal_time`): the sum to have, what is already put aside (0
  unless said), the monthly deposit and a yearly rate (0 unless said) → the whole monthly
  deposits until the goal is reached, the total put in and the balance then; the block also
  gives the balance a month before, short of the goal, so "after 12 months do I have enough?"
  is answered from it. No word names it: the model's reading of a goal named with a monthly
  deposit and no time to reach it by is one ("a laptop, its 45000 birr. i can save 3500 birr a
  month, bank gives 7% interest per year. how long" was worked as savings that *started* at
  45,000, and "12.2 months" then "you have enough after 12 months" where the 13th deposit
  reaches it; round 2 live chat, 2026-12-06). The savings word rule reads no lump sum beside
  a monthly deposit unless a word says it is already put aside ("I have", "starting with",
  "already"): such a sum may be the start or the goal, and the model's reading says which.
- **Paying a loan off sooner** (`extra`): the amount, the yearly rate, the term in months and
  an extra the user pays each month on top of the payment → the interest saved, the whole
  payments with the extra (the last one may be smaller) and the total interest; the block adds the
  loan's own payment, its interest over the full term and the last payment. The interest is
  that schedule's to the cent: every whole payment, then the balance left with its month's
  interest (`floor` in the tree). No word names it: only the model's reading, of an extra the
  user states ("how much would i actually save w the extra 50" got "roughly $250 to $270"
  and then a defended "$250" where it is $291.73; jordan#10-11). A reply never picks an
  extra, a deposit or a price itself and works figures for it (`MONEY_NO_INVENTED_SUM`).
- **Down payment**: a loan with money down says, beside the loan's own total, what the thing
  costs in all with the down payment ("Total paid: $8,124.11, including the $2,000.00 down
  payment" was the loan's total alone; jordan#7).

**One value per slot.** The word rules work a request only from what it says once, read whole: one
sum for each input, one rate, one term, one money down, one compounding. Two rates or two
terms (a comparison, a refinance, "15 or 30 years"), two sums for one input, a sum the reader
cannot read whole ("5 lakh", "1.2 billion"; digits are read in every grouping: "250,000.50",
"250.000,50", "5,00,000", "10 000" and "250 000,50" (spaced thousands; with plain spaces only
as a round thousand or a short lead and one group, so "250 300 dollars" and "250 300 450"
may be lists and are no sum); a rate's decimal comma is its decimal point, "3,5%" is 3.5%, and
"3,125%" could be either, so it is not read), a deposit paid each week, or a compounding word it cannot read
give no worked numbers from the word rules and no card: the model answers. The model's reading
works one comparison the word rules do not: two values for one slot, both in the user's last
line, with every other value the same and a rate the user gave when the term is what differs
(see "Two options compared" below). "N% down" is always the share of the
price put down, never the rate; a plan's name ("401k", "529 plan") is no sum; interest said
to be simple ("if interest is simple", "no compounding", "I = PRT") is left to maths.

**A rate's period and a count of payments** (`periods.py`, `terms.py`; live 2026-11-14, a
grade 12 book: "repay the loan in 48 equal monthly payments … 2% per month on the unpaid
balance" was worked as a yearly 2% over a 5-year term it assumed, 1,665.14 a month where the
loan costs 3,097.17). A rate's period is read from the words beside its percent, after it
("2% per month", "1% a month", "3% per quarter", "12% per annum", "1% p.m.", "2% interest
per month", "2% monthly interest", "12% annual interest") or before it ("a monthly interest
rate of 1.5%", "the interest rate per quarter is 3%"). The slider and the sums keep a yearly
rate: one charged by a period is the percent times its periods a year, as an APR is (2% a
month is 24%, a card's 0.05% a day 18.25%), and the block and the market note say both ("2%
a month (24% a year)"); the card's rate slider is then labelled "Yearly rate"
(`money.yearly_rate`; a card's APR says so already). A mortgage, a car or a student loan is
quoted by the year only, so a rate said by another period there ("a $25,000 car loan at 1.9%
a month") works no numbers (`Product.yearly_only`); on any other product a yearly rate that
comes to more or less than the product is plausibly charged (`RateLookup.plausible`, else
the widest of its family's: a loan 1 to 40%) was a yearly rate said casually, so it is not
worked (2026-11-14 reviews, `fits.py`). A period said as a time is none ("6% a month from
now", "a year later", "a month ago", "in a month", "for a year"). A period word in the
percent's sentence that belongs to nothing else leaves the rate unknown, never yearly ("The
bank charges 2% on the unpaid balance each month", "at 2%, charged monthly", "1.5%,
applied monthly to the balance", "interest accrues daily"); one in brackets beside the
percent is its own ("2% (per month)" is 24% a year). A percent said "in" a thing ("1% a
month in fees") or in a sentence about none of the loan's things ("My salary is $60,000 a
year at 3% raise; my car loan is $20,000") is no rate. Savings compound by their
rate's period unless the request says otherwise. A describing word alone after a percent
("1.5% monthly", "4% quarterly", "2% interest monthly") may be the rate's period or how often
it is paid or compounded, so it is not worked unless it is a year's ("6% annually"); one
before a payment or a compounding ("6% monthly payments", "5% quarterly compounded") is not
the rate's. "1% pm" is per month, as "p.m." and "pa" are. A period said of the interest
"at" the percent ("monthly interest at 2%") or away from it ("interest per month at the rate
of 2%", "pays interest each month at 4%") must be the one the percent has, or a year's, or
nothing is worked. A follow-up rate after a rate by the month ("what about 1.5%?") goes to
the model. A count of payments is a term at its frequency ("48 monthly payments" is 4 years,
"8 equal quarterly payments" 2, "24 EMIs" 2) only in the loan's own sentence and only opened
by "in", "with", "over", "by" or "for", or as an item between commas ("car loan $30k, 72
monthly payments, 6.9% apr"). Any other count there ("I'm three monthly payments behind",
"I can afford 400 monthly payments", "made 12 monthly payments", "after 24 monthly
payments") is no term: beside a term the user gives it changes nothing, and with none it
leaves the term unknown. A count with no frequency of its own must be the term's at the
loan's schedule ("for 3 years, 36 payments"; "for 3 years, 12 payments" works none). A
length in weeks or quarters is a term only after "for" or "over", with the loan repaid in
it, as an item, or naming the loan ("over 8 quarters", "repay it in 26 weeks", "a 26-week
loan"); any other ("in 3 weeks", "30 weeks pregnant", "a 2-week vacation", "200 quarters in
a jar") is about something else, and the term is read without it. A length in days said
as the term works no numbers. A first ask's term is held to what a follow-up's is: on the
product's term slider and at least two payments ("for 2 weeks", "900 monthly payments" and
"if I wait 3 months to buy" on a mortgage work none). A sum said after
its frequency is paid by it ("36 monthly deposits of $200" deposits 200 a month for 3 years,
never a start of 200; "quarterly deposits of $500" pays in each quarter, which no product
works).

**Whose payments, and what shape** (`ownership.py`, `fits.py`; a third review, 2026-11-14,
found "a $20,000 car loan at 6% with 24 monthly payments missed" worked over 24 months, "and
we pay our insurance in 4 quarterly payments" setting the loan's schedule, "the first one
made today" and "a final balloon of $5,000" worked as an ordinary loan, and "2% per mth" as a
yearly 2%). A count of payments is the loan's term only when its clause's subject or object
is the loan ("A $20,000 car loan at 6% with …", "repay it in …", "is to be repaid in …",
"The rate is 2% on a $10,000 loan … with quarterly payments"), the clause follows the loan
after a comma, or the payments are said to be on it ("12 quarterly payments on a loan of
10,000"; never "on my old car" or "her loan"), and only when nothing follows them but the
clause's end, a sum, a term, a rate or the loan ("missed", "already made", "left",
"deferred", "that I missed" make it none). A length still to run ("3 years left") reads no
term. The loan's sentences that time its first payment otherwise than one period after the
loan is made ("the first one made today", "beginning at the end of the third year",
"starting 6 months from now", "in advance", "at the beginning of each year", "after a 2 year
deferment", "a 6-month grace period", "after graduation", "on signing"), or leave a part of
it to its end ("balloon", "residual", "a final payment", "a lump sum", "a guaranteed future
value", "$10,000 due at the end"), or put another sum into it ("a $1,200 warranty rolled
in"), work no numbers; "the first due one year from now" and "at the end of the first year"
are the ordinary timing and are worked. A grace period of days or weeks is a late fee's
window, not a deferral. A period the vocabulary does not read ("per semester", "per 30 days",
"per six months", "/ fortnight") and a rate not charged on the balance ("9% flat", "2% per
month flat", "6% add-on") leave the rate unknown, never yearly; "per mth", "pcm", "per
calendar month", "p/m" and "per qtr" are read. A rate in words ("six percent") or with no
percent ("interest rate: 6") is none the reader certifies, so today's average never takes its
place. A savings rate said as its year's yield ("4.5% APY", "AER") compounds once a year at
it; a loan's effective rate ("EAR", "an effective annual rate of 12.68%") works none. Two
loans named by their own words ("my car loan … my student loan", "a car loan …; I also have
a mortgage", a savings account beside a personal loan), two sums borrowed together ("$20,000
for a car and $5,000 for a motorbike"), a savings goal ("to have $20,000 in 10 years") and a
length in another of the app's languages ("25 Jahre") work none. A length joined to a noun
that is not the loan's ("a 3-year warranty") or said in a clause about none of its things
("we plan to stay 7 years") is no term. A sum with spaced thousands ("down 5 000") is read
where a comma-grouped one is.

A term the user didn't give comes from the row's default (a 30-year mortgage, a 5-year car loan),
and the reply says it assumed one. A count no word says how often it is paid ("60 payments")
or a length no term counts ("in 90 days"), when the request gives no other term, works no
numbers: a term is never assumed beside one the user stated. A term in words is read as in digits ("seven years",
"twenty-five years", "two and a half years", "one hundred twenty months"), by the first ask, the follow-up grammar and the
two-line loan alike (`phrases.py`). A length of time that is no term is left out: an age, time
gone by or a gap ("thirty years old", "ten years ago", "five years apart", "been paying for
three years", "twelve months of payments", "the past 2 years", and any "for N years" in a
clause about time already spent paying or holding a loan: "I've been paying my mortgage at
4% for five years", "we've had our loan for 5 years"; looking at, thinking about or saving
for a new loan keeps its term). A currency named before its sum ("Birr 3,000", "USD 500")
marks it as money; an exchange rate ("USD 1 = ETB 57", "57 birr to the dollar"), a note or
coin ("Birr 500 notes") and the same sum said again ("that's about USD 21,600") are no sum
(`sums.py`).

Which sum is the loan (`loan_sums.py`; live 2026-10-31, a house that "costs Birr 250,000" with
"Birr 50,000 which he will use as a deposit" was worked as a 250,000 loan):

- A sum said to be borrowed or owed ("borrow 20k", "still owe 20k") is the loan as it stands;
  money put down came off it already. "Borrowed" and "borrows" name a loan only when no
  product's own word does, and only as one lent at a rate above 0 and repaid in payments,
  never interest-free and from no one but a lender (`Product.asked_words`, `fits.lends`):
  "Ato Kebede borrowed Birr 10,000 at 1.5% per month and repays it in 18 equal monthly
  payments" is a loan, "I borrowed $15,000 for a car" a car loan, and "Tom borrowed $2,000
  at 8% per annum. How much interest after 3 years?", "He borrowed $50,000 from his uncle
  with no interest, payments of $1,000 a month" and "my sister borrowed $200 from me and
  paid back 10%" no loan at all (2026-11-14 reviews). A loan that states its payment ("my
  payment is $100 a month", "48 monthly payments of $500") with no term or no rate asks for
  what is missing, so none is assumed.
- Otherwise the price less the sum put down, said as a down payment or a deposit, also in a
  clause after it ("which he will use as a deposit"; not a deposit with a landlord, a bank or
  a booking), or as paid toward it when "the rest" is borrowed ("she pays $5,000 and borrows
  the rest").
- One sum named as the loan ("a $15,000 car loan", "a 300k mortgage") beside others is the loan.
- Two sums, one said to be a price and none borrowed or named a loan ("costs 250,000 and I have
  50,000 saved", "the difference between a $300,000 house and a $350,000 house"), name no loan,
  and none is assumed: the model answers. An income ("my salary is $90,000", "I make 80k a
  year") is never a candidate. A rate they didn't give comes from today's average when there
is one; otherwise the model asks for it.

## Follow-ups

"hmm what if i only do 3 years instead" right after a money reply is that request with the term
changed, and the server works it and sends the card exactly as for a first ask. The follow-up
chips under a money reply ask exactly this; before, the model did the arithmetic itself and was
off by dollars (live 2026-10-25: $340.58 a month for $340.45).

- The server works two changes only, both common and safe: a new term ("3 years", "36 months",
  "over 4 years", "a 15 year mortgage", "make it 4 years", "pay it off in 2 years") and a new
  rate with its words ("at 6%", "6% apr", "6% interest", "the rate is 6%", "a 6% rate"). The line
  must ask for the change: it opens (after "hmm", "ok", "so") with "what if", "what about", "how
  about", "and", "or", "make it", "try", "do", "go with" or "i only do", or ends with "instead"
  or "instead of N". Every other change (a price or amount, a down payment, a card payment or
  balance, a savings deposit or start, used or new) and every other line ("36 months?", "7%",
  "is it 6%?") goes to the model, as before. Four reviews (2026-10-25) of wider readers each
  found new shapes they misread, and a misread follow-up is a wrong number the reply calls the
  answer: a model year as a price, a card payment ("my payment is 3%") as the APR, "it's 40k
  miles" as a $40,000 loan, "it's been 5 years" as a 5-year mortgage.
- The line is read by a positive grammar (`change_line.py`): every word must belong to the frame,
  a term or rate phrase, or a short filler list. Any other word ("miles", "payment", "make",
  "been", "then", "from", "left") means no follow-up. "6% for 10 years" without "at" is a rate
  for a while, "at 5 years" and "in 2 years" are points in time, "interest only" is another kind
  of loan, and a line about the person ("what if I'm 30 years") changes nothing.
- The new value must lie on the slider the request's last card had (`fence.slider_range`): a
  mortgage runs 5 to 40 years, so "2 years" is no new term.
- The turn passes the user's earlier lines and the last reply (`turn_prep/money.py`), each
  line in the parts its own turn read it in (a multi-part line's plan, read in the pool with the
  message), so "set a reminder for 9 tomorrow and what's the payment on a 20000 car loan at 6%"
  is the 20000 loan, not one of 9. A line the pool did not plan (one with no text) ends the run;
  it is never planned on the event loop. The request a line changes is the last one in the user's
  last three lines, and every line after it must be a change of it too; a line about something
  else, or a change the server left to the model, ends the run.
- The follow-up's average is read again for its own kind and term. When that is not the rate
  the last reply's card showed (a stand-in the first time, the used-car average now), the
  block says the rate changed and why.
- The money block tells the model which inputs changed and that the numbers below are the
  answer, never to be redone from the earlier reply.

## A loan told over two lines

"I am planing to buy a car", a reply asking new or used and the budget, then "20k with 6
percent" is a car loan of 20,000 at 6%, worked by the server with its card. Neither line is a
request on its own, so before (live 2026-10-25) the model did the sums and was off ($1,930
interest where 20k at 6% over 36 months is $1,904). Both lines are read by a positive grammar
(`purchase.py`); any word outside it leaves the line to the model, as before.

- The user's line before says only that they are buying what a loan product finances, its
  `goods` (a car, truck, SUV or vehicle; a house, home or condo): "I am planning to buy a
  car", "we want to buy a used car", "buying a house for 400k", "House buying for 400k", "I'm
  getting a 30k truck next month". Not "I bought a car last week", "buy a house in minecraft",
  "buying a car for my son" or a line that also asks something. A used car there is the
  used-car loan, as in one line.
- With no price there, this line is only an amount and a rate ("with", "at"), and maybe a term:
  "20k with 6 percent", "$20,000 at 6% apr", "20k at 6% for 3 years". The amount is the loan's,
  as "car loan 20k at 6%" reads in one line. "20k steps with 6 percent incline", "my car does
  20k miles a year", "20k with 6 percent growth for 3 years" and a salary line are not.
- With a price there, a bare amount is not certain: "60k at 6 percent", after the reply asked
  for the down payment and the rate, may be either, so it goes to the model. Only an amount
  said to be down is read ("60k down at 6 percent", "with 60k down", "down payment of 60k at
  6%"), and the loan is the price less it. The reply's question is not read to decide.
- A down payment after a line with no price ("Down payment 3k" after "20k with 6 percent")
  goes to the model: whether the 20k was the price or the loan was never said.
- A what-if after the loan ("what if 3 years instead") changes it like any other request.

## A request told over many lines, read by a model

The owner's chat (2026-11-22): "Is it a good idea to buy a car for 40k?", "My monthly is
20k", "What would be my exact monthly payment ?", "The interest is 6", "Down payment is 20
percent", "72 months", then a mortgage the same way. No word rule read any line (each holds
one value, or none, and "The interest is 6" has no percent), so every turn was `money: None`
and the reply's model did the sums: $542 for 72 months where the loan costs $530.33, and a
"correction" of $4,563.29 to a wrong $4,550.63.

**Two options compared.** The model's reading gives a value the user compares twice ("compare a
3yr loan vs 5yr loan on 8k at 8%": `years` 3 and `years` 5); the server works both, says each
one's results and what the second costs beside the first (a gap in months between the two as
shown: 33.7 and 20.1 are 13.6 apart), and the card shows the first; the block says its sliders
reach the other only when the second value lies on the first's slider (a 100k loan is not on a
5k loan's 1,000-20,000 slider) (the reply had worked them itself, $250.73 and $1,732.60 for
$250.69 and $1,732.67; jordan#155). Both values must be in the user's last line: a second
value a later line gives is a change of mind or a misreading ("Down payment is 20 percent"
read as a rate), never an option. Options that differ in more than one value, a third
option, a value no slider holds (two home prices beside an income), a price or a down payment
compared (each moves the amount and the cash paid at once), two terms at a rate the
user did not give (each term has its own average), or a value compared that another product
would work, work nothing. A reply that
compares states two payments, so the agreement line (`agreement.py`) is not added to it.

A turn no word rule reads, whose read (`chat.decision.turn_decision`) says it is about the user's
money (`subject` money), now has a model write the chat's request down (`model_read`,
`ROUTING.money_read`, `money_read_enabled`, waited on at most `money_read_timeout_seconds`):
whether the last message asks for a figure (advice, "is 3 per hour a good salary?", "should
I buy new or used?", is not), the product, and each value the request uses as it stands now,
the latest when the user changed it, with the words that state it. The server holds every
value to the chat (`read_check`): its quote is in one of the user's lines and holds that
number ("40k", "$1 million", "The interest is 6", "72 months"); an income said by the month
is no year's. Only an amount the last reply proposed, which the user asked it to choose ("U come
up with the loan amount"), may be quoted from a reply; it is said as the reply's in the block.
A rate or a term only a reply assumed is dropped, and the default or today's average stands
in, said as assumed. A value that fails, two values for one slot that are no comparison
(below), two slots for one value that disagree ("30k car, 5k down or 20% down" read as a sum
down of 5,000 and a share down of 20%, or a card's APR and rate apart), a rate above the product's
plausible range, a share down outside 0 to 100%, or a term ("for 24 months") or a percent the
user's last line states for a slot the reading left empty (its default or today's average would
take the user's own value's place: "780 a month at 4% for 24 months" got a 10-year card) works
nothing: the reply's model answers.
A loan's term off its product's slider (a "mortgage" over 36 months) is the plain loan's. A
request with values but nothing to size it (no amount yet) gets a block that asks for it and
works nothing; a reading with no value at all is left to the reply. The turn's read is
waited on here at most `live_read_wait_seconds`, as the reply waits on it anyway; small talk
is never waited on. `tests/behavior/money_eval.py` measures the path on
`money_corpus.json` (56 lines: the owner's chat, loans, cards and savings told over several
lines, what an income affords, savings goals, and look-alikes that must get no card).

## Today's rates

`rates.py` looks up today's average with one web search through the web-search module's own
cached search, for example "average 30-year fixed mortgage rate this week the United States".
One small structured read (`ROUTING.background`, validated by `RateReading`) takes the rate, the
date it describes and the URL that states it from the top results. The reading counts only when:

- the rate lies in the product's plausible range (`RateLookup.plausible`);
- the date parses and is no older than the row's `fresh_days` (and not in the future);
- the URL is one of the pages the search returned;
- that page gives the date itself (`stated_by`): its published day, or the date written in its
  title, text or address with its year (numbers in the country's order: 10/16/2026 in the United
  States, 16/10/2026 elsewhere), or the month or quarter a monthly or quarterly figure describes.
  A 2017 press release read as "as of Nov 26, 2026" stood under every card payoff before this.

Anything else is no average. One answer serves every turn for the same product, term bucket
and country for `money_rate_cache_seconds`, so most turns never search; an answer with no checked
rate is kept a quarter of an hour, and turns asking while a lookup runs share it. A miss searches
on the turn's reservation (its message on Free, one of its daily searches on Pro) beside the
turn's own search, never in its place (`web_search.side_search_budget`).

The country comes from the request's currency (birr → Ethiopia), else the user's saved place,
else the United States; the query carries it, so every country takes the same path.

The lookup starts with the turn. It is waited on before the prompt only when the numbers need it
(no rate given, or "what are rates now?"), for at most a few seconds; otherwise it runs while the
reply streams and the finalize pass collects it. No average means no note and no marker; the
model is told never to state a market rate itself, and a rates question without one says it
could not find today's figure.

The note compares the user's rate with the average. A rate below `average ÷ ratio` or above
`average × ratio` (`money_unrealistic_ratio`, default 2) "is not realistic"; any other gets
"for reference"; a rate taken from the average says so. The server writes the note, with the
average's date and a link to its source. A note for reference is said once while an earlier
reply in the turn's recent window still holds it (`note.said_before`; a regenerate's own reply
does not count); the card keeps its marker.

## The `calculator` fence

The server appends it after the reply; the model never writes one. JSON, one object:

```json
{
  "v": 1,
  "product": "loan",
  "title_key": "money.title.mortgage",
  "currency": "USD",
  "controls": [
    {"name": "amount", "label_key": "money.amount", "format": "money",
     "min": 50000, "max": 1000000, "step": 5000, "value": 300000},
    {"name": "rate", "label_key": "money.rate", "format": "percent",
     "min": 0, "max": 15, "step": 0.05, "value": 1,
     "marker": {"value": 6.27, "label_key": "money.average", "as_of": "2026-10-16",
                "source": "Mortgage Rates - Freddie Mac",
                "source_url": "https://www.freddiemac.com/pmms"}},
    {"name": "years", "label_key": "money.term_years", "format": "years",
     "min": 1, "max": 40, "step": 1, "value": 30}
  ],
  "readouts": [
    {"name": "payment", "label_key": "money.monthly_payment", "format": "money",
     "primary": true, "tree": {"op": "...", "a": []}},
    {"name": "interest", "label_key": "money.total_interest", "format": "money", "tree": {}},
    {"name": "total", "label_key": "money.total_paid", "format": "money", "tree": {}}
  ]
}
```

- `product` is the product's family: `loan`, `card_payoff`, `savings`, `afford`, `goal` or
  `goal_time`. An output the block says but the card does not show (`Output.on_card`) has no
  readout.
- `format` is a closed list: `money`, `percent`, `years`, `months`, `number`.
- Each readout's `tree` is over the control names only. A value that is not finite (a card
  payment that never pays off) shows the readout's `never_key` text, or a dash.
- `marker` is optional: today's average on the rate slider, with its date, the source's title
  and, optionally, `source_url` (the page the rate came from).
- `currency` is the one the request named, else the user's saved place's, else USD when no
  place is saved (`currencies.currency_for`). It is "" only for a saved place the list does not
  know; the phone then shows plain numbers, no symbol.
- Labels are i18n keys the phone translates; there is no English text in the fence.
- The server checks every tree before sending: only the closed operations and declared names,
  finite at the asked values and at every corner of the control ranges where the formula is
  defined, and equal to the server's own numbers at the asked values. A card that fails is not
  sent; the reply still has its worked numbers.

## Label keys

The fence names text by key, and the phone translates it in all eight languages. Every key starts
with `money.`; the phone refuses a fence whose `title_key` or `label_key` doesn't, and shows a
fallback (the title "Loan", an empty label, a dash) for a `money.` key it has no text for, never
the raw key. Keys the phone has (a server test, `test_money_label_keys.py`, holds the catalog to them):

| Use | Keys |
|-----|------|
| `title_key` | `money.title.mortgage`, `money.title.car`, `money.title.personal`, `money.title.student`, `money.title.loan`, `money.title.card`, `money.title.savings`, `money.title.investing`, `money.title.afford`, `money.title.goal` |
| control `label_key` | `money.amount`, `money.rate` (a rate said by a shorter period: `money.yearly_rate`), `money.term_years`, `money.term_months`, `money.balance`, `money.apr`, `money.payment`, `money.start`, `money.deposit`, `money.income`, `money.debts`, `money.goal`, `money.extra_payment` |
| readout `label_key` | `money.monthly_payment` (a loan paid otherwise: `money.quarterly_payment`, `money.semiannual_payment`, `money.yearly_payment`, `money.weekly_payment`), `money.total_interest`, `money.total_paid`, `money.months_to_payoff`, `money.final_balance`, `money.total_deposited`, `money.interest_earned`, `money.most_loan`, `money.most_payment`, `money.deposit_needed`, `money.months_to_goal`, `money.interest_saved` |
| readout `never_key` | `money.never` ("Never at this payment"; a loan or card payment that never pays off), `money.never_goal` ("Never at this deposit"; deposits that never reach a goal) |
| marker `label_key` | `money.average` ("Avg {{value}} · {{date}}"); with no `as_of` the phone uses `money.average_undated` |

The phone's own keys, not sent by the server: `money.average_a11y`, `money.average_a11y_undated`,
`money.source`, `money.source_undated` (the line under the card naming the marker's source and
date), `money.reset`, `money.reset_a11y`, and the counted `money.years_count` / `money.months_count`
that print a `years` or `months` value ("30 years"; a `months` readout counts a last part-month).

On the phone: the card is `components/rich/CalculatorBlock.tsx`, its reader `lib/money/calculator.ts`,
its formatting `lib/money/format.ts` (money in the fence's `currency` and the app's language: to the
cent, rounded half up, thousands grouped, as the server's `school_rounding.money_amount` writes every
sum, owner 2026-12-02; a currency with no minor unit keeps none). Tapping the marker sets the slider to the marker's
exact value. Where the user left the sliders survives the list recycling the card and is cleared at
sign-out. Copy and Read aloud leave the card out: the reply's own text states its numbers.

Control names per product: mortgage `amount, rate, years`; car `amount, rate, months`; student `amount, rate, years`; personal `amount, rate, months`; loan `amount, rate, years`; card `balance, apr, payment`; savings and investing `start, deposit, rate, years`; afford `income, debts, rate, years`; goal `goal, start, rate, months`; time to a goal `goal, start, deposit, rate`; a loan paid off sooner `amount, rate, months, extra`. A car or personal loan's, a loan paid off sooner's and a goal's term is `months`; time to a goal has no term (it is the readout); every other term is `years`.

## The formula tree

The same closed language the catalog's expressions use (`expression.py`), as JSON, never as
text:

| Node | JSON |
|------|------|
| number | `{"n": 0.05}` |
| name (a control, or `pi`) | `{"v": "rate"}` |
| `+ - * / ^` | `{"op": "+", "a": [left, right]}` |
| unary minus | `{"op": "neg", "a": [x]}` |
| function (`sqrt sin cos tan asin acos atan exp log abs floor`) | `{"fn": "log", "a": [x]}` |
| condition | `{"op": "if", "a": [{"cmp": ">", "a": [left, right]}, then, else]}` |

`cmp` is one of `> >= < <= ==`. Division by zero, a negative base to a fractional power or a
function outside its domain gives no number (the phone shows a dash). Depth is at most 32 and a
tree at most 512 nodes.

`docs/fixtures/formula_tree_cases.json` holds trees, values and the server's result; the phone's
jest test evaluates each and must agree to 1e-9 relative (`null` means no number). The server
test that writes it runs with `UPDATE_FORMULA_TREE_FIXTURE=1`.
