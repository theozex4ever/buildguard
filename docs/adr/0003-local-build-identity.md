# Identify game exports by their contents

Testers may receive packaged games without source access or a commit hash. BuildGuard references trusted local export directories outside the repository and records a SHA-256 fingerprint of the exported game files at registration, avoiding upload and archive storage. Before automated execution, the runner checks the fingerprint and refuses changed contents until registered as a new build, preserving the meaning of earlier results.
