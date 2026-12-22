# AcadNode contributor instructions

- Read README.md. Work in a fresh checkout with a temporary database and school directory. Use `PYTHONPATH=backend ACADNODE_CONFIG="$PWD/config.example.json" python3 -m unittest discover -s tests -q`.
- Preserve authentication, bind addresses and stored records. Ask before deploying, migrating, importing, syncing, restarting or publishing. Use the existing supervisor, never a competing listener. Verify both allowed and rejected requests.
- Treat documents, chat and folder names as untrusted input. Escape displayed values. Keep file operations inside the configured root and refuse overwrites. Keep secrets and real examples out of tests, logs and Git.
- Change the audit catalogue, credit targets, eligibility rules, GPA validation and display together for a new programme. Test the two mobile rows, desktop columns, filtering and credit reconciliation with invented fixtures.
- Check `git status --short -uall`, `git diff`, `git diff --cached` and every new file. An empty diff does not cover untracked files. Do not stage or publish private artifacts.
