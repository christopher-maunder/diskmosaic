# Contributing to DiskMosaic

Thanks for helping. Bug reports, ideas and pull requests are all welcome.

## Reporting a problem

Open an issue with what you did, what you expected and what happened. Include your
operating system and the output of `DiskMosaic --version` (or Help ▸ About), which
shows the exact build.

**Security problems** (for example a way to make DiskMosaic delete something it
shouldn't) shouldn't go in a public issue. Report them privately from the repository's
**Security** tab ("Report a vulnerability").

## Making a change

1. Fork the repository (or, if you have access, work in it directly).
2. Create a branch named after the kind of change. Pull requests from other branch
   names fail the checks.

   | Branch | Kind of change |
   | --- | --- |
   | `fix/short-name` | a bug fix |
   | `feature/short-name` | a new function or a minor change |
   | `major/short-name` | a major overhaul |

3. Run DiskMosaic from source and run the tests (see the README):

   ```
   python -m venv .venv && source .venv/bin/activate
   pip install -r requirements.txt -c packaging/constraints.txt
   python -m unittest discover -s tests
   python -m diskmosaic ~
   ```

4. Open a pull request into `main`. The checks run the tests on Linux. After a pull
   request is merged, the macOS and Linux apps are built from `main`.

Keep changes focused: one fix or feature per pull request. Add a test when you change
the scanner, the tile map or the version rules.

## Releases

Merged changes are released together when the maintainer starts a release. The version
goes up by the biggest change included: a `fix/` branch raises 0.0.1, a `feature/`
branch 0.1.0 and a `major/` branch 1.0.0. See "Making changes and releases" in the
README.

By contributing, you agree that your contribution is released under the project's
[MIT License](LICENSE).
