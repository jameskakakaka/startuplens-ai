# Vietnamese intent test set

`vi_test.jsonl`: 80 Vietnamese customer-support utterances, 5 per intent for 16 of
the 77 BANKING77 intents. Written by hand for this project (by the AI assistant
that helped build it; pending review by the author), not translated from BANKING77.
It is used only for **zero-shot cross-lingual evaluation**: no Vietnamese text
is used in training. Macro-F1 is computed over the 16 intents present, while the
model predicts among all 77.
