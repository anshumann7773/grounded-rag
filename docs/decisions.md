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

The model must fill in a form: passage number, quote, sentence, in that order. With the quote already written, the sentence can lean on it. A quote is also something that can be checked without any model: it is in the passage or it isn't. Only case, spacing and punctuation may differ. An earlier version let a long quote differ by a word or two, and so accepted "may carry over" where the source says "may not carry over". The strict rule costs little: with the 4B model, 4 of 266 sentences fail it.

If the quote is real but the number of the passage is wrong, the citation is corrected instead of thrown away.

## Why the check uses other models

A model that made something up will often agree with itself. The two judges are small classifiers trained to compare a claim with a source. They run on the CPU in a fraction of a second, and they cost nothing per question.

They were chosen because they fail differently. One marks single words it doubts, the other judges the whole sentence. The average of the two was better than either alone. The threshold is the plain 0.5 and was not tuned.

## Why the judges mark a sentence and don't remove it

At first they could remove it. By themselves they looked good enough for that: they catch 93% of made-up mistakes. In whole answers they were not. With 189 questions, they took away 15 right answers of a 4B model, 17 of a 9B model and 20 of a 35B model, and did not lower the number of wrong ones. With the 9B model they even added 3 wrong ones: the sentence that answered the question was removed, and a side remark stayed behind as the answer.

There are two reasons. A model's own mistakes are not like the made-up ones: it copies a real sentence that belongs to another country or another team, so sentence and source agree. And the judges doubt short, true sentences such as "The weekly support call for Europe is held on Thursday", where the source says "EMEA".

A quote and a number can be compared exactly, so those tests still remove a sentence. The judges give an opinion, so the reader gets to see it: the sentence stays, marked "not confirmed". This was decided with the test questions themselves, after a test with 60 of them had already pointed the same way. The smaller practice set has too few such cases to decide it.

## How answers are counted

Each question has a pattern for its key fact, such as `31 days`. A wrong answer is one that is shown and lacks the key fact.

A pattern can be unfair in both directions, so the answers of all three models were read next to it. Some patterns rejected a right answer in other words ("6-hour" for "6 hours") and were widened. Others accepted too much, for example a word that was already in the question, and were tightened. A test now makes sure that repeating the question never counts as right. The patterns are the same for every model.

The questions were written by an AI model that looked at randomly chosen passages, from as many different pages as possible. The ones for choosing settings are kept apart.

## Why removed sentences are still listed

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
