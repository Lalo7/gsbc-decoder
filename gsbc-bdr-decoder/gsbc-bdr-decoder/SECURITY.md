# Security and data handling

## Sensitive data

GSBC dumps can contain a VIN, ECU serial and part numbers, and recorded driving data. Treat them
as confidential.

- Do **not** attach real XML files or reports to issues or pull requests.
- `.gitignore` excludes `*.xml` and `*.pdf` except the synthetic files in `examples/`.
- If you accidentally commit real data, remove it from the history (for example with
  `git filter-repo`) and contact the maintainer.

## Reporting a vulnerability

Please open a private security advisory on GitHub (Security tab > "Report a vulnerability")
instead of a public issue.
