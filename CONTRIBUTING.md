# Contributing

Pull requests are welcome. Fork the repository, make your change on a branch and open a pull request
against `main`. The maintainer reviews and merges.

A pull request must pass the **required** check:

- tests on Ubuntu, macOS and Windows
- JavaScript files parse
- `CHANGELOG.md` has a section for the version in `build.py`
- `package.json` matches `build.py` (change `build.py`, then run `python3 build.py`)
- every local file the extension loads is listed in `.vscodeignore`

Run the same tests before you push (needs Python 3 and Node 22):

```bash
python3 -m unittest discover -s tests
```

```bash
node --test tests/test_dashboard.js tests/test_org.js
```

```bash
python3 build.py
```

Add a test with each fix or feature. Do not include prompts, handoff files or keys in a pull request.
Contributions are released under the [MIT license](LICENSE).
