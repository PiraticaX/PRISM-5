# cryptographic-lab/

The post-quantum cryptography laboratory is implemented in `backend/app/services/crypto.py`
(ML-DSA FIPS 204 and ML-KEM FIPS 203 via pyca/cryptography 50 on OpenSSL) and exposed through
`/api/crypto/*` and the PRISM-SHIELD screen. The 27-case laboratory test suite (PQC-T01 … T14) runs
from the UI or `POST /api/crypto/test-suite`. See documentation/CRYPTOGRAPHIC_RESEARCH.md.
No private keys are stored in this repository; keys are generated at runtime and sealed in the
keystore under `PRISM_STORAGE_DIR/keystore` with `PRISM_KEYSTORE_KEY`.
