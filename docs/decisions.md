# Why it is built this way

## Why two searches

A search by meaning turns the question and each passage into a vector and looks for close ones. It finds "injury at the workplace" when someone writes "I got hurt". It is weak at codes, names and labels, which look alike to it.

A keyword search (BM25) is the opposite. A rare word such as `severity::2` counts a lot, a common one hardly at all.

The two kinds of score can't be compared, so the lists are merged by rank: a passage gets 1 / (60 + rank) from each list, and the sums decide. No weight had to be tuned.

## Why BM25 is written here and not taken from a library

Qdrant stores sparse vectors and multiplies in how rare each word is. What remains is a formula of three lines and the question of what a word is, and that second part matters. `CI/CD`, `severity::2` and `gitlab.com` are kept whole and in parts, and `$5,000` matches `5000`.

## Why a reranker

The two searches look at the question and the passage separately. A reranker reads them together, which is far more precise and far too slow for 42,000 passages. It is fast enough for 24.

## Why the quote comes before the sentence

The model must fill in a form: passage number, quote, sentence, in that order. With the quote already written, the sentence can lean on it. A quote is also something that can be checked without any model: it is in the passage or it isn't. Only case, spacing and punctuation may differ. An earlier version let a long quote differ by a word or two, and so accepted "may carry over" where the source says "may not carry over". With the strict rule, the 60 test questions lose one sentence, from a quote that skipped the number of a list item. No measured share changes.

If the quote is real but the number of the passage is wrong, the citation is corrected instead of thrown away.

## Why the check uses other models

A model that made something up will often agree with itself. The two judges are small classifiers trained to compare a claim with a source. They run on the CPU in a fraction of a second, and they cost nothing per question.

They were chosen because they fail differently. One marks single words it doubts, the other judges the whole sentence. The average of the two was better than either alone. The threshold is the plain 0.5 and was not tuned.

In whole answers the check is stricter than in that test. With a 4B model it held back 8 right answers out of 60 and stopped 2 of the 5 wrong ones. The right ones were mostly short ones such as "The weekly support call for Europe is held on Thursday", where the source says "EMEA". On the practice questions I tried four other ways to ask the judges, and none kept more true sentences without letting more false ones through, so the check stayed as it was.

## How answers are counted

Each question has a pattern for its key fact, such as `31 days`. After reading all 60 answers I widened three patterns that had rejected a right answer in other words ("does not need approval", "fiscal year 2024" for "FY24"). A wrong answer is one that is shown and lacks the key fact.

## Why removed sentences are shown

Hiding them would look better and be less honest. A reader who sees that a sentence was removed, and why, can open the source and decide.

## Why old passages stay

When a page changes, its old passages get an end date and stay in the index. That makes questions about the past possible, and an update never has to delete anything. The cost is a larger index: a year with five versions holds about 69,000 passages instead of 42,000.

One limit: a passage has a single start and end. If a passage is removed and later comes back word for word, it counts as never having been away.

## Why access is a filter and not a rule in the prompt

"Don't mention the salary page" in a prompt is a request, and requests can be talked around. A filter inside the search is a guarantee: the passage never reaches the model. In a real company the reader would come from the login. Here it is a menu, so that you can see the difference.

## What is missing

- Questions that need several pages at once ("compare the leave in France and Germany") work only if one search finds both.
- There is no conversation. Each question stands alone.
- Images and linked files such as PDFs are not read.
