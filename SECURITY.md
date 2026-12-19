# Security Policy

## Supported Versions
| Version | Supported |
| :--- | :--- |
| `1.0.x` | Yes |

## Security Design
- **Bring Your Own Key (BYOK):** KursorAI never ships bundled API keys or central proxy servers. Your `GEMINI_API_KEY` stays locally inside `.env` (gitignored).
- **Zero Hidden Telemetry:** Audio/screen data streams only to the Gemini API endpoints authorized by your own key.
- **Safety Guardrails:** Dedicated **`F9`** abort hotkey, destructive-command confirmation (`CONFIRM_DESTRUCTIVE=true`), self-window protection shield, and SHA-256 checksums (`SHA256SUMS.txt`) on every release.

## Reporting a Vulnerability
If you discover a security vulnerability, **please do not open a public issue with exploit details or exposed secrets.**

Instead, report it privately via **GitHub Security Advisories** (`Security` tab → `Report a vulnerability`) on:
https://github.com/root-subhan-dev/kursor-ai/security/advisories

Please include a short description, reproduction steps, and potential impact.
