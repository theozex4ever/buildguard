# Separate local game execution from the portfolio demo

Reviewers need to reproduce the portal workflow without Swordster files. Demo mode uses isolated synthetic records and clearly labelled simulated evidence. For local verification a separate Python CLI checks the fingerprint, runs only explicitly configured trusted exports, collects diagnostics and submits results through the API. This keeps game startup and timeouts outside web requests.
