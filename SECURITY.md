# Security

PHANTOM runs generated tests in a subprocess with a reduced environment (no API keys), a timeout, and network access limited to localhost. This is process isolation, not a container: only run missions against sites you control. Destructive actions require explicit approval.

To report a vulnerability, please use GitHub's private reporting: **Security › Report a vulnerability** on this repository, rather than a public issue.
