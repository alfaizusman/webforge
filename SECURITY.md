# Security

## Build privately

The website URL you enter and the IPA download link appear in workflow run
logs and the job summary. Anyone who can see the repository can see them.
Always run builds in a **private** copy of this repo — never in a public
one.

## Secrets

- `GOFILE_TOKEN` and `DROPDRIVE_TOKEN` are optional. Add them only as
  repository secrets in your private copy, never commit them to code.
- The workflow passes all inputs to scripts through environment variables,
  never by interpolating them into shell commands.
- URLs with embedded credentials (`https://user:pass@host`) are rejected so
  credentials can't end up baked into an IPA or printed in logs.

## Reporting

Found a security issue? Please open an issue describing the problem without
including any tokens, private URLs, or download links.
