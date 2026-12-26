# Security policy

## Report a security problem privately

Use [Report a vulnerability](https://github.com/lisu188/clash-hd/security/advisories/new)
for issues that could affect other players or their files. Avoid posting a
security report in a public issue or pull request.

Include the launcher version from **Information**, the operating system,
where you obtained the download, a short description of the impact and
steps to reproduce it with synthetic files when possible. A file's SHA-256
is useful for identifying a build. Remove account details, personal paths,
credentials and tokens. Keep game executables, DLLs, saves, screenshots,
memory dumps and generated game folders private.

## Which build to check

The current release candidate is **1.0.0-rc.1**. For a build from source or
GitHub Actions, include the commit ID and workflow run link if available.
A stable display setting refers to gameplay testing. It does not describe
security support for an old package.

Use the [Windows setup guide](docs/hd/INSTALL.md) to identify the project ZIP.
The launcher requires a local GOG installation. It never needs a GOG password.
If a game file or wrapper is missing, repair the installation through GOG.
Do not replace it with a binary from an issue attachment or DLL site.

For ordinary setup or rendering problems, use [the issue tracker](https://github.com/lisu188/clash-hd/issues/new)
with redacted error text.
