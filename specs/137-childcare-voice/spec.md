# Spec 137: speaking to the childcare journal

Owner decisions of 29 December 2026: the alpha uses the dictation of the phone's own keyboard. A microphone inside Butler comes
later, with the engine that wins the speech-to-text benchmark. Synthetic data only.

## Slice A: dictated sentences (built; no migration, grant, route or model)

The parent taps the text box, dictates, reviews and saves, as with typing. Butler receives text only.

- R1. "From 13:00 to 14:20" on a sleep or a feeding is its start and its length: "de 13h à 14h20", "from 1 PM to 2:20 PM",
  "13:00 - 14:20". Before this, "de 13h à 14h20" was saved as 780 minutes of sleep.
- R2. A time of day is never a length: "nap 13h", "until 14h", "dodo 02h30". It is asked. "2h30" stays a length.
- R3. "Sieste de 1h30 à 14h" is a length at a time. "Sieste de 1h à 2h20" can be both, so it is asked.
- R4. A sleep that would end later than now is asked; a night belongs to the day before after one tap.
- R4a. A length is the time that really passed, also when the clocks change in between. A start or an end in the hour that is
  repeated or skipped is asked, on every day that is offered, and its length is never guessed.
- R5. "Noon", "midday", "midi" and "mediodía" are 12:00. "Midi et demi", "repas de midi" and midnight are asked.
- R6. "120 millilitres", "drank", "a bu" and "bebió" are read as a feeding.
- R7. "Carrots, chicken and pasta" is one meal. After a comma, only a list that ends in "and" with at most three words each
  counts as foods.
- R8. A line may start with its time: "12h05 : dodo".
- R9. What is shown, and what is saved as a text, are the parent's own words. Anything not understood is still asked.

Limits: a list without commas ("carrots chicken and pasta") keeps the first two together. Two events without "and" or a
full stop between them are one question. A nappy change "from 14:00 to 14:10" is asked, since it has no length. Two naps in one line
are asked.

## Slice B: a microphone in Butler (later, design only)

A push-to-talk button; speech becomes text on the Mac, without network access; the sound is deleted right after; the same review
before saving. The benchmark's winner is used. The container, the model file and the page's microphone permission need the
owner's approval first.
