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
