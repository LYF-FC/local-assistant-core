# Spec 124: a separate PDF reader for background OCR

Follows [spec 120](../120-background-ocr-candidate/spec.md). Gate 6, DOC-02. Synthetic data only. No activation, migration, grant, new route or changed limit. This document claims no gate acceptance.

## Problem

`pdf-worker/worker.py` handles one request at a time. In the background OCR candidate, the OCR worker and the API share that process. A background job may use it for 120 seconds, while an upload waits at most 20 seconds for its text. An upload made during a job is therefore stored with its text extraction `unavailable`, although nothing is wrong with the file or the reader.

## What changes

1. The background OCR stack starts a second reader, `pdf_ocr_worker`: the same image and the same confinement (no network, read-only root, no capabilities, same process and memory limits), on its own socket volume. The OCR worker mounts only that volume. The API mounts only the interactive one.
2. A reader is started for one lane. Without an argument it is interactive and accepts plain text and short OCR (`OCR1`). With `--background` it accepts only `OCR2`. It closes a request of the other lane without parsing, which the application already treats as an unavailable reader. A wiring mistake therefore fails visibly and cannot bring the blocking back.
3. An unknown argument stops the reader at start.

## What does not change

Page, time, size and text limits, the job table and its fence, one running job at a time, the restriction to development and test, the family installation, and every stack that does not use the background override.

## Known limits

- The interactive reader still handles one request at a time. A synchronous two-page OCR (18 seconds) can still delay an upload made in the same moment. Page-by-page background OCR for all scans removes that case; it is part of the big-document work.
- The candidate stack uses up to 384 MB and one CPU more while it runs.

## Acceptance

- Each reader answers its own lane and stays silent on the other (unit).
- The second reader has the same confinement as the first (unit, on the Compose files).
- With the background reader frozen, the API still reads an upload and a short scan, and a background request to the interactive reader is refused (containers phase, hosted CI).
- The existing background OCR tests pass unchanged on the new wiring.
