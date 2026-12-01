# Security policy

## Reporting a vulnerability

Please do **not** open a public issue for a security problem. Use GitHub's private reporting instead: on the repository page, open **Security → Report a vulnerability**. You will get an answer there; please allow up to 14 days.

Useful details: the version or commit (`genein --version`), the operating system (Linux, or Windows with WSL2), how to reproduce the problem, and what an attacker could do with it.

## Scope

Gene-In runs locally. The dashboard listens only on `127.0.0.1` and requires the session address printed when it starts. Reports about the dashboard, the command line, the installers, the handling of input files (FASTQ, FASTA, manifests) and the release packages are in scope. Scientific limitations (for example sensitivity on real samples) are not security issues; please open a normal issue for them.

## Supported versions

Only the latest release receives security fixes.

---

# Política de segurança (PT)

Não abra uma issue pública para um problema de segurança. Use o relato privado do GitHub: na página do repositório, **Security → Report a vulnerability**. Informe a versão ou o commit (`genein --version`), o sistema (Linux ou Windows com WSL2), como reproduzir e o que um atacante conseguiria fazer. Só a release mais recente recebe correções de segurança.
