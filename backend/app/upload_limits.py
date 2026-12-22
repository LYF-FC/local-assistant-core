"""Byte and time bounds of the binary PDF upload and the local-folder filing (spec 112).

One place for the numbers the API, the parser exchange and the folder destination share. The PDF worker
runs in its own image and repeats MAX_PDF_BYTES; a test fails if the two differ.
"""

LEGACY_BYTES = 131072  # the base64 JSON path, text originals and the managed archive copy
MAX_PDF_BYTES = 8 * 1024 * 1024  # one PDF original, upload through filing
UPLOAD_SECONDS = 60  # the whole request body must arrive within this time
UPLOAD_CONCURRENCY = 2  # request bodies read at the same time per API process
HEADER_CHARS = 6144  # the encoded metadata header
MAX_RETAINED_BYTES = 64 * 1024 * 1024  # per owner: originals of every revision plus text

# Spec 120 (provisional number): isolated background OCR candidate. These are safety ceilings so the candidate
# can run, not measured budgets and not final resource settings. pdf-worker/worker.py repeats the page and
# deadline numbers; a test fails if they differ.
OCR_SYNC_PAGES = 2  # the synchronous OCR path, unchanged
OCR_BACKGROUND_PAGES = 12  # background mode only, development/test candidate stacks
OCR_BACKGROUND_SECONDS = 120  # whole-request deadline inside the PDF worker for the background mode
OCR_BACKGROUND_API_SECONDS = 130  # how long the application waits for that reply
OCR_QUEUE_DEPTH = 10  # jobs queued or running, all owners
OCR_MAX_ATTEMPTS = 3  # claims of one job before it fails
OCR_MAX_RETRIES = 3  # owner retries of one failed job
OCR_LEASE_SECONDS = (
    180  # a running job whose lease passed is reaped (longer than the worker deadline)
)
OCR_BACKOFF_SECONDS = 30  # times the attempt number, after the parser was unavailable
