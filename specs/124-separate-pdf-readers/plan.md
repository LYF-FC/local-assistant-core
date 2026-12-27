# Plan: spec 124

- `pdf-worker/worker.py`: one start argument, one check in the request handler.
- `infra/core/ocr-background.override.yml`: service `pdf_ocr_worker`, volume `pdf_ocr_socket`, the OCR worker's dependency and mount.
- `scripts/test-containers.sh`: the frozen-reader check in the existing `ocr_candidate` phase.
- `backend/tests/test_pdf_ocr_worker.py`: lanes, start argument, Compose confinement.

A threaded reader was rejected: one process would then hold several documents at once, and its memory and process limits would be shared. A priority queue was rejected because a running job still blocks.
